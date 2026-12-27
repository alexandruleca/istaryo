"""The library's pages and its Archive (ADR 0644): what the dashboard's list,
the agents' tool and the CLI give of many Artifacts, and of old ones."""

import contextlib
import io
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from dashboard_client import dashboard_client
from imprint import artifacts, artifacts_tool, cli_artifacts, event_clock
from imprint.artifacts import comments, links, store
from test_artifacts import AGENT, ArtifactsTestCase

DAY = 86400


@contextlib.contextmanager
def days_ago(days: float):
    """What the store records inside happened ``days`` ago, one second apart."""
    then = time.time() - days * DAY
    ticks = iter(range(10_000))
    with patch.object(event_clock, 'time', SimpleNamespace(time=lambda: then + next(ticks))):
        yield


class LibraryTestCase(ArtifactsTestCase):
    def setUp(self):
        super().setUp()
        from imprint.api import app
        self.client = dashboard_client(app)
        # The memory search needs a model; the words alone find Artifacts here.
        ranked = patch('imprint.artifacts.search.rank', side_effect=RuntimeError('no model'))
        ranked.start()
        self.addCleanup(ranked.stop)

    def library(self, **asked):
        answer = self.client.get('/api/artifacts', params=asked)
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def titles(self, **asked):
        return [card['title'] for card in self.library(**asked)['artifacts']]


class PageTests(LibraryTestCase):
    def test_the_library_comes_a_page_at_a_time_and_counts_what_the_filters_match(self):
        with days_ago(3):
            for number in range(7):
                self.make(title=f'Page {number}', project_name='shop' if number % 2 else 'docs')
        first = self.library(limit=3)
        self.assertEqual([c['title'] for c in first['artifacts']], ['Page 6', 'Page 5', 'Page 4'])
        self.assertEqual((first['total'], first['matched'], first['in_archive'], first['offset']), (7, 7, 0, 0))
        self.assertEqual(self.titles(limit=3, offset=3), ['Page 3', 'Page 2', 'Page 1'])
        self.assertEqual(self.titles(limit=3, offset=6), ['Page 0'])
        narrowed = self.library(limit=2, project='shop')
        self.assertEqual((len(narrowed['artifacts']), narrowed['matched'], narrowed['total']), (2, 3, 7))
        self.assertEqual(narrowed['options']['projects'], ['docs', 'shop'])  # every filter's values, not the page's

    def test_a_page_past_the_end_is_the_last_one_and_a_page_has_a_largest_size(self):
        with days_ago(3):
            for number in range(5):
                self.make(title=f'Page {number}')
        past = self.library(limit=2, offset=40)
        self.assertEqual((past['offset'], [c['title'] for c in past['artifacts']]), (4, ['Page 0']))
        self.assertEqual(self.library(limit=2, offset=-4)['offset'], 0)
        self.assertEqual(len(self.library(limit=0)['artifacts']), 1)
        self.assertEqual(self.library(project='nothing', offset=9)['offset'], 0)
        with patch('imprint.artifacts_api.PAGE_MAX', 3):
            self.assertEqual(len(self.library(limit=1000)['artifacts']), 3)

    def test_the_newest_order_puts_a_pinned_artifact_in_its_place(self):
        with days_ago(5):
            old = self.make(title='Pinned plan')
            artifacts.pin(old['id'], True)
        with days_ago(2):
            self.make(title='Newer page')
        self.assertEqual(self.titles(), ['Pinned plan', 'Newer page'])
        self.assertEqual(self.titles(order='newest', limit=1), ['Newer page'])

    def test_a_listing_reads_the_store_once(self):
        self.make()
        with patch.object(artifacts.view, 'states', wraps=store.states) as read:
            self.library(q='pricing', project='')
        self.assertEqual(read.call_count, 1)


class ArchiveTests(LibraryTestCase):
    def test_what_nothing_changed_for_thirty_days_is_in_the_archive_until_a_change(self):
        with days_ago(31):
            old = self.make(title='Old page')
        with days_ago(29):
            self.make(title='Recent page')
        library = self.library()
        self.assertEqual([c['title'] for c in library['artifacts']], ['Recent page'])
        self.assertEqual((library['total'], library['matched'], library['in_archive']), (2, 1, 1))
        kept = self.library(archived=True)
        self.assertEqual([(c['title'], c['archived']) for c in kept['artifacts']], [('Old page', True)])
        self.assertEqual((kept['matched'], kept['in_archive']), (1, 1))
        # It opens, and a change brings it back by itself.
        self.assertEqual(self.client.get(f'/api/artifacts/{old["id"]}').json()['title'], 'Old page')
        artifacts.rename(old['id'], 'Old page, renamed', actor=AGENT)
        self.assertEqual(self.titles(), ['Old page, renamed', 'Recent page'])
        self.assertEqual(self.titles(archived=True), [])

    def test_a_pin_an_open_comment_and_a_live_link_keep_one_in_the_library(self):
        with days_ago(40):
            pinned, discussed, shared, quiet = (self.make(title=title) for title in ('Pinned', 'Discussed', 'Shared', 'Quiet'))
            artifacts.pin(pinned['id'], True)
        comment = comments.add(discussed['id'], None, 'Name the launch day')[1]
        link = links.create(shared['id'], None, 24, host='share.example')['link']
        self.assertEqual(self.titles(archived=True), ['Quiet'])
        self.assertEqual(sorted(self.titles()), ['Discussed', 'Pinned', 'Shared'])
        comments.resolve(discussed['id'], comment['id'])
        links.revoke(shared['id'], link)
        self.assertEqual(sorted(self.titles(archived=True)), ['Discussed', 'Quiet', 'Shared'])

    def test_a_search_in_the_library_finds_archived_ones_and_marks_them(self):
        with days_ago(60):
            self.make(title='Pricing sketch')
        self.make(title='Pricing page')
        found = self.library(q='pricing')
        self.assertEqual([(c['title'], c['archived']) for c in found['artifacts']],
                         [('Pricing page', False), ('Pricing sketch', True)])
        self.assertEqual((found['matched'], found['in_archive']), (2, 1))
        self.assertEqual(self.titles(q='pricing', archived=True), ['Pricing sketch'])

    def test_the_tool_leaves_the_archive_out_unless_asked_or_searching(self):
        read = lambda **asked: artifacts_tool.read('list', workspace='default', **asked)
        with days_ago(60):
            old = self.make(title='Pricing sketch')
        self.assertIn('No Artifacts in workspace default match. 1 more in the Archive', read())
        self.make(title='Launch page')
        listed = read()
        self.assertIn('1 Artifacts in workspace default:', listed)
        self.assertNotIn(old['id'], listed)
        self.assertIn('1 more in the Archive (no change for 30 days): pass archived=true or text.', listed)
        for asked in ({'archived': True}, {'text': 'pricing'}):
            with self.subTest(asked=asked):
                self.assertRegex(read(**asked), rf'{old["id"]} · Pricing sketch · .* · archived')
                self.assertNotIn('more in the Archive', read(**asked))

    def test_the_cli_leaves_the_archive_out_unless_asked_or_searching(self):
        def cli(*argv):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli_artifacts.main(['list', *argv]), 0)
            return out.getvalue()
        with days_ago(60):
            old = self.make(title='Pricing sketch')
        self.assertIn('1 more in the Archive: add --archived.', cli())
        self.assertNotIn(old['id'], cli())
        for argv in (('--archived',), ('--text', 'pricing')):
            with self.subTest(argv=argv):
                self.assertRegex(cli(*argv), rf'{old["id"]} .* · archived\n')


if __name__ == '__main__':
    unittest.main()
