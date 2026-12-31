from datetime import date
import unittest

from ledger import due, record


class LedgerTest(unittest.TestCase):
    def test_windows_start_after_first_recrawl(self):
        events = {}
        d = date.fromisoformat
        record(events, "A", d("2026-03-01"), "draft", "preview")
        self.assertFalse(list(due(events, d("2026-05-01"))))
        record(events, "A", d("2026-03-03"), "live", "checked on the site")
        for day in ("2026-03-06", "2026-03-14"):
            record(events, "A", d(day), "recrawled", "URL Inspection")
        self.assertEqual(list(due(events, d("2026-04-02")))[0],
                         ["A", d("2026-02-03"), d("2026-03-02"), d("2026-03-07"), d("2026-04-03"), "recorded", "waiting"])
        self.assertEqual(list(due(events, d("2026-04-03")))[0][-1], "due")
        record(events, "A", d("2026-04-04"), "reviewed", "keep")
        self.assertFalse(list(due(events, d("2026-05-01"))))

    def test_wrong_order(self):
        events, day = {}, date(2026, 3, 2)
        for state in ("recrawled", "reviewed"):
            with self.assertRaises(ValueError):
                record(events, "B", day, state, "never went live")
        record(events, "B", day, "live", "checked")
        with self.assertRaises(ValueError):
            record(events, "B", day, "live", "second change")


if __name__ == "__main__":
    unittest.main()
