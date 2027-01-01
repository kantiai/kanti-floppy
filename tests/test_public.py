#!/usr/bin/env python3
"""Standalone self-check for kanti-floppy (no private paths or external dependencies)."""
from __future__ import annotations
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import fat12

def main() -> int:
    img = (ROOT / "MONSTER.IMG").read_bytes()
    htm = (ROOT / "MONSTER.HTM").read_bytes()
    assert len(img) == 1_474_560, f"Unexpected image size: {len(img)}"
    ext = fat12.extract_and_verify_fat12(img, expected_filename="MONSTER.HTM")
    assert ext.data == htm, "Extracted MONSTER.HTM does not match repo MONSTER.HTM"

    # Negative check: one-byte overflow rejected
    try:
        fat12.build_fat12_image(b"x" * (fat12.MAX_FILE_BYTES + 1))
    except ValueError:
        pass
    else:
        raise AssertionError("Overflow should fail")

    print(f"kanti-floppy public self-check PASSED ({ext.size:,} bytes, {ext.clusters}/2847 clusters)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
