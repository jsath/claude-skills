import csv
from pathlib import Path
import tempfile
import unittest

from common import load_config
import visibility as v

CONFIG = Path(__file__).resolve().parents[1] / "example" / "config.json"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


class VisibilityTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "out"
        self.cfg = load_config(CONFIG)
        v.template(self.root / "panel.csv", self.cfg)
        self.panel = read(self.root / "panel.csv")

    def row(self, index, day, **updates):
        return {**self.panel[index], "status": "answered", "provider": "test", "method": "web", "model": "v1",
                "observed_at": f"2026-01-{day:02d}T12:00:00Z", "mention": "0", "recommendation": "0", **updates}

    def save(self, name, *rows):
        path = self.root / name
        v.write(path, v.FIELDS, ([row[k] for k in v.FIELDS] for row in rows))
        return path

    def test_template(self):
        self.assertEqual(len(self.panel), len(v.panel(self.cfg)) * len(self.cfg["ai_engines"]))
        with self.assertRaises(ValueError):
            v.template(self.root / "panel.csv", self.cfg)

    def test_questions_must_not_name_the_brand(self):
        self.cfg["prompts_path"] = self.root / "prompts.csv"
        self.cfg["prompts_path"].write_text("id,category,prompt\nP01,x,Is Larkstone any good?\n")
        with self.assertRaises(ValueError):
            v.panel(self.cfg)

    def test_pairs_and_sources(self):
        prev = self.save("prev", self.row(0, 1), self.row(1, 1), self.row(2, 1))
        urls = ("https://www.larkstone.example/a?utm_id=1|https://www.larkstone.example/a#ref"
                "|https://larkstone.example.org/b")
        cur = self.save("cur", self.row(0, 2, mention="1", recommendation="1", citation_urls=urls),
                        self.row(0, 3), self.row(1, 2, status="failed", recommendation="", mention=""),
                        self.row(2, 2, model="v2"), self.row(3, 2))
        v.compare(cur, prev, self.out, self.cfg)
        match = next(r for r in read(self.out / "matched.csv") if r["category"] == "All"
                     and r["metric"] == "recommendation" and r["model"] == "v1")
        self.assertEqual((match["matched_answers"], match["change_points"]), ("1", "100.0"))
        cov = next(r for r in read(self.out / "coverage.csv") if r["category"] == "All"
                   and r["period"] == "current" and r["model"] == "v1")
        self.assertEqual((cov["tried"], cov["answered"], cov["owned_citation_pct"]), ("3", "2", "50.0"))
        sources = read(self.out / "sources.csv")
        self.assertEqual([r["source_url"] for r in sources if r["owned"] == "1"], ["https://www.larkstone.example/a"])
        self.assertEqual(len(sources), 2)

    def test_no_overview_is_not_a_no(self):
        google = next(i for i, r in enumerate(self.panel) if r["engine"] == v.GOOGLE)
        cur = self.save("cur", self.row(google, 2, status="no_overview", mention="", recommendation=""))
        v.compare(cur, None, self.out, self.cfg)
        cov = read(self.out / "coverage.csv")[0]
        self.assertEqual((cov["no_overview"], cov["answered"], cov["mention_pct"]), ("1", "0", ""))
        with self.assertRaises(ValueError):
            v.compare(cur, None, self.out, self.cfg)

    def test_bad_rows(self):
        for i, change in enumerate(({"prompt": "edited"}, {"recommendation": "1"}, {"status": "failed"},
                                    {"citation_urls": "https://a.example" + chr(64) + "www.larkstone.example"},
                                    {"observed_at": "2026-01-01"})):
            with self.assertRaises(ValueError):
                v.load(self.save(f"bad{i}", self.row(0, 3, **change)), v.panel(self.cfg), self.cfg)
        with self.assertRaises(ValueError):
            v.compare(self.save("cur", self.row(0, 1)), self.save("prev", self.row(0, 2)), self.out, self.cfg)


if __name__ == "__main__":
    unittest.main()
