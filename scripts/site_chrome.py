#!/usr/bin/env python3
"""Same menu and footer on every page, and no broken internal links (HOLZMAN-479).

Every page is hand-written and carries its own copy of the top menu
(<header class="site-bar">) and the footer (<footer class="site-foot">).
A menu change means editing every page; this check catches the page that
was missed.

  check [--root DIR]   exit 0 when all is well, 1 with one line per problem.

What it checks:
  1. Menu: every page's menu equals the menu most pages share, after two
     harmless differences are evened out: aria-current="page" is dropped,
     and a same-page link "#x" is read as "/<page>#x". Pages that differ on
     purpose are listed in MENU_EXCEPTIONS with the exact lines they drop
     and add. An exception that is no longer needed is also a failure, so
     the list stays true.
  2. Footer: the same rule, with FOOTER_EXCEPTIONS (empty today).
  3. Links: every internal href/src on every served page, and every
     https://holzman.ai/... address in sitemap.xml, robots.txt and llms.txt,
     points at a file the site serves (not hidden by .assetsignore) or at a
     _redirects rule. A "#part" must name an id on the target page.
     Outside addresses are not checked (no network).

CI runs `check` on every pull request and every push to main. It only reads
files; pages and the deploy are untouched.
"""
import argparse
import collections
import fnmatch
import html.parser
import pathlib
import re
import sys
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE_HOSTS = {"holzman.ai", "www.holzman.ai"}
SKIP_SCHEMES = ("mailto:", "tel:", "javascript:", "data:")

HEADER_RE = re.compile(r'<header class="site-bar">.*?</header>', re.S)
FOOTER_RE = re.compile(r'<footer class="site-foot">.*?</footer>', re.S)

# Pages whose menu differs from the shared one ON PURPOSE. Lines are compared
# after normalizing (see module docstring), with surrounding spaces removed.
MENU_EXCEPTIONS = {
    "examples.html": {
        "why": "has its own contact form, so the menu button says Get in touch and jumps to it",
        "drop": [
            '<a href="/book">Book a call</a>',
            '<a class="btn btn-white btn-sm nav-wide" href="/#contact">Start a conversation</a>',
        ],
        "add": [
            '<a class="btn btn-white btn-sm nav-wide" href="/examples#contact">Get in touch</a>',
        ],
    },
    "ledgerly.html": {
        "why": "Ledgerly pages link to each other; the main menu leaves Ledgerly out; it has its own contact section",
        "drop": [
            '<a class="btn btn-white btn-sm nav-wide" href="/#contact">Start a conversation</a>',
        ],
        "add": [
            '<a href="/ledgerly">Ledgerly</a>',
            '<a class="btn btn-white btn-sm nav-wide" href="/ledgerly#contact">Start a conversation</a>',
        ],
    },
    "privacy.html": {
        "why": "a Ledgerly page: links back to Ledgerly",
        "drop": [],
        "add": ['<a href="/ledgerly">Ledgerly</a>'],
    },
    "terms.html": {
        "why": "a Ledgerly page: links back to Ledgerly",
        "drop": [],
        "add": ['<a href="/ledgerly">Ledgerly</a>'],
    },
}
FOOTER_EXCEPTIONS = {}


def slug(page: str) -> str:
    """URL path of a top-level page: index.html -> "/", about.html -> "/about"."""
    stem = page[: -len(".html")]
    return "/" if stem == "index" else "/" + stem


def normalize(block: str, page: str) -> list:
    block = block.replace(' aria-current="page"', "")
    block = re.sub(r'href="#', 'href="' + slug(page) + "#", block)
    return [line.strip() for line in block.splitlines() if line.strip()]


def drop_each(lines: list, remove: list):
    """lines minus one copy of each item in remove; None if one is missing."""
    out = list(lines)
    for item in remove:
        if item not in out:
            return None
        out.remove(item)
    return out


def check_shared(name: str, regex, exceptions: dict, pages: dict, problems: list):
    blocks = {}
    for page, text in pages.items():
        found = regex.findall(text)
        if len(found) != 1:
            problems.append(f"{page}: expected one {name}, found {len(found)}")
            continue
        blocks[page] = normalize(found[0], page)
    if not blocks:
        return
    for page in exceptions:
        if page not in pages:
            problems.append(f"{page}: listed in the {name} exceptions but the page does not exist")
    plain = [tuple(lines) for page, lines in blocks.items() if page not in exceptions]
    counts = collections.Counter(plain).most_common()
    if not counts or counts[0][1] * 2 <= len(plain):
        problems.append(f"no single {name} is shared by most pages; cannot tell which copy is right")
        return
    shared = list(counts[0][0])
    for page, lines in sorted(blocks.items()):
        rule = exceptions.get(page)
        if rule is None:
            if lines != shared:
                problems.append(f"{page}: {name} differs from the one most pages share: {first_diff(shared, lines)}")
            continue
        if lines == shared:
            problems.append(f"{page}: {name} now matches the shared one; remove its exception")
            continue
        want = drop_each(shared, rule["drop"])
        if want is None:
            problems.append(f"{page}: {name} exception drops a line the shared {name} no longer has; update the exception")
            continue
        have = drop_each(lines, rule["add"])
        if have is None or have != want:
            problems.append(f"{page}: {name} differs beyond its listed exception: {first_diff(want, have or lines)}")


def first_diff(want: list, have: list) -> str:
    for i in range(max(len(want), len(have))):
        a = want[i] if i < len(want) else "(nothing)"
        b = have[i] if i < len(have) else "(nothing)"
        if a != b:
            return f"expected {a!r}, found {b!r}"
    return "same lines, different order"


class Links(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.urls, self.ids = [], set()

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in ("href", "src") and value is not None:
                self.urls.append(value)
            elif key == "id" and value:
                self.ids.add(value)
            elif key == "name" and tag == "a" and value:
                self.ids.add(value)


def ignored_patterns(root: pathlib.Path) -> list:
    path = root / ".assetsignore"
    if not path.exists():
        return []
    lines = path.read_text().splitlines()
    return [l.strip().rstrip("/") for l in lines if l.strip() and not l.strip().startswith("#")]


def is_served(rel: str, patterns: list) -> bool:
    parts = rel.split("/")
    prefixes = ["/".join(parts[: i + 1]) for i in range(len(parts))]
    return not any(fnmatch.fnmatch(p, pat) for pat in patterns for p in prefixes)


def redirect_rules(root: pathlib.Path) -> list:
    path = root / "_redirects"
    if not path.exists():
        return []
    rules = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            rules.append(line.split()[0])
    return rules


def redirected(path: str, rules: list) -> bool:
    for src in rules:
        if src == path or (src.endswith("*") and path.startswith(src[:-1])):
            return True
    return False


def resolve(path: str, root: pathlib.Path, patterns: list):
    """The served file for a URL path, or None."""
    rel = urllib.parse.unquote(path).lstrip("/")
    if rel == "" or rel.endswith("/"):
        candidates = [rel + "index.html"]
    else:
        candidates = [rel, rel + ".html", rel + "/index.html"]
    for c in candidates:
        f = root / c
        if ".." not in c.split("/") and f.is_file() and is_served(c, patterns):
            return c
    return None


def check_links(root: pathlib.Path, pages: dict, problems: list) -> int:
    patterns = ignored_patterns(root)
    rules = redirect_rules(root)
    parsed = {}

    def page_ids(rel: str) -> set:
        if rel not in parsed:
            p = Links()
            p.feed((root / rel).read_text())
            parsed[rel] = p
        return parsed[rel].ids

    checked = 0

    def check(source: str, url: str, base_path: str):
        nonlocal checked
        if url.lower().startswith(SKIP_SCHEMES):
            return
        parts = urllib.parse.urlsplit(url)
        if parts.scheme or parts.netloc:
            if parts.scheme not in ("http", "https", "") or parts.hostname not in SITE_HOSTS:
                return  # outside address: not checked
        checked += 1
        path = parts.path
        if not parts.scheme and not parts.netloc:
            path = urllib.parse.urljoin(base_path, path) if path else base_path
        if path == "":
            path = "/"
        if redirected(path, rules):
            return
        target = resolve(path, root, patterns)
        if target is None:
            problems.append(f"{source}: link {url!r} points at nothing the site serves")
            return
        frag = urllib.parse.unquote(parts.fragment)
        if frag and target.endswith(".html") and frag not in page_ids(target):
            problems.append(f"{source}: link {url!r}: no id {frag!r} on {target}")

    for page in pages:
        p = Links()
        p.feed(pages[page])
        parsed[page] = p
        for url in p.urls:
            check(page, url, slug(page))
    for name in ("sitemap.xml", "robots.txt", "llms.txt"):
        f = root / name
        if f.is_file():
            for url in re.findall(r"https?://[^\s<>\"')\]]+", f.read_text()):
                check(name, url, "/")
    return checked


def served_pages(root: pathlib.Path) -> dict:
    patterns = ignored_patterns(root)
    return {
        f.name: f.read_text()
        for f in sorted(root.glob("*.html"))
        if is_served(f.name, patterns)
    }


def cmd_check(args) -> int:
    root = pathlib.Path(args.root).resolve()
    pages = served_pages(root)
    problems = []
    if not pages:
        problems.append(f"no pages found under {root}")
    check_shared("menu", HEADER_RE, MENU_EXCEPTIONS, pages, problems)
    check_shared("footer", FOOTER_RE, FOOTER_EXCEPTIONS, pages, problems)
    links = check_links(root, pages, problems)
    for p in problems:
        print(p)
    if problems:
        print(f"FAIL: {len(problems)} problem(s)")
        return 1
    print(f"ok: {len(pages)} pages share one menu and one footer "
          f"({len(MENU_EXCEPTIONS)} listed menu exceptions); {links} internal links resolve")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--root", default=str(ROOT))
    c.set_defaults(func=cmd_check)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
