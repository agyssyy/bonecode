#!/usr/bin/env python3
"""Termux native support: find or install a bionic Chromium and wire Playwright to it.

Termux native uses bionic (/system/bin/linker64); Playwright's own Chromium is
glibc and cannot run there. So on Termux we look for a system chromium first
(TUR `chromium-beta` or `chromium`), and if it is missing we offer to install it
via pkg, then point Playwright at it with CHROME_PATH.
"""
import os
import shutil
import subprocess
import sys

TERMUX_PREFIXES = ("/data/data/com.termux/files/usr",)


def is_termux():
    return "com.termux" in os.environ.get("PREFIX", "") or os.environ.get("TERMUX_VERSION")


def has_termux_pkg():
    return bool(shutil.which("pkg"))


def find_termux_chromium():
    """Bionic chromium binary from TUR, if installed."""
    cands = []
    for prefix in [os.environ.get("PREFIX", "")] + list(TERMUX_PREFIXES):
        if not prefix:
            continue
        cands += [
            os.path.join(prefix, "bin", "chromium-beta"),
            os.path.join(prefix, "bin", "chromium"),
            os.path.join(prefix, "opt", "chromium-beta", "chromium"),
            os.path.join(prefix, "opt", "chromium", "chromium"),
        ]
    env_path = os.environ.get("CHROME_PATH")
    if env_path:
        cands.insert(0, env_path)
    for c in cands:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return shutil.which("chromium-beta") or shutil.which("chromium") or shutil.which("chromium-browser")


def install_termux_chromium(auto=True):
    """Try pkg install via TUR. Returns the resolved binary path or None."""
    if not has_termux_pkg():
        print("  pkg not found; install chromium manually", file=sys.stderr)
        return None
    steps = []
    # make sure the TUR repo is subscribed
    if shutil.which("apt") or True:
        try:
            if not os.path.exists(os.path.join(os.environ.get("PREFIX", ""), "etc", "apt", "sources.list.d", "tur.list")):
                steps.append(["pkg", "install", "-y", "tur-repo"])
        except Exception:
            pass
    steps += [["pkg", "update", "-y"], ["pkg", "install", "-y", "chromium-beta"], ["pkg", "install", "-y", "chromium"]]
    for cmd in steps:
        try:
            subprocess.run(cmd, check=False, stdout=sys.stderr, stderr=sys.stderr, timeout=900)
        except Exception as e:
            print(f"  step failed {cmd}: {e}", file=sys.stderr)
        found = find_termux_chromium()
        if found:
            return found
    return find_termux_chromium()


def ensure_browser(auto=True):
    """On Termux, ensure CHROME_PATH points at a working bionic chromium.

    Returns the path or None. On non-Termux it does nothing (Playwright's
    downloaded browser is used as before).
    """
    if not is_termux():
        return os.environ.get("CHROME_PATH") or None
    path = find_termux_chromium()
    if not path and auto:
        print("  Termux: chromium not found, installing from TUR (chromium-beta) ...", file=sys.stderr)
        path = install_termux_chromium()
    if path:
        os.environ["CHROME_PATH"] = path
    return path


if __name__ == "__main__":
    print("termux:", is_termux())
    print("pkg:", has_termux_pkg())
    print("chromium:", find_termux_chromium())
