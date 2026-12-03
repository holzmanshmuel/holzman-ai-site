#!/usr/bin/env python3
"""Tests for scripts/site_chrome.py (HOLZMAN-479).

The cases run against a small made-up site built here, not against the real
pages, so a correct menu or footer change on the real site never breaks them.
One case also runs the check on the real site, exactly as CI does.
Run: python3 -I tests/test_site_chrome.py
"""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "site_chrome.py"

MENU = """<header class="site-bar">
  <nav aria-label="Main">
    <a href="/">Home</a>
    <a href="/#how">How</a>
    <a href="/work">Work</a>
    <a class="btn" href="/#contact">Contact</a>
  </nav>
</header>"""
FOOTER = """<footer class="site-foot">
  <nav aria-label="Legal"><a href="/legal">Legal</a></nav>
</footer>"""
EXCEPTIONS = {
    "menu": {
        "special.html": {
            "why": "has its own contact section",
            "drop": ['<a class="btn" href="/#contact">Contact</a>'],
            "add": ['<a class="btn" href="/special#contact">Ask here</a>'],
        }
    },
    "footer": {},
}


def page(title, body="", menu=MENU, footer=FOOTER, head=""):
    return (f"<!doctype html><html><head><title>{title}</title>{head}</head><body>\n"
            f"{menu}\n<main id=\"main\">{body}</main>\n{footer}\n</body></html>\n")


def run(root):
    r = subprocess.run([sys.executable, "-I", str(SCRIPT), "check", "--root", str(root)],
                       capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


class SiteChrome(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="site-chrome-test-"))
        r = self.root = self.tmp / "site"
        (r / "scripts").mkdir(parents=True)
        (r / "scripts" / "site_chrome_exceptions.json").write_text(json.dumps(EXCEPTIONS))
        (r / ".assetsignore").write_text("# never served\nscripts\nREADME.md\n")
        (r / "README.md").write_text("notes\n")
        (r / "_redirects").write_text("# comment\n/old      /work  301\n/old/*    /work  301\n/book https://example.com/x 302\n")
        (r / "card.png").write_bytes(b"png")
        (r / "index.html").write_text(page(
            "Home", '<section id="how">How</section><section id="contact">Contact</section>',
            head='<meta property="og:image" content="https://holzman.ai/card.png">'
                 '<script type="application/ld+json">{"@id": "https://holzman.ai/#organization"}</script>'))
        (r / "work.html").write_text(page("Work", '<a href="/#how">how</a> <a href="#main">top</a>'))
        (r / "legal.html").write_text(page("Legal", '<a href="mailto:x@example.com">mail</a>'))
        (r / "about.html").write_text(page("About", '<a href="https://example.com/nowhere">out</a>'))
        special = MENU.replace('<a class="btn" href="/#contact">Contact</a>',
                               '<a class="btn" href="#contact">Ask here</a>')
        (r / "special.html").write_text(page("Special", '<section id="contact">Ask</section>', menu=special))
        (r / "sitemap.xml").write_text("<urlset><url><loc>https://holzman.ai/work</loc></url></urlset>\n")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def edit(self, name, old, new):
        f = self.root / name
        text = f.read_text()
        self.assertIn(old, text, f"fixture: {old!r} not in {name}")
        f.write_text(text.replace(old, new))

    def assertPasses(self):
        rc, out = run(self.root)
        self.assertEqual(rc, 0, out)
        return out

    def assertFails(self, *needles):
        rc, out = run(self.root)
        self.assertEqual(rc, 1, out)
        for n in needles:
            self.assertIn(n, out)
        return out

    def plain_pages(self):
        return ["index.html", "work.html", "legal.html", "about.html"]

    # --- the real site, as CI runs it -------------------------------------
    def test_real_site_passes(self):
        rc, out = run(REPO)
        self.assertEqual(rc, 0, out)
        self.assertIn("ok:", out)

    # --- the fixture -------------------------------------------------------
    def test_fixture_passes(self):
        out = self.assertPasses()
        self.assertIn("5 pages", out)
        self.assertIn("1 listed menu exceptions", out)

    def test_menu_missed_on_one_page(self):
        self.edit("about.html", ">Work</a>", ">Our work</a>")
        out = self.assertFails("about.html: menu differs from the one most pages share")
        self.assertEqual(out.count("menu differs"), 1, out)

    def test_menu_missed_on_exception_page(self):
        self.edit("special.html", ">Work</a>", ">Our work</a>")
        self.assertFails("special.html: menu differs beyond its listed exception")

    def test_menu_changed_on_every_page_passes(self):
        for name in self.plain_pages() + ["special.html"]:
            self.edit(name, ">Work</a>", ">Our work</a>")
        self.assertPasses()

    def test_aria_current_and_same_page_anchor_are_not_differences(self):
        self.edit("work.html", '<a href="/work">', '<a href="/work" aria-current="page">')
        self.edit("index.html", '<a href="/#how">How</a>', '<a href="#how">How</a>')
        self.assertPasses()

    def test_exception_no_longer_needed(self):
        (self.root / "special.html").write_text(page("Special", '<section id="contact">Ask</section>'))
        self.assertFails("special.html: menu now matches the shared one; remove its exception")

    def test_stale_exception_drop_line(self):
        for name in self.plain_pages():
            self.edit(name, ">Contact</a>", ">Talk to us</a>")
        self.assertFails("menu exception drops a line the shared menu no longer has")

    def test_exception_for_missing_page(self):
        (self.root / "special.html").unlink()
        self.assertFails("special.html: listed in the menu exceptions but the page does not exist")

    def test_footer_missed_on_one_page(self):
        self.edit("legal.html", ">Legal</a></nav>", ">Terms</a></nav>")
        self.assertFails("legal.html: footer differs")

    def test_footer_missing(self):
        self.edit("about.html", FOOTER, "")
        self.assertFails("about.html: expected one footer, found 0")

    def test_no_majority_menu(self):
        for i, name in enumerate(self.plain_pages()):
            self.edit(name, ">Work</a>", f">Work {i}</a>")
        self.assertFails("no single menu is shared by most pages")

    def test_broken_internal_link(self):
        self.edit("about.html", "</main>", '<a href="/nope">x</a></main>')
        self.assertFails("about.html: link '/nope' points at nothing")

    def test_broken_fragment(self):
        self.edit("work.html", 'href="/#how">how', 'href="/#hows">how')
        self.assertFails("no id 'hows' on index.html")

    def test_link_to_file_hidden_by_assetsignore(self):
        self.edit("about.html", "</main>", '<a href="/README.md">x</a><a href="/scripts/site_chrome_exceptions.json">y</a></main>')
        self.assertFails("link '/README.md' points at nothing", "link '/scripts/site_chrome_exceptions.json' points at nothing")

    def test_redirect_source_counts_as_existing(self):
        self.edit("about.html", "</main>", '<a href="/old">a</a><a href="/old/x">b</a><a href="/book">c</a></main>')
        self.assertPasses()

    def test_own_host_absolute_link_checked(self):
        self.edit("about.html", "</main>", '<a href="https://www.holzman.ai/wrk">x</a></main>')
        self.assertFails("link 'https://www.holzman.ai/wrk' points at nothing")

    def test_meta_image_checked(self):
        self.edit("index.html", "https://holzman.ai/card.png", "https://holzman.ai/cards.png")
        self.assertFails("index.html: link 'https://holzman.ai/cards.png' points at nothing")

    def test_json_ld_path_checked_but_not_its_identifier(self):
        # "#organization" is a JSON-LD identifier, not a place on the page: fine.
        self.assertPasses()
        self.edit("index.html", '"https://holzman.ai/#organization"', '"https://holzman.ai/org#organization"')
        self.assertFails("link 'https://holzman.ai/org#organization' points at nothing")

    def test_address_in_a_sentence_keeps_its_punctuation_out(self):
        self.edit("about.html", "</main>",
                  "<p>See https://holzman.ai/work. Or https://holzman.ai/work; or “https://holzman.ai/work”!"
                  " `https://holzman.ai/work` {https://holzman.ai/work}</p>"
                  '<meta name="description" content="Go to &quot;https://holzman.ai/work&quot;, now"></main>')
        self.assertPasses()

    def test_broken_address_reported_once(self):
        self.edit("about.html", "</head>", '<link rel="canonical" href="https://holzman.ai/abuot"></head>')
        self.edit("about.html", "</main>", '<a href="https://holzman.ai/abuot">x</a></main>')
        out = self.assertFails("link 'https://holzman.ai/abuot' points at nothing")
        self.assertEqual(out.count("abuot"), 1, out)

    def test_outside_address_not_checked(self):
        self.edit("about.html", "https://example.com/nowhere", "https://example.com/elsewhere")
        self.assertPasses()

    def test_lookalike_host_not_treated_as_own(self):
        self.edit("about.html", "</main>", '<a href="https://holzman.ai.example.com/x">x</a></main>')
        self.assertPasses()

    def test_sitemap_address_checked(self):
        self.edit("sitemap.xml", "https://holzman.ai/work", "https://holzman.ai/wrk")
        self.assertFails("sitemap.xml: link 'https://holzman.ai/wrk' points at nothing")


if __name__ == "__main__":
    unittest.main(verbosity=1)
