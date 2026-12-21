#!/usr/bin/env python3
"""R40: magic-byte artifact scan + log redaction.

Name-only scans are bypassed by renaming. This checks file headers for
game art/executables/containers and redacts secrets from logs before
upload. Allowlist: launcher mipmap icons (path), and with --allow-apk
the ELF/dex/arsc entries an APK legitimately contains.
"""
import argparse, hashlib, io, os, re, shutil, sys, zipfile

MAGICS = [
    (b"\x89PNG\r\n\x1a\n", "PNG"), (b"\xff\xd8\xff", "JPEG"),
    (b"RIFF", "RIFF/WebP/WAV"), (b"DDS ", "DDS"),
    (b"\xabKTX 11\xbb\r\n\x1a\n", "KTX"), (b"XEX2", "XEX"),
    (b"CON ", "STFS"), (b"LIVE", "STFS"), (b"PIRS", "STFS"),
    (b"BIKi", "BIK"), (b"\x30\x26\xb2\x75\x8e\x66\xcf\x11", "ASF/WMV"),
    (b"OggS", "Ogg"), (b"ID3", "MP3"), (b"\xff\xfb", "MP3"),
    (b"GIF87a", "GIF"), (b"GIF89a", "GIF"), (b"fLaC", "FLAC"),
    (b"MICROSOFT*XBOX*MEDIA", "GDFX"),
    (b"\x7fELF", "ELF"), (b"\xfe\xed\xfe\xed", "JKS"),
    (b"\x30\x82", "PKCS12/DER"),
]
BAD_EXT = re.compile(r"(?i)(^|/)(cover|aurora|hero_bg)(\.|$)|(^|/)(\.env|credentials\.json|google-services\.json|gradle\.properties|local\.properties)$|\.(xex|stfs|ipk|iso|bik|wmv|rdpk|xexp|keystore|p12|pem|jks|key|pfx|bin|img|pirs|live|con|dds|ktx|wav|mp3|ogg|png|jpg|jpeg|webp|gif|mp4|flac|svg|arc|pak|dat|xbe)$")
MIPMAP = re.compile(r"(?i)(^|/)(app/src/main/res|res)/mipmap-[^/]+/ic_launcher\.png$")
# Run #77: AAPT2 resource shrinking renames compiled icons to flat
# res/<short>.png (res/9w.png, res/o-.png...), so the mipmap path
# allowlist never matches inside a release APK and Verify APK fails
# on the launcher's own icons. Allow flat res/*.png only inside an
# APK scan, only as a real PNG whose IHDR is icon-sized (<=512x512;
# xxxhdpi launcher is 192, adaptive foreground 432), only <=256 KiB,
# and never under an art name. Game/hero art (1920x1080, hundreds of
# KiB) and assets/ PNGs stay blocked; scan_zip also caps the count
# and total bytes so art cannot be sliced into icon-sized tiles.
APK_RES_PNG = re.compile(r"(?i)^res/[^/]+\.png$")
ART_NAME = re.compile(r"(?i)(^|/)(cover|aurora|hero_bg)(\.|$)")

def is_apk_res_png(head, norm, size):
    if not APK_RES_PNG.match(norm) or ART_NAME.search(norm):
        return False
    if size is not None and size > 262144:
        return False
    if len(head) < 24 or not head.startswith(b"\x89PNG\r\n\x1a\n"):
        return False
    if head[12:16] != b"IHDR":
        return False
    width = int.from_bytes(head[16:20], "big")
    height = int.from_bytes(head[20:24], "big")
    return 0 < width <= 512 and 0 < height <= 512

def sniff(head, name, allow_apk, size=None):
    norm = name.replace("\\", "/")
    # R41: icon allowlist is PNG-only and size-bounded, in both the
    # source path and the compiled APK res/ path.
    if MIPMAP.search(norm) and head.startswith(b"\x89PNG\r\n\x1a\n") \
            and (size is None or size <= 262144):
        return None
    if allow_apk and is_apk_res_png(head, norm, size):
        return None
    # R42: ELF is legitimate only as an APK native library entry.
    if allow_apk and norm.lower().startswith("lib/") and norm.lower().endswith(".so") \
            and head.startswith(b"\x7fELF"):
        return None
    # JAR/v1 signing blocks (META-INF/*.RSA|*.DSA|*.EC) are DER and start
    # with 30 82; without this, a v1-signed APK fails Verify APK as
    # "PKCS12/DER". Only the signature entries, only inside an APK scan.
    if allow_apk and re.fullmatch(r"(?i)META-INF/[^/]+\.(RSA|DSA|EC)", norm):
        return None
    for magic, label in MAGICS:
        if head.startswith(magic):
            return label
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return "MP4"
    text = head[:4096].lstrip().lower()
    # R42 text secrets renamed innocently.
    if b"-----begin" in text and b"private key-----" in text:
        return "PEM-private-key"
    if norm.lower().endswith((".env", "credentials.json", "google-services.json")):
        return "credentials-file"
    if b'"private_key"' in text or b"aws_secret_access_key" in text:
        return "credentials-json"
    if text.startswith(b"<svg") or (text.startswith(b"<?xml") and b"<svg" in text):
        return "SVG"
    if len(head) > 32774 and head[32769:32774] == b"CD001":
        return "ISO9660"
    if head.startswith(b"PK\x03\x04") and not (allow_apk and norm.lower().endswith(".apk")):
        return "ZIP"
    if BAD_EXT.search(name):
        return "bad-name"
    return None

def scan_tree(root, allow_apk=False):
    bad = []
    for dirpath, dirs, files in os.walk(root):
        for d in list(dirs):
            if os.path.islink(os.path.join(dirpath, d)):
                bad.append((os.path.join(dirpath, d), "symlink-dir"))
                dirs.remove(d)
        for fn in files:
            path = os.path.join(dirpath, fn)
            if os.path.islink(path):
                bad.append((path, "symlink")); continue
            with open(path, "rb") as fh:
                head = fh.read(40000)
            hit = sniff(head, path, allow_apk, os.path.getsize(path))
            if hit:
                bad.append((path, hit))
    return bad

def scan_zip(path, allow_apk=False, _depth=0):
    bad = []
    res_png_count = 0
    res_png_bytes = 0
    with zipfile.ZipFile(path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            with zf.open(info) as fh:
                head = fh.read(40000)
            # R41: nested ZIP is never a legitimate APK/source entry.
            if head.startswith(b"PK\x03\x04"):
                bad.append((info.filename, "nested-zip"))
                if _depth < 2 and info.file_size <= 67108864:
                    try:
                        data = zf.read(info)
                        for n, h in scan_zip(io.BytesIO(data), False, _depth + 1):
                            bad.append((info.filename + "!" + n, h))
                    except Exception:
                        bad.append((info.filename, "nested-zip-unreadable"))
                continue
            if allow_apk and is_apk_res_png(head, info.filename.replace("\\", "/"),
                                             info.file_size):
                res_png_count += 1
                res_png_bytes += info.file_size
                if res_png_count > 32 or res_png_bytes > 1048576:
                    bad.append((info.filename, "res-png-budget"))
                    continue
            hit = sniff(head, info.filename, allow_apk, info.file_size)
            if hit:
                bad.append((info.filename, hit))
    return bad

REDACTIONS = [
    (re.compile(r"https?:(?:\\/|//)[^\s\"'<>]+"), "[url-redacted]"),
    (re.compile(r"(?i)\bBearer\s+[^\s,;\"'<>]+"), "Bearer [redacted]"),
    (re.compile(r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"), "[token-redacted]"),
    (re.compile(r"(?i)([\"']?(?:password|token|secret|api[_-]?key)[\"']?\s*[:=]\s*)[\"'][^\"']*[\"']"), r"\1[redacted]"),
    (re.compile(r"(?i)\b(bearer|token|password|secret|api[_-]?key)\b\s*[:=]\s*[^\s,;]+"), r"\1=[redacted]"),
    (re.compile(r"\b[0-9a-fA-F]{64}\b"), "[sha256-redacted]"),
    (re.compile(r"(?i)(drive\.google\.com|docs\.google\.com)[^\s\"'<>]*"), "[drive-redacted]"),
    (re.compile(r"/(?:home|Users)/[^/\s]+"), "/home/[user]"),
    (re.compile(r"[A-Za-z]:\\Users\\[^\\\s]+"), r"C:\\Users\\[user]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "[jwt-redacted]"), # R42
    (re.compile(r"(?i)\bAuthorization:\s*Basic\s+[^\s,;]+"), "Authorization: Basic [redacted]"),
    (re.compile(r"(?i)\b(?:folder[_-]?id|file[_-]?id|drive[_-]?id)\s*[:=]\s*[A-Za-z0-9_-]{20,}"), "drive-id=[redacted]"),
]

def redact_logs(src_globs, dest, require=False):
    import glob
    os.makedirs(dest, exist_ok=True)
    count = 0
    for pattern in src_globs:
        for path in glob.glob(pattern, recursive=True):
            if not os.path.isfile(path):
                continue
            with open(path, "rb") as fh:
                text = fh.read().decode("utf-8", "replace")
            for rx, repl in REDACTIONS:
                text = rx.sub(repl, text)
            # R41: preserve relative path; same-basename .cxx logs
            # must not overwrite each other.
            rel = os.path.relpath(path)
            if rel.startswith(".." + os.sep) or os.path.isabs(rel):
                rel = hashlib.sha256(path.encode()).hexdigest()[:8] + "-" + os.path.basename(path)
            out = os.path.join(dest, rel)
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "w", encoding="utf-8") as fh:
                fh.write(text)
            count += 1
    print(f"redacted {count} log file(s) -> {dest}")
    if require and count == 0:
        print("::error::redact-logs matched 0 files (glob wrong?)")
        return 1
    return 0

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("scan", "scan-zip"):
        p = sub.add_parser(name); p.add_argument("path"); p.add_argument("--allow-apk", action="store_true")
    p = sub.add_parser("redact-logs"); p.add_argument("dest"); p.add_argument("--require", action="store_true"); p.add_argument("globs", nargs="+")
    args = ap.parse_args()
    if args.cmd == "redact-logs":
        return redact_logs(args.globs, args.dest, args.require)
    bad = scan_tree(args.path, args.allow_apk) if args.cmd == "scan" else scan_zip(args.path, args.allow_apk)
    for path, hit in bad:
        print(f"::error::artifact scan: {hit} in {path}")
    if bad:
        return 1
    print(f"artifact magic scan OK: {args.path}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
