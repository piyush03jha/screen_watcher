import unittest
from datetime import date
from daylens.classify import classify
from daylens.report import summarize
from daylens.store import add, bounds, connect, rows_for_day


class CoreTests(unittest.TestCase):
    def test_classification(self):
        self.assertEqual(classify("YouTube Bayes theorem").category, "Study")
        self.assertEqual(classify("YouTube").category, "Unclassified")
        self.assertEqual(classify("Instagram Reels").category, "Entertainment")
        self.assertEqual(classify("VS Visual Studio Code Voxel3D").topic, "Voxel3D")
        self.assertEqual(classify("OTP password manager probability").category, "Private")

    def test_daily_boundary(self):
        db = connect(":memory:")
        day = date(2026, 11, 30)
        start, end = bounds(day)
        add(db, end-5, end+5, classify("Bayes theorem"))
        rows = rows_for_day(db, day)
        self.assertEqual(rows[0][3]-rows[0][2], 5)
        self.assertEqual(summarize(rows)[0]["Study"], 5)
        db.close()

    def test_switches_and_gaps(self):
        rows = [("Study", "Probability", 100, 105, 0),
                ("Study", "Probability", 105, 110, 0),
                ("Entertainment", "Video", 110, 115, 0),
                ("Study", "Probability", 200, 205, 1)]
        totals, _, _, idle, switches, longest = summarize(rows)
        self.assertEqual(totals["Study"], 15)
        self.assertEqual(idle, 5)
        self.assertEqual(switches, 1)
        self.assertEqual(longest, 10)


if __name__ == "__main__":
    unittest.main()
