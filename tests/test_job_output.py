"""A job's log shows its output as it is printed, not when the job ends, and
its stream replays that log and closes once the job has ended."""

import asyncio
import json
import os
import sys
import textwrap
import unittest
from unittest.mock import patch

from imprint import api, queue
from test_queue_priority import QueueCase
from emulation import slack, until


class JobOutputTests(QueueCase):
    def test_python_output_reaches_the_log_while_the_job_runs(self):
        # Into a pipe, Python holds stdout back in blocks unless the job's
        # environment says otherwise; an ingest showed no line for minutes.
        seen = self.root / 'seen'
        child = textwrap.dedent(f'''
            import os, time
            print("Scanning")
            deadline = time.monotonic() + {slack(20)}  # longer than the test waits for this line
            while not os.path.exists({str(seen)!r}) and time.monotonic() < deadline:
                time.sleep(0.05)
        ''')

        async def scenario():
            job_id = queue.enqueue('status', {})
            run = asyncio.create_task(queue._run_job(queue.get_job(job_id)))
            log = queue._logs_dir() / f'{job_id}.log'

            def printed():
                return log.exists() and 'Scanning' in log.read_text(encoding='utf-8')
            if await until(lambda: run.done() or printed(), 15, every=.05) and not run.done():
                seen.touch()
            while_running = seen.exists()
            await run
            return while_running

        with patch.dict(os.environ), \
                patch.object(queue, '_build_argv', return_value=[sys.executable, '-c', child]):
            os.environ.pop('PYTHONUNBUFFERED', None)
            self.assertTrue(asyncio.run(scenario()))


class JobStreamTests(QueueCase):
    """GET /api/jobs/{id}/stream, read the way the server sends it."""

    async def open(self, job_id):
        response = await api.api_job_stream(job_id)
        self.addAsyncCleanup(response.body_iterator.aclose)
        return response.body_iterator

    async def next(self, stream):
        chunk = await asyncio.wait_for(anext(stream), slack(10))
        return json.loads(chunk.removeprefix('data: '))

    async def rest(self, stream):
        """Every event left, which must include the stream's end."""
        async def read():
            return [json.loads(chunk.removeprefix('data: ')) async for chunk in stream]
        return await asyncio.wait_for(read(), slack(20))

    def job(self, child):
        """A waiting job that runs this Python source."""
        argv = patch.object(queue, '_build_argv', return_value=[sys.executable, '-c', textwrap.dedent(child)])
        argv.start()
        self.addCleanup(argv.stop)
        return queue.enqueue('status', {})

    async def run_job(self, job_id):
        await asyncio.wait_for(queue._run_logged(queue.get_job(job_id), None), slack(20))

    def scenario(self, steps):
        """Run steps in one loop, closing the streams it opened."""
        streams = []
        self.addAsyncCleanup = lambda close: streams.append(close)

        async def run():
            try:
                await steps()
            finally:
                for close in streams:
                    await close()
        asyncio.run(run())
        self.assertEqual(queue._STREAMS, {}, 'a closed stream is forgotten')

    def output(self, *lines):
        return [{'type': 'output', 'text': line} for line in lines]

    def test_a_stream_opened_after_a_job_ended_replays_it_and_closes(self):
        for code, status in ((0, 'done'), (3, 'failed')):
            with self.subTest(status=status):
                async def steps():
                    job_id = self.job(f"import sys; print('first'); print('last'); sys.exit({code})")
                    await self.run_job(job_id)
                    expected = [*self.output('first\n', 'last\n'), {'type': 'done', 'exit_code': code, 'status': status}]
                    self.assertEqual(await self.rest(await self.open(job_id)), expected)
                    self.assertEqual(await self.rest(await self.open(job_id)), expected, 'and again')
                self.scenario(steps)

    def test_a_stream_opened_while_the_job_waits_shows_lines_as_they_are_printed(self):
        async def steps():
            seen = self.root / 'seen'
            job_id = self.job(f"""
                import os, time
                print('early')
                deadline = time.monotonic() + {slack(20)}
                while not os.path.exists({str(seen)!r}) and time.monotonic() < deadline:
                    time.sleep(0.02)
                print('late' if os.path.exists({str(seen)!r}) else 'nobody read the first line')
            """)
            stream = await self.open(job_id)
            run = asyncio.create_task(self.run_job(job_id))
            self.assertEqual([await self.next(stream)], self.output('early\n'))
            self.assertFalse(run.done())
            seen.touch()
            self.assertEqual(await self.rest(stream),
                             [*self.output('late\n'), {'type': 'done', 'exit_code': 0, 'status': 'done'}])
            await run
        self.scenario(steps)

    def test_a_job_that_ends_while_its_log_is_replayed_still_ends_the_stream(self):
        async def steps():
            job_id = self.job('')
            self.set_status(job_id, 'running')
            log = queue._logs_dir() / f'{job_id}.log'
            log.write_text('replayed\n', encoding='utf-8')
            stream = await self.open(job_id)
            # The stream stands between the last line it replayed and its wait.
            self.assertEqual([await self.next(stream)], self.output('replayed\n'))
            with log.open('a', encoding='utf-8') as out:
                out.write('written meanwhile\n')
            queue._finalize(job_id, status='failed', exit_code=1, error=None)
            queue._wake_streams(job_id, ended=True)
            self.assertEqual(await self.rest(stream), [*self.output('written meanwhile\n'),
                                                       {'type': 'done', 'exit_code': 1, 'status': 'failed'}])
        self.scenario(steps)

    def test_a_slow_reader_misses_nothing_beside_a_fast_one(self):
        # One shared event let the fast reader take the slow one's wake-up,
        # and output past 20,000 lines never reached a live reader.
        count = 20_050

        async def steps():
            job_id = self.job(f"for n in range({count}): print(n)")
            slow, fast = await self.open(job_id), await self.open(job_id)
            run = asyncio.create_task(self.run_job(job_id))
            self.assertEqual([await self.next(slow)], self.output('0\n'))
            expected = self.output(*(f'{n}\n' for n in range(count))) + [{'type': 'done', 'exit_code': 0, 'status': 'done'}]
            self.assertEqual(await self.rest(fast), expected)
            await run
            self.assertEqual(await self.rest(slow), expected[1:])
        self.scenario(steps)

    def test_a_line_is_sent_once_it_is_whole(self):
        async def steps():
            job_id = self.job('')
            self.set_status(job_id, 'running')
            log = queue._logs_dir() / f'{job_id}.log'
            whole = 'één regel\n'.encode()
            log.write_bytes(b'before\r\n' + whole[:1])  # half a character
            stream = await self.open(job_id)
            self.assertEqual([await self.next(stream)], self.output('before\n'))
            following = asyncio.create_task(self.next(stream))
            await asyncio.sleep(0)
            log.write_bytes(b'before\r\n' + whole + b'no newline')
            queue._wake_streams(job_id)
            self.assertEqual([await following], self.output('één regel\n'))
            queue._finalize(job_id, status='done', exit_code=0, error=None)
            queue._wake_streams(job_id, ended=True)
            self.assertEqual(await self.rest(stream), [*self.output('no newline'),
                                                       {'type': 'done', 'exit_code': 0, 'status': 'done'}])
        self.scenario(steps)

    def test_every_other_way_a_job_ends_closes_its_stream(self):
        async def cancelled_while_waiting(job_id):
            # As the API's worker threads do.
            await asyncio.to_thread(queue.cancel, job_id)

        async def cancelled_with_its_process_gone(job_id):
            self.set_status(job_id, 'running')
            await asyncio.to_thread(queue.cancel, job_id)

        async def reaped(job_id):
            self.set_status(job_id, 'running')
            queue._reap_dead_running()

        async def never_started(job_id):
            with patch.object(queue, '_build_argv', side_effect=OSError('no CLI')):
                await self.run_job(job_id)

        for end, status in ((cancelled_while_waiting, 'cancelled'), (cancelled_with_its_process_gone, 'cancelled'),
                            (reaped, 'cancelled'), (never_started, 'failed')):
            with self.subTest(end=end.__name__):
                async def steps():
                    job_id = self.job('')
                    stream = await self.open(job_id)
                    events = asyncio.create_task(self.rest(stream))
                    await asyncio.sleep(0)  # it waits now
                    self.assertIn(job_id, queue._STREAMS)
                    await end(job_id)
                    self.assertEqual(await events, [{'type': 'done', 'exit_code': None, 'status': status}])
                self.scenario(steps)


if __name__ == '__main__':
    unittest.main()
