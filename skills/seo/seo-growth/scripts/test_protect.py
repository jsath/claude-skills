from datetime import date
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from protect import FIELDS, load, shared_keywords, stops

SCRIPT = Path(__file__).resolve().with_name("protect.py")


class ProtectTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "pages.csv"

    def pages(self, *rows):
        self.file.write_text("\n".join([",".join(FIELDS), *rows]) + "\n")
        return load(self.file)

    def check(self, url, changing, today="2026-03-01"):
        return subprocess.run([sys.executable, "-B", str(SCRIPT), "--registry", str(self.file), "--today", today,
                               "check", "--url", url, "--changing", changing], capture_output=True, text=True)

    def test_reasons_to_stop(self):
        locked, waiting, testing, frozen = self.pages("/a,roof cover,title|h1,,,", "/b,b,,,,2026-03-02",
                                                      "/c,c,,,EXP-01,", "/d,d,all,,,")
        day = date(2026, 3, 1)
        self.assertEqual(stops(locked, {"body"}, day), [])
        self.assertIn("title", stops(locked, {"title", "body"}, day)[0])
        self.assertTrue(stops(locked, {"all"}, day))
        self.assertTrue(stops(waiting, {"body"}, day))
        self.assertEqual(stops(waiting, {"body"}, date(2026, 3, 2)), [])
        self.assertIn("EXP-01", stops(testing, {"links"}, day)[0])
        self.assertTrue(stops(frozen, {"links"}, day))

    def test_command(self):
        self.pages("/a,roof cover,title,Keep the price table,,")
        ok = self.check("https://www.larkstone.example/a/?ref=1", "body")
        self.assertEqual(ok.returncode, 0)
        self.assertIn("Keep the price table", ok.stdout)
        self.assertEqual(self.check("/a", "title").returncode, 1)
        self.assertEqual(self.check("/missing", "title").returncode, 1)
        self.assertEqual(self.check("/a", "tilte").returncode, 2)

    def test_bad_lists(self):
        for rows in (["/a,x,,,,", "https://larkstone.example/a/,y,,,,"], ["/a,x,colour,,,"], ["/a,x,,,,soon"], ["a,x,,,,"]):
            with self.assertRaises(ValueError):
                self.pages(*rows)

    def test_two_pages_one_keyword(self):
        self.assertEqual(shared_keywords(self.pages("/a,Roof cover,,,,", "/b,roof  cover,,,,", "/c,,,,,", "/d,,,,,")),
                         {"roof cover": ["/a", "/b"]})


if __name__ == "__main__":
    unittest.main()
