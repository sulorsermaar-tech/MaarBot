#!/usr/bin/env python3
"""Changelog fragments for one Maar code repo. Master copy: MaarHub/tools/code-repo/.

    python tools/changelog.py new <type> <area> "<summary>"
    python tools/changelog.py check --base <ref> [--allow-release]
    python tools/changelog.py release <version>
"""
import datetime as dt
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
FRAGMENTS = ROOT / "changelog.d"
CHANGELOG = ROOT / "CHANGELOG.md"
TYPES = ["feat", "fix", "perf", "refactor", "docs", "chore", "security", "ops"]
TYPE_TITLES = {
    "feat": "Added", "fix": "Fixed", "perf": "Faster", "refactor": "Changed inside",
    "docs": "Docs", "chore": "Chores", "security": "Security", "ops": "Deploys and ops",
}
MARKER = "<!-- releases -->\n"


def git(*args):
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=False)
    return result.stdout.decode("utf-8", errors="replace")


def slug(text, limit):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:limit].rstrip("-")


def today():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")


def fragments():
    return sorted(p for p in FRAGMENTS.glob("*.md") if not p.name.startswith(("_", "README")))


def is_fragment(path):
    name = path.split("/")[-1]
    return path.startswith("changelog.d/") and name.endswith(".md") and not name.startswith(("_", "README"))


def new(kind, area, summary):
    if kind not in TYPES:
        sys.exit(f"type must be one of: {', '.join(TYPES)}")
    author = slug(git("config", "user.name"), 48) or "unknown"
    stem = f"{today()}-{author}-{slug(summary, 40)}"
    path, n = FRAGMENTS / f"{stem}.md", 2
    while path.exists():
        path, n = FRAGMENTS / f"{stem}-{n}.md", n + 1
    FRAGMENTS.mkdir(exist_ok=True)
    path.write_text(f"---\ntype: {kind}\narea: {area}\nauthor: {author}\nrefs:\n---\n{summary}\n",
                    encoding="utf-8", newline="\n")
    print(path.relative_to(ROOT).as_posix())


def check(base, allow_release):
    files = []
    for line in git("diff", "--name-status", "--no-renames", f"{base}...HEAD").splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            files.append((parts[0][0], parts[-1]))
    code = [p for s, p in files if not p.startswith("changelog.d/") and p != "CHANGELOG.md"]
    added = [p for s, p in files if s == "A" and is_fragment(p)]
    released = allow_release and any(p == "CHANGELOG.md" for s, p in files)
    if code and not added and not released and os.environ.get("MAAR_NO_CHANGELOG") != "1":
        sys.exit("changelog check failed: code changed but no new changelog.d/ fragment.\n"
                 "  Run: python tools/changelog.py new <type> <area> \"<summary>\"")
    for p in added:
        text = (ROOT / p).read_text(encoding="utf-8")
        if not re.match(r"---\ntype: (" + "|".join(TYPES) + r")\n", text):
            sys.exit(f"changelog check failed: {p} has no valid 'type:' front matter")
    print(f"changelog check ok ({len(added)} new fragment(s))")


def release(version):
    frags = fragments()
    if not frags:
        sys.exit("no fragments in changelog.d/")
    groups = {}
    for p in frags:
        m = re.match(r"---\n(.*?)\n---\n?(.*)", p.read_text(encoding="utf-8"), re.S)
        meta = dict(l.split(":", 1) for l in m.group(1).splitlines() if ":" in l) if m else {}
        meta = {k.strip(): v.strip() for k, v in meta.items()}
        body = " ".join((m.group(2) if m else "").split())
        refs = f" ({meta['refs']})" if meta.get("refs") else ""
        line = f"- **{meta.get('area', '?')}**: {body}{refs} _({meta.get('author', '?')})_"
        groups.setdefault(meta.get("type", "chore"), []).append(line)
    section = [f"## {version} ({today()})", ""]
    for kind in TYPES:
        if kind in groups:
            section += [f"### {TYPE_TITLES[kind]}", "", *groups[kind], ""]
    text = CHANGELOG.read_text(encoding="utf-8")
    if MARKER not in text:
        sys.exit("CHANGELOG.md is missing the '<!-- releases -->' marker")
    CHANGELOG.write_text(text.replace(MARKER, MARKER + "\n" + "\n".join(section), 1),
                         encoding="utf-8", newline="\n")
    for p in frags:
        p.unlink()
    print(f"CHANGELOG.md: added {version} from {len(frags)} fragments")


def main(argv):
    if argv[:1] == ["new"] and len(argv) == 4:
        new(*argv[1:])
    elif argv[:2] == ["check", "--base"] and len(argv) in (3, 4):
        check(argv[2], argv[3:] == ["--allow-release"])
    elif argv[:1] == ["release"] and len(argv) == 2:
        release(argv[1])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
