"""Fail closed on prohibited material in the public DeepWiki container."""
import json
import re
import sys
import tarfile
from pathlib import PurePosixPath

CREDENTIAL_ENV = re.compile(r"(?:KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL)$", re.I)
ALLOWED_SYSTEM_ENV = {"GPG_KEY"}
CREDENTIAL_BYTES = re.compile(
    rb"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|"
    rb"(?<![A-Za-z0-9_])(?:gh[pousr]_[A-Za-z0-9]{30,}|"
    rb"github_pat_[A-Za-z0-9_]{45,}|sk-(?:or-v1-|proj-|ant-api\d+-)[A-Za-z0-9_-]{25,}|"
    rb"AIza[A-Za-z0-9_-]{35}|xox[baprs]-[A-Za-z0-9-]{18,}|"
    rb"hf_[A-Za-z0-9]{28,}|ptr_[A-Za-z0-9_-]{25,})(?![A-Za-z0-9_])"
)
PRIVATE_DOCLING = re.compile(
    rb"https?://(?:192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
    rb"172\.(?:1[6-9]|2[0-9]|3[01])\.\d{1,3}\.\d{1,3}):5001\b"
)
TEXT_EXTENSIONS = {".py", ".js", ".mjs", ".cjs", ".json", ".md", ".yaml", ".yml", ".toml", ".sh", ".html"}


def check_config(stream):
    for binding in json.load(stream):
        key, sep, value = binding.partition("=")
        if sep and value and CREDENTIAL_ENV.search(key) and key not in ALLOWED_SYSTEM_ENV:
            raise SystemExit(f"Prohibited credential environment value: {key}")
    print("Image environment contains no unexpected credential fields.")


def check_filesystem(stream):
    saw_license = False
    with tarfile.open(fileobj=stream, mode="r|*") as archive:
        for item in archive:
            path = PurePosixPath(item.name)
            if path == PurePosixPath("usr/share/licenses/deepwiki-open/LICENSE"):
                saw_license = item.isfile() and item.size > 0
            if not path.parts or path.parts[0] != "app":
                continue
            if {".git", ".github"}.intersection(path.parts):
                raise SystemExit(f"Prohibited source metadata: {path}")
            if path.name.startswith(".env"):
                if not (path == PurePosixPath("app/.env") and item.isfile() and item.size == 0):
                    raise SystemExit(f"Prohibited environment file: {path}")
            if path.suffix.lower() in {".pem", ".key", ".bak"}:
                raise SystemExit(f"Prohibited private or backup file type: {path}")
            if not item.isfile() or "node_modules" in path.parts:
                continue
            if path.suffix.lower() not in TEXT_EXTENSIONS:
                continue
            source = archive.extractfile(item)
            remaining = b""
            while chunk := source.read(1024 * 1024):
                data = remaining + chunk
                if CREDENTIAL_BYTES.search(data) or PRIVATE_DOCLING.search(data):
                    raise SystemExit(f"Prohibited credential or private endpoint pattern: {path}")
                remaining = data[-512:]
    if not saw_license:
        raise SystemExit("DeepWiki MIT license missing from final image")
    print("Image filesystem checks passed; included license and no prohibited application material.")


if __name__ == "__main__":
    {"config": check_config, "filesystem": check_filesystem}[sys.argv[1]](sys.stdin.buffer)
