"""Over-the-air updates from this project's GitHub releases.

stable.json = {"manifest": "<JSON text>", "signature": "<Ed25519 signature of that exact text>"}
The app installs nothing unless the signature matches PUBLIC_KEY and the installer's
SHA-256 matches the signed manifest. release.py creates both files.
"""
import base64
import hashlib
import json
import os
import subprocess
import tempfile
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlparse

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from version import VERSION

URL = "https://github.com/imshailesh593/Whatsapp-Bulk-Grouping-/releases/latest/download/stable.json"
PUBLIC_KEY = "tyjftk5jk5MElqlj3vMYF0hcDb1rcrKkH6bnVAM1DLY="
MAX_BYTES = 500 * 1024 * 1024


class UpdateError(Exception):
    """A message that can be shown to the user as it is."""


def _version(text):
    try:
        return tuple(int(part) for part in text.split("."))
    except ValueError as exc:
        raise UpdateError(f"Bad version number '{text}'.") from exc


def _open(url):
    parts = urlparse(url)
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname == "127.0.0.1"):
        raise UpdateError("The update address must be https.")
    request = urllib.request.Request(url, headers={"User-Agent": "MavericPulse"})
    return urllib.request.urlopen(request, timeout=30)


def check(url=URL, public_key=PUBLIC_KEY, current=VERSION):
    """The manifest of a newer, correctly signed version, or None."""
    try:
        with _open(url) as reply:
            outer = json.loads(reply.read(100_000))
        Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key)).verify(
            base64.b64decode(outer["signature"]), outer["manifest"].encode())
        manifest = json.loads(outer["manifest"])
    except urllib.error.HTTPError as exc:
        if exc.code == 404:      # nothing published yet
            return None
        raise UpdateError(f"The update server answered {exc.code}. Try later.") from exc
    except UpdateError:
        raise
    except OSError as exc:
        raise UpdateError("Could not reach the update server. Check the internet connection.") from exc
    except Exception as exc:
        raise UpdateError("The update information is not validly signed, so it was ignored.") from exc
    if _version(manifest["version"]) <= _version(current):
        return None
    manifest["url"] = urljoin(url, manifest["file"])
    return manifest


def download(manifest):
    """Download the installer and verify it. Returns its path."""
    name = os.path.basename(manifest["file"])
    path = os.path.join(tempfile.mkdtemp(prefix="mp_update_"), name)
    digest, size = hashlib.sha256(), 0
    try:
        with _open(manifest["url"]) as reply, open(path, "wb") as f:
            while chunk := reply.read(256 * 1024):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise UpdateError("The update file is too large.")
                digest.update(chunk)
                f.write(chunk)
    except OSError as exc:
        raise UpdateError("The download failed. Try again.") from exc
    if digest.hexdigest() != manifest["sha256"].lower():
        os.remove(path)
        raise UpdateError("The downloaded file failed its safety check, so it was not installed.")
    return path


def install(path):
    """Run the verified installer silently. The caller must close the app right after."""
    # without this, the restarted app would try to reuse this copy's temporary folder
    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    subprocess.Popen([path, "/SILENT", "/NOCANCEL", "/CLOSEAPPLICATIONS"], env=env, close_fds=True,
                     creationflags=subprocess.DETACHED_PROCESS)
