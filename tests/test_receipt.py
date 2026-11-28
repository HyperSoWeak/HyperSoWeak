import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import receipt  # noqa: E402


def repo(*langs):
    return {"languages": {"edges": [{"size": s, "node": {"name": n}} for n, s in langs]}}


STATS = {
    "generated": "2026-11-28T00:00+00:00", "created": "2023-02-17", "this_year": 2675,
    "weeks": [0, 5, 120, 30] * 13, "streak": 5, "longest": 33, "commits": 4479, "prs": 130,
    "additions": 4393798, "deletions": 1083626, "stars": 101, "followers": 34, "total": 5247,
    "languages": [["TypeScript", 24.1], ["C++", 22.9], ["Python", 17.7]],
    "ratings": {"codeforces": 1998, "atcoder": 1316},
}


class Streaks(unittest.TestCase):
    def test_runs(self):
        self.assertEqual(receipt.streaks([1, 1, 0, 1, 1, 1, 0, 2, 3]), (2, 3))

    def test_empty_today_keeps_current_run(self):
        self.assertEqual(receipt.streaks([0, 4, 2, 0]), (2, 2))

    def test_two_empty_days_end_run(self):
        self.assertEqual(receipt.streaks([3, 0, 0]), (0, 1))


class Short(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(receipt.short(950), "950")
        self.assertEqual(receipt.short(218_971), "219K")
        self.assertEqual(receipt.short(999_999), "1.0M")
        self.assertEqual(receipt.short(4_393_798), "4.4M")


class Languages(unittest.TestCase):
    def test_each_repo_weighs_the_same(self):
        repos = [repo(("C++", 9_000_000)), repo(("Python", 10)), repo(("Python", 5), ("HTML", 999))]
        self.assertEqual(receipt.language_shares(repos, {"HTML"}),
                         [("Python", 200 / 3), ("C++", 100 / 3)])

    def test_repo_with_only_excluded_languages_is_ignored(self):
        self.assertEqual(receipt.language_shares([repo(("TeX", 5)), repo(("Rust", 1))], {"TeX"}),
                         [("Rust", 100.0)])


class Render(unittest.TestCase):
    def test_svgs_are_valid_and_same_height(self):
        with tempfile.TemporaryDirectory() as d:
            receipt.render(STATS, Path(d))
            heights = set()
            for f in Path(d).glob("receipt-*.svg"):
                root = ET.parse(f).getroot()
                heights.add(root.get("height"))
            self.assertEqual(len(list(Path(d).glob("*.svg"))), 4 + 2 + 2 * len(receipt.CONFIG["badges"]))
            self.assertEqual(len(heights), 1)
            text = (Path(d) / "receipt-activity-light.svg").read_text()
            self.assertIn("REPRINT #1380", text)
            self.assertIn("+4.4M / -1.1M", text)
            self.assertNotIn("LEETCODE", (Path(d) / "receipt-skills-dark.svg").read_text())


if __name__ == "__main__":
    unittest.main()
