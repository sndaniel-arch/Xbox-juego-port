#!/usr/bin/env python3
"""Fetch the game input for the one-click GitHub Actions workflow.

    python tools/ci_fetch.py <url> <dest_dir>

Accepts anything a phone can hand over as a link:
  * a direct URL to default.xex, an .iso, a GoD/STFS package or an archive
  * a Google Drive share link (any of the usual shapes) -- via gdown
  * a Dropbox share link (dl=0 is rewritten to dl=1)
  * .zip / .7z / .rar archives -> extracted; the default.xex (or ISO) inside
    is what the pipeline gets

Prints the container path rexauto.py should receive on the last stdout line
and writes it to $GITHUB_OUTPUT (container=...) when running in Actions.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
import zipfile

UA = "rexauto-ci/1.0"
MAX_DOWNLOAD = 8 << 30
MAX_UNPACK = 16 << 30
MAX_ENTRIES = 200000
ARCHIVE_EXT = (".zip", ".7z", ".rar", ".tar", ".tar.gz", ".tgz", ".tar.xz", ".tar.bz2")
CONTAINER_EXT = (".iso", ".xex", ".xexp", ".bin", ".img")
XEX_MAGIC = b"XEX2"


def log(msg):
    print("[ci_fetch] " + msg, flush=True)


# ---------------------------------------------------------------- downloading
def _gdrive_id(url):
    u = urllib.parse.urlparse(url)
    if u.username or u.password or u.hostname not in ("drive.google.com", "docs.google.com", "drive.usercontent.google.com"):
        return None
    m = re.search(r"/file/d/([A-Za-z0-9_-]+)", u.path)
    if m:
        return m.group(1)
    q = urllib.parse.parse_qs(u.query)
    if "id" in q:
        return q["id"][0]
    return None


def _gdrive_folder_id(url):
    u = urllib.parse.urlparse(url)
    if u.username or u.password or u.hostname not in ("drive.google.com", "docs.google.com"):
        return None
    m = re.search(r"/drive/(?:u/\d+/)?folders/([A-Za-z0-9_-]+)", u.path)
    return m.group(1) if m else None


def _gdown_call(fn, **kwargs):
    """gdown/requests exceptions can embed the Drive URL with its id. GitHub
    only masks the exact ISO_URL string, not a rebuilt URL, so report just the
    exception type instead of letting the traceback reach the log."""
    try:
        return fn(**kwargs)
    except Exception as e:
        raise SystemExit("gdown failed (%s; details redacted) -- is the link shared as "
                         "'Anyone with the link'?" % type(e).__name__) from None


def _filename_from_response(resp, url):
    cd = resp.headers.get("Content-Disposition", "")
    m = re.search(r"filename\*=(?:UTF-8'')?\"?([^\";]+)", cd, re.I) or \
        re.search(r'filename="?([^";]+)"?', cd, re.I)
    if m:
        name = os.path.basename(urllib.parse.unquote(m.group(1).strip()))
    else:
        name = os.path.basename(urllib.parse.urlparse(url).path)
        name = urllib.parse.unquote(name) or "download.bin"
    if any(ord(c) < 32 or ord(c) == 127 or c in ':*?"<>|' for c in name) or name in (".", "..") or name.rstrip(" .") != name or name.split(".")[0].upper() in ("CON","PRN","AUX","NUL","COM1","COM2","COM3","COM4","COM5","COM6","COM7","COM8","COM9","LPT1","LPT2","LPT3","LPT4","LPT5","LPT6","LPT7","LPT8","LPT9"):
        raise SystemExit("unsafe download filename")  # R38 Windows/ADS
    return name


def download(url, dest_dir):
    if not url.lower().startswith("https://"): raise SystemExit("only https links")
    os.makedirs(dest_dir, exist_ok=True)
    folder_id = _gdrive_folder_id(url)
    if folder_id:
        log("Google Drive folder link -> gdown (id redacted)")
        import gdown
        if getattr(gdown, "__version__", "") != "5.2.0":
            raise SystemExit("gdown 5.2.0 required")
        folder_dest = os.path.join(dest_dir, "drive-folder")
        os.makedirs(folder_dest, exist_ok=True)
        out = _gdown_call(gdown.download_folder, id=folder_id, output=folder_dest, quiet=True, use_cookies=False)
        if not out:
            raise SystemExit("gdown could not fetch the folder -- is it shared as 'Anyone with the link'?")
        candidates = []
        total = 0
        for base, _dirs, files in os.walk(folder_dest):
            for name in files:
                path = os.path.join(base, name)
                size = os.path.getsize(path)
                total += size
                if total > MAX_DOWNLOAD:
                    raise SystemExit("download too large")
                if size == 1585451008:
                    with open(path, "rb") as fh:
                        if fh.read(4) == b"LIVE":
                            candidates.append(path)
        if len(candidates) != 1:
            raise SystemExit("Drive folder must contain exactly one Child of Light LIVE package of 1585451008 bytes")
        return candidates[0]
    gid = _gdrive_id(url)
    if gid:
        log("Google Drive link -> gdown (id redacted)")
        import gdown  # pinned by CI; never pip-install unpinned here
        if getattr(gdown,"__version__","") != "5.2.0":
            raise SystemExit("gdown 5.2.0 required")
        out = _gdown_call(gdown.download, id=gid, output=os.path.join(dest_dir, ""), quiet=True, fuzzy=True)
        if out and os.path.isfile(out):
            if os.path.commonpath([os.path.abspath(out),os.path.abspath(dest_dir)]) != os.path.abspath(dest_dir): raise SystemExit("gdown output outside dest")
            if os.path.getsize(out) > MAX_DOWNLOAD: os.remove(out); raise SystemExit("download too large")
            head=open(out,"rb").read(512)
            if b"<html" in head.lower() or b"<!doctype" in head.lower(): raise SystemExit("Drive returned HTML, not a file")
        if not out or not os.path.isfile(out):
            raise SystemExit("gdown could not fetch the file -- is the link shared as "
                             "'Anyone with the link'?")
        return out
    _h = urllib.parse.urlparse(url).hostname or ""
    if _h == "dropbox.com" or _h.endswith(".dropbox.com"):
        url = re.sub(r"[?&]dl=0", lambda m: m.group(0)[0] + "dl=1", url)
        if "dl=1" not in url:
            url += ("&" if "?" in url else "?") + "dl=1"
    if "mega" in url:
        raise SystemExit("that host is not accepted; use direct https")
    log("GET direct link (url redacted)")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    class _HttpsOnly(urllib.request.HTTPRedirectHandler):  # R38 no downgrade
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if not newurl.lower().startswith("https://"):
                raise SystemExit("redirect to non-https refused")
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    _opener = urllib.request.build_opener(_HttpsOnly())
    with _opener.open(req, timeout=120) as resp:
        name = _filename_from_response(resp, url)
        path = os.path.join(dest_dir, name)
        total = int(resp.headers.get("Content-Length") or 0)
        if total > MAX_DOWNLOAD: raise SystemExit("download too large")
        got, last = 0, -1
        with open(path, "wb") as f:
            while True:
                chunk = resp.read(1 << 22)
                if not chunk:
                    break
                got += len(chunk)
                if got > MAX_DOWNLOAD: raise SystemExit("download too large")
                f.write(chunk)
                if total:
                    pct = got * 100 // total
                    if pct // 10 != last:
                        last = pct // 10
                        log("  %d%% (%.1f / %.1f MB)" % (pct, got / 1e6, total / 1e6))
        log("saved %s (%.1f MB)" % (path, got / 1e6))
    # (A5-R9-03, ronda 9.) Sniff ALWAYS, not just for tiny downloads: the
    # old `if got < 1024` guard let a typical >1 KiB HTML error page
    # (Drive quota, Dropbox 404) through as the game input, failing late
    # and confusingly in extract.py. Reading 512 B is cheap at any size,
    # and no legitimate input starts with `<html` / `<!doctype`
    # (XEX `XEX2`, ISO system area + `CD001` at 0x8001, STFS `CON `/`LIVE`/
    # `PIRS`, zip `PK` -- see extract.py:874,946 and XEX_MAGIC above).
    head = open(path, "rb").read(512)
    if b"<html" in head.lower() or b"<!doctype" in head.lower():
        raise SystemExit("the link returned an HTML page, not a file -- use a DIRECT "
                         "download link (or a Google Drive / Dropbox share link)")
    return path


# ---------------------------------------------------------------- unpacking
def _sevenzip():
    for c in ("7z", r"C:\Program Files\7-Zip\7z.exe", "7za", "7zr"):
        p = shutil.which(c) or (c if os.path.isfile(c) else None)
        if p:
            return p
    return None


def unpack(path, dest_dir):
    low = path.lower()
    if not low.endswith(ARCHIVE_EXT):
        return None
    out = os.path.join(dest_dir, "unpacked")
    os.makedirs(out, exist_ok=True)
    log("archive -> extracting to %s" % out)
    if low.endswith(".zip") and zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_UNPACK:
                raise SystemExit("archive too large")
            z.extractall(out)
    else:
        sz = _sevenzip()
        if not sz:
            raise SystemExit("no 7z available to unpack %s" % path)
        lst=subprocess.check_output([sz,"l","-slt","-ba",path],text=True,errors="replace",timeout=300)
        paths=re.findall(r"^Path = (.+)$",lst,re.M); sizes=[int(x) for x in re.findall(r"^Size = (\d+)$",lst,re.M)]
        if len(paths)>MAX_ENTRIES or sum(sizes)>MAX_UNPACK: raise SystemExit("archive too large")
        for q in paths:
            if os.path.isabs(q) or ".." in q.replace("\\","/").split("/"): raise SystemExit("unsafe archive path")
        # R39: a symlink/hardlink entry plus a later entry writing through
        # it escapes dest_dir; reject link entries before extracting.
        if re.search(r"^Attributes = .*\bl[rwx-]{9}\b", lst, re.M) or "Symbolic Link" in lst or "Hard Link" in lst:
            raise SystemExit("archive contains link entries")
        subprocess.check_call([sz, "x", "-y", "-o" + out, path],timeout=3600)
    return out


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 23)  # 8 MiB: a game dump is ~1.5 GB
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- selection
def _is_xex(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == XEX_MAGIC
    except OSError:
        return False


def pick_container(root):
    """Return the path rexauto.py should get: a folder containing default.xex,
    an ISO/GoD/STFS file, or the folder itself."""
    if os.path.isfile(root):
        if _is_xex(root):
            folder = os.path.dirname(root)
            want = os.path.join(folder, "default.xex")
            if os.path.abspath(root) != os.path.abspath(want):
                log("renaming %s -> default.xex" % os.path.basename(root))
                shutil.move(root, want)
            return folder
        return root  # iso / GoD / STFS: extract.py sniffs the format
    xexes, isos, others = [], [], []
    for r, _, files in os.walk(root):
        for fn in files:
            p = os.path.join(r, fn)
            fl = fn.lower()
            if fl == "default.xex":
                xexes.append(p)
            elif fl.endswith(".iso"):
                isos.append(p)
            elif _is_xex(p) and not fl.endswith(".xexp"):
                others.append(p)
    if xexes:
        return os.path.dirname(sorted(xexes, key=len)[0])
    if isos:
        return sorted(isos, key=lambda p: -os.path.getsize(p))[0]
    if others:
        return pick_container(others[0])
    return root  # let extract.py decide (GoD folders etc.)


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    url, dest = sys.argv[1].strip(), os.path.abspath(sys.argv[2])
    if not url:
        raise SystemExit("empty URL")
    # ISO_SHA256 is OPTIONAL: CI only has the ISO_URL secret, and integrity
    # there is the exact size + LIVE magic ("Verify game container" step).
    # When set it is enforced; a malformed value fails before downloading.
    _exp = os.environ.get("ISO_SHA256", "").strip().lower()
    if _exp and not re.fullmatch(r"[0-9a-f]{64}", _exp):
        raise SystemExit("ISO_SHA256 is set but malformed (expected 64 hex characters)")
    got = download(url, os.path.join(dest, "dl"))
    # (A-1.) Hash the downloaded FILE before unpacking: pick_container()
    # returns a DIRECTORY for .xex/.zip/STFS inputs, and the workflow cannot
    # hash a directory -- that is why iso_sha256 was never verified for the
    # real dispatch input. The hash is of the file as downloaded (an archive
    # URL hashes the archive, not its contents).
    sha = _sha256_file(got)
    if _exp and sha != _exp:
        raise SystemExit("SHA-256 mismatch before unpack")
    log("downloaded file: %s" % got)  # never log the hash itself
    root = unpack(got, dest) or got
    container = pick_container(root)
    log("container for rexauto: %s" % container)
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a", encoding="utf-8") as f:
            for k, v in (("container", container), ("downloaded_file", got),
                         ("downloaded_sha256", sha)):
                if "\n" in v or "\r" in v: raise SystemExit("unsafe output path")
                f.write("%s=%s\n" % (k, v))
    print(container)


if __name__ == "__main__":
    main()
