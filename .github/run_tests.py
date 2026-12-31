"""Run each CI discovery group and reject empty suites or unexpected skips."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Supply at least one discovery pattern")
    for pattern in sys.argv[1:]:
        print(f"::group::{pattern}", flush=True)
        suite = unittest.defaultTestLoader.discover("tests", pattern=pattern)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        print("::endgroup::", flush=True)
        if not result.testsRun or result.skipped or not result.wasSuccessful():
            raise SystemExit(f"Failed, empty or skipped tests in {pattern}")
