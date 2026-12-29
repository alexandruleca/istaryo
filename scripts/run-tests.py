#!/usr/bin/env python3
"""Run the Python test suite in parallel worker processes (ADR 0333).

Every module discovery would load (``tests/test*.py``) goes to one of N workers,
packed by its recorded duration (``scripts/test-durations.json``, or
``test-durations-windows.json`` on Windows) so the workers end together. A worker
loads its modules as ``python -m unittest discover -s tests`` does (the start
folder first on ``sys.path``, the repository as the working directory) and runs
them one after another, so a module's tests still share one process. Each
worker's output is printed whole when it ends, folded into a group on GitHub
Actions; the exit status is 1 when any worker failed. A worker still running
after ``--timeout`` seconds prints every thread's stack and exits; the problems
it had found by then are printed too. Workers run with the Hugging Face hub
offline: a test that would download a model fails instead of fetching it, on CI
and on a machine without it. ONNX Runtime's telemetry, which starts as it is
imported, is off in them too. They do not get the variables of the agent session
this may be run from, which CI has not either. On Linux a worker fails a test that leaves a file
open in its temporary folder, as Windows does, which cannot delete an open file.

    python scripts/run-tests.py [-j N] [-v] [--record] [module ...]
    python scripts/run-tests.py --record-log LOG    # the durations a CI job's log lists
"""
import argparse
import errno
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DURATIONS = ROOT / 'scripts' / 'test-durations.json'
MARK = '@@run-tests '
SESSION_VARIABLES = ('CLAUDE', 'CODEX_', 'CURSOR_', 'GROK_', 'OPENCODE', 'IMPRINT_CLIENT_SESSION', 'IMPRINT_DISPATCH_',
                     'IMPRINT_HOSTED_')
SECONDS_OF = 'Seconds of each module on '  # then the platform and its durations, for --record-log


def default_jobs() -> int:
    try:
        cpus = len(os.sched_getaffinity(0))
    except AttributeError:  # Windows and macOS
        cpus = os.cpu_count() or 1
    return max(1, min(8, cpus))


def durations_file(platform: str) -> Path:
    """Where ``platform``'s durations are recorded. Starting a process takes far longer on Windows, so
    the modules that run git hundreds of times are a much larger part of the suite there."""
    return DURATIONS.with_name('test-durations-windows.json') if platform == 'win32' else DURATIONS


def recorded_durations(platform: str) -> dict[str, float]:
    try:
        return json.loads(durations_file(platform).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def record(measured: dict[str, float], platform: str) -> None:
    durations = dict(sorted({**recorded_durations(platform), **measured}.items()))
    durations_file(platform).write_text(json.dumps(durations, indent=1) + '\n', encoding='utf-8', newline='\n')


def record_log(log: Path) -> int:
    """Record the durations a CI job's log lists, for the platform the job ran on."""
    found = re.search(re.escape(SECONDS_OF) + r'(\w+): (\{[^}]*\})', log.read_text(encoding='utf-8', errors='replace'))
    if not found:
        print(f'{log} lists no durations: the job was cut off, or ran before they were printed')
        return 1
    record(json.loads(found[2]), found[1])
    print(f'Recorded in {durations_file(found[1])}')
    return 0


def without_session(variables) -> dict[str, str]:
    """``variables`` without those of the agent session this is run from: a test would take that session, its inbox
    and its Dispatched run for its own, and pass or fail otherwise than on CI."""
    return {name: value for name, value in variables.items() if not name.upper().startswith(SESSION_VARIABLES)}


def modules_in(start: Path) -> list[str]:
    return sorted(path.stem for path in start.glob('test*.py'))


def pack(modules: list[str], durations: dict[str, float], jobs: int) -> list[list[str]]:
    """Longest first into the least loaded worker; a module without a recorded
    duration counts as the median one. Each worker keeps its modules in name order."""
    known = [durations[m] for m in modules if m in durations]
    guess = statistics.median(known) if known else 1.0
    count = max(1, min(jobs, len(modules)))
    loads, groups = [0.0] * count, [[] for _ in range(count)]
    for module in sorted(modules, key=lambda m: (-durations.get(m, guess), m)):
        lightest = loads.index(min(loads))
        loads[lightest] += durations.get(module, guess)
        groups[lightest].append(module)
    return [sorted(group) for group in groups if group]


def open_files_in(folder: str) -> list[str]:
    """The files under ``folder`` this process holds open, from Linux's /proc."""
    root, held = os.path.realpath(folder) + os.sep, set()
    for descriptor in os.listdir('/proc/self/fd'):
        try:
            path = os.readlink(f'/proc/self/fd/{descriptor}')
        except OSError:  # closed since the listing, as the listing's own is
            continue
        if path.startswith(root) and not path.endswith(' (deleted)'):
            held.add(path[len(root):])
    return sorted(held)


def fail_on_open_files(grace: float = 5) -> None:
    """Make ``TemporaryDirectory.cleanup`` fail on a file still open in the folder, as it does on
    Windows. A file a background thread has open for a moment gets ``grace`` seconds. The folder is
    removed all the same, so a failing test leaves nothing behind."""
    cleanup = tempfile.TemporaryDirectory.cleanup
    now, sleep = time.monotonic, time.sleep  # a test may have put its own in the module

    def checked(self):
        if self._ignore_cleanup_errors:
            return cleanup(self)
        until = now() + grace
        while (held := open_files_in(self.name)) and now() < until:
            sleep(0.05)
        cleanup(self)
        if held:
            raise PermissionError(errno.EACCES, f'still open in a temporary folder at its cleanup, which fails on Windows: '
                                                f'{", ".join(held)}', self.name)

    tempfile.TemporaryDirectory.cleanup = checked


class Result(unittest.TextTestResult):
    """Reports each problem at once: a worker that is cut at the time limit, or crashes, never gets
    to print them at its end."""

    def __init__(self, stream, verbosity: int, report):
        super().__init__(stream, True, verbosity)
        self._report = report
        self._reported = {'errors': 0, 'failures': 0}

    def startTest(self, test):
        # Start without the activity store an earlier test left open. While it is open, a test that
        # uses it opens nothing in its own folder, so what it leaves open would show only in a worker
        # where no earlier test had opened the store.
        if sys.platform == 'linux' and (activity := sys.modules.get('imprint.agent_activity')):
            activity.close()
        super().startTest(test)

    def _report_new(self) -> None:
        for kind, label in (('errors', 'ERROR'), ('failures', 'FAIL')):
            found = getattr(self, kind)
            for test, trace in found[self._reported[kind]:]:
                self._report({'problem': kind, 'text': f'{label}: {self.getDescription(test)}\n{trace}'})
            self._reported[kind] = len(found)

    def addError(self, test, err):
        super().addError(test, err)
        self._report_new()

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._report_new()

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        self._report_new()


def work(modules: list[str], start: Path, verbosity: int, timeout: float) -> int:
    """One worker: run ``modules`` in order, reporting each one's duration and each problem at once."""
    import faulthandler
    if timeout > 0:
        faulthandler.dump_traceback_later(timeout, exit=True)
    if sys.platform == 'linux':
        fail_on_open_files()
    # As `python -m unittest discover -s tests` from the repository: the start folder, then the
    # working folder, where this script's own folder would otherwise be.
    sys.path[0:1] = [str(start), os.getcwd()]
    stdout = sys.stdout  # a test that fails may have put its own in place

    def report(event: dict) -> None:
        print(MARK + json.dumps(event), file=stdout, flush=True)

    loader = unittest.TestLoader()
    stream = unittest.runner._WritelnDecorator(sys.stderr)
    result = Result(stream, verbosity, report)
    began = time.perf_counter()
    result.startTestRun()
    try:
        for name in modules:
            clock = time.perf_counter()
            loader.loadTestsFromName(name)(result)
            report({'module': name, 'seconds': round(time.perf_counter() - clock, 2), 'ran': result.testsRun})
    finally:
        result.stopTestRun()
    taken = time.perf_counter() - began
    result.printErrors()
    stream.writeln(result.separator2)
    stream.writeln(f'Ran {result.testsRun} tests in {taken:.3f}s')
    stream.writeln()
    problems = [f'{kind}={len(found)}' for kind, found in (('failures', result.failures), ('errors', result.errors),
                                                          ('unexpected successes', result.unexpectedSuccesses)) if found]
    details = problems + ([f'skipped={len(result.skipped)}'] if result.skipped else [])
    stream.writeln(('FAILED' if problems else 'OK') + (f" ({', '.join(details)})" if details else ''))
    stream.flush()
    reasons: dict[str, int] = {}
    for _, reason in result.skipped:
        reasons[reason] = reasons.get(reason, 0) + 1
    report({'ran': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
            'skipped': len(result.skipped), 'reasons': reasons, 'seconds': round(taken, 2)})
    return 0 if result.wasSuccessful() else 1


def read_log(log) -> tuple[list[str], list[dict]]:
    """A worker's own output, and the events it reported between, which can follow a test's dots."""
    output, events = [], []
    for line in log:
        before, mark, event = line.partition(MARK)
        if mark:
            try:
                events.append(json.loads(event))
            except ValueError:  # a test printed the mark
                before = line
        if before:
            output.append(before)
    return output, events


def unfinished(group: list[str], finished: list[str], problems: list[str]) -> str:
    """What is known of a worker that was cut or crashed: where it was, and what had failed by then."""
    left = [module for module in group if module not in finished]
    lines = ['', f'The worker ended before its report, with {len(finished)} of its {len(group)} modules done; '
                 f'not finished: {" ".join(left) or "none"}']
    if problems:
        lines.append(f'Problems it had found: {len(problems)}')
        for problem in problems:
            lines += [Result.separator1, problem.rstrip()]
    return '\n'.join(lines) + '\n'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('modules', nargs='*', help='test modules to run (default: every tests/test*.py)')
    parser.add_argument('-j', '--jobs', type=int, default=default_jobs(), help='worker processes (default: CPUs, at most 8)')
    parser.add_argument('-v', '--verbose', action='store_true', help='name each test as it runs')
    parser.add_argument('--start-dir', default='tests', help='folder of test modules (default: tests)')
    parser.add_argument('--timeout', type=float, default=45 * 60, help='seconds before a worker dumps its stacks and exits (0: none)')
    parser.add_argument('--record', action='store_true',
                        help=f'write the measured durations to {durations_file(sys.platform).relative_to(ROOT)}')
    parser.add_argument('--record-log', type=Path, metavar='LOG', help="write the durations a CI job's log lists, and run nothing")
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    start = (ROOT / args.start_dir).resolve()
    verbosity = 2 if args.verbose else 1
    if args.worker:
        return work(args.modules, start, verbosity, args.timeout)

    # Workers write UTF-8; a console that cannot show a character gets an escape, not a crash.
    sys.stdout.reconfigure(errors='backslashreplace')
    if args.record_log:
        return record_log(args.record_log)
    modules = args.modules or modules_in(start)
    groups = pack(modules, recorded_durations(sys.platform), args.jobs)
    github = os.environ.get('GITHUB_ACTIONS') == 'true'
    began = time.monotonic()
    running = []
    with tempfile.TemporaryDirectory(prefix='run-tests-') as logs:
        for index, group in enumerate(groups):
            log = open(Path(logs) / f'worker{index}.log', 'w+', encoding='utf-8', errors='replace')
            command = [sys.executable, '-X', 'faulthandler', str(Path(__file__).resolve()), '--worker',
                       '--start-dir', str(start), '--timeout', str(args.timeout), *(['-v'] if args.verbose else []), *group]
            running.append((index, group, log, time.monotonic(),
                            subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                             env={**without_session(os.environ), 'PYTHONIOENCODING': 'utf-8', 'HF_HUB_OFFLINE': '1',
                                                  'ORT_DISABLE_TELEMETRY': '1'})))
        print(f'{len(modules)} modules in {len(groups)} workers', flush=True)
        totals = {'ran': 0, 'failures': 0, 'errors': 0, 'skipped': 0}
        reasons: dict[str, int] = {}  # why tests were skipped, and how many
        measured: dict[str, float] = {}
        failed: list[tuple[int, str]] = []
        try:
            for index, group, log, started, process in running:
                code = process.wait()
                taken = time.monotonic() - started
                log.seek(0)
                output, events = read_log(log)
                log.close()
                done = [event for event in events if 'module' in event]
                problems = [event for event in events if 'problem' in event]
                report = next((event for event in events if 'reasons' in event), None)
                measured.update((event['module'], event['seconds']) for event in done)
                if report:
                    taken = report['seconds']  # it may have ended while an earlier worker ran on
                    for key in totals:
                        totals[key] += report[key]
                    for reason, count in report['reasons'].items():
                        reasons[reason] = reasons.get(reason, 0) + count
                else:
                    totals['ran'] += done[-1]['ran'] if done else 0
                    for event in problems:
                        totals[event['problem']] += 1
                title = f"worker {index}: {len(group)} modules, {'passed' if code == 0 else f'FAILED (exit {code})'} in {taken / 60:.1f} min"
                if code != 0:
                    failed.append((index, title))
                    if report is None:
                        output.append(unfinished(group, [event['module'] for event in done], [event['text'] for event in problems]))
                if github and code == 0:
                    print(f'::group::{title}', flush=True)
                    sys.stdout.writelines(output)
                    print('::endgroup::', flush=True)
                else:
                    print(f'===== {title}', flush=True)
                    sys.stdout.writelines(output)
                sys.stdout.flush()
        except BaseException:  # Ctrl+C, or the runner failing: no worker outlives it
            for *_, log, _, process in running:
                process.kill()
                process.wait()
                log.close()
            raise
    wall = time.monotonic() - began
    print(f"\nRan {totals['ran']} tests in {len(groups)} workers in {wall / 60:.1f} min "
          f"({sum(measured.values()) / 60:.1f} min of module time); failures={totals['failures']} "
          f"errors={totals['errors']} skipped={totals['skipped']}")
    for name, seconds in sorted(measured.items(), key=lambda item: -item[1])[:10]:
        print(f'  {seconds:7.1f}s  {name}')
    if reasons:
        print('Skipped, by reason:')
        for reason, count in sorted(reasons.items(), key=lambda item: -item[1]):
            print(f'  {count:5d}  {reason}')
    if github:
        print(f'::group::{SECONDS_OF}{sys.platform}\n{SECONDS_OF}{sys.platform}: {json.dumps(measured)}\n::endgroup::')
    if args.record and measured:
        record(measured, sys.platform)
    for index, title in failed:
        print(f'::error::{title}' if github else title)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
