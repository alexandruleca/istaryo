"""What a sync session reports when its relay cannot be reached or closes the
connection (T-k6g9x): plain words that name the relay, never the socket's or
websockets' own text. A pair records the session's last error as last_error,
which the phone's Check sync and the laptop's Devices show
(tests/test_sync_pairs.py checks that record)."""
import asyncio
import json
import os
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs

import websockets
from websockets.asyncio.server import serve
from websockets.protocol import State

from imprint import config, sync_ws
from imprint.sync_ws import RELAY_TOO_BIG, SyncPolicy
from test_sync_live import STATS
from emulation import slack

BOTH, SEND, RECEIVE = (SyncPolicy.parse(direction) for direction in ('both', 'send', 'receive'))
# One record far larger than any handshake frame, so only the data goes over the relay's limit.
EXPORT = [json.dumps(line) for line in (
    {'kind': 'meta', 'datasets': {'memories': 1, 'facts': 0}, 'vectors': True},
    {'kind': 'batch', 'dataset': 'memories', 'seq': 1, 'records': [{'content': 'x' * 20_000, 'vector': [0.5]}]},
    {'kind': 'done'},
)]
LIMIT = 10_000
PEER_LEFT = 'The relay closed the connection because the other device disconnected before the sync finished'


class LimitedRelay:
    """Pairs provider and consumer by room as cmd/relay.go does, with a read
    limit of ``LIMIT`` bytes: a message over it closes the sender's connection
    with ``close`` (1009 there) and the other one's with 1001 "peer
    disconnected"."""

    def __init__(self, close=(1009, 'message too big')):
        self.close = close
        self.rooms: dict[str, dict] = {}

    async def handler(self, ws):
        room, _, query = ws.request.path.lstrip('/').partition('?')
        role = parse_qs(query)['role'][0]
        peers = self.rooms.setdefault(room, {})
        peers[role] = ws
        other_role = 'consumer' if role == 'provider' else 'provider'
        while other_role not in peers:
            if ws.state is State.CLOSED:
                return
            await asyncio.sleep(0.005)
        other = peers[other_role]
        try:
            async for frame in ws:
                if len(frame) > LIMIT:
                    await ws.close(*self.close)
                    break
                await other.send(frame)
        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            await other.close(1001, 'peer disconnected')


def errors(events):
    return [event['message'] for event in events if event['type'] in ('error', 'warning')]


class RelayErrorTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        for item in (patch.object(config, 'get_data_dir', return_value=Path(directory.name)),
                     patch.dict(os.environ, {'IMPRINT_WORKSPACE': ''}),
                     patch.object(sync_ws, 'export_lines', Mock(return_value=EXPORT)),
                     patch.object(sync_ws, 'process_import_buffer', Mock(return_value=STATS))):
            item.start()
            self.addCleanup(item.stop)
        config.register_workspace('team')

    def sync(self, relay, consumer):
        """Serve 'team' through ``relay`` and join it with ``consumer``'s
        directions; returns each side's errors and warnings."""
        async def run():
            async with serve(relay.handler, '127.0.0.1', 0) as server:
                endpoint = sync_ws.Relay('ws', f"127.0.0.1:{server.sockets[0].getsockname()[1]}")
                provider_events: list[dict] = []
                ready = asyncio.get_running_loop().create_future()

                async def provide():
                    room = {}
                    async for event in sync_ws.serve_session('team', BOTH, endpoint):
                        provider_events.append(event)
                        if event['type'] == 'room':
                            room = event
                        elif event.get('status') == 'waiting':
                            ready.set_result(room)
                        elif event['type'] == 'approval_required':
                            sync_ws.submit_approval(room['session_id'], 'accept')

                task = asyncio.create_task(provide())
                room = await asyncio.wait_for(ready, slack(10))
                consumer_events: list[dict] = []
                async for event in sync_ws.receive_session(endpoint, room['room_id'], room['pin'], 'team', consumer):
                    consumer_events.append(event)
                    if event['type'] == 'confirm_push':
                        sync_ws.submit_approval(consumer_events[0]['session_id'], 'accept')
                await asyncio.wait_for(task, slack(10))
                return provider_events, consumer_events

        provider_events, consumer_events = asyncio.run(run())
        return errors(provider_events), errors(consumer_events)

    @staticmethod
    def alone(session):
        """A session's errors, run until it ends."""
        async def run():
            return errors([event async for event in session])
        return asyncio.run(run())

    def test_a_message_over_the_relays_limit_is_named_on_the_serving_side(self):
        # The serving device sends the pull: the relay closes its connection with 1009.
        provider, consumer = self.sync(LimitedRelay(), RECEIVE)
        self.assertEqual(provider, [RELAY_TOO_BIG])
        self.assertEqual(consumer, [PEER_LEFT])

    def test_a_message_over_the_relays_limit_is_named_on_the_joining_side(self):
        # The joining device sends the push: the relay closes its connection with 1009,
        # whether it notices while sending or while waiting for the push's answer.
        _, consumer = self.sync(LimitedRelay(), SEND)
        self.assertEqual(consumer, [RELAY_TOO_BIG])

    def test_any_other_close_on_the_joining_side_says_the_relay_closed_it_and_why(self):
        _, consumer = self.sync(LimitedRelay(close=(1011, 'internal error')), SEND)
        self.assertEqual(consumer, ['The relay closed the connection before the sync finished: internal error'])

    def test_a_relay_that_refuses_the_connection_is_named_in_both_roles(self):
        with socket.socket() as probe:  # a port where nothing listens
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        relay = sync_ws.Relay('ws', f'127.0.0.1:{port}')
        said = f'This device could not reach the relay at ws://127.0.0.1:{port}: the connection was refused'
        self.assertEqual(self.alone(sync_ws.serve_session('team', BOTH, relay)), [said])
        self.assertEqual(self.alone(sync_ws.receive_session(relay, 'room', 'pin', 'team', BOTH)), [said])

    def test_a_relay_that_does_not_answer_or_cannot_be_found_is_named_in_plain_words(self):
        relay = sync_ws.Relay('wss', 'relay.example.net')
        for error, why in ((TimeoutError(), 'it did not answer in time'),
                           (socket.gaierror(-2, 'Name or service not known'), 'its address could not be found'),
                           (OSError(101, 'Network is unreachable'), 'check that it runs and that this device is online')):
            with patch.object(sync_ws, 'ws_connect', side_effect=error):
                for session in (sync_ws.serve_session('team', BOTH, relay),
                                sync_ws.receive_session(relay, 'room', 'pin', 'team', BOTH)):
                    self.assertEqual(self.alone(session),
                                     [f'This device could not reach the relay at wss://relay.example.net: {why}'])


if __name__ == '__main__':
    unittest.main()
