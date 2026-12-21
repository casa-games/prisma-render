"""Review a downstream snapshot or every commit of a proposed contribution."""

import argparse
from functools import lru_cache
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
# The fork can also carry independent fixes and experiments in these files.
SHARED = {
    "Makefile",
    "docs/portable-assets.md",
    "runtime/webgpu/daemon.mjs",
    "studio/bake.hpp",
    "studio/blender_photo.py",
    "studio/export.py",
    "studio/export_photo.py",
    "studio/gltf_export_ir.py",
    "studio/gltf_import.py",
    "studio/main.cpp",
    "studio/package_photo.py",
    "studio/photo.py",
    "studio/portable.py",
    "tests/check_editor.py",
    "tests/check_interchange.py",
    "tests/check_portable.py",
    "tests/check_webgpu_runtime.py",
}
# "Dawn" on its own is the WebGPU implementation used by the renderer.
MARKERS = re.compile(
    r"casa|dawn[ _-]?engine|nursery"
    r"|studio-reference|/Users/|/home/|/var/folders/|\.codex/",
    re.I,
)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8")


def revision(ref):
    return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").strip()


@lru_cache
def local_terms(root):
    common = git("rev-parse", "--git-common-dir").strip()
    terms = root / common / "info" / "contribution-terms"
    if not terms.exists():
        return None
    names = [
        re.escape(line.strip())
        for line in terms.read_text().splitlines()
        if line.strip()
    ]
    return re.compile(r"(?:" + "|".join(names) + r")(?![a-z])", re.I) if names else None


def clean(text, label):
    private = local_terms(ROOT)
    if "\0" in text or MARKERS.search(text) or (private and private.search(text)):
        raise ValueError(f"{label} needs review (binary or downstream marker)")


def changes(base, tip, allowed, *, downstream):
    names = git("diff", "--name-only", "--no-renames", "-z", base, tip).split("\0")
    checked = set()
    for name in filter(None, names):
        if downstream and (
            name == "casa-prisma" or name.startswith(("casa/", "docs/casa/"))
        ):
            continue
        if name not in allowed:
            raise ValueError(f"{tip[:8]} unexpected path {name!r}")
        entry = git("ls-tree", tip, "--", name)
        if not entry.startswith(("100644 blob ", "100755 blob ")):
            raise ValueError(f"{name} removed or changed type")
        clean(git("show", f"{tip}:{name}"), f"{tip[:8]} {name}")
        checked.add(name)
    git("diff", "--check", base, tip)
    return checked


def audit(base, candidate=None, only=()):
    base, tip = revision(base), revision(candidate or "HEAD")
    if git("merge-base", base, tip).strip() != base:
        raise ValueError("start at the selected upstream revision and retest")
    if not candidate:
        files = changes(base, tip, SHARED, downstream=True)
        return f"downstream snapshot {tip[:8]}, {len(files)} shared files"

    clean(candidate, "branch name")
    allowed = set(only)
    if not allowed or not allowed <= SHARED:
        raise ValueError("specify the exact reviewed shared paths with --only")
    commits = git("rev-list", "--reverse", f"{base}..{tip}").splitlines()
    parent = base
    for commit in commits:
        if git("show", "-s", "--format=%P", commit).strip() != parent:
            raise ValueError("review a linear contribution without merges")
        metadata = git("show", "-s", "--format=%an%n%ae%n%cn%n%ce%n%B", commit)
        clean(metadata, f"{commit[:8]} commit metadata")
        if not git(
            "show", "-s", "--format=%(trailers:key=Verification,valueonly)", commit
        ).strip():
            raise ValueError(f"{commit[:8]} needs a Verification trailer")
        changes(parent, commit, allowed, downstream=False)
        parent = commit
    if changes(base, tip, allowed, downstream=False) != allowed:
        raise ValueError("final diff does not match the requested paths")
    return f"candidate {tip[:8]}, {len(commits)} commits, {len(allowed)} files"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="reviewed upstream dev revision")
    parser.add_argument(
        "--candidate", help="contribution ref, checked commit by commit"
    )
    parser.add_argument("--only", nargs="+", metavar="FILE")
    args = parser.parse_args()
    if bool(args.candidate) != bool(args.only):
        parser.error("use --candidate and --only together")
    try:
        print("PASS", audit(args.base, args.candidate, args.only))
    except (ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Review required: {error}")
