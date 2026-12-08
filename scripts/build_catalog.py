#!/usr/bin/env python3
"""
Build deterministic plugin ZIP packages and regenerate index.json for muse-launcher-plugins.

Usage:
    python3 scripts/build_catalog.py
    python3 scripts/build_catalog.py --check   # verify dist/ and index.json are up-to-date
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGINS_DIR = ROOT / "plugins"
DIST_DIR = ROOT / "dist"
INDEX_PATH = ROOT / "index.json"

REPO_SLUG = "seekstars306/muse-launcher-plugins"
DEFAULT_BRANCH = "main"
RAW_BASE = f"https://raw.githubusercontent.com/{REPO_SLUG}/{DEFAULT_BRANCH}/dist"

VALID_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,31}$")
ALLOWED_PERMS = {"muse.fuel", "storage", "tts", "stt"}
ALLOWED_PLATFORMS = {"mobile", "desktop", "multi"}
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def validate_manifest(plugin_dir: Path) -> dict:
    mf_path = plugin_dir / "manifest.json"
    if not mf_path.is_file():
        raise ValueError(f"Missing manifest.json in {plugin_dir}")
    data = json.loads(mf_path.read_text(encoding="utf-8"))

    pid = str(data.get("id", "")).strip()
    if not VALID_ID_RE.match(pid):
        raise ValueError(f"Invalid plugin id '{pid}' in {mf_path}")
    if pid != plugin_dir.name:
        raise ValueError(f"Plugin id '{pid}' must match directory name '{plugin_dir.name}'")

    name = str(data.get("name", "")).strip()
    version = str(data.get("version", "")).strip()
    entry = str(data.get("entry", "index.html")).strip()
    bridge_ver = int(data.get("bridgeVersion", 1))
    if not name or not version:
        raise ValueError(f"Missing name or version in {mf_path}")
    if bridge_ver < 1 or bridge_ver > 1:
        raise ValueError(f"Unsupported bridgeVersion {bridge_ver} in {mf_path}")
    if entry.startswith("/") or ".." in Path(entry).parts:
        raise ValueError(f"Unsafe entry path '{entry}' in {mf_path}")
    entry_file = plugin_dir / entry
    if not entry_file.is_file():
        raise ValueError(f"Entry file not found: {entry_file}")

    perms = data.get("permissions", [])
    if not isinstance(perms, list) or any(p not in ALLOWED_PERMS for p in perms):
        raise ValueError(f"Invalid permissions {perms} in {mf_path}")

    platform = str(data.get("platform", "multi")).strip().lower()
    if platform not in ALLOWED_PLATFORMS:
        raise ValueError(f"Invalid platform '{platform}' in {mf_path}; expected one of {sorted(ALLOWED_PLATFORMS)}")
    data["platform"] = platform

    # Optional inline JS syntax check if node is installed
    if entry_file.suffix.lower() in {".html", ".htm"}:
        html = entry_file.read_text(encoding="utf-8")
        m = re.search(r"<script>([\s\S]*?)</script>", html)
        if m:
            try:
                with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
                    tf.write(m.group(1))
                    tf_path = tf.name
                res = subprocess.run(["node", "--check", tf_path], capture_output=True, text=True)
                os.unlink(tf_path)
                if res.returncode != 0:
                    raise ValueError(f"JS syntax error in {entry_file}:\n{res.stderr}")
            except FileNotFoundError:
                pass  # node not installed

    return data


def pack_plugin(plugin_dir: Path, manifest: dict) -> tuple[Path, str, int]:
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    pid = manifest["id"]
    ver = manifest["version"]
    zip_name = f"{pid}-v{ver}.zip"
    zip_path = DIST_DIR / zip_name

    # Remove older zips of the same plugin id so dist/ stays clean
    for old in DIST_DIR.glob(f"{pid}-v*.zip*"):
        if old.name not in {zip_name, zip_name + ".sha256"}:
            old.unlink()

    files = sorted(
        p for p in plugin_dir.rglob("*")
        if p.is_file() and not any(part.startswith(".") for part in p.relative_to(plugin_dir).parts)
    )
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for f in files:
            arcname = f.relative_to(plugin_dir).as_posix()
            zi = zipfile.ZipInfo(arcname, date_time=FIXED_ZIP_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, f.read_bytes())

    raw = zip_path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    (DIST_DIR / f"{zip_name}.sha256").write_text(f"{sha}  {zip_name}\n", encoding="utf-8")
    return zip_path, sha, len(raw)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Muse Launcher plugin packages and catalog.")
    parser.add_argument("--check", action="store_true", help="Verify dist/ and index.json match current plugins/")
    args = parser.parse_args()

    if not PLUGINS_DIR.is_dir():
        print(f"No plugins directory found at {PLUGINS_DIR}", file=sys.stderr)
        return 1

    plugin_dirs = sorted(p for p in PLUGINS_DIR.iterdir() if p.is_dir() and not p.name.startswith("."))
    entries = []
    for pdir in plugin_dirs:
        mf = validate_manifest(pdir)
        zip_path, sha, size_bytes = pack_plugin(pdir, mf)
        entries.append({
            "id": mf["id"],
            "name": mf["name"],
            "nameEn": mf.get("nameEn", mf["name"]),
            "version": mf["version"],
            "bridgeVersion": int(mf.get("bridgeVersion", 1)),
            "platform": mf["platform"],
            "author": mf.get("author", ""),
            "description": mf.get("description", ""),
            "descriptionEn": mf.get("descriptionEn", mf.get("description", "")),
            "downloadUrl": f"{RAW_BASE}/{zip_path.name}",
            "sha256": sha,
            "sizeBytes": size_bytes,
        })
        print(f"Built {zip_path.name}: {size_bytes} bytes, sha256={sha}")

    catalog = {
        "schemaVersion": 1,
        "plugins": entries,
    }
    rendered = json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"

    if args.check:
        if not INDEX_PATH.is_file() or INDEX_PATH.read_text(encoding="utf-8") != rendered:
            print("ERROR: index.json is out of date. Run: python3 scripts/build_catalog.py", file=sys.stderr)
            return 1
        print("OK: index.json and dist/ are up to date.")
        return 0

    INDEX_PATH.write_text(rendered, encoding="utf-8")
    print(f"Updated {INDEX_PATH} ({len(entries)} plugin(s)) at {datetime.now(timezone.utc).isoformat()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
