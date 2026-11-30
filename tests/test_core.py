import unittest
from datetime import date
from daylens.classify import classify
from daylens.geometry import frame_size
from daylens.report import summarize
from daylens.store import add, bounds, connect, rows_for_day


class CoreTests(unittest.TestCase):
    def test_bounded_capture_geometry(self):
        self.assertEqual(frame_size(1280, (1920, 1080)), (1280, 720))
        self.assertEqual(frame_size(1280, (2560, 1600)), (1280, 800))
        self.assertEqual(frame_size(1280, (1080, 1920)), (720, 1280))
        self.assertEqual(frame_size(1280, (640, 480)), (640, 480))
        self.assertEqual(frame_size(960), (960, 540))
        self.assertEqual(frame_size(1280, (0, 999999999)), (1280, 720))
        self.assertLessEqual(max(frame_size(1280, (32768, 1))), 1280)

    def test_classification(self):
        self.assertEqual(classify("YouTube Bayes theorem").category, "Study")
        self.assertEqual(classify("YouTube").category, "Unclassified")
        self.assertEqual(classify("Instagram Reels").category, "Entertainment")
        self.assertEqual(classify("VS Visual Studio Code Voxel3D").topic, "Voxel3D")
        self.assertEqual(classify("OTP password manager probability").category, "Private")

    def test_window_context_classification(self):
        self.assertEqual(classify("probability", "code", "screen_watcher").topic, "DayLens")
        self.assertEqual(classify("git pull origin main", "konsole").category, "Development")
        self.assertEqual(classify("DayLens Daily review local report Probability").category, "Other")
        self.assertEqual(classify("generic text", "google-chrome", "GATE lecture Bayes theorem").topic, "Probability")
        self.assertEqual(classify("generic text", "google-chrome", "New Tab").category, "Unclassified")
        self.assertEqual(classify("password manager", "code").category, "Private")
        self.assertEqual(classify("generic text", "konsole").category, "Unclassified")

    def test_daily_boundary(self):
        db = connect(":memory:")
        day = date(2026, 11, 30)
        start, end = bounds(day)
        add(db, end-5, end+5, classify("Bayes theorem"))
        rows = rows_for_day(db, day)
        self.assertEqual(rows[0][3]-rows[0][2], 5)
        self.assertEqual(summarize(rows)[0]["Study"], 5)
        db.close()

    def test_compact_storage_without_bridging_gaps(self):
        db = connect(":memory:")
        activity = classify("Bayes theorem")
        for start in range(100, 400, 5):
            add(db, start, start + 5, activity)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM observations").fetchone()[0], 1)
        add(db, 400, 405, activity)  # Segment length capped at 300 seconds.
        add(db, 410, 415, activity)  # Do not merge across a gap.
        add(db, 415, 420, activity, inactive=True)  # Preserve inactivity transitions.
        self.assertEqual(db.execute("SELECT COUNT(*) FROM observations").fetchone()[0], 4)
        self.assertEqual(db.execute("SELECT SUM(ended-started) FROM observations").fetchone()[0], 315)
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
