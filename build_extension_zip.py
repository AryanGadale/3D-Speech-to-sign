#!/usr/bin/env python3
"""Package chrome-extension/ into asl-extension.zip with optional hosted --url override."""
import argparse
import io
import json
import os
import zipfile

EXT_DIR = "chrome-extension"
DEFAULT_URL = "http://localhost:8000"


def _rewrite_file_for_url(rel_path: str, raw: bytes, target_url: str) -> bytes:
    if not target_url or target_url == DEFAULT_URL:
        return raw
    clean_url = target_url.rstrip("/")
    if rel_path in ("content.js", "popup.js", "popup.html"):
        text = raw.decode("utf-8")
        text = text.replace(DEFAULT_URL, clean_url)
        return text.encode("utf-8")
    if rel_path == "manifest.json":
        try:
            data = json.loads(raw.decode("utf-8"))
            perms = data.get("host_permissions", [])
            hosted_perm = f"{clean_url}/*"
            if hosted_perm not in perms:
                perms.append(hosted_perm)
                data["host_permissions"] = perms
            return (json.dumps(data, indent=2) + "\n").encode("utf-8")
        except Exception:
            return raw
    return raw


def build_extension_zip_bytes(server_url: str | None = None) -> bytes:
    target_url = (server_url or "").strip().rstrip("/") or DEFAULT_URL
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(EXT_DIR):
            for fn in sorted(files):
                full_path = os.path.join(root, fn)
                rel_path = os.path.relpath(full_path, EXT_DIR).replace("\\", "/")
                with open(full_path, "rb") as f:
                    raw = f.read()
                data = _rewrite_file_for_url(rel_path, raw, target_url)
                zf.writestr(f"asl-extension/{rel_path}", data)
    return buf.getvalue()


def main():
    parser = argparse.ArgumentParser(description="Build asl-extension.zip from chrome-extension/")
    parser.add_argument("--url", default=None, help="Hosted server URL, e.g. https://your-app.onrender.com")
    parser.add_argument("--out", default="asl-extension.zip", help="Output zip path")
    args = parser.parse_args()

    payload = build_extension_zip_bytes(args.url)
    with open(args.out, "wb") as f:
        f.write(payload)
    print(f"Built {args.out} ({len(payload)} bytes) -> {args.url or DEFAULT_URL}")


if __name__ == "__main__":
    main()
