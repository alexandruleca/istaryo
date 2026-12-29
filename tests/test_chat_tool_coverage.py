"""Every read tool the MCP server's results suggest is one chat can call.

Search, graph_scope and neighbors end their results with follow-ups such as
get_memory(memory_id="…"); a chat that cannot run them answers with
"[tool error] unknown tool" instead of reading the evidence."""
import inspect
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastmcp import Client

from imprint import api, chat, chat_memory, chat_store, imprint_graph, read_api, server

# Tools that change state or this session, or plan with their own model:
# chat offers its own write tools and recall would nest a model in a model.
# Board tools act as an agent session (ADR 0210), and mend_repair and mend_decide require a running mending (ADRs 0313, 0491).
# Artifacts are published by agent sessions; the dashboard shows them on its own page (ADR 0410).
# Chat has its own set_reminder, set_timer, list_reminders and cancel_reminder (ADR 0158).
# Connectors are for the person's agents: Chat answers from memory, and may do so with a company's model.
NOT_FOR_CHAT = {"store", "delete", "purge_sources", "kg_edit", "ingest_url", "ingest_content",
                "use_workspace", "device_context", "recall", "skill_edit", "tasks", "task_edit", "mend_repair", "mend_decide",
                "artifacts", "artifact_edit", "connectors", "remote_control", "reminders"}


class NativeReadImportsTests(unittest.TestCase):
    def test_native_read_clients_do_not_load_the_mcp_adapter(self):
        import os
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        for module in ('imprint.recall', 'imprint.chat', 'imprint.voice_api'):
            with self.subTest(module=module), tempfile.TemporaryDirectory() as data:
                code = (f'import {module}\n'
                        'import sys\n'
                        'assert "imprint.server" not in sys.modules, "MCP adapter imported"\n'
                        'assert "fastmcp" not in sys.modules, "FastMCP imported"\n')
                entered = subprocess.run([sys.executable, '-c', code], cwd=root, text=True, capture_output=True,
                                         env={**os.environ, 'IMPRINT_DATA_DIR': data}, timeout=30)
                self.assertEqual(entered.returncode, 0, entered.stderr)


class CoverageTests(unittest.IsolatedAsyncioTestCase):
    async def test_every_suggested_read_tool_is_offered(self):
        async with Client(server.mcp) as client:
            mcp_tools = {tool.name for tool in await client.list_tools()}
        source = inspect.getsource(server) + inspect.getsource(read_api)
        suggested = {name for name in mcp_tools if re.search(rf'\b{name}\(', source)}
        self.assertIn("get_memory", suggested)
        missing = sorted((suggested - NOT_FOR_CHAT) - set(chat.TOOLS))
        self.assertEqual(missing, [], f"suggested by results but not offered to chat: {missing}")

    def test_mend_repair_is_not_exposed_in_chat(self):
        self.assertNotIn("mend_repair", chat.TOOLS)
        self.assertNotIn("mend_decide", chat.TOOLS)

    def test_voice_gets_every_read_tool(self):
        offered = {schema["function"]["name"] for schema in chat._tool_schemas(read_only=True)}
        for name in ("search", "get_memory", "neighbors", "graph_scope", "file_chunks", "read_source", "kg_query"):
            self.assertIn(name, offered)
        self.assertNotIn("store", offered)

    def test_get_memory_takes_either_spelling_of_the_id(self):
        calls = []
        original = read_api.get_memory
        read_api.get_memory = lambda **kw: calls.append(kw) or "ok"
        try:
            self.assertEqual(chat._run_tool("get_memory", {"id": "abc"}, "default", True), "ok")
            self.assertEqual(chat._run_tool("get_memory", chat._typed_args("get_memory", {"memory_id": "def", "max_chars": "200"}), "default", True), "ok")
            self.assertIn("missing required memory_id", chat._run_tool("get_memory", {}, "default", True))
        finally:
            read_api.get_memory = original
        self.assertEqual([c["memory_id"] for c in calls], ["abc", "def"])
        self.assertEqual(calls[1]["max_chars"], 200)


class DashboardWordingTests(unittest.TestCase):
    def test_the_page_names_every_tool_a_reply_may_call(self):
        """A tool the page has no name for reads "Looked something up" in the simple dashboard, also when it wrote."""
        conversation = Path(__file__).resolve().parents[1] / 'imprint/ui/src/components/conversation'
        # A reply adds these itself; no registry holds them.
        offered = {*chat.TOOLS, chat.ASK_USER, chat_memory.TOOL, 'read_chat_section'}
        for file, table, key in (('tool-row.tsx', 'MEMORY_TOOLS', r'^  (\w+): \{'), ('tool-runs.ts', 'MEMORY_KINDS', r'(\w+): "')):
            with self.subTest(table=table):
                source = (conversation / file).read_text(encoding='utf-8')
                body = re.search(rf'^const {table}\b.*?= \{{\n(.*?)^\}};', source, re.S | re.M)
                self.assertIsNotNone(body, f'{file} has no {table}')
                named = set(re.findall(key, body[1], re.M))
                self.assertEqual(sorted(offered - named), [], f'name these chat tools in {table} of {file}')
                self.assertEqual(sorted(named - offered), [], f'chat has no such tool any more: {table} of {file}')


class FailedCallTests(unittest.TestCase):
    """The pages say "Saved a memory" of a call only when it did (T-kmqfy)."""

    def setUp(self):
        self.enterContext(patch.dict(os.environ, {'IMPRINT_DATA_DIR': self.enterContext(tempfile.TemporaryDirectory())}))
        os.environ.pop('IMPRINT_WORKSPACE', None)
        for store in (chat_store, imprint_graph):
            store._close_all()
            self.addCleanup(store._close_all)

    def outcome(self, name, **args):
        result = chat._run_tool(name, args, 'default', False)
        return chat.call_failed(name, result), result

    def test_a_write_that_wrote_nothing_failed(self):
        failed, added = self.outcome('kg_add', subject='api', predicate='uses', object='Postgres')
        self.assertFalse(failed, added)
        fact = int(re.search(r'fact:(\d+)', added)[1])
        self.assertFalse(self.outcome('kg_invalidate', fact_id=fact)[0])
        with patch('imprint.cli_ingest_url.ingest_one', side_effect=[(3, 'stored'), (0, 'skipped-unchanged'), (0, 'HTTP 404')]), \
                patch.object(server.vs, 'get_url_sources', return_value={}):
            page = {'url': 'https://example.com/plan'}
            self.assertEqual([self.outcome('ingest_url', **page)[0] for _ in range(3)], [False, False, True])
        with patch.object(server.vs, 'store', side_effect=OSError('no space left')):
            self.assertTrue(self.outcome('store', content='The launch is Friday.')[0])
        for name, args in (('kg_invalidate', {'fact_id': fact}), ('kg_add', {'subject': 'api', 'predicate': 'uses', 'object': ''}),
                           ('cancel_reminder', {'id': 'nothing1'})):
            failed, result = self.outcome(name, **args)
            self.assertTrue(failed, f'{name}: {result}')

    def test_a_read_that_read_nothing_failed(self):
        with patch.object(read_api, 'chunk_rows', return_value=[]), patch.object(read_api, 'summary_row', return_value=None), \
                patch.object(read_api, 'gone_sources', return_value={}):
            for name in ('file_chunks', 'file_summary', 'read_source'):
                failed, result = self.outcome(name, source='docs/launch.md')
                self.assertTrue(failed, f'{name}: {result}')

    def test_only_what_the_tool_did_not_do_counts(self):
        repeated = '[repeated call] {} already ran with these arguments in this reply (call 1).'
        for name, result, failed in (
            ('store', 'Stored [1a2b3c4d]', False), ('store', 'Error: workspace unknown', True),
            # Its result is above, so it was read; a reminder asked for twice was not set twice.
            ('search', repeated.format('search'), False), ('set_reminder', repeated.format('set_reminder'), True),
            ('cancel_reminder', 'Cancelled "call Dan" (was tomorrow at 10:00).', False),
            ('cancel_reminder', '"call Dan" is already cancelled.', True),
            # Looked, and there was nothing; words of another tool mean nothing here.
            ('search', 'No results.', False), ('neighbors', 'No neighbors for 1a2b3c4d.', False),
            ('search', 'No chunks found for: a line of a document', False),
            # A passage opens with its bracketed source.
            ('read_chat_section', '[chat-source-1 …]\nPage two of it.', False),
            ('ask_user', 'No answer came within 30 minutes.', False), ('edit_file', 'Edited notes/plan.md', False),
        ):
            with self.subTest(name=name, result=result):
                self.assertIs(chat.call_failed(name, result), failed)

    def test_an_opened_chat_says_which_calls_failed(self):
        sid = chat_store.create_session()
        for role, content, tool in (('user', 'Remember the launch', None), ('tool', 'Error: the disk is full', 'store'),
                                    ('tool', 'Stored [1a2b3c4d]', 'store'), ('assistant', 'Saved now.', None)):
            chat_store.append_message(sid, role, content, tool_name=tool)
        messages = api.api_chat_get_session(sid)['messages']
        self.assertEqual([message.get('failed') for message in messages], [None, True, False, None])


def _hits(*ids):
    return "Workspace: default.\n" + "".join(
        f"[{n}] id:{memory} sim:0.5 | project:p | source:{memory}.md\ntext of {memory}\n\n" for n, memory in enumerate(ids, 1))


class GuessedFilterTests(unittest.TestCase):
    """The model's tag filters are guesses; a wrong one must not hide the answer."""

    def run_search(self, filtered, unfiltered, **filters):
        calls = []

        def search(**kw):
            calls.append(kw)
            return filtered if any(k in kw for k in ("domain", "layer", "lang", "kind", "type")) else unfiltered
        with patch.object(read_api, "search", side_effect=search), \
                patch.object(read_api, "validate_workspace", return_value=("default", None)):
            return chat._tool_search("qdrant port", workspace="default", **filters), calls

    def test_results_the_guessed_filters_left_out_are_shown_after_the_filtered_ones(self):
        footer = "More results may exist: offset=3; use filters."
        result, calls = self.run_search(_hits("aaaaaaaa11", "bbbbbbbb22"), _hits("aaaaaaaa11", "cccccccc33", "dddddddd44") + footer,
                                        domain="infra,db", project="p")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1], {"query": "qdrant port", "workspace": "default", "project": "p"})
        head, tail = result.split("Also matching without domain=infra,db")
        self.assertIn("bbbbbbbb22", head)
        self.assertIn("cccccccc33", tail)
        self.assertIn("dddddddd44", tail)
        self.assertNotIn("aaaaaaaa11", tail)
        self.assertNotIn("More results may exist", tail)

    def test_without_guessed_filters_search_runs_once_and_unchanged(self):
        result, calls = self.run_search("", _hits("aaaaaaaa11"), project="p", limit=5)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result, _hits("aaaaaaaa11"))

    def test_nothing_is_added_when_the_filters_left_nothing_out(self):
        result, _ = self.run_search(_hits("aaaaaaaa11"), _hits("aaaaaaaa11"), layer="docs")
        self.assertNotIn("Also matching", result)


class RepeatedCallTests(unittest.TestCase):
    def test_a_read_call_repeated_with_the_same_arguments_is_not_run_again(self):
        ran = {}
        first = {"name": "search", "args": {"query": "qdrant", "limit": 5}}
        self.assertEqual(chat._repeated(first, ran), "")
        again = {"name": "search", "args": {"limit": 5, "query": "qdrant"}}
        note = chat._repeated(again, ran)
        self.assertTrue(note.startswith("[repeated call] search already ran"))
        self.assertEqual(chat._repeated({"name": "search", "args": {"query": "qdrant port"}}, ran), "")

    def test_writes_and_questions_always_run(self):
        ran = {}
        for call in ({"name": "store", "args": {"content": "x"}}, {"name": "ask_user", "args": {"question": "Which?"}}):
            self.assertEqual(chat._repeated(call, ran), "")
            self.assertEqual(chat._repeated(call, ran), "")

    def test_the_same_reminder_or_note_is_not_made_twice_in_a_reply_but_a_timer_may_be(self):
        # Qwen3.5-4B has made one set_reminder call without a time 45 times in a reply.
        ran = {}
        for name, args in (("set_reminder", {"message": "call Dan"}), ("take_note", {"text": "x", "title": "y"}),
                           ("schedule_job", {"command": "organize", "in": "1h"}), ("schedule_prompt", {"question": "q", "in": "1h"})):
            self.assertEqual(chat._repeated({"name": name, "args": args}, ran), "")
            self.assertTrue(chat._repeated({"name": name, "args": args}, ran).startswith(f"[repeated call] {name}"))
        self.assertEqual(chat._repeated({"name": "set_reminder", "args": {"message": "call Dan", "in": "1h"}}, ran), "")
        for _ in range(2):
            self.assertEqual(chat._repeated({"name": "set_timer", "args": {"duration": "10m"}}, ran), "")

    def test_a_repeated_call_note_is_not_new_evidence(self):
        from imprint.chat_research import ResearchBudget
        budget = ResearchBudget(seconds=30, tokens=5000, patience=2)
        self.assertFalse(budget.observe([("[repeated call] search already ran with these arguments", False)]))


if __name__ == "__main__":
    unittest.main()
