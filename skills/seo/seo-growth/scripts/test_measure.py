from datetime import date, timedelta
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import fetch_analytics as fetch
from measure import channel, measure

LIVE = date(2026, 2, 2)
START, END = date(2026, 1, 5), date(2026, 3, 2)


class MeasureTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        days = [START + timedelta(days=n) for n in range((END - START).days + 1)]
        self.search = self.save("search.csv", ["Date,Clicks,Impressions,CTR,Position"]
                                + [f"{d},{2 if d > LIVE else 1},{10 if d != LIVE else 9999},1%,5" for d in days])
        self.days = days

    def save(self, name, lines):
        path = self.root / name
        path.write_text("\n".join(lines) + "\n")
        return path

    def test_channels(self):
        for source, medium, want in (
                ("google", "organic", "google"), ("www.google.co.uk", "Organic Search", "google"),
                ("google", "cpc", "other"), ("www.google.com", "Paid Search", "other"),
                ("gemini.google.com", "referral", "ai"), ("chatgpt.com", "(not set)", "ai"),
                ("www.perplexity.ai", "referral", "ai"), ("copilot.example", "AI", "ai"),
                ("bing", "organic", "other"), ("notchatgpt.com", "referral", "other")):
            self.assertEqual(channel(source, medium), want, source)

    def test_chain(self):
        lines = ["date,source,medium,page,visits,enquiries,booked_calls"]
        for d in self.days:
            lines += [f"{d},google,organic,/a,{2 if d > LIVE else 1},{int(d.day == 10)},",
                      f"{d},chatgpt.com,referral,/a/,1,0,", f"{d},google,organic,/b,50,1,"]
        spans, table, notes = measure(self.search, self.save("visits.csv", lines), LIVE, page="/a")
        self.assertEqual(spans, ((START, date(2026, 2, 1)), (date(2026, 2, 3), END)))
        got = {(c, s): (a, b) for c, s, a, b, *_ in table}
        self.assertEqual(got["google", "impressions"], (280, 280))
        self.assertEqual(got["google", "visits"], (28, 56))
        self.assertEqual(got["ai", "visits"], (28, 28))
        self.assertEqual(got["google", "booked_calls"], ("not tracked", "not tracked"))
        self.assertTrue(any("Too few" in n for n in notes))

    def test_too_early_and_half_filled(self):
        visits = self.save("visits.csv", ["date,source,visits,enquiries", f"{START},google,1,0", f"{END},google,1,0"])
        with self.assertRaisesRegex(ValueError, "Too early"):
            measure(self.search, visits, LIVE, crawl=date(2026, 2, 5))
        with self.assertRaisesRegex(ValueError, "page column"):
            measure(self.search, visits, LIVE, page="/a")
        half = self.save("half.csv", ["date,source,visits,enquiries", f"{START},google,1,", f"{END},google,1,0"])
        with self.assertRaisesRegex(ValueError, "some rows"):
            measure(self.search, half, LIVE)


class FetchTest(unittest.TestCase):
    def call(self, function, settings, *answers):
        sent = []

        def fake(request, timeout):
            sent.append(request)
            return io.BytesIO(json.dumps(answers[len(sent) - 1]).encode())
        with mock.patch("urllib.request.urlopen", fake):
            return function(settings, START, END), sent

    def test_posthog(self):
        settings = {"project_id": "1", "enquiry_event": "enquiry_sent"}
        with mock.patch.dict(os.environ, {"POSTHOG_API_KEY": "test"}):
            rows, sent = self.call(fetch.posthog, settings,
                                   {"results": [["2026-01-05", "www.google.com", "Organic Search", "/a", 3, 1, None]]})
            self.assertEqual(rows, [["2026-01-05", "www.google.com", "Organic Search", "/a", 3, 1, ""]])
            self.assertEqual(sent[0].full_url, "https://us.posthog.com/api/projects/1/query/")
            sql = json.loads(sent[0].data)["query"]["query"]
            self.assertIn("event = 'enquiry_sent'", sql)
            with self.assertRaises(ValueError):
                fetch.posthog({**settings, "enquiry_event": "x' OR 1"}, START, END)

    def test_ga4_joins_events_and_pages_through_results(self):
        def answer(count, *rows):
            return {"rowCount": count, "rows": [{"dimensionValues": [{"value": v} for v in r[:-1]],
                                                 "metricValues": [{"value": str(r[-1])}]} for r in rows]}
        day = ("20260105", "google", "organic")
        with mock.patch.dict(os.environ, {"GA4_ACCESS_TOKEN": "test"}):
            rows, sent = self.call(fetch.ga4, {"property_id": "9", "enquiry_event": "generate_lead"},
                                   answer(2, (*day, "/a", 5)), answer(2, (*day, "/b", 4)),
                                   answer(1, (*day, "/a", "generate_lead", 2)))
        self.assertEqual(rows, [["2026-01-05", "google", "organic", "/a", 5, 2, ""],
                                ["2026-01-05", "google", "organic", "/b", 4, 0, ""]])
        self.assertEqual(json.loads(sent[1].data)["offset"], "1")

    def test_key_only_from_environment(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "POSTHOG_API_KEY"):
                fetch.posthog({"project_id": "1"}, START, END)


class ExampleTest(unittest.TestCase):
    def test_example_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(__file__).resolve().with_name("run_example.py")
            done = subprocess.run([sys.executable, "-B", str(script), "--out", tmp + "/out"], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
