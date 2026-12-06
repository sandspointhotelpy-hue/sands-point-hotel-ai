"""Read a consistent snapshot of the dedicated private workbook repository."""

from hashlib import sha1
import json
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPORT_REPOSITORY = "sandspointhotelpy-hue/sands-point-hotel-reports"
API_ROOT = f"https://api.github.com/repos/{REPORT_REPOSITORY}"
MAX_WORKBOOK_BYTES = 25 * 1024 * 1024
MAX_METADATA_BYTES = 2 * 1024 * 1024


class PrivateStorageError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _get(path, token, *, raw=False):
    media = "application/vnd.github.raw+json" if raw else "application/vnd.github+json"
    request = Request(API_ROOT + path, headers={
        "Authorization": f"Bearer {token}",
        "Accept": media,
        "X-GitHub-Api-Version": "2022-11-28",
    })
    maximum = MAX_WORKBOOK_BYTES if raw else MAX_METADATA_BYTES
    try:
        with build_opener(NoRedirect()).open(request, timeout=12) as reply:
            data = reply.read(maximum + 1)
    except HTTPError as exc:
        raise PrivateStorageError(
            f"Private report storage returned HTTP {exc.code}. Check the Contents read-only token."
        ) from exc
    except (URLError, OSError) as exc:
        raise PrivateStorageError("The private report storage connection failed.") from exc
    if len(data) > maximum:
        raise PrivateStorageError("A private report exceeds the supported download size.")
    if raw:
        return data
    try:
        return json.loads(data)
    except (UnicodeError, ValueError) as exc:
        raise PrivateStorageError("Private report storage returned an unreadable response.") from exc


def load_snapshot(destination, token):
    """Download root-level Excel workbooks from one private Git commit."""
    repo = _get("", token)
    if not isinstance(repo, dict) or repo.get("private") is not True:
        raise PrivateStorageError("Shared workbooks require a private report repository.")

    ref = _get("/git/ref/heads/main", token)
    if not isinstance(ref, dict) or not isinstance(ref.get("object"), dict):
        raise PrivateStorageError("The private report repository has no readable main branch.")
    revision = ref["object"].get("sha", "")
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise PrivateStorageError("Private report storage did not return a valid revision.")

    files = _get(f"/contents?ref={revision}", token)
    if not isinstance(files, list):
        raise PrivateStorageError("Could not list the private report workbooks.")

    count = 0
    for entry in files:
        if not isinstance(entry, dict) or entry.get("type") != "file":
            continue
        name = entry.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]*\.xlsx", name, re.I):
            continue
        size = entry.get("size")
        if not isinstance(size, int) or not 0 < size <= MAX_WORKBOOK_BYTES:
            raise PrivateStorageError(f"The private workbook {name} exceeds the supported size or is empty.")
        data = _get(f"/contents/{quote(name)}?ref={revision}", token, raw=True)
        fingerprint = sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()
        if len(data) != size or fingerprint != entry.get("sha"):
            raise PrivateStorageError(f"The private workbook {name} failed its integrity check.")
        (Path(destination) / name).write_bytes(data)
        count += 1
    return count
