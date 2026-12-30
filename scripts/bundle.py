#!/usr/bin/env python3
"""Bundle Playwright Python + its JS driver into a self-contained pydeps/ folder.

We ship only what the async API needs:
  - playwright/ (Python sources, minus the glibc Node binary)
  - playwright/driver/package/ (the JS driver; Node comes from the system)
  - greenlet is NOT bundled (sync API only), no pyee dependency in this version.

The result goes to BONECODE_HOME/pydeps, and the launcher adds it to
PYTHONPATH. Chromium is not bundled: on Termux native use TUR chromium
(agent/termux.py installs it); elsewhere Playwright downloads its own.

Usage: python3 scripts/bundle.py [--dest DIR]
"""
import argparse
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_DEST = os.path.join(ROOT, "pydeps")


def find_playwright():
    try:
        import playwright
    except ImportError:
        raise SystemExit("playwright tidak terpasang di python ini")
    return os.path.dirname(os.path.abspath(playwright.__file__))


def copy_tree(src, dst, skip=()):
    if os.path.exists(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*skip))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=DEFAULT_DEST)
    args = ap.parse_args()
    src = find_playwright()
    dest = args.dest
    pkg = os.path.join(dest, "playwright")
    copy_tree(src, pkg, skip=("__pycache__", "*.pyc", "node", "node.exe", "types", "*.map"))
    # drop the bundled glibc node (system node is used on Termux and linux)
    for junk in ("driver/node", "driver/node.exe"):
        p = os.path.join(pkg, junk)
        if os.path.exists(p):
            os.remove(p)
    # trim the JS driver: keep cli.js + lib, drop types/tests
    drv = os.path.join(pkg, "driver", "package")
    for junk in ("types", "**/*.map"):
        for hit in __import__("glob").glob(os.path.join(drv, junk), recursive=True):
            shutil.rmtree(hit, ignore_errors=True) if os.path.isdir(hit) else os.remove(hit)
    size = sum(os.path.getsize(os.path.join(dp, f))
               for dp, _, fn in os.walk(dest) for f in fn)
    print(f"bundled playwright -> {dest} ({size / 1e6:.1f} MB)")
    # sanity: importable from dest
    sys.path.insert(0, dest)
    import importlib
    importlib.invalidate_caches()
    mod = importlib.import_module("playwright.async_api")
    print("import ok:", mod.__file__)


if __name__ == "__main__":
    main()
