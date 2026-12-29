import unittest

from scripts.eval_metrics import evaluate, first_rank


class MetricTests(unittest.TestCase):
    label = {"query": "cat", "video": "studio", "seconds": [5, 9]}

    def test_boundaries_and_misses(self):
        ranks = [1, 5, 6, 10, 11]
        rankings = [[("other", 5)] * (r - 1) + [("studio", 9)] for r in ranks] + [[]]
        result = evaluate([self.label] * 6, rankings)
        self.assertEqual(result["first_ranks"], ranks + [None])
        self.assertEqual((result["hits@5"], result["hits@10"]), (2, 4))
        self.assertEqual(result["positive_queries"], 6)

    def test_duplicates_and_negatives(self):
        negative = {"query": "absent", "video": None, "seconds": []}
        result = evaluate(
            [self.label, negative, negative], [[("studio", 5)] * 10, [], [("studio", 5)]]
        )
        self.assertEqual(result["hits@5"], 1)
        self.assertEqual(result["positive_queries"], 1)
        self.assertEqual(result["negatives_with_hits"], 1)

    def test_time_tolerance_and_wrong_video(self):
        self.assertEqual(
            first_rank(self.label, [("other", 5), ("studio", 5.06), ("studio", 4.96)]), 3
        )

    def test_missing_run_is_not_a_miss(self):
        with self.assertRaises(ValueError):
            evaluate([self.label], [])
