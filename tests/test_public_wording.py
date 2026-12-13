#!/usr/bin/env python3
"""Tests for scripts/public_wording.py, the content check (HOLZMAN-581).

The cases use a made-up term (TERM), added through the check's test variable;
the real list is only hashes and never appears here. Cases run against small
made-up sites in a temp folder; one case also runs the check on the real site,
exactly as CI does.
Run: python3 -I tests/test_public_wording.py
"""
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "public_wording.py"
TERM = "zqvexmol"
WORD = "qx" + TERM + "vq"
FAKE = {"CONTENT_CHECK_TEST_TERM": TERM}


def masked(text):
    """Output safe to print in a failure message."""
    return re.sub(re.escape(TERM), "<term>", text or "", flags=re.I)


def run(*args, env=None, cwd=None, fake=True):
    full_env = dict(os.environ)
    full_env.pop("CONTENT_CHECK_TEST_TERM", None)
    full_env.pop("GITHUB_ACTIONS", None)  # CI sets it; the cases choose it themselves
    if fake:
        full_env.update(FAKE)
    full_env.update(env or {})
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], capture_output=True, text=True,
                          env=full_env, cwd=cwd)


class Tree(unittest.TestCase):
    def site(self, files):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        for name, content in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                path.write_bytes(content)
            else:
                path.write_text(content, encoding="utf-8")
        return root

    def assert_flags(self, files, where):
        result = run("check", "--root", str(self.site(files)))
        self.assertFalse(TERM in result.stdout.lower(), "the output carries the term")  # CI logs are public
        self.assertEqual(result.returncode, 1, masked(result.stdout))
        self.assertTrue(where in result.stdout, masked(result.stdout))
        return result

    def test_clean_site_passes(self):
        result = run("check", "--root", str(self.site({
            "index.html": "<html><head><meta name='description' content='We build automations'></head>"
                          "<body><p>Pages and posts</p></body></html>",
            "llms.txt": "# Holzman AI\nAutomation for small teams.\n",
        })))
        self.assertEqual(result.returncode, 0, masked(result.stdout))
        self.assertTrue("clean" in result.stdout, masked(result.stdout))

    def test_page_text(self):
        self.assert_flags({"index.html": "<p>Help with %s here</p>" % WORD}, "index.html:1")

    def test_meta_tag_and_json_ld(self):
        self.assert_flags({"a.html": '<head>\n<meta property="og:description" content="%s">\n</head>' % WORD.title()},
                          "a.html:2")
        self.assert_flags({"b.html": '<script type="application/ld+json">{"description": "%s"}</script>' % WORD},
                          "b.html:1")

    def test_llms_txt_and_other_files(self):
        self.assert_flags({"llms.txt": "line one\n%s line\n" % WORD.upper()}, "llms.txt:2")
        self.assert_flags({"README.md": "notes about %s" % WORD}, "README.md:1")
        self.assert_flags({".github/workflows/ci.yml": "# %s\n" % WORD}, ".github/workflows/ci.yml:1")

    def test_other_forms_of_the_term(self):
        for n, form in enumerate((TERM + "q", "q" + TERM, "qq" + TERM + "qq", TERM.upper(), TERM)):
            with self.subTest(i=n):
                self.assert_flags({"p.html": "<p>%s</p>" % form}, "p.html:1")

    def test_markup_cannot_hide_it(self):
        split = "<p>%s<b>%s</b>%s</p>" % (WORD[:4], WORD[4:8], WORD[8:])
        entity = "<p>&#%d;%s</p>" % (ord(WORD[0]), WORD[1:])
        soft = "<p>%s%s%s</p>" % (WORD[:5], chr(0x00AD), WORD[5:])
        bidi = "<p>%s%s%s</p>" % (WORD[:3], chr(0x200E), WORD[3:])
        quoted = '<p>%s<span title="Home > Help">%s</span></p>' % (WORD[:4], WORD[4:])
        comment = "<p>%s<!-- a>b -->%s</p>" % (WORD[:4], WORD[4:])
        lt = "<p>a &lt; b: %s<wbr>%s</p>" % (WORD[:4], WORD[4:])
        # Malformed comments and bogus tags browsers drop, and invisible characters outside the old list.
        empty_comment = "<p>%s<!-->%s</p>" % (WORD[:4], WORD[4:])
        bang_comment = "<p>%s<!-- x --!>%s</p>" % (WORD[:4], WORD[4:])
        empty_end = "<p>%s</>%s</p>" % (WORD[:4], WORD[4:])
        bogus_end = "<p>%s</ x>%s</p>" % (WORD[:4], WORD[4:])
        invisible = "<p>%s%s%s%s%s</p>" % (WORD[:3], chr(0x2063), WORD[3:6], chr(0x034F), WORD[6:])
        selector = "<p>%s%s%s</p>" % (WORD[:5], chr(0xFE0F), WORD[5:])
        mongolian = "<p>%s%s%s%s%s</p>" % (WORD[:2], chr(0x180B), WORD[2:6], chr(0x17B4), WORD[6:])
        script_comment = '<script>var s="<!--";</script><p>%s<b>%s</b></p>' % (WORD[:4], WORD[4:])
        for n, page in enumerate((split, entity, soft, bidi, quoted, comment, lt, empty_comment, bang_comment,
                                  empty_end, bogus_end, invisible, selector, mongolian, script_comment)):
            with self.subTest(i=n):
                self.assert_flags({"p%d.html" % n: page}, "p%d.html" % n)

    def test_binary_and_odd_encodings(self):
        self.assert_flags({"logo.png": b"\x89PNG\x00\x00tEXt" + WORD.encode()}, "logo.png")
        self.assert_flags({"a.html": b"<p>don\x92t " + WORD.encode() + b"</p>"}, "a.html:1")
        self.assert_flags({"u.html": ("<p>%s</p>" % WORD).encode("utf-16")}, "u.html")
        self.assert_flags({"nobom.txt": ("x %s y" % WORD).encode("utf-16-le")}, "nobom.txt")
        self.assert_flags({"be.txt": ("x %s y" % WORD).encode("utf-16-be")}, "be.txt")
        self.assert_flags({"nul.html": ("<p>%s" % WORD[:5]).encode() + b"\x00" + ("%s</p>" % WORD[5:]).encode()},
                          "nul.html")
        self.assert_flags({"nul2.html": ("<p>%s<b>%s</b></p>\n" % (WORD[:4], WORD[4:])).encode() + b"\x00"},
                          "nul2.html")
        self.assert_flags({"photo.jpg": b"\xff\xd8\xff\xe1\x00\x10XPTitle\x00" + WORD.encode("utf-16-le") + b"\x00\x00"},
                          "photo.jpg")

    def test_file_and_folder_names(self):
        result = self.assert_flags({"pages/%s-page.html" % WORD: "<p>fine</p>"}, "an item under pages/")
        self.assertTrue("the name of" in result.stdout, masked(result.stdout))
        self.assert_flags({"og-%s/img.png" % TERM: b"\x89PNG"}, "an item under ./")

    def test_only_top_level_tool_folders_are_skipped(self):
        result = run("check", "--root", str(self.site({
            "node_modules/x/readme.md": WORD,
            ".git/COMMIT_EDITMSG": WORD,
            ".wrangler/tmp/x.js": WORD,
            "index.html": "<p>fine</p>",
        })))
        self.assertEqual(result.returncode, 0, masked(result.stdout))
        self.assert_flags({"sub/node_modules/x.md": WORD}, "sub/node_modules/x.md:1")
        in_ci = run("check", "--root", str(self.site({"node_modules/x/readme.md": WORD, ".git/x": WORD})),
                    env={"GITHUB_ACTIONS": "true"})
        self.assertEqual(in_ci.returncode, 1, masked(in_ci.stdout))
        self.assertTrue("node_modules/x/readme.md:1" in in_ci.stdout, masked(in_ci.stdout))
        self.assertFalse(".git/" in in_ci.stdout, masked(in_ci.stdout))

    def test_real_site_is_clean(self):
        result = run("check", fake=False)
        self.assertEqual(result.returncode, 0, masked(result.stdout))


def event(title="t", body="b", ref="fix-menu", base="", head=""):
    return {"pull_request": {"title": title, "body": body, "head": {"ref": ref, "sha": head},
                             "base": {"sha": base}}}


class PullRequest(unittest.TestCase):
    def run_pr(self, ev, cwd=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = pathlib.Path(tmp.name) / "event.json"
        path.write_text(json.dumps(ev), encoding="utf-8")
        return run("check-pr", env={"GITHUB_EVENT_PATH": str(path)}, cwd=cwd or tmp.name)

    def repo(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = tmp.name

        def git(*args):
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                                  cwd=repo, capture_output=True, text=True, check=True).stdout.strip()

        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "base")
        base = git("rev-parse", "HEAD")
        git("commit", "-q", "--allow-empty", "-m", "fine change")
        clean_head = git("rev-parse", "HEAD")
        message = pathlib.Path(repo) / ".msg"  # through a file, never argv
        message.write_text("subject\n\nchecked: no %s left" % WORD, encoding="utf-8")
        git("commit", "-q", "--allow-empty", "-F", str(message))
        return repo, base, clean_head, git("rev-parse", "HEAD")

    def test_title_body_and_branch_name(self):
        repo, base, clean_head, _ = self.repo()
        for n, (ev, where) in enumerate((
                (event(title="Add %s page" % WORD, base=base, head=clean_head), "pull request title"),
                (event(body="no\n%s here" % WORD, base=base, head=clean_head), "pull request body"),
                (event(ref="pm-%s-page" % TERM, base=base, head=clean_head), "pull request branch name"))):
            with self.subTest(i=n):
                result = self.run_pr(ev, cwd=repo)
                self.assertFalse(TERM in result.stdout.lower(), "the output carries the term")
                self.assertEqual(result.returncode, 1, masked(result.stdout))
                self.assertTrue(where in result.stdout, masked(result.stdout))

    def test_clean_pull_request(self):
        repo, base, clean_head, _ = self.repo()
        result = self.run_pr(event(title="Fix menu", body="Menu fix.", base=base, head=clean_head), cwd=repo)
        self.assertEqual(result.returncode, 0, masked(result.stdout))

    def test_files_in_any_pull_request_commit(self):
        # A term added in one commit and removed in the next would still reach main through a merge that keeps
        # commits, so every commit's added or changed files are checked, by name and content.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = tmp.name

        def git(*args):
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                                  cwd=repo, capture_output=True, text=True, check=True).stdout.strip()

        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "base")
        base = git("rev-parse", "HEAD")
        page = pathlib.Path(repo) / "page.html"
        page.write_text("<p>%s</p>\n" % WORD, encoding="utf-8")
        git("add", "page.html")
        git("commit", "-q", "-m", "add a page")
        page.write_text("<p>fine</p>\n", encoding="utf-8")
        named = pathlib.Path(repo) / ("%s.txt" % TERM)
        named.write_text("fine\n", encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "tidy")
        named.unlink()
        git("add", "-A")
        git("commit", "-q", "-m", "tidy more")
        head = git("rev-parse", "HEAD")
        result = self.run_pr(event(base=base, head=head), cwd=repo)
        self.assertFalse(TERM in result.stdout.lower(), "the output carries the term")
        self.assertEqual(result.returncode, 1, masked(result.stdout))
        self.assertTrue("page.html" in result.stdout, masked(result.stdout))
        self.assertTrue("the name of a file or folder in commit" in result.stdout, masked(result.stdout))
        self.assertTrue("fresh branch from main" in result.stdout, masked(result.stdout))

    def test_folder_name_in_an_earlier_pull_request_commit(self):
        # Codex P2 on PR 24: a term in a folder name, renamed away by a later commit of the same PR, stays in the
        # history a keep-commits merge publishes; git lists files only, so every part of the path is checked.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = tmp.name

        def git(*args):
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                                  cwd=repo, capture_output=True, text=True, check=True).stdout.strip()

        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "base")
        base = git("rev-parse", "HEAD")
        folder = pathlib.Path(repo) / ("pages-%s" % TERM)
        folder.mkdir()
        (folder / "a.html").write_text("<p>fine</p>\n", encoding="utf-8")
        (folder / "b.html").write_text("<p>fine</p>\n", encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "add pages")
        git("mv", folder.name, "pages")
        git("commit", "-q", "-m", "rename the folder")
        head = git("rev-parse", "HEAD")
        result = self.run_pr(event(base=base, head=head), cwd=repo)
        self.assertFalse(TERM in result.stdout.lower(), "the output carries the term")
        self.assertEqual(result.returncode, 1, masked(result.stdout))
        self.assertEqual(result.stdout.count("the name of a file or folder in commit"), 1, masked(result.stdout))
        self.assertTrue("an item under ./" in result.stdout, masked(result.stdout))

    def test_commit_messages(self):
        repo, base, _, head = self.repo()
        dirty = self.run_pr(event(base=base, head=head), cwd=repo)
        self.assertFalse(TERM in dirty.stdout.lower(), "the output carries the term")
        self.assertEqual(dirty.returncode, 1, masked(dirty.stdout))
        self.assertTrue("commit %s message" % head[:7] in dirty.stdout, masked(dirty.stdout))
        self.assertTrue("fresh branch from main" in dirty.stdout, masked(dirty.stdout))

    def test_unreadable_commits_or_event_fail(self):
        result = self.run_pr(event(base="a" * 40, head="b" * 40))
        self.assertEqual(result.returncode, 1, masked(result.stdout))
        self.assertTrue("could not read" in result.stdout, masked(result.stdout))
        result = self.run_pr(event())
        self.assertEqual(result.returncode, 1, masked(result.stdout))
        result = run("check-pr", env={"GITHUB_EVENT_PATH": "/nonexistent/event.json"})
        self.assertEqual(result.returncode, 1, masked(result.stdout))
        self.assertTrue("could not read the GitHub event file" in result.stdout, masked(result.stdout))


class Push(unittest.TestCase):
    def setUp(self):
        self.repo_helper = PullRequest()
        self.repo_helper._cleanups = []

    def tearDown(self):
        self.repo_helper.doCleanups()

    def run_push(self, ev, cwd):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = pathlib.Path(tmp.name) / "event.json"
        path.write_text(json.dumps(ev), encoding="utf-8")
        return run("check-push", env={"GITHUB_EVENT_PATH": str(path)}, cwd=cwd)

    def test_pushed_commit_messages(self):
        repo, base, clean_head, head = self.repo_helper.repo()
        clean = self.run_push({"before": base, "after": clean_head}, repo)
        self.assertEqual(clean.returncode, 0, masked(clean.stdout))
        dirty = self.run_push({"before": clean_head, "after": head}, repo)
        self.assertFalse(TERM in dirty.stdout.lower(), "the output carries the term")
        self.assertEqual(dirty.returncode, 1, masked(dirty.stdout))
        self.assertTrue("commit %s message" % head[:7] in dirty.stdout, masked(dirty.stdout))
        new_branch = self.run_push({"before": "0" * 40, "after": head}, repo)
        self.assertEqual(new_branch.returncode, 1, masked(new_branch.stdout))
        bad = self.run_push({"before": base, "after": "not-a-sha"}, repo)
        self.assertEqual(bad.returncode, 1, masked(bad.stdout))
        self.assertTrue("could not read" in bad.stdout, masked(bad.stdout))


class TermList(unittest.TestCase):
    def test_real_list_is_hashes_only(self):
        spec = importlib.util.spec_from_file_location("public_wording", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertTrue(module.TERM_HASHES)
        for length, digest in module.TERM_HASHES:
            self.assertIsInstance(length, int)
            self.assertRegex(digest, r"\A[0-9a-f]{64}\Z")

    def test_test_term_is_not_on_the_real_list(self):
        result = run("check", "--root", str(REPO / "tests"), fake=False)
        self.assertEqual(result.returncode, 0, masked(result.stdout))


if __name__ == "__main__":
    unittest.main(verbosity=2)
