"""Build the patched AdalFlow wheel for CVE-2025-69872 (requires wheel 0.45.1)."""

import hashlib
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlretrieve


UPSTREAM = "adalflow-1.1.4-py3-none-any.whl"
UPSTREAM_URL = (
    "https://files.pythonhosted.org/packages/04/a6/"
    "8d90616dfeb479c3c17c2fefab2937477b3b345815b5c0e992fcb9408ee0/"
    + UPSTREAM
)
UPSTREAM_SHA256 = "d14e8c1cfab739c92cc72c7d648bfe25bf34001e6e837be85d694a0d1e7e789e"
PATCHED_VERSION = "1.1.4+deepwiki.1"
VENDOR_DIR = Path(__file__).resolve().parent


def build():
    with TemporaryDirectory() as work_dir:
        work = Path(work_dir)
        original = work / UPSTREAM
        urlretrieve(UPSTREAM_URL, original)
        if hashlib.sha256(original.read_bytes()).hexdigest() != UPSTREAM_SHA256:
            raise ValueError("AdalFlow wheel checksum mismatch")

        subprocess.run(
            [sys.executable, "-m", "wheel", "unpack", str(original), "-d", str(work)],
            check=True,
        )
        package = work / "adalflow-1.1.4"
        cache_module = package / "adalflow" / "utils" / "cache.py"
        cache_module.write_bytes((VENDOR_DIR / "adalflow_cache.py").read_bytes())

        dist_info = package / "adalflow-1.1.4.dist-info"
        metadata_path = dist_info / "METADATA"
        metadata = metadata_path.read_bytes()
        dependency = b"Requires-Dist: diskcache (>=5.6.3,<6.0.0)\n"
        version = b"\nVersion: 1.1.4\n"
        if metadata.count(dependency) != 1 or metadata.count(version) != 1:
            raise ValueError("Unexpected upstream AdalFlow metadata")
        metadata = metadata.replace(dependency, b"")
        metadata = metadata.replace(version, f"\nVersion: {PATCHED_VERSION}\n".encode())
        metadata_path.write_bytes(metadata)
        dist_info.rename(package / f"adalflow-{PATCHED_VERSION}.dist-info")

        subprocess.run(
            [sys.executable, "-m", "wheel", "pack", str(package), "-d", str(VENDOR_DIR)],
            check=True,
            env={**os.environ, "SOURCE_DATE_EPOCH": "315532800"},
        )


if __name__ == "__main__":
    build()
