"""The parallel test runner, through its command line."""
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

PASSING = """
    import unittest

    class Passing(unittest.TestCase):
        def test_one(self):
            print("noise from a passing test")

        def test_two(self):
            pass

        @unittest.skip("no")
        def test_skipped(self):
            pass

        @unittest.expectedFailure
        def test_known(self):
            self.fail()
    """

BROKEN = """
    import unittest

    class Broken(unittest.TestCase):
        def test_fails(self):
            print("what the failing test printed")
            self.assertEqual("real", "wanted")

        def test_errors(self):
            raise KeyError("missing key")

        def test_cases(self):
            for number in (1, 2, 3):
                with self.subTest(number=number):
                    self.assertEqual(number, 2)

    class Surprise(unittest.TestCase):
        @unittest.expectedFailure
        def test_surprise(self):
            pass

    class SetUpFails(unittest.TestCase):
        @classmethod
        def setUpClass(cls):
            raise ValueError("no set up")

        def test_never(self):
            pass
    """

CRASHING = """
    import os
    import unittest

    class Crashing(unittest.TestCase):
        def test_dies(self):
            print("last words", flush=True)
            os._exit({code})
    """


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class RunTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tests = Path(temporary.name)

    def write(self, name, text):
        path = self.tests / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(textwrap.dedent(text))

    def run_tests(self, *args):
        result = subprocess.run([sys.executable, str(RUN), "-s", str(self.tests), *args], cwd=self.tests,
                                text=True, capture_output=True, timeout=60,
                                # A file rewritten within a second would run from its old cached bytecode.
                                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(result.stderr, "")
        return result.returncode, result.stdout

    def test_passing_prints_only_the_summary(self):
        self.write("test_ok.py", PASSING)
        code, output = self.run_tests()
        self.assertEqual(code, 0, output)
        self.assertNotIn("noise", output)
        self.assertEqual(len(output.splitlines()), 3, output)
        self.assertIn("Ran 4 tests in", output)
        self.assertIn("OK (skipped=1, expected failures=1)", output)

    def test_every_kind_of_failure_is_shown(self):
        self.write("test_ok.py", PASSING)
        self.write("test_broken.py", BROKEN)
        code, output = self.run_tests()
        self.assertEqual(code, 1, output)
        for text in ("FAIL: test_fails", "'real' != 'wanted'", "what the failing test printed",
                     "ERROR: test_errors", "missing key", "(number=1)", "(number=3)",
                     "UNEXPECTED SUCCESS: test_surprise", "ERROR: setUpClass", "no set up"):
            self.assertIn(text, output)
        self.assertNotIn("(number=2)", output)
        self.assertNotIn("noise", output)
        self.assertIn("Ran 8 tests in", output)
        self.assertIn("FAILED (failures=3, errors=2, skipped=1, expected failures=1, unexpected successes=1)",
                      output)

    def test_import_error_fails(self):
        self.write("test_ok.py", PASSING)
        self.write("test_import.py", "import module_that_does_not_exist\n")
        code, output = self.run_tests()
        self.assertEqual(code, 1, output)
        self.assertIn("No module named 'module_that_does_not_exist'", output)
        self.assertIn("Ran 5 tests in", output)
        self.assertIn("errors=1", output)

    def test_crashed_process_fails_and_names_its_tests(self):
        self.write("test_ok.py", PASSING)
        for code_of_crash in (0, 3):
            with self.subTest(code=code_of_crash):
                self.write("test_crash.py", CRASHING.format(code=code_of_crash))
                code, output = self.run_tests()
                self.assertEqual(code, 1, output)
                self.assertIn(f"CRASH: the process ended with code {code_of_crash}", output)
                self.assertIn("  test_crash.Crashing.test_dies", output)
                self.assertIn("last words", output)
                self.assertIn("Ran 4 tests in", output)
                self.assertIn("errors=1", output)

    def test_module_hooks_load_tests_and_packages_are_kept(self):
        self.write("test_module.py", """
            import unittest
            ready = []

            def setUpModule():
                raise ValueError("module set up")

            class First(unittest.TestCase):
                def test_first(self):
                    pass

            class Second(unittest.TestCase):
                def test_second(self):
                    pass
            """)
        self.write("test_load.py", """
            import unittest

            class Loaded(unittest.TestCase):
                def test_listed(self):
                    pass

                def test_left_out(self):
                    self.fail()

            def load_tests(loader, tests, pattern):
                return unittest.TestSuite([Loaded("test_listed")])
            """)
        self.write("package/__init__.py", "")
        self.write("package/test_inside.py", PASSING)
        code, output = self.run_tests("-j", "2")
        self.assertEqual(code, 1, output)
        # One error for the module, not one for each of its classes.
        self.assertIn("errors=1", output)
        self.assertIn("Ran 5 tests in", output)

    def test_long_classes_are_split_unless_they_set_up_once(self):
        self.write("test_long.py", """
            import os
            import unittest

            class Split(unittest.TestCase):
                pass

            class Once(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    cls.process = os.getpid()

            def report(self):
                self.fail(f"{type(self).__name__} in process {os.getpid()}")

            for number in range(10):
                setattr(Split, f"test_{number}", report)
                setattr(Once, f"test_{number}", report)
            """)
        code, output = self.run_tests()
        self.assertEqual(code, 1, output)
        self.assertIn("Ran 20 tests in", output)
        self.assertGreater(len(set(re.findall(r"Split in process (\d+)", output))), 1)
        self.assertEqual(len(set(re.findall(r"Once in process (\d+)", output))), 1)

    def test_a_failed_timed_test_is_run_again_on_its_own(self):
        # The name of a timed test of the real suite. It fails the first time only.
        self.write("test_clean_branches.py", """
            import unittest
            from pathlib import Path

            class HookTest(unittest.TestCase):
                def test_busy_machine(self):
                    first = Path(__file__).with_name("first")
                    if not first.exists():
                        first.touch()
                        self.fail("too slow")

                def test_always_slow(self):
                    self.fail("always too slow")
            """)
        code, output = self.run_tests()
        self.assertEqual(code, 1, output)
        self.assertIn("Passed when run again, after this FAIL: test_busy_machine", output)
        self.assertIn("too slow", output)
        self.assertIn("FAIL: test_always_slow", output)
        self.assertIn("Timed tests that failed and were run again on their own: 2", output)
        self.assertIn("Ran 2 tests in", output)
        self.assertIn("FAILED (failures=1)", output)

    def test_only_a_pass_on_the_second_run_clears_a_timed_failure(self):
        for then in ("self.skipTest('now')", "os._exit(0)"):
            with self.subTest(then=then):
                (self.tests / "first").unlink(missing_ok=True)
                self.write("test_clean_branches.py", f"""
                    import os
                    import unittest
                    from pathlib import Path

                    class HookTest(unittest.TestCase):
                        def test_busy_machine(self):
                            first = Path(__file__).with_name("first")
                            if first.exists():
                                {then}
                            first.touch()
                            self.fail("too slow")
                    """)
                code, output = self.run_tests()
                self.assertEqual(code, 1, output)
                self.assertIn("too slow", output)
                self.assertIn("FAILED (failures=1)", output)

    def test_a_module_that_ends_the_process_on_import_fails(self):
        self.write("test_exit.py", "import os\nos._exit(0)\n")
        code, output = self.run_tests()
        self.assertEqual(code, 1, output)
        self.assertIn("CRASH: looking for the tests", output)

    def test_sigterm_stops_the_workers_and_what_they_started(self):
        self.write("test_slow.py", """
            import os
            import subprocess
            import sys
            import unittest
            from pathlib import Path

            class Slow(unittest.TestCase):
                def test_slow(self):
                    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
                    pids = Path(__file__).with_name("pids")
                    pids.with_suffix(".new").write_text(f"{os.getpid()} {child.pid}")
                    pids.with_suffix(".new").rename(pids)
                    child.wait()
            """)
        process = subprocess.Popen([sys.executable, str(RUN), "-s", str(self.tests)], stdout=subprocess.DEVNULL)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        pids = self.tests / "pids"
        self.wait(pids.exists)
        process.terminate()
        self.assertEqual(process.wait(timeout=10), 128 + signal.SIGTERM)
        for pid in map(int, pids.read_text().split()):
            self.wait(lambda: not alive(pid))

    def wait(self, condition):
        deadline = time.monotonic() + 30
        while not condition():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)

    def test_every_timed_name_exists(self):
        sys.path.insert(0, str(RUN.parent))
        self.addCleanup(sys.path.remove, str(RUN.parent))
        import run
        for name in run.TIMED:
            with self.subTest(name=name):
                suite = unittest.defaultTestLoader.loadTestsFromName(name)
                self.assertTrue(all(run.is_timed(case.id()) for case in run.flatten(suite)))

    def test_the_same_class_in_two_files_runs_twice(self):
        self.write("test_ok.py", PASSING)
        self.write("test_again.py", "from test_ok import Passing\n")
        code, output = self.run_tests()
        self.assertEqual(code, 0, output)
        self.assertIn("Ran 8 tests in", output)

    def test_no_tests_fails(self):
        code, output = self.run_tests()
        self.assertEqual(code, 1, output)
        self.assertIn("No tests found", output)


if __name__ == "__main__":
    unittest.main()
