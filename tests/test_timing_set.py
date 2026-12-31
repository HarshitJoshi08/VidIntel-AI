import unittest

from scripts.eval_metrics import first_rank
from scripts.timing_set import labels


class TimingTests(unittest.TestCase):
    def test_labels(self):
        rows = labels()
        self.assertEqual(len(rows), 22)
        self.assertEqual(len({r["query"] for r in rows}), 22)
        self.assertEqual(sum(r["video"] is None for r in rows), 4)
        for name in ("outdoors", "studio"):
            times = [t for r in rows if r["video"] == name for t in r["seconds"]]
            self.assertEqual(sorted(times), sorted(list(range(12)) * 2))

    def test_offsets(self):
        rows = [r for r in labels() if r["video"]]
        self.assertEqual(
            [r["seconds"] for r in rows if len(r["seconds"]) == 1], [[8], [8], [6], [6]]
        )
        for step, start, count in [(2, 0, 18), (2, 1, 14), (1, 0, 18)]:
            samples = [(v, t) for v in ("outdoors", "studio") for t in range(start, 12, step)]
            self.assertEqual(sum(first_rank(r, samples) is not None for r in rows), count)
