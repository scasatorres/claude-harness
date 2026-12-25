"""Acceptance criteria of the parallel test runner, compared with unittest itself on small folders."""
import os
import re
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

RUN = Path(__file__).resolve().parent / "run.py"
COUNTS = ("failures", "errors", "skipped", "expected failures", "unexpected successes")


def case(body, name="Case"):
    return ("import os, signal, subprocess, sys, time, unittest\nfrom pathlib import Path\n\n"
            f"class {name}(unittest.TestCase):\n" + textwrap.indent(textwrap.dedent(body), "    "))


class RunnerCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / "tests").mkdir()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text))

    def call(self, *command, **options):
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        env.pop("PYTHONPATH", None)
        return subprocess.run([sys.executable, *command], cwd=self.root, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=60, **options)

    def runner(self, *args):
        result = self.call(str(RUN), "-s", "tests", *args)
        return result.returncode, result.stdout.decode(errors="replace")

    def summary(self, output):
        ran = re.findall(r"^Ran (\d+) tests? in", output, re.M)
        last = re.findall(r"^(?:OK|FAILED|NO TESTS RAN)(?: \((.*)\))?$", output, re.M)
        self.assertTrue(ran and last, output)
        found = dict(part.split("=") for part in last[-1].split(", ") if part)
        return {"run": int(ran[-1]), **{key: int(found.get(key, 0)) for key in COUNTS}}

    def assert_same_as_unittest(self):
        base = self.call("-m", "unittest", "discover", "-s", "tests")
        expected = self.summary(base.stdout.decode(errors="replace"))
        code, output = self.runner()
        self.assertEqual(self.summary(output), expected, output)
        self.assertEqual(code == 0, base.returncode == 0, output)
        return output


class SameResultTest(RunnerCase):
    def test_skips_at_every_level(self):
        self.write("tests/test_module_skip.py", "import unittest\nraise unittest.SkipTest('whole module')\n")
        self.write("tests/test_setup_module_skip.py", "import unittest\n"
                   "def setUpModule():\n    raise unittest.SkipTest('module')\n" + case("""
                       def test_a(self): pass
                       def test_b(self): pass
                       """))
        self.write("tests/test_class_skip.py", case("""
            @classmethod
            def setUpClass(cls): raise unittest.SkipTest('class')
            def test_a(self): pass
            def test_b(self): pass
            """) + "\n@unittest.skip('decorated')\n" + case("""
            def test_a(self): pass
            def test_b(self): pass
            """, "Other"))
        self.write("tests/test_in_test.py", case("""
            def setUp(self):
                if self.id().endswith('b'): self.skipTest('set up')
            def test_a(self):
                for n in range(3):
                    with self.subTest(n=n):
                        if n: self.skipTest('sub')
            def test_b(self): pass
            """))
        self.assert_same_as_unittest()

    def test_errors_outside_the_test_method(self):
        self.write("tests/test_hooks.py", "def tearDownModule():\n    raise ValueError('tear down module')\n" + case("""
            @classmethod
            def tearDownClass(cls): raise ValueError('tear down class')
            def test_a(self): pass
            def test_b(self): self.fail('b')
            """) + "\n" + case("""
            def tearDown(self): raise ValueError('tear down')
            def test_both(self): self.fail('both')
            def test_cleanup(self): self.addCleanup(int, 'x')
            def test_exit(self): sys.exit(0)
            """, "Other"))
        self.write("tests/test_subs.py", case("""
            def test_mixed(self):
                for n in range(6):
                    with self.subTest(n=n):
                        if n % 3 == 1: self.fail('sub fail')
                        if n % 3 == 2: raise KeyError('sub error')
            """))
        output = self.assert_same_as_unittest()
        for text in ("tear down module", "tear down class", "sub fail", "sub error", "SystemExit"):
            self.assertIn(text, output)

    def test_class_cleanup_errors(self):
        self.write("tests/test_cleanups.py", case("""
            @classmethod
            def setUpClass(cls): cls.addClassCleanup(int, 'class-cleanup')
            def test_a(self): pass
            """))
        self.assertIn("class-cleanup", self.assert_same_as_unittest())

    def test_modules_that_do_not_import(self):
        self.write("tests/test_ok.py", case("def test_a(self): pass"))
        self.write("tests/test_syntax.py", "def (\n")
        self.write("tests/test_exit_import.py", "raise RuntimeError('at import')\n")
        self.write("tests/package/__init__.py", "raise RuntimeError('broken package')\n")
        self.write("tests/package/test_hidden.py", case("def test_a(self): pass"))
        output = self.assert_same_as_unittest()
        for text in ("SyntaxError", "at import", "broken package"):
            self.assertIn(text, output)

    def test_discovery(self):
        body = case("def test_a(self): self.assertTrue(True)")
        self.write("tests/test_ok.py", body)
        self.write("tests/helper.py", case("def test_shared(self): pass", "Base"))
        self.write("tests/test_inherits.py", "from helper import Base\nclass Child(Base):\n    pass\n")
        self.write("tests/package/__init__.py", "")
        self.write("tests/package/test_ok.py", body)
        self.write("tests/not_a_package/test_ignored.py", body)
        self.write("tests/check_ignored.py", body)
        self.write("tests/test_run_test.py", "import unittest\nclass T(unittest.TestCase):\n"
                   "    def runTest(self):\n        pass\n")
        self.write("tests/test_function.py", "import unittest\ndef load_tests(loader, tests, pattern):\n"
                   "    return unittest.TestSuite([unittest.FunctionTestCase(lambda: None)] * 2)\n")
        self.assert_same_as_unittest()

    def test_a_module_in_the_project_root_can_be_imported(self):
        self.write("helper_at_root.py", "VALUE = 1\n")
        self.write("tests/test_root.py", "import helper_at_root\n" + case("def test_a(self): pass"))
        self.assert_same_as_unittest()

    def test_output_that_bypasses_sys_stdout(self):
        self.write("tests/test_noise.py", case(r"""
            def test_descriptor(self):
                os.write(1, b'\xff\xfe raw bytes\n')
                os.write(2, b'{"ran": 99}\nRan 99 tests in 0s\n\nOK\n')
            def test_child(self):
                subprocess.run([sys.executable, '-c', 'print("x" * 3000000)'])
            def test_stdin(self):
                sys.stdin.read()
            def test_original_stream(self):
                print('to the original', file=sys.__stdout__, flush=True)
            """))
        code, output = self.runner()
        self.assertEqual(code, 0, output[-3000:])
        self.assertEqual(self.summary(output)["run"], 4)
        self.assertNotIn("xxxxxxxxxx", output)


class NothingIsLostTest(RunnerCase):
    def test_every_way_a_process_can_die(self):
        deaths = {"sigkill": "os.kill(os.getpid(), signal.SIGKILL)", "exit": "os._exit(0)",
                  "term": "os.kill(os.getpid(), signal.SIGTERM)"}
        places = {
            "in_test": "def test_a(self): {}\ndef test_b(self): pass",
            "in_set_up_class": "@classmethod\ndef setUpClass(cls): {}\ndef test_a(self): pass",
            "in_tear_down_class": "@classmethod\ndef tearDownClass(cls): {}\ndef test_a(self): pass",
        }
        self.write("tests/test_ok.py", case("def test_a(self): pass"))
        for place, body in places.items():
            for kind, death in deaths.items():
                with self.subTest(place=place, kind=kind):
                    self.write("tests/test_dies.py", case(body.format(death)))
                    code, output = self.runner()
                    self.assertNotEqual(code, 0, output)
                    self.assertIn("test_dies", output)

    def test_a_process_that_dies_while_importing(self):
        self.write("tests/test_ok.py", case("def test_a(self): pass"))
        for death in ("os._exit(0)", "raise SystemExit(0)", "os._exit(3)"):
            with self.subTest(death=death):
                self.write("tests/test_dies.py", f"import os\n{death}\n")
                code, output = self.runner()
                self.assertNotEqual(code, 0, output)

    def test_keyboard_interrupt_raised_by_a_test_fails(self):
        self.write("tests/test_ok.py", case("def test_a(self): pass"))
        self.write("tests/test_stop.py", case("def test_a(self): raise KeyboardInterrupt\ndef test_b(self): pass"))
        code, output = self.runner()
        self.assertNotEqual(code, 0, output)
        self.assertIn("test_stop", output)

    def test_a_folder_that_does_not_exist_fails(self):
        result = self.call(str(RUN), "-s", "missing")
        self.assertNotEqual(result.returncode, 0, result.stdout)

    def test_a_wrong_number_of_processes_does_not_pass_silently(self):
        self.write("tests/test_ok.py", case("def test_a(self): pass"))
        for jobs in ("0", "-1", "many"):
            with self.subTest(jobs=jobs):
                code, output = self.runner("-j", jobs)
                self.assertNotIn("Traceback", output)
                if code == 0:
                    self.assertEqual(self.summary(output)["run"], 1, output)


class TimedRetryTest(RunnerCase):
    """test_busy_machine of test_clean_branches.HookTest is one of the timed tests."""

    def timed(self, first, then):
        self.write("tests/test_clean_branches.py", case(f"""
            def test_busy_machine(self):
                marker = Path(__file__).with_name('seen')
                if not marker.exists():
                    marker.touch()
                    {first}
                else:
                    {then}
            """, "HookTest"))
        return self.runner()

    def test_a_second_failure_of_any_kind_is_reported(self):
        for then in ("self.fail('again')", "raise KeyError('again')", "os._exit(0)", "os._exit(4)",
                     "os.kill(os.getpid(), signal.SIGKILL)"):
            with self.subTest(then=then):
                (self.root / "tests/seen").unlink(missing_ok=True)
                code, output = self.timed("self.fail('slow')", then)
                self.assertNotEqual(code, 0, output)
                self.assertIn("test_busy_machine", output)

    def test_a_skip_on_the_second_run_does_not_hide_the_failure(self):
        code, output = self.timed("self.fail('slow')", "self.skipTest('now skipped')")
        self.assertNotEqual(code, 0, output)

    def test_a_retried_pass_is_announced(self):
        code, output = self.timed("self.fail('slow')", "pass")
        self.assertEqual(code, 0, output)
        self.assertIn("run again", output)
        self.assertEqual(self.summary(output)["run"], 1, output)

    def test_a_crash_the_first_time_is_not_forgiven(self):
        code, output = self.timed("os._exit(5)", "pass")
        self.assertNotEqual(code, 0, output)


class GentleOnTheMachineTest(RunnerCase):
    PROBE = """
        def test_{0}(self):
            start = time.time()
            time.sleep(1)
            with open(Path(__file__).with_name('log'), 'a') as log:
                log.write(f'{{os.getpid()}} {{os.nice(0)}} {{start}} {{time.time()}}\\n')
        """

    def test_half_of_the_processors_at_low_priority_by_default(self):
        half = max(1, os.cpu_count() // 2)
        for index in range(half * 2 + 2):
            self.write(f"tests/test_probe{index}.py", case(textwrap.dedent(self.PROBE).format("a")))
        code, output = self.runner()
        self.assertEqual(code, 0, output)
        lines = [line.split() for line in (self.root / "tests/log").read_text().splitlines()]
        spans = [(float(start), float(end)) for _, _, start, end in lines]
        most = max(sum(a <= moment < b for a, b in spans) for moment, _ in spans)
        self.assertLessEqual(most, half)
        self.assertGreater(min(int(nice) for _, nice, _, _ in lines), os.nice(0) if os.nice(0) < 19 else 18)


class InterruptedTest(RunnerCase):
    def test_stopping_the_runner_leaves_no_process_behind(self):
        for stop in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(stop=stop.name):
                pids = self.root / "tests/pids"
                pids.unlink(missing_ok=True)
                self.write("tests/test_slow.py", case("""
                    def test_a(self):
                        with open(Path(__file__).with_name('pids'), 'a') as log:
                            log.write(f'{os.getpid()}\\n')
                        time.sleep(20)
                    """))
                # Its own group, so that the signal reaches it as Ctrl+C in a terminal would.
                process = subprocess.Popen([sys.executable, str(RUN), "-s", "tests"], cwd=self.root,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           start_new_session=True,
                                           # A shell's background job passes SIGINT on as ignored.
                                           preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
                self.addCleanup(process.wait)
                deadline = time.monotonic() + 20
                while not (pids.exists() and pids.read_text().endswith("\n")) and time.monotonic() < deadline:
                    time.sleep(0.05)
                worker = int(pids.read_text().split()[0])
                if stop == signal.SIGINT:
                    os.killpg(process.pid, stop)
                else:
                    process.send_signal(stop)
                try:
                    self.assertNotEqual(process.wait(timeout=10), 0)
                    time.sleep(0.5)
                    with self.assertRaises(ProcessLookupError, msg="the worker is still running"):
                        os.kill(worker, 0)
                finally:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except OSError:
                        pass
                    try:
                        os.kill(worker, signal.SIGKILL)
                    except OSError:
                        pass


if __name__ == "__main__":
    unittest.main()
