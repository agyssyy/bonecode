#!/usr/bin/env python3
"""Bundle Playwright Python + its JS driver + Node.js into a self-contained pydeps/.

Playwright loads its driver with:
    node  = PLAYWRIGHT_NODEJS_PATH  or  <playwright>/driver/node[.exe]
So to make the bundle run on a machine without Node installed, put a Node binary
at pydeps/playwright/driver/node (or node.exe). This script copies the Node that
ships with the installed playwright, and can download a Node for another OS.

Usage:
  python3 scripts/bundle.py                     # bundle with the local driver node
  python3 scripts/bundle.py --node /path/to/node
  python3 scripts/bundle.py --download linux-x64
  python3 scripts/bundle.py --download win-x64 --download linux-arm64 ...

Platforms for --download: linux-x64 linux-arm64 linux-armv7l darwin-x64
darwin-arm64 win-x64 win-arm64. Downloads go to pydeps/playwright/driver/node-<plat>
so several can live side by side; cli.py picks the matching one at runtime.
"""
import argparse
import json
import os
import shutil
import sys
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_DEST = os.path.join(ROOT, "pydeps")
NODE_VERSION = "v22.14.0"
NODE_BASE = f"https://nodejs.org/dist/{NODE_VERSION}"


def find_playwright():
    try:
        import playwright
    except ImportError:
        raise SystemExit("playwright is not installed for this python")
    return os.path.dirname(os.path.abspath(playwright.__file__))


def copy_tree(src, dst, skip=()):
    if os.path.exists(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*skip))


def node_archive(plat):
    if plat.startswith("win"):
        return f"node-{NODE_VERSION}-win-{plat.split('-')[1]}.zip"
    return f"node-{NODE_VERSION}-{plat}.tar.gz"


def download_node(plat, driver_dir):
    """Download a Node build and extract its binary as driver/node-<plat>."""
    name = node_archive(plat)
    url = f"{NODE_BASE}/{name}"
    tmp = os.path.join("/tmp", name)
    print(f"downloading {url}")
    urllib.request.urlretrieve(url, tmp)
    target = os.path.join(driver_dir, "node-" + plat)
    if name.endswith(".zip"):
        with zipfile.ZipFile(tmp) as z:
            member = next(n for n in z.namelist() if n.endswith("/node.exe"))
            with z.open(member) as f, open(target, "wb") as out:
                shutil.copyfileobj(f, out)
    else:
        import tarfile
        with tarfile.open(tmp, "r:gz") as t:
            member = next(m for m in t.getmembers() if m.name.endswith("/bin/node"))
            with t.extractfile(member) as f, open(target, "wb") as out:
                shutil.copyfileobj(f, out)
        os.chmod(target, 0o755)
    os.remove(tmp)
    print(f"  -> {target} ({os.path.getsize(target)/1e6:.0f} MB)")
    return target


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=DEFAULT_DEST)
    ap.add_argument("--node", help="copy this node binary into the bundle")
    ap.add_argument("--download", action="append", default=[], help="download Node for OS-arch")
    args = ap.parse_args()
    src = find_playwright()
    dest = args.dest
    pkg = os.path.join(dest, "playwright")
    copy_tree(src, pkg, skip=("__pycache__", "*.pyc", "types", "*.map"))
    driver = os.path.join(pkg, "driver")

    # Which Node ends up in the bundle:
    if args.download:
        for plat in args.download:
            download_node(plat, driver)
    else:
        src_node = args.node or os.path.join(driver, "node")
        if not os.path.exists(src_node):
            src_node = os.path.join(src, "driver", "node")
        dst_node = os.path.join(driver, "node")
        if os.path.exists(src_node):
            if os.path.abspath(src_node) != os.path.abspath(dst_node):
                shutil.copy2(src_node, dst_node)
            print(f"node bundled from {src_node}")
        else:
            print("warning: no node found to bundle (set --node or --download)", file=sys.stderr)

    # trim JS driver extras
    drv = os.path.join(pkg, "driver", "package")
    import glob
    for hit in glob.glob(os.path.join(drv, "types")) + glob.glob(os.path.join(drv, "**", "*.map"), recursive=True):
        shutil.rmtree(hit, ignore_errors=True) if os.path.isdir(hit) else os.remove(hit)

    size = sum(os.path.getsize(os.path.join(dp, f))
               for dp, _, fn in os.walk(dest) for f in fn)
    print(f"bundled playwright -> {dest} ({size / 1e6:.1f} MB)")
    sys.path.insert(0, dest)
    import importlib
    importlib.invalidate_caches()
    from playwright._impl._driver import compute_driver_executable
    print("driver:", compute_driver_executable())


if __name__ == "__main__":
    main()
