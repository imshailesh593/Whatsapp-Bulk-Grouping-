"""Publish the built installer as a GitHub release that installed copies update from.

  1. Raise VERSION in version.py, commit and push.
  2. .\\build_installer.ps1
  3. python release.py "What changed"

Signs stable.json with the private key in %USERPROFILE%\\.maveric_pulse (never commit or share it)
and uses the GitHub sign-in that Git has saved on this PC. The token is never printed or stored.
"""
import base64
import datetime
import hashlib
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from cryptography.hazmat.primitives import serialization

import updater
from version import VERSION

HERE = Path(__file__).resolve().parent
REPO = "imshailesh593/Whatsapp-Bulk-Grouping-"
KEY = Path.home() / ".maveric_pulse" / "update_private.pem"


def git(*args):
    return subprocess.run(["git", *args], cwd=HERE, check=True, capture_output=True, text=True).stdout.strip()


def token():
    reply = subprocess.run(["git", "credential", "fill"], input="protocol=https\nhost=github.com\n\n",
                           capture_output=True, text=True, timeout=60,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    for line in reply.stdout.splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1]
    sys.exit("Git has no saved GitHub sign-in on this PC.")


def sign(installer, notes):
    manifest = json.dumps({"version": VERSION, "file": installer.name,
                           "sha256": hashlib.sha256(installer.read_bytes()).hexdigest(),
                           "notes": notes, "published": datetime.date.today().isoformat()})
    key = serialization.load_pem_private_key(KEY.read_bytes(), None)
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    if base64.b64encode(public).decode() != updater.PUBLIC_KEY:
        sys.exit("The private key does not match PUBLIC_KEY in updater.py.")
    signature = base64.b64encode(key.sign(manifest.encode())).decode()
    out = installer.parent / "stable.json"
    out.write_text(json.dumps({"manifest": manifest, "signature": signature}), encoding="utf-8")
    return out


def main():
    if len(sys.argv) != 2 or not sys.argv[1].strip():
        sys.exit('Usage: python release.py "What changed"')
    notes, tag = sys.argv[1].strip(), f"v{VERSION}"
    installer = HERE / "dist" / f"MavericPulse_Setup_{VERSION}.exe"
    if git("status", "--porcelain"):
        sys.exit("Commit your changes first.")
    git("fetch", "--quiet", "origin", "main")
    head = git("rev-parse", "HEAD")
    if head != git("rev-parse", "origin/main"):
        sys.exit("Push your commits first.")
    sources = [HERE / name for name in git("ls-files", "*.py", "web", "*.iss").splitlines()
               if name != "release.py"]
    if not installer.exists() or installer.stat().st_mtime < max(s.stat().st_mtime for s in sources):
        sys.exit("Build the installer first: .\\build_installer.ps1")
    feed = sign(installer, notes)

    auth = {"Authorization": f"Bearer {token()}", "Accept": "application/vnd.github+json",
            "User-Agent": "MavericPulse-release"}

    def call(method, url, data=None, kind="application/json"):
        request = urllib.request.Request(url, data=data, method=method, headers={**auth, "Content-Type": kind})
        with urllib.request.urlopen(request, timeout=600) as reply:
            return json.loads(reply.read() or b"{}")

    api = f"https://api.github.com/repos/{REPO}"
    if any(r["tag_name"] == tag for r in call("GET", f"{api}/releases?per_page=100")):
        sys.exit(f"Release {tag} already exists. Raise VERSION in version.py.")
    # a draft is invisible, so apps never see a release with files still missing
    release = call("POST", f"{api}/releases", json.dumps({
        "tag_name": tag, "target_commitish": head, "name": f"Maveric Pulse {VERSION}",
        "body": notes, "draft": True}).encode())
    upload = release["upload_url"].split("{")[0]
    for path in (installer, feed):
        print(f"Uploading {path.name}...")
        call("POST", f"{upload}?name={path.name}", path.read_bytes(), "application/octet-stream")
    done = call("PATCH", f"{api}/releases/{release['id']}",
                json.dumps({"draft": False, "make_latest": "true"}).encode())
    print("Published:", done["html_url"])


if __name__ == "__main__":
    try:
        main()
    except urllib.error.HTTPError as exc:
        sys.exit(f"GitHub refused ({exc.code}): {exc.read()[:500].decode(errors='replace')}")
