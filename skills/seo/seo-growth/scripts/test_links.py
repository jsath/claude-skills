from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest

from common import load_config
from crawl import crawl
from links import scan

CONFIG = Path(__file__).resolve().parents[1] / "example" / "config.json"
SITE = "https://www.larkstone.example"


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class LinksTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = load_config(CONFIG)

    def test_screaming_frog_headers_and_rules(self):
        pages, links = self.root / "pages.csv", self.root / "links.csv"
        pages.write_text("Address,Status Code,Indexability,Title 1,H1-1\n" + "".join(
            f"{SITE}{p},200,{i},{t},{t}\n" for p, i, t in (
                ("/services/workers-comp", "Indexable", "Cover"), ("/blog/one", "Indexable", "Workers comp basics"),
                ("/blog/two", "Indexable", "Workers comp rates"), ("/blog/hidden", "Non-Indexable", "Workers comp"),
                ("/blog/jobs", "Indexable", "Workers comp jobs"), ("/about", "Indexable", "Workers comp team"))))
        links.write_text("Type,Source,Destination,Anchor,Follow,Target,Rel,Link Position\n" + "".join(
            f"Hyperlink,{SITE}{s},{SITE}/services/workers-comp,cover,true,_blank,,{area}\n"
            for s, area in (("/blog/one", "Navigation"), ("/blog/two", "Content"))))
        _, found = scan(self.cfg, pages, links, None, self.root / "out")
        self.assertEqual([r[0] for r in found], [SITE + "/blog/one"])

    def test_crawl(self):
        site = self.root / "site"
        site.mkdir()
        (site / "robots.txt").write_text("User-agent: *\nDisallow: /private\n")
        (site / "index.html").write_text(
            "<title>Home</title><nav><a href='/b.html'>B</a></nav><h1>Hi <b>there</b></h1>"
            "<p><a href='/a.html#x' rel='nofollow'>See <i>A</i></a><a href='/private.html'>P</a>"
            "<a href='https://other.example/'>O</a><a href='/gone.html'>G</a></p>")
        (site / "a.html").write_text("<title>A</title><meta name='robots' content='noindex'>")
        (site / "b.html").write_text("<title>B</title><link rel='canonical' href='/a.html'>")
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(site)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        home = f"http://127.0.0.1:{server.server_port}/"
        pages, links, more = crawl(home, {"domains": ["127.0.0.1"]}, 20, 0)
        self.assertFalse(more)
        got = {url.removeprefix(home): (status, ok) for url, status, ok, *_ in pages}
        self.assertEqual(got, {"": (200, "true"), "a.html": (200, "false"), "b.html": (200, "false"),
                               "gone.html": (404, "false")})
        self.assertEqual(pages[0][3:], ["Home", "Hi there"])
        self.assertIn([home, home + "a.html", "body", "See A", "nofollow"], links)
        self.assertIn([home, home + "b.html", "nav", "B", ""], links)


if __name__ == "__main__":
    unittest.main()
