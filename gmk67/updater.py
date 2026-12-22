"""Update check against the public GitHub releases of this project (no extra dependencies)."""
import hashlib
import json
import os
import re
import shutil
import sys
import urllib.request
from pathlib import Path

REPO = "bitten-security/zuoya-gmk67"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
UA = "GMK67Control-updater"


def parse_version(text):
    """'v0.3.2' -> (0, 3, 2); anything unparsable -> (0,) so it never looks newer."""
    nums = re.findall(r"\d+", text or "")
    return tuple(int(n) for n in nums[:3]) if nums else (0,)


def latest_release(timeout=8):
    """The newest published release: {'version', 'tag', 'page', 'notes', 'assets': {name: {url, size, sha256}}}."""
    req = urllib.request.Request(API, headers={"Accept": "application/vnd.github+json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    assets = {}
    for a in data.get("assets", []):
        digest = a.get("digest") or ""
        assets[a["name"]] = {"url": a["browser_download_url"], "size": a.get("size", 0),
                             "sha256": digest.split(":", 1)[1] if digest.startswith("sha256:") else None}
    return {"version": data["tag_name"].lstrip("v"), "tag": data["tag_name"], "page": data["html_url"],
            "notes": data.get("body") or "", "assets": assets}


def check(current, timeout=8):
    """The newer release if there is one, else None."""
    rel = latest_release(timeout)
    return rel if parse_version(rel["version"]) > parse_version(current) else None


def installed_by_setup():
    """True when this is the Windows build installed by GMK67Control-Setup.exe (Inno leaves unins000.exe beside it)."""
    return sys.platform == "win32" and getattr(sys, "frozen", False) and \
        (Path(sys.executable).parent / "unins000.exe").exists()


def setup_asset(release):
    return release["assets"].get("GMK67Control-Setup.exe")


def portable_asset(release):
    return release["assets"].get("GMK67Control.exe")


def portable_swappable():
    """True for the portable Windows exe sitting in a folder the user can write to (it replaces itself)."""
    return sys.platform == "win32" and getattr(sys, "frozen", False) and not installed_by_setup() \
        and os.access(Path(sys.executable).parent, os.W_OK)


def swap_portable(new_file):
    """Replaces the running exe with new_file. Windows lets a running exe be renamed but not overwritten, so the
    old one is renamed to <exe>.old (removed by cleanup_old on the next start). Returns the exe path."""
    cur = Path(sys.executable)
    old = cur.with_name(cur.name + ".old")
    old.unlink(missing_ok=True)
    os.replace(cur, old)
    try:
        shutil.move(str(new_file), str(cur))
    except Exception:
        os.replace(old, cur)                  # put the old one back if the new one could not be placed
        raise
    return cur


def cleanup_old():
    if getattr(sys, "frozen", False):
        Path(sys.executable).with_name(Path(sys.executable).name + ".old").unlink(missing_ok=True)


def download(asset, dest, progress=None, timeout=30):
    """Downloads asset['url'] to dest. Only github.com release assets are fetched; the SHA-256 published by GitHub
    is verified when present. Returns dest, or raises ValueError on a hash mismatch."""
    url = asset["url"]
    if not url.startswith(f"https://github.com/{REPO}/releases/download/"):
        raise ValueError("unexpected download address")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    h = hashlib.sha256()
    done = 0
    with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or asset.get("size") or 0)
        while chunk := r.read(256 * 1024):
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    if asset.get("sha256") and h.hexdigest().lower() != asset["sha256"].lower():
        Path(dest).unlink(missing_ok=True)
        raise ValueError("checksum mismatch")
    return dest
