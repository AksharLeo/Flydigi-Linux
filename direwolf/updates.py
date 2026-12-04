# SPDX-License-Identifier: GPL-3.0-only
"""Check official application releases and replace a user-owned AppImage atomically."""

import fcntl
import hashlib
import json
import os
import re
import stat
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from platform import machine
from tempfile import NamedTemporaryFile
from time import monotonic
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from flydigi_linux import VERSION_PATTERN

from .library import write_profile

REPOSITORY = "AksharLeo/Flydigi-Linux"
RELEASES_URL = f"https://github.com/{REPOSITORY}/releases"
API_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
MAX_RELEASE_SIZE = 1024 * 1024
MAX_APPIMAGE_SIZE = 512 * 1024 * 1024
CHUNK_SIZE = 256 * 1024
DIGEST = re.compile(r"sha256:([a-f0-9]{64})")


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class Asset:
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Release:
    version: str
    page: str
    appimage: Asset | None


@dataclass(frozen=True)
class AppImage:
    path: Path
    identity: tuple[int, int, int, int]


@dataclass(frozen=True)
class Settings:
    check: bool = True
    auto_install: bool = False


def settings_path():
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return config / "flydigi-linux" / "updates.json"


def load_settings():
    try:
        values = json.loads(settings_path().read_text())
        return Settings(values.get("check") is not False, values.get("auto_install") is True)
    except (OSError, ValueError, AttributeError):
        return Settings()


def save_settings(settings):
    path = settings_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_profile(path, (json.dumps({"check": settings.check, "auto_install": settings.auto_install}) + "\n").encode())


def version_number(value):
    match = VERSION_PATTERN.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise UpdateError("The release version is invalid.")
    return tuple(int(part) for part in match.groups())


def is_newer(release, installed_version):
    return installed_version is not None and version_number(release.version) > version_number(installed_version)


def parse_release(record):
    if not isinstance(record, dict) or record.get("draft") is not False or record.get("prerelease") is not False:
        raise UpdateError("GitHub did not return a stable release.")
    tag = record.get("tag_name")
    version_number(tag)
    version = tag.removeprefix("v")
    page = f"{RELEASES_URL}/tag/{quote(tag, safe='')}"
    name = f"Flydigi-Linux-{version}-x86_64.AppImage"
    url = f"{RELEASES_URL}/download/{quote(tag, safe='')}/{name}"
    asset = None
    assets = record.get("assets")
    if isinstance(assets, list):
        for item in assets:
            if not isinstance(item, dict) or item.get("name") != name or item.get("browser_download_url") != url:
                continue
            digest = DIGEST.fullmatch(str(item.get("digest")))
            size = item.get("size")
            if digest and type(size) is int and 20 <= size <= MAX_APPIMAGE_SIZE:
                asset = Asset(url, size, digest[1])
                break
    return Release(version, page, asset)


class GitHubRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        url = urlsplit(new_url)
        if url.scheme != "https" or url.netloc not in {
            "github.com", "api.github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
        }:
            raise UpdateError("GitHub redirected the update to an unexpected address.")
        return super().redirect_request(request, fp, code, message, headers, new_url)


def open_github(url, accept):
    request = Request(url, headers={"Accept": accept, "User-Agent": "Flydigi-Linux update checker"})
    return build_opener(GitHubRedirects()).open(request, timeout=12)


def fetch_latest():
    with open_github(API_URL, "application/vnd.github+json") as response:
        body = response.read(MAX_RELEASE_SIZE + 1)
    if len(body) > MAX_RELEASE_SIZE:
        raise UpdateError("The GitHub release response is too large.")
    try:
        return parse_release(json.loads(body))
    except (ValueError, UnicodeError) as error:
        raise UpdateError("The GitHub release response could not be read.") from error


def appimage_header(header):
    return header[:6] == b"\x7fELF\x02\x01" and header[8:11] == b"AI\x02" and header[18:20] == b"\x3e\x00"


def writable_appimage(installed_version):
    filename = os.environ.get("APPIMAGE")
    if installed_version is None or not filename or machine() != "x86_64":
        return None
    try:
        path = Path(filename).resolve(strict=True)
        if path.suffix.lower() != ".appimage" or not os.access(path.parent, os.W_OK | os.X_OK):
            return None
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            return None
        with path.open("rb") as source:
            if appimage_header(source.read(20)) and file_identity(os.fstat(source.fileno())) == file_identity(info):
                return AppImage(path, file_identity(info))
    except (OSError, RuntimeError):
        return None


def file_identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def install_appimage(target, release, installed_version, cancelled=lambda: False):
    if not is_newer(release, installed_version) or release.appimage is None:
        raise UpdateError("A newer AppImage with a verified SHA-256 digest is required.")
    asset = release.appimage
    path = target.path
    with path.open("rb") as current:
        try:
            fcntl.flock(current, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise UpdateError("Another process is updating this AppImage.") from error
        info = os.fstat(current.fileno())
        if file_identity(info) != target.identity:
            raise UpdateError("The AppImage has already changed. Reopen it and check again.")
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or not appimage_header(current.read(20))):
            raise UpdateError("The running AppImage is no longer available for updating.")
        with NamedTemporaryFile(prefix=".flydigi-update-", dir=path.parent, delete=False) as staged:
            temporary = Path(staged.name)
            try:
                digest = hashlib.sha256()
                received = 0
                deadline = monotonic() + 10 * 60
                with open_github(asset.url, "application/octet-stream") as response:
                    while chunk := response.read1(CHUNK_SIZE):
                        received += len(chunk)
                        if cancelled():
                            raise UpdateError("The update was cancelled.")
                        if received > asset.size:
                            raise UpdateError("The AppImage exceeded its published size.")
                        if monotonic() > deadline:
                            raise UpdateError("The AppImage download took too long.")
                        digest.update(chunk)
                        staged.write(chunk)
                if received != asset.size or digest.hexdigest() != asset.sha256:
                    raise UpdateError("The downloaded AppImage did not match GitHub's SHA-256 digest and size.")
                staged.seek(0)
                if not appimage_header(staged.read(20)):
                    raise UpdateError("The download is not an x86-64 AppImage.")
                os.fchmod(staged.fileno(), stat.S_IMODE(info.st_mode) & 0o777)
                os.fsync(staged.fileno())
                if cancelled():
                    raise UpdateError("The update was cancelled.")
                if file_identity(path.lstat()) != file_identity(info):
                    raise UpdateError("The AppImage changed during the download. Reopen it and check again.")
                os.replace(temporary, path)
                with suppress(OSError):
                    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                    try:
                        os.fsync(directory)
                    finally:
                        os.close(directory)
            finally:
                temporary.unlink(missing_ok=True)
