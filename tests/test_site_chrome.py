#!/usr/bin/env python3
"""Tests for scripts/site_chrome.py (HOLZMAN-479).

Each case copies the site into a throwaway folder, changes one thing, and runs
`check --root <copy>` exactly as CI runs it on the repo.
Run: python3 -I tests/test_site_chrome.py
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "site_chrome.py"
SKIP = shutil.ignore_patterns(".git", "node_modules", ".wrangler", "tests", "scripts", ".github")


def run(root):
    r = subprocess.run([sys.executable, "-I", str(SCRIPT), "check", "--root", str(root)],
                       capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


class SiteChrome(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="site-chrome-test-"))
        self.root = self.tmp / "site"
        shutil.copytree(REPO, self.root, ignore=SKIP)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def edit(self, name, old, new, count=1):
        f = self.root / name
        text = f.read_text()
        self.assertIn(old, text, f"fixture: {old!r} not in {name}")
        f.write_text(text.replace(old, new, count))

    def assertFails(self, *needles):
        rc, out = run(self.root)
        self.assertEqual(rc, 1, out)
        for n in needles:
            self.assertIn(n, out)
        return out

    def pages(self):
        return sorted(p.name for p in self.root.glob("*.html"))

    def test_real_site_passes(self):
        rc, out = run(REPO)
        self.assertEqual(rc, 0, out)
        self.assertIn("ok:", out)

    def test_copy_passes(self):
        rc, out = run(self.root)
        self.assertEqual(rc, 0, out)

    def test_menu_missed_on_one_page(self):
        self.edit("terms.html", ">Amazon sellers</a>", ">Amazon</a>")
        self.assertFails("terms.html: menu differs beyond its listed exception")

    def test_menu_missed_on_a_plain_page(self):
        self.edit("accessibility.html", '<a href="/examples">Examples</a>', '<a href="/examples">Work</a>')
        out = self.assertFails("accessibility.html: menu differs from the one most pages share")
        self.assertEqual(out.count("menu differs"), 1, out)

    def test_menu_changed_on_every_page_passes(self):
        for page in self.pages():
            self.edit(page, ">Amazon sellers</a>", ">Amazon stores</a>")
        rc, out = run(self.root)
        self.assertEqual(rc, 0, out)

    def test_menu_link_added_on_every_page_passes(self):
        for page in self.pages():
            self.edit(page, '        <a href="/amazon-sellers"',
                      '        <a href="/for-agents">For agents</a>\n        <a href="/amazon-sellers"')
        rc, out = run(self.root)
        self.assertEqual(rc, 0, out)

    def test_aria_current_and_same_page_anchor_are_not_differences(self):
        # index.html uses "#how"; other pages use "/#how". Both are the same link.
        text = (self.root / "index.html").read_text()
        self.assertIn('href="#how"', text)
        rc, out = run(self.root)
        self.assertEqual(rc, 0, out)

    def test_exception_no_longer_needed(self):
        self.edit("privacy.html", '        <a href="/ledgerly">Ledgerly</a>\n', "")
        self.assertFails("privacy.html: menu now matches the shared one; remove its exception")

    def test_stale_exception_drop_line(self):
        for page in self.pages():
            if page != "examples.html":  # its menu says "Get in touch" instead
                self.edit(page, ">Start a conversation</a>", ">Talk to us</a>")
        self.assertFails("menu exception drops a line the shared menu no longer has")

    def test_footer_missed_on_one_page(self):
        self.edit("for-agents.html", ">Accessibility</a><a", ">Access</a><a")
        self.assertFails("for-agents.html: footer differs")

    def test_footer_missing(self):
        text = (self.root / "404.html").read_text()
        start = text.index('<footer class="site-foot">')
        end = text.index("</footer>", start) + len("</footer>")
        (self.root / "404.html").write_text(text[:start] + text[end:])
        self.assertFails("404.html: expected one footer, found 0")

    def test_broken_internal_link(self):
        self.edit("amazon-pnl.html", 'href="/amazon-sellers"', 'href="/amazon-seller"')
        self.assertFails("amazon-pnl.html: link '/amazon-seller' points at nothing")

    def test_broken_fragment(self):
        self.edit("examples.html", 'href="/#how"', 'href="/#hows"')
        self.assertFails("no id 'hows' on index.html")

    def test_link_to_file_hidden_by_assetsignore(self):
        self.edit("for-agents.html", 'href="/llms.txt"', 'href="/README.md"')
        self.assertFails("for-agents.html: link '/README.md' points at nothing")

    def test_redirect_source_counts_as_existing(self):
        self.edit("for-agents.html", 'href="/llms.txt"', 'href="/marginstory/anything"')
        rc, out = run(self.root)
        self.assertEqual(rc, 0, out)

    def test_own_host_absolute_link_checked(self):
        self.edit("examples.html", 'href="https://holzman.ai/examples"', 'href="https://holzman.ai/example"')
        self.assertFails("link 'https://holzman.ai/example' points at nothing")

    def test_outside_address_not_checked(self):
        self.edit("for-agents.html", 'href="/llms.txt"', 'href="https://example.com/nowhere"')
        rc, out = run(self.root)
        self.assertEqual(rc, 0, out)

    def test_sitemap_address_checked(self):
        self.edit("sitemap.xml", "<loc>https://holzman.ai/terms</loc>", "<loc>https://holzman.ai/term</loc>")
        self.assertFails("sitemap.xml: link 'https://holzman.ai/term' points at nothing")

    def test_no_majority_menu(self):
        # Give every plain page a different menu: no copy is shared by most.
        plain = [p for p in self.pages() if p not in ("examples.html", "ledgerly.html", "privacy.html", "terms.html")]
        for i, page in enumerate(plain):
            self.edit(page, ">Examples</a>", f">Examples {i}</a>")
        self.assertFails("no single menu is shared by most pages")


if __name__ == "__main__":
    unittest.main(verbosity=1)
