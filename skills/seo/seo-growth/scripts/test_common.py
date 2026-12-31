import json
from pathlib import Path
import tempfile
import unittest

from common import find_phrase, is_own, load_config, page_key, under, write_table

CONFIG = Path(__file__).resolve().parents[1] / "example" / "config.json"


class CommonTest(unittest.TestCase):
    def test_config_must_be_filled_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            good = json.loads(CONFIG.read_text())
            for change in ({"brand": ""}, {"brand_terms": []}, {"domains": ["https://a.example/"]}, {"pages": [{}]}):
                path.write_text(json.dumps({**good, **change}))
                with self.assertRaises(ValueError):
                    load_config(path)
            path.write_text("{")
            with self.assertRaises(ValueError):
                load_config(path)

    def test_words(self):
        self.assertEqual(find_phrase("Workers' Compensation cost", ["workers comp*"]), "workers comp*")
        self.assertEqual(find_phrase("research tools", ["arc", "tool"]), "")
        self.assertEqual(find_phrase("caf\u00e9 insurance", ["caf\u00e9"]), "caf\u00e9")

    def test_own_pages(self):
        cfg = load_config(CONFIG)
        self.assertTrue(is_own("blog.larkstone.example", cfg))
        self.assertFalse(is_own("notlarkstone.example", cfg))
        self.assertEqual(page_key("https://www.larkstone.example/a/?x=1#y", cfg), page_key("/a", cfg))
        self.assertTrue(under("https://larkstone.example/blog/x", ["/blog"]))
        self.assertFalse(under("https://larkstone.example/blogger", ["/blog"]))

    def test_formulas_are_quoted_and_numbers_are_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.csv"
            write_table(path, ["a", "b"], [["=1+1", -5]])
            self.assertIn("'=1+1,-5", path.read_text(encoding="utf-8-sig"))


if __name__ == "__main__":
    unittest.main()
