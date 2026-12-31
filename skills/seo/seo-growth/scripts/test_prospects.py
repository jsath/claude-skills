from pathlib import Path
import tempfile
import unittest

from prospects import analyze, score

CFG = {"domains": ["mine.example"]}


class ProspectsTest(unittest.TestCase):
    def test_blank_is_not_zero(self):
        self.assertEqual(score({})["possible_max"], 100)
        result = score(dict(traffic="0", relevance="5", evidence="read it", as_of="2026-03-01"))
        self.assertEqual([result[k] for k in ("points", "evaluated", "possible_max")], [30, 45, 85])
        for value in ("-1", "nan", "6"):
            with self.assertRaises(ValueError):
                score(dict(relevance=value, evidence="read it", as_of="2026-03-01"))
        with self.assertRaises(ValueError):
            score(dict(traffic="4"))

    def test_groups_and_gaps(self):
        with tempfile.TemporaryDirectory() as tmp:
            f, ratings = Path(tmp) / "links.csv", Path(tmp) / "ratings.csv"
            f.write_text("source_url,target_domain,publisher_domain,publisher_group\n"
                         "https://www.a.test/x,rival.test,,\n"
                         "https://www.a.test/x,rival.test,,\n"
                         "https://a.test/y,rival2.test,,\n")
            self.assertEqual(analyze([f], CFG)[0]["status"], "add your own links first")
            with f.open("a") as out:
                out.write("https://news.a.test/q, www.mine.example ,a.test,\n"
                          "https://b.test/z,rival.test,,Wire\n"
                          "https://c.test/z,rival.test,,wire\n")
            ratings.write_text("source_url,kind,citation,evidence,as_of\n"
                               "https://b.test/z,independent,5,AI answers,2026-03-01\n")
            gap, existing = analyze([f], CFG, ratings)
            self.assertEqual((gap["status"], gap["points"], gap["pages"]), ("gap", 25, 2))
            self.assertEqual((existing["status"], existing["competitor_count"]), ("already links to you", 2))
            ratings.write_text("source_url,kind\nhttps://b.test/z,paid\nhttps://c.test/z,reject\n")
            self.assertIn("excluded", {r["status"] for r in analyze([f], CFG, ratings)})


if __name__ == "__main__":
    unittest.main()
