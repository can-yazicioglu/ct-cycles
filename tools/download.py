#!/usr/bin/env python3
"""Download the pinned sources of config/sources.json into third_party/, which git ignores.

Usage: python3 tools/download.py NAME ...
"""
import fcntl
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = json.loads((ROOT / "config" / "sources.json").read_text())


def git(folder, *arguments):
    done = subprocess.run(["git", "-C", str(folder), *arguments], capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"git {arguments[0]} failed: {done.stderr.strip()}")
    return done.stdout.strip()


def download(name):
    folder = ROOT / "third_party" / name
    folder.mkdir(parents=True, exist_ok=True)
    with (folder.parent / f"{name}.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # another command that needs this source waits here
        download_alone(name, folder)


def download_alone(name, folder):
    source = SOURCES[name]
    if not (folder / ".git").exists():
        git(folder, "init", "--quiet")
        git(folder, "remote", "add", "origin", source["url"])
    # A commit names its content, so a check-out of this commit is the pinned source.
    if subprocess.run(["git", "-C", str(folder), "cat-file", "-e", source["commit"] + "^{commit}"],
                      capture_output=True).returncode:
        print(f"{name}: downloading {source['commit'][:12]} from {source['url']}")
        git(folder, "fetch", "--quiet", "--depth", "1", "origin", source["commit"])
    git(folder, "checkout", "--quiet", "--detach", source["commit"])
    changed = git(folder, "status", "--porcelain", "--untracked-files=no")
    if changed:
        raise SystemExit(f"{name}: files differ from the pinned commit:\n{changed}")
    print(f"{name}: at {git(folder, 'rev-parse', 'HEAD')}")


if __name__ == "__main__":
    for wanted in sys.argv[1:]:
        download(wanted)
