#!/usr/bin/env python3
"""Independent CLI verifier and extractor for a 1.44 MB FAT12 talking-book floppy image."""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fat12


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify and optionally extract a 1.44 MB FAT12 image.")
    ap.add_argument("image", type=Path, help="Path to FAT12 image (e.g. MONSTER.IMG)")
    ap.add_argument("--filename", default="MONSTER.HTM", help="Expected 8.3 filename inside image")
    ap.add_argument("--compare", type=Path, default=None, help="Compare extracted file byte-for-byte with this path")
    ap.add_argument("--extract", type=Path, default=None, help="Write extracted file to this path")
    args = ap.parse_args(argv)

    img_bytes = args.image.read_bytes()
    ext = fat12.extract_and_verify_fat12(img_bytes, expected_filename=args.filename)
    img_sha = hashlib.sha256(img_bytes).hexdigest()
    htm_sha = hashlib.sha256(ext.data).hexdigest()

    if args.compare is not None:
        expected = args.compare.read_bytes()
        if ext.data != expected:
            print(f"FAIL: extracted {ext.filename} differs from {args.compare}", file=sys.stderr)
            return 1

    if args.extract is not None:
        args.extract.parent.mkdir(parents=True, exist_ok=True)
        args.extract.write_bytes(ext.data)

    print(f"OK {args.image.name}: {len(img_bytes):,} bytes (SHA-256 {img_sha})")
    print(f"  Volume:   {ext.volume_label} (ID {ext.volume_id:#010x})")
    print(f"  File:     {ext.filename} ({ext.size:,} bytes, SHA-256 {htm_sha})")
    print(f"  Clusters: {ext.clusters:,} used / 2,847 total ({ext.free_clusters:,} free, {fat12.MAX_FILE_BYTES - ext.size:,} data bytes free)")
    if args.compare is not None:
        print(f"  Compare:  byte-identical to {args.compare}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
