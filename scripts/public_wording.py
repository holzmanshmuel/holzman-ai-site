#!/usr/bin/env python3
"""Content check for this public repository and the site it publishes (HOLZMAN-581).

Some terms must never appear in this repository or on the site. The site
publishes on every merge to main and the repository is public, so the check
fails the pull request first. The term list holds only SHA-256 hashes
(TERM_HASHES), so no copy of a term is kept here; a hit is reported by place
and term number only.

  check [--root DIR]   every file and folder name, and every file's content
                       (pages, llms.txt, meta tags, JSON-LD, sitemap, scripts,
                       README, CI files, images). Exit 0 when clean, 1 with one
                       line per hit.
  check-pr             the pull request's title, body and branch name, and for
                       every commit in it: the message and the names and contents
                       of the files it adds or changes (a merge that keeps the
                       commits would publish them), read from the GitHub event
                       file ($GITHUB_EVENT_PATH), so nothing passes through step
                       env values, which GitHub prints in the public log.
  check-push           the messages of the commits a push to main brought in
                       (the event's before..after), e.g. an edited squash message.

Text is read three ways, so markup cannot hide a term: as written, with HTML
entities decoded (meta tags, JSON-LD), and as rendered (comments and tags
removed without a space, a ">" inside a quoted attribute does not end a tag,
then entities decoded). Invisible characters (Unicode format characters,
direction marks, variation selectors, fillers) are dropped first. Matching
ignores case: every run of letters is hashed in windows of each listed length.
A file that is not UTF-8 is read with replacement characters; a file with a
zero byte (an image) is searched byte by byte and as UTF-16. In CI everything
but .git is checked; on a Mac the top-level node_modules and .wrangler folders
are skipped too.

CI runs `check` on every pull request and push to main, and `check-pr` on
every pull request. It only reads; pages and the deploy are untouched.
"""
import argparse
import codecs
import hashlib
import html
import json
import os
import pathlib
import re
import subprocess
import sys
import unicodedata

# (length, sha256 of the lower-case term). Terms are letters only (runs of letters are hashed). Add new ones the
# same way.
TERM_HASHES = ((8, "55f50c107d33183014ff731b7e0bb195b6315e928a0ea56b1669526109241920"),)
# Tests add a made-up term here (it can only add to the list, never remove from it).
TEST_TERM_ENV = "CONTENT_CHECK_TEST_TERM"
# In CI the checkout holds only tracked files, so only .git is skipped there.
SKIP_TOP = {".git"} if os.environ.get("GITHUB_ACTIONS") == "true" else {".git", "node_modules", ".wrangler"}
# Default-ignorable code points that are not format characters (Cf): browsers draw nothing for them.
IGNORABLE = ((0x034F, 0x034F), (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F), (0x3164, 0x3164),
             (0xFE00, 0xFE0F), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0x1BCA0, 0x1BCA3), (0xE0000, 0xE0FFF))
ATTRS = r"""(?:"[^"]*"|'[^']*'|[^'">])*"""  # a > inside a quoted attribute doesn't end the tag
# Comments, scripts and styles in ONE pass, in source order, so a "<!--" inside a script stays script text. A
# comment ends at -->, --!> or right away (<!--> and <!--->); an unclosed one runs to the end.
HIDDEN = re.compile(r"(?is)<!--(?:->|>|.*?--!?>|.*\Z)|<(script|style)(?=[\s/>])" + ATTRS + r">.*?(?:</\1\s*>|\Z)")
# A tag, or a bogus one browsers drop: </>, </ x>, <!...>, <?...>.
TAG = re.compile(r"(?s)</?[A-Za-z]" + ATTRS + ">|</>|</[^A-Za-z>][^>]*>|<[!?][^>]*>")
FIX = {
    "file": "take it out",
    "commit-file": "take it out, then re-commit on a fresh branch from main and close this pull request (a merge"
                   " that keeps commits would publish this one)",
    "pr": "edit the pull request text; the check runs again on its own, and if the merge gate still counts the old"
          " failed run, push a new commit (the old text stays in the edit history)",
    "branch": "push the commits to a branch with a clean name, open a new pull request, close this one"
              " and delete this branch",
    "commit": "history cannot be rewritten here: re-commit on a fresh branch from main with a clean message,"
              " then close this pull request",
}


def term_hashes(environ=os.environ):
    hashes = list(TERM_HASHES)
    extra = environ.get(TEST_TERM_ENV, "").strip().lower()
    if extra:
        hashes.append((len(extra), hashlib.sha256(extra.encode()).hexdigest()))
    return hashes


def visible(text):
    """Drop characters a reader can't see, so they can't split a term."""
    return "".join(ch for ch in text if not (
        unicodedata.category(ch) == "Cf" or any(low <= ord(ch) <= high for low, high in IGNORABLE)))


def views(text):
    """The text as written, with entities decoded, and as rendered."""
    raw = visible(text)
    decoded = visible(html.unescape(raw))
    rendered = visible(html.unescape(TAG.sub("", HIDDEN.sub("", raw))))
    return raw, decoded, rendered


def term_offsets(text, hashes):
    """[(term number, offset)] of every listed term in text (case ignored)."""
    low = text.lower()
    found = []
    for number, (length, digest) in enumerate(hashes, 1):
        for run in re.finditer(r"[^\W\d_]{%d,}" % length, low):
            word = run.group()
            for i in range(len(word) - length + 1):
                if hashlib.sha256(word[i:i + length].encode()).hexdigest() == digest:
                    found.append((number, run.start() + i))
    return found


def hits_in(text, hashes=None):
    """[(term number, line number or None)] for every listed term found in any view."""
    hashes = term_hashes() if hashes is None else hashes
    raw, decoded, rendered = views(text)
    found = []
    in_raw = term_offsets(raw, hashes)
    for number, offset in in_raw:
        found.append((number, raw.count("\n", 0, offset) + 1))
    numbers = {number for number, _ in in_raw}
    for number, _ in term_offsets(decoded, hashes) + term_offsets(rendered, hashes):
        if number not in numbers:
            numbers.add(number)
            found.append((number, None))
    return sorted(set(found), key=lambda hit: (hit[0], hit[1] or 0))


def hits_in_bytes(data, hashes=None):
    """Binary content: search the ASCII letters in the bytes themselves (PNG text chunks and the like)."""
    hashes = term_hashes() if hashes is None else hashes
    letters = data.decode("latin-1")
    return [(number, None) for number in sorted({n for n, _ in term_offsets(letters, hashes)})]


def walk(root):
    """Yield (relative name, path or None for a folder) for everything under root."""
    for folder, dirs, files in os.walk(root):
        top = pathlib.Path(folder) == root
        dirs[:] = sorted(d for d in dirs if not (top and d in SKIP_TOP))
        for name in dirs:
            yield (pathlib.Path(folder) / name).relative_to(root).as_posix(), None
        for name in sorted(files):
            path = pathlib.Path(folder) / name
            yield path.relative_to(root).as_posix(), path


def content_hits(data):
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return hits_in(data.decode("utf-16", errors="replace"))
    if b"\0" in data:
        # Bytes as they are, the text with zero bytes dropped (browsers ignore them), and two-byte text (UTF-16
        # without a BOM, title fields inside images) in both byte orders.
        found = set(hits_in_bytes(data))
        found.update((number, None) for number, _ in hits_in(data.replace(b"\0", b"").decode("utf-8", errors="replace")))
        for codec in ("utf-16-le", "utf-16-be"):
            for start in (0, 1):
                found.update((number, None) for number, _ in hits_in(data[start:].decode(codec, errors="replace")))
        return sorted(found)
    return hits_in(data.decode("utf-8", errors="replace"))


def report(where, found, fix="file"):
    out = []
    for number, line in found:
        place = "%s:%d" % (where, line) if line else "%s (after decoding or removing markup)" % where
        out.append("%s: listed term #%d (HOLZMAN-581); %s" % (place, number, FIX[fix]))
    return out


def safe_place(name):
    """A name to print: the path up to (not including) the first part that has a listed term."""
    parts = name.split("/")
    for i, part in enumerate(parts):
        if hits_in(part):
            return "an item under %s/" % ("/".join(parts[:i]) or ".")
    return name


def check_tree(root):
    root = pathlib.Path(root).resolve()
    problems = []
    for name, path in walk(root):
        place = safe_place(name)  # never print a name that has a listed term: the CI log is public
        if place != name and hits_in(name.rsplit("/", 1)[-1]):
            problems.extend(report("the name of " + place, sorted({(n, None) for n, _ in hits_in(name)})))
        if path is None:
            continue
        try:
            data = path.read_bytes()
        except OSError as exc:
            problems.append("%s: could not be read (%s)" % (place, exc.__class__.__name__))
            continue
        problems.extend(report(place, content_hits(data)))
    return problems


def fetch(*shas):
    """CI checks out one commit with no history: fetch the full history quietly (output captured, so no branch
    list reaches the public log), then the commits the log needs."""
    try:
        shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], capture_output=True, text=True,
                                 timeout=30).stdout.strip() == "true"
        if shallow:
            subprocess.run(["git", "fetch", "--quiet", "--no-tags", "--unshallow", "origin"], capture_output=True,
                           timeout=300)
        subprocess.run(["git", "fetch", "--quiet", "--no-tags", "origin", *shas], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        pass


def commit_file_problems(sha):
    """Names and contents of the files one commit adds or changes."""
    try:
        names = subprocess.run(["git", "diff-tree", "--no-commit-id", "--root", "-r", "-m", "--name-only",
                                "--diff-filter=d", "-z", sha], capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        return ["could not read the files of commit %s (%s)" % (sha[:7], exc.__class__.__name__)]
    problems = []
    named = set()
    for raw in sorted({n for n in names.split(b"\0") if n}):
        name = raw.decode("utf-8", errors="replace")
        clean = safe_place(name)
        place = "commit %s %s" % (sha[:7], clean)
        # A term in ANY part of the path counts, a folder too (git lists files only), once per place.
        if clean != name and clean not in named:
            named.add(clean)
            problems.extend(report("the name of a file or folder in " + place,
                                   sorted({(n, None) for n, _ in hits_in(name)}), "commit-file"))
        try:
            data = subprocess.run(["git", "cat-file", "blob", "%s:%s" % (sha, name)], capture_output=True,
                                  check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            continue  # a submodule or a path git can't show as a blob
        problems.extend(report(place, content_hits(data), "commit-file"))
    return problems


def message_problems(base, head, files=False):
    """Problems for every commit message in base..head (head alone when base is empty), and with files=True for
    the files each commit adds or changes."""
    fetch(*[sha for sha in (base, head) if sha])
    span = "%s..%s" % (base, head) if base else head
    extra = [] if base else ["-1"]
    try:
        log = subprocess.run(["git", "log", *extra, "--format=%H%n%B%x00", span],
                             capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        return ["could not read the commits (%s)" % exc.__class__.__name__]
    problems = []
    for entry in log.split("\0"):
        entry = entry.strip()
        if not entry:
            continue
        sha, _, message = entry.partition("\n")
        problems.extend(report("commit %s message" % sha[:7], hits_in(message), "commit"))
        if files:
            problems.extend(commit_file_problems(sha))
    return problems


def check_push(event):
    before, after = (event or {}).get("before") or "", (event or {}).get("after") or ""
    if not re.fullmatch(r"[0-9a-f]{40}", after):
        return ["could not read the pushed commit from the event"]
    if not re.fullmatch(r"[0-9a-f]{40}", before) or set(before) == {"0"}:
        before = ""
    return message_problems(before, after)


def check_pr(event):
    pr = (event or {}).get("pull_request") or {}
    problems = []
    problems.extend(report("pull request title", hits_in(pr.get("title") or ""), "pr"))
    problems.extend(report("pull request body", hits_in(pr.get("body") or ""), "pr"))
    problems.extend(report("pull request branch name", hits_in((pr.get("head") or {}).get("ref") or ""), "branch"))
    base, head = (pr.get("base") or {}).get("sha", ""), (pr.get("head") or {}).get("sha", "")
    if not (re.fullmatch(r"[0-9a-f]{40}", base or "") and re.fullmatch(r"[0-9a-f]{40}", head or "")):
        return problems + ["could not read the pull request's base and head commits from the event"]
    return problems + message_problems(base, head, files=True)


def read_event(environ):
    try:
        with open(environ["GITHUB_EVENT_PATH"], encoding="utf-8") as f:
            return json.load(f)
    except (KeyError, OSError, ValueError):
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    sub.add_parser("check-pr")
    sub.add_parser("check-push")
    args = ap.parse_args(argv)
    if args.cmd == "check":
        problems = check_tree(args.root)
    else:
        event = read_event(os.environ)
        if not event:
            problems = ["could not read the GitHub event file ($GITHUB_EVENT_PATH)"]
        else:
            problems = check_pr(event) if args.cmd == "check-pr" else check_push(event)
    for line in problems:
        print(line)
    if problems:
        print("%d problem(s). This repository is public: take the term out, do not reword around the check."
              % len(problems))
        return 1
    print("content check: clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
