#!/usr/bin/env python3
"""
Verify registry/*.json entries and build index.json for muse-launcher-plugins.

Usage:
  python3 scripts/verify_registry.py --build
  python3 scripts/verify_registry.py --verify-remote --build
  python3 scripts/verify_registry.py --verify-remote --files registry/night-watch.json --summary-md summary.md
  python3 scripts/verify_registry.py --check-index
"""
import argparse
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY_DIR = ROOT / "registry"
INDEX_PATH = ROOT / "index.json"

VALID_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,31}$")
VALID_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
VALID_VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?$")
VALID_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
ALLOWED_PERMS = {"muse.fuel", "muse.fuel.multi", "storage", "tts", "stt"}
ALLOWED_PLATFORMS = {"mobile", "desktop", "multi"}
ALLOWED_THUMB_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
MAX_ZIP_BYTES = 20 * 1024 * 1024  # 20 MB cap
MAX_THUMB_BYTES = 512 * 1024      # 512 KB cap
MAX_UNCOMPRESSED_BYTES = 64 * 1024 * 1024


def is_valid_image_bytes(raw: bytes, ext: str) -> bool:
    if ext == ".png":
        return raw.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in {".jpg", ".jpeg"}:
        return raw.startswith(b"\xff\xd8\xff")
    if ext == ".webp":
        return len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    return False


def validate_entry_schema(path: Path) -> dict:
    if not path.is_file():
        raise ValueError(f"Registry file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: root must be a JSON object")

    pid = str(data.get("id", "")).strip()
    if not VALID_ID_RE.match(pid):
        raise ValueError(f"{path}: invalid plugin id '{pid}'")
    if path.name != f"{pid}.json":
        raise ValueError(f"{path}: filename '{path.name}' must match '{pid}.json'")

    repo = str(data.get("repo", "")).strip()
    if not VALID_REPO_RE.match(repo):
        raise ValueError(f"{path}: invalid repo '{repo}' (expected owner/repo)")

    version = str(data.get("version", "")).strip()
    if not VALID_VERSION_RE.match(version):
        raise ValueError(f"{path}: invalid semver version '{version}'")

    name = str(data.get("name", "")).strip()
    if not name:
        raise ValueError(f"{path}: missing required 'name'")

    bridge_ver = int(data.get("bridgeVersion", 1))
    if bridge_ver != 1:
        raise ValueError(f"{path}: unsupported bridgeVersion {bridge_ver}")

    platform = str(data.get("platform", "multi")).strip().lower()
    if platform not in ALLOWED_PLATFORMS:
        raise ValueError(f"{path}: invalid platform '{platform}'")
    data["platform"] = platform

    expected_url = f"https://github.com/{repo}/releases/download/v{version}/{pid}-v{version}.zip"
    download_url = str(data.get("downloadUrl", "")).strip()
    if download_url != expected_url:
        raise ValueError(
            f"{path}: downloadUrl must point to an immutable GitHub Release asset:\n"
            f"  got:      {download_url}\n"
            f"  expected: {expected_url}"
        )

    thumb_url = str(data.get("thumbnailUrl", "")).strip()
    if thumb_url:
        thumb_prefix = f"https://github.com/{repo}/releases/download/v{version}/{pid}-v{version}-thumb"
        valid_thumb_urls = {f"{thumb_prefix}{ext}" for ext in ALLOWED_THUMB_EXTS}
        if thumb_url not in valid_thumb_urls:
            raise ValueError(
                f"{path}: thumbnailUrl must point to an immutable GitHub Release thumbnail asset:\n"
                f"  got:      {thumb_url}\n"
                f"  expected: {thumb_prefix}.(png|jpg|jpeg|webp)"
            )
    data["thumbnailUrl"] = thumb_url

    sha256 = str(data.get("sha256", "")).strip().lower()
    if not VALID_SHA256_RE.match(sha256):
        raise ValueError(f"{path}: invalid sha256 '{sha256}'")
    data["sha256"] = sha256

    size_bytes = int(data.get("sizeBytes", 0))
    if size_bytes <= 0 or size_bytes > MAX_ZIP_BYTES:
        raise ValueError(f"{path}: invalid sizeBytes {size_bytes} (must be 1..{MAX_ZIP_BYTES})")
    data["sizeBytes"] = size_bytes

    return data


def download_bytes(url: str, max_bytes: int = MAX_ZIP_BYTES) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "muse-launcher-plugins-verifier/1.0",
            "Accept": "application/octet-stream, application/zip, image/*",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        chunks = []
        total = 0
        while True:
            buf = resp.read(65536)
            if not buf:
                break
            total += len(buf)
            if total > max_bytes:
                raise ValueError(f"Downloaded asset exceeds {max_bytes} byte limit: {url}")
            chunks.append(buf)
        return b"".join(chunks)


def verify_remote_zip(entry: dict) -> dict:
    url = entry["downloadUrl"]
    raw = download_bytes(url, MAX_ZIP_BYTES)

    actual_size = len(raw)
    if actual_size != entry["sizeBytes"]:
        raise ValueError(
            f"{entry['id']}: sizeBytes mismatch (registry={entry['sizeBytes']}, actual={actual_size})"
        )

    actual_sha = hashlib.sha256(raw).hexdigest()
    if actual_sha != entry["sha256"]:
        raise ValueError(
            f"{entry['id']}: sha256 mismatch (registry={entry['sha256']}, actual={actual_sha})"
        )

    with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
        total_uncompressed = 0
        names = set()
        for info in zf.infolist():
            arc = info.filename
            if arc.startswith("/") or arc.startswith("\\") or ".." in Path(arc).parts:
                raise ValueError(f"{entry['id']}: unsafe zip entry path '{arc}'")
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ValueError(f"{entry['id']}: symlinks are not allowed in plugin zip ('{arc}')")
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                raise ValueError(f"{entry['id']}: uncompressed zip exceeds {MAX_UNCOMPRESSED_BYTES} bytes")
            names.add(arc)

        if "manifest.json" not in names:
            raise ValueError(f"{entry['id']}: zip is missing root manifest.json")

        mf = json.loads(zf.read("manifest.json").decode("utf-8"))
        # Cross-check registry entry fields against signed zip manifest.json
        for field in ("id", "version", "name", "author", "description"):
            if str(mf.get(field, "")).strip() != str(entry.get(field, "")).strip():
                raise ValueError(
                    f"{entry['id']}: manifest.json field '{field}' ({mf.get(field)!r}) "
                    f"does not match registry entry ({entry.get(field)!r})"
                )
        if str(mf.get("nameEn", mf["name"])).strip() != str(entry.get("nameEn", entry["name"])).strip():
            raise ValueError(f"{entry['id']}: manifest.json 'nameEn' does not match registry entry")
        if str(mf.get("descriptionEn", mf.get("description", ""))).strip() != str(
            entry.get("descriptionEn", entry.get("description", ""))
        ).strip():
            raise ValueError(f"{entry['id']}: manifest.json 'descriptionEn' does not match registry entry")
        if int(mf.get("bridgeVersion", 1)) != int(entry["bridgeVersion"]):
            raise ValueError(f"{entry['id']}: manifest.json 'bridgeVersion' mismatch")
        if str(mf.get("platform", "multi")).strip().lower() != entry["platform"]:
            raise ValueError(f"{entry['id']}: manifest.json 'platform' mismatch")

        perms = mf.get("permissions", [])
        if not isinstance(perms, list) or any(p not in ALLOWED_PERMS for p in perms):
            raise ValueError(f"{entry['id']}: invalid permissions {perms}")

        entry_rel = str(mf.get("entry", "index.html")).strip()
        if not entry_rel or entry_rel.startswith("/") or ".." in Path(entry_rel).parts:
            raise ValueError(f"{entry['id']}: unsafe manifest entry '{entry_rel}'")
        if entry_rel not in names:
            raise ValueError(f"{entry['id']}: manifest entry '{entry_rel}' missing inside zip")

        # Cross-verify optional thumbnail inside zip and remote thumbnailUrl
        thumb_rel = str(mf.get("thumbnail", "")).strip()
        thumb_url = entry.get("thumbnailUrl", "").strip()
        has_thumb = False
        if thumb_rel:
            if thumb_rel.startswith("/") or thumb_rel.startswith("\\") or ".." in Path(thumb_rel).parts:
                raise ValueError(f"{entry['id']}: unsafe manifest thumbnail '{thumb_rel}'")
            ext = Path(thumb_rel).suffix.lower()
            if ext not in ALLOWED_THUMB_EXTS:
                raise ValueError(f"{entry['id']}: unsupported manifest thumbnail ext '{ext}'")
            if thumb_rel not in names:
                raise ValueError(f"{entry['id']}: manifest thumbnail '{thumb_rel}' missing inside zip")
            zip_thumb_bytes = zf.read(thumb_rel)
            if len(zip_thumb_bytes) == 0 or len(zip_thumb_bytes) > MAX_THUMB_BYTES:
                raise ValueError(f"{entry['id']}: thumbnail inside zip exceeds {MAX_THUMB_BYTES} bytes")
            if not is_valid_image_bytes(zip_thumb_bytes, ext):
                raise ValueError(f"{entry['id']}: invalid image bytes for '{thumb_rel}'")
            if thumb_url:
                remote_thumb = download_bytes(thumb_url, MAX_THUMB_BYTES)
                if remote_thumb != zip_thumb_bytes:
                    raise ValueError(f"{entry['id']}: remote thumbnailUrl does not match '{thumb_rel}' inside zip")
                has_thumb = True
        elif thumb_url:
            raise ValueError(f"{entry['id']}: registry declares thumbnailUrl, but manifest.json has no 'thumbnail'")

        # Validate inline JS syntax if entry is HTML and node is available
        if Path(entry_rel).suffix.lower() in {".html", ".htm"}:
            html = zf.read(entry_rel).decode("utf-8")
            for idx, m in enumerate(re.finditer(r"<script(?:\s+[^>]*)?>([\s\S]*?)</script>", html, re.I)):
                code = m.group(1).strip()
                if not code:
                    continue
                try:
                    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
                        tf.write(code)
                        tf_path = tf.name
                    res = subprocess.run(["node", "--check", tf_path], capture_output=True, text=True)
                    os.unlink(tf_path)
                    if res.returncode != 0:
                        raise ValueError(f"{entry['id']}: JS syntax error in {entry_rel} script #{idx + 1}:\n{res.stderr}")
                except FileNotFoundError:
                    break

        return {
            "id": entry["id"],
            "version": entry["version"],
            "repo": entry["repo"],
            "author": entry.get("author", ""),
            "platform": entry["platform"],
            "permissions": perms,
            "sizeBytes": actual_size,
            "sha256": actual_sha,
            "hasThumb": has_thumb,
            "fileCount": len([n for n in names if not n.endswith("/")]),
        }


def build_index_payload(all_entries: list[dict]) -> str:
    plugins = []
    for e in sorted(all_entries, key=lambda x: x["id"]):
        item = {
            "id": e["id"],
            "name": e["name"],
            "nameEn": e.get("nameEn", e["name"]),
            "version": e["version"],
            "bridgeVersion": int(e.get("bridgeVersion", 1)),
            "platform": e["platform"],
            "author": e.get("author", ""),
            "repo": e["repo"],
            "description": e.get("description", ""),
            "descriptionEn": e.get("descriptionEn", e.get("description", "")),
            "downloadUrl": e["downloadUrl"],
            "sha256": e["sha256"],
            "sizeBytes": int(e["sizeBytes"]),
        }
        if e.get("thumbnailUrl"):
            item["thumbnailUrl"] = e["thumbnailUrl"]
        plugins.append(item)
    catalog = {
        "schemaVersion": 1,
        "plugins": plugins,
    }
    return json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"


def write_summary(summary_path: Path, results: list[dict]) -> None:
    lines = [
        "## Muse Plugin Registry Audit Summary",
        "",
        "| Plugin ID | Version | Platform | Thumb | Author | Repo | Permissions | Size | SHA-256 (prefix) | Status |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        perms = ", ".join(f"`{p}`" for p in r["permissions"]) if r["permissions"] else "_none_"
        repo_link = f"[{r['repo']}](https://github.com/{r['repo']}/releases/tag/v{r['version']})"
        thumb_flag = "YES" if r.get("hasThumb") else "—"
        lines.append(
            f"| `{r['id']}` | `{r['version']}` | `{r['platform']}` | {thumb_flag} | `{r['author']}` | {repo_link} "
            f"| {perms} | {r['sizeBytes']:,} B ({r['fileCount']} files) | `{r['sha256'][:12]}…` | PASS |"
        )
    lines.append("")
    with summary_path.open("a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Muse Plugin Registry and generate index.json.")
    parser.add_argument("--files", nargs="*", help="Specific registry/*.json files to verify remotely")
    parser.add_argument("--verify-remote", action="store_true", help="Download release zips and verify SHA-256/manifest/JS")
    parser.add_argument("--build", action="store_true", help="Write index.json from all registry/*.json files")
    parser.add_argument("--check-index", action="store_true", help="Check that index.json matches registry/*.json")
    parser.add_argument("--summary-md", default="", help="Append Markdown audit table to file")
    args = parser.parse_args()

    if not REGISTRY_DIR.is_dir():
        print(f"Missing registry directory: {REGISTRY_DIR}", file=sys.stderr)
        return 1

    all_paths = sorted(REGISTRY_DIR.glob("*.json"))
    if not all_paths:
        print("No registry/*.json files found.", file=sys.stderr)
        return 1

    all_entries = [validate_entry_schema(p) for p in all_paths]
    seen_ids = set()
    for e in all_entries:
        if e["id"] in seen_ids:
            raise ValueError(f"Duplicate plugin id '{e['id']}'")
        seen_ids.add(e["id"])

    if args.verify_remote:
        if args.files:
            target_paths = [Path(f) if Path(f).is_absolute() else (ROOT / f) for f in args.files]
            target_entries = [validate_entry_schema(p) for p in target_paths]
        else:
            target_entries = all_entries

        audit_results = []
        for entry in target_entries:
            info = verify_remote_zip(entry)
            audit_results.append(info)
            print(
                f"VERIFIED {info['id']} v{info['version']}: "
                f"{info['sizeBytes']} bytes, thumb={info['hasThumb']}, sha256={info['sha256'][:16]}…"
            )
        if args.summary_md and audit_results:
            write_summary(Path(args.summary_md), audit_results)

    rendered = build_index_payload(all_entries)
    if args.check_index:
        if not INDEX_PATH.is_file() or INDEX_PATH.read_text(encoding="utf-8") != rendered:
            print("ERROR: index.json is out of date with registry/*.json", file=sys.stderr)
            return 1
        print(f"OK: index.json matches {len(all_entries)} registry entry(ies).")

    if args.build:
        INDEX_PATH.write_text(rendered, encoding="utf-8")
        print(f"Built {INDEX_PATH} with {len(all_entries)} plugin(s).")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
