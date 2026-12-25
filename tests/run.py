"""Runs the unittest suite in parallel and prints only what fails.

It runs the same tests as `python3 -m unittest discover -s tests`, one process per
few tests of a class. A class with `setUpClass` or `tearDownClass`, or a module with
its own `load_tests`, `setUpModule` or `tearDownModule`, stays in one process. A
test that measures time (`TIMED`) and fails is run again once nothing else is running,
and only a pass then clears the failure.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import warnings
from concurrent.futures import ThreadPoolExecutor

OUTPUT_LIMIT = 4000
# A few tests per process: the slowest classes would otherwise leave most of the cores idle at the end.
CHUNK = 3
CLASS_HOOKS = ("setUpClass", "tearDownClass")
# Tests, or classes, that assert how long something takes: a busy machine alone can fail them.
TIMED = (
    "test_acceptance_main_guard.UnparseableTest.test_large_commands_answer_before_the_hook_timeout",
    "test_acceptance_updates.CurrentTest.test_missing_or_silent_remotes",
    "test_clean_branches.HookTest",
    "test_main_branch_guard.ResolutionTest.test_commands_without_git_are_fast",
    "test_update_check.NoticeTest.test_unreachable_remotes_do_not_delay_the_session",
    "test_update_check.NoticeTest.test_fetch_never_prompts_and_kills_its_children",
)
WHOLE_MODULE = ("load_tests", "setUpModule", "tearDownModule")


def discover(start):
    """The units of work: suites that can each run in their own process."""
    sys.path[0] = os.getcwd()  # As `python3 -m unittest` sets it.
    if not sys.warnoptions:
        warnings.simplefilter("default")  # Also as `python3 -m unittest`.

    def units(suite):
        cases = list(flatten(suite))
        if not cases:
            return []
        children = list(suite)
        split = type(suite) is unittest.TestSuite and all(isinstance(child, unittest.TestSuite) for child in children)
        modules = {type(case).__module__ for case in cases}
        whole = len(modules) == 1 and any(hasattr(sys.modules.get(min(modules)), name) for name in WHOLE_MODULE)
        if split and not whole:
            return [unit for child in children for unit in units(child)]
        classes = {type(case) for case in cases}
        if whole or type(suite) is not unittest.TestSuite or len(classes) != 1 or has_class_hooks(classes.pop()):
            return [suite]
        others = [case for case in cases if not is_timed(case.id())]
        return ([unittest.TestSuite(others[first:first + CHUNK]) for first in range(0, len(others), CHUNK)]
                + [unittest.TestSuite([case]) for case in cases if is_timed(case.id())])

    return units(unittest.defaultTestLoader.discover(start))


def has_class_hooks(cls):
    return any(getattr(cls, name).__func__ is not getattr(unittest.TestCase, name).__func__ for name in CLASS_HOOKS)


def is_timed(name):
    return any(name == timed or name.startswith(timed + ".") for timed in TIMED)


def flatten(suite):
    for child in suite:
        if isinstance(child, unittest.TestSuite):
            yield from flatten(child)
        else:
            yield child


def ids(suite):
    return [case.id() for case in flatten(suite)]


starting = threading.Lock()
stopped = threading.Event()


def stop_children():
    """Kills every worker and whatever its tests have started."""
    with starting:  # No worker can start from now on.
        stopped.set()
    listing = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], text=True, capture_output=True, check=True).stdout
    children = {}
    for line in listing.split("\n"):
        if line.strip():
            pid, parent = map(int, line.split())
            children.setdefault(parent, []).append(pid)
    # All found before killing any: a killed parent's children no longer point to it.
    found = [os.getpid()]
    for pid in found:
        found += children.get(pid, [])
    for pid in found[1:]:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def interrupted(number, frame):
    signal.signal(number, signal.SIG_IGN)  # A second one must not cut the cleanup short.
    sys.exit(128 + number)


def work(start, index, expected, report):
    """Child process: runs one unit and writes its result."""
    suite = discover(start)[index]
    with open(expected, encoding="utf-8") as stream:
        if ids(suite) != json.load(stream):
            sys.exit("The tests found differ from the ones to run.")
    result = unittest.TestResult()
    result.startTestRun()
    suite.run(result)
    result.stopTestRun()
    problems = [(kind, str(test), text) for kind, found in (("ERROR", result.errors), ("FAIL", result.failures))
                for test, text in found]
    problems += [("UNEXPECTED SUCCESS", str(test), "") for test in result.unexpectedSuccesses]
    with open(report, "w", encoding="utf-8") as stream:
        json.dump({"run": result.testsRun, "problems": problems, "skipped": len(result.skipped),
                   "expected failures": len(result.expectedFailures)}, stream)


def child(arguments, log, environment):
    """Runs this script again. Returns its exit code and output."""
    # A file, not a pipe: a background process left by a test would keep a pipe open.
    with open(log, "wb") as stream:
        with starting:
            if stopped.is_set():
                return None, ""
            process = subprocess.Popen([sys.executable, os.path.abspath(__file__), *arguments],
                                       stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                                       env=environment)
        code = process.wait()
    with open(log, "rb") as stream:
        return code, stream.read().decode("utf-8", "replace")


def read_json(code, path):
    """What a child wrote, or None if it did not finish."""
    if code != 0 or not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as stream:
        return json.load(stream)


def launch(start, index, names, folder, environment):
    """Runs one unit in a child. Returns its result, or None if it did not finish, and its output."""
    expected, report, log = (os.path.join(folder, f"{index}.{kind}") for kind in ("ids", "json", "log"))
    with open(expected, "w", encoding="utf-8") as stream:
        json.dump(names, stream)
    if os.path.exists(report):  # From an earlier run of this unit.
        os.remove(report)
    code, output = child(["-s", start, "--worker", str(index), expected, report], log, environment)
    return read_json(code, report), code, output


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-s", "--start", default=os.path.dirname(os.path.abspath(__file__)), help="tests folder")
    # Half of the CPUs, at low priority: the computer must stay usable while the suite runs.
    parser.add_argument("-j", "--jobs", type=int, default=max((os.cpu_count() or 2) // 2, 1), help="processes at once")
    parser.add_argument("--worker", nargs=3, help=argparse.SUPPRESS)
    parser.add_argument("--list", help=argparse.SUPPRESS)
    options = parser.parse_args()
    start = os.path.abspath(options.start)
    if options.worker:
        index, expected, report = options.worker
        return work(start, int(index), expected, report)
    if options.list:
        names = [ids(unit) for unit in discover(start)]
        with open(options.list, "w", encoding="utf-8") as stream:
            json.dump(names, stream)
        return 0

    began = time.monotonic()
    sys.stdout.reconfigure(errors="backslashreplace")
    environment = dict(os.environ)
    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, interrupted)
    total = {"run": 0, "failures": 0, "errors": 0, "skipped": 0, "expected failures": 0, "unexpected successes": 0}
    counted = {"FAIL": "failures", "ERROR": "errors", "UNEXPECTED SUCCESS": "unexpected successes"}
    os.nice(10)  # The workers inherit it.
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(max(options.jobs, 1)) as pool:
        # In a child too: a module that ends the process on import must not end the runner.
        try:
            listed = os.path.join(folder, "units.json")
            code, output = child(["-s", start, "--list", listed], os.path.join(folder, "list.log"), environment)
        except BaseException:
            stop_children()
            raise
        units = read_json(code, listed)
        if units is None:
            print(f"CRASH: looking for the tests ended the process with code {code}")
            print(output[-OUTPUT_LIMIT:].rstrip())
            print("FAILED")
            return 1
        # The units with most tests first, so that a long one does not start last.
        order = sorted(range(len(units)), key=lambda index: -len(units[index]))
        futures = {index: pool.submit(launch, start, index, units[index], folder, environment) for index in order}
        again = []

        def report(index, result, code, output):
            if result is None:
                total["errors"] += 1
                print("=" * 70)
                print(f"CRASH: the process ended with code {code} and these tests have no result:")
                print("\n".join(f"  {name}" for name in units[index]))
            else:
                for key in ("run", "skipped", "expected failures"):
                    total[key] += result[key]
                for kind, test, text in result["problems"]:
                    total[counted[kind]] += 1
                    print("=" * 70)
                    print(f"{kind}: {test}")
                    print("-" * 70)
                    print(text)
                if not result["problems"]:
                    return
            if output.strip():
                print("--- Output of that process ---")
                print(output[-OUTPUT_LIMIT:].rstrip())
            sys.stdout.flush()

        try:
            for index in range(len(units)):
                result, code, output = futures[index].result()
                if result and result["problems"] and all(is_timed(name) for name in units[index]):
                    again.append(index)
                else:
                    report(index, result, code, output)
            pool.shutdown()  # Waits for the others: these run with the machine to themselves.
            for index in again:
                first = futures[index].result()
                result, code, output = launch(start, index, units[index], folder, environment)
                passed = result is not None and result["run"] == len(units[index]) \
                    and not any(result[key] for key in ("problems", "skipped", "expected failures"))
                if passed:
                    for kind, test, text in first[0]["problems"]:  # Named, never counted.
                        print("=" * 70)
                        print(f"Passed when run again, after this {kind}: {test}")
                        print("-" * 70)
                        print(text)
                    report(index, result, code, output)
                else:
                    report(index, *first)
                    print("Run again on its own, it did not pass either.")
        except BaseException:
            for future in futures.values():
                future.cancel()
            stop_children()
            raise

    failed = any(total[key] for key in counted.values()) or not units
    details = ", ".join(f"{key}={value}" for key, value in total.items() if value and key != "run")
    print("-" * 70)
    print(f"Ran {total['run']} tests in {time.monotonic() - began:.1f}s")
    if again:
        print(f"Timed tests that failed and were run again on their own: {len(again)}")
    if not units:
        print(f"No tests found in {start}")
    print(("FAILED" if failed else "OK") + (f" ({details})" if details else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
