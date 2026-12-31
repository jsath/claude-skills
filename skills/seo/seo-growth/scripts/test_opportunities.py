import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from common import load_config, read_table
from opportunities import buyer_type, ctr_floor, page_warning, read

HERE = Path(__file__).resolve().parent
CONFIG = HERE.parent / "example" / "config.json"


def sample(query, impressions, page="a", clicks=0, position=6):
    return dict(keys=[query, "https://www.larkstone.example/" + page], impressions=impressions,
                clicks=clicks, position=position)


class OpportunityTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = load_config(CONFIG)

    def save(self, name, data):
        path = self.root / name
        path.write_text(data if isinstance(data, str) else json.dumps(data))
        return path

    def run_cli(self, *extra):
        return subprocess.run([sys.executable, "-B", str(HERE / "opportunities.py"), "--config", str(CONFIG),
                               "--end", "2026-03-08", "--out", "out", *extra],
                              cwd=self.root, capture_output=True, text=True)

    def test_buyer_types(self):
        self.assertEqual(buyer_type("insurance for roofers", "", self.cfg), "contractors")
        self.assertEqual(buyer_type("insurance jobs for contractors", "", self.cfg), "job seekers")
        self.assertEqual(buyer_type("how it works", "https://larkstone.example/services/x", self.cfg), "any business owner")
        self.assertEqual(buyer_type("how it works", "", self.cfg), "unsorted")
        self.assertIn("job seekers", page_warning("contractors", "https://larkstone.example/careers", self.cfg))
        self.assertEqual((ctr_floor(8), ctr_floor(8.01)), (1.2, 0))

    def test_rejects_bad_exports(self):
        twice = self.save("twice.json", [sample("query", 10), sample("query ", 20)])
        other = self.save("other.json", [dict(sample("query", 10), keys=["query", "https://larkstone.example.org/a"])])
        for path in (twice, other):
            with self.assertRaises(ValueError):
                read([path], self.cfg)

    def test_full_run(self):
        self.save("now.json", [sample("larkstone", 400), sample("workers comp", 200),
                               sample("do small teams need workers comp", 20), sample("unseen", 50), sample("a", 75)])
        self.save("prior.json", {"rows": [sample("a", 25)]})
        self.save("long.json", [sample("x", 85), sample("x", 15, "b"), sample("y", 80), sample("y", 20, "b", 4, 2)])
        base = ["--current", "now.json", "--previous", "prior.json"]
        self.assertEqual(self.run_cli(*base, "--ninety", "long.json").returncode, 0)
        meta = json.loads((self.root / "out/summary.json").read_text())
        self.assertEqual([meta[k]["rows"] for k in ("striking", "ctr", "breakout")], [2, 1, 3])
        rows = list(read_table(self.root / "out/overlap.csv", {"query": ["query"], "days": ["window_days"]}))
        self.assertEqual({(r["query"], r["days"]) for r in rows}, {("x", "90")})
        self.assertNotEqual(self.run_cli(*base, "--ninety", "now.json").returncode, 0)

    def test_website_export_without_pages(self):
        head = "Top queries,Clicks,Impressions,CTR,Position\n"
        self.save("now.csv", head + "roof insurance,4,340,1.18%,11.4\n")
        self.save("prior.csv", head + "roof insurance,1,100,1%,12\n")
        self.assertEqual(self.run_cli("--current", "now.csv", "--previous", "prior.csv").returncode, 0)
        meta = json.loads((self.root / "out/summary.json").read_text())
        self.assertFalse(meta["has_pages"])
        self.assertEqual([meta[k]["rows"] for k in ("striking", "breakout", "overlap")], [1, 1, 0])
        bad = self.run_cli("--current", "now.csv", "--previous", "prior.csv", "--ninety", str(self.save("n.csv", head + "a,1,9,1%,2\n")))
        self.assertIn("page column", bad.stderr)


if __name__ == "__main__":
    unittest.main()
