"""Deterministic 1.44 MB FAT12 floppy disk image builder and independent verifier.

Creates a standard 2,880-sector (1,474,560-byte) FAT12 image holding one file
(by default MONSTER.HTM) with fixed timestamps, volume ID, and no boot code.
Usable data capacity: 2,847 sectors = 1,457,664 bytes.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from typing import Tuple

SECTOR_SIZE = 512
TOTAL_SECTORS = 2880
IMAGE_SIZE = TOTAL_SECTORS * SECTOR_SIZE  # 1,474,560 bytes
RESERVED_SECTORS = 1
NUM_FATS = 2
SECTORS_PER_FAT = 9
ROOT_ENTRIES = 224
ROOT_DIR_SECTORS = (ROOT_ENTRIES * 32) // SECTOR_SIZE  # 14 sectors
DATA_START_SECTOR = RESERVED_SECTORS + NUM_FATS * SECTORS_PER_FAT + ROOT_DIR_SECTORS  # 33
DATA_SECTORS = TOTAL_SECTORS - DATA_START_SECTOR  # 2,847 sectors
MAX_FILE_BYTES = DATA_SECTORS * SECTOR_SIZE  # 1,457,664 bytes
MEDIA_DESCRIPTOR = 0xF0

# Fixed reproducible metadata: 2027-01-01 20:30:00
DEFAULT_VOLUME_LABEL = "MONSTERDISK"
DEFAULT_VOLUME_ID = 0x20270101
DEFAULT_DOS_DATE = ((2027 - 1980) << 9) | (1 << 5) | 1
DEFAULT_DOS_TIME = (20 << 11) | (30 << 5) | 0


def format_83_name(filename: str) -> bytes:
    """Convert an 8.3 ASCII filename (e.g. MONSTER.HTM) into an 11-byte FAT name."""
    if "." in filename:
        base, ext = filename.split(".", 1)
    else:
        base, ext = filename, ""
    base = base.upper()
    ext = ext.upper()
    if not (1 <= len(base) <= 8) or len(ext) > 3:
        raise ValueError(f"Filename must fit 8.3 format: {filename!r}")
    valid = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")
    if not set(base).issubset(valid) or not set(ext).issubset(valid):
        raise ValueError(f"Invalid characters in 8.3 filename: {filename!r}")
    return (base.ljust(8) + ext.ljust(3)).encode("ascii")


def _set_fat12_entry(fat: bytearray, cluster: int, value: int) -> None:
    offset = (cluster * 3) // 2
    value &= 0xFFF
    if cluster % 2 == 0:
        fat[offset] = value & 0xFF
        fat[offset + 1] = (fat[offset + 1] & 0xF0) | ((value >> 8) & 0x0F)
    else:
        fat[offset] = (fat[offset] & 0x0F) | ((value & 0x0F) << 4)
        fat[offset + 1] = (value >> 4) & 0xFF


def _get_fat12_entry(fat: bytes, cluster: int) -> int:
    offset = (cluster * 3) // 2
    if cluster % 2 == 0:
        return fat[offset] | ((fat[offset + 1] & 0x0F) << 8)
    return ((fat[offset] >> 4) & 0x0F) | (fat[offset + 1] << 4)


def build_fat12_image(
    file_bytes: bytes,
    filename: str = "MONSTER.HTM",
    volume_label: str = DEFAULT_VOLUME_LABEL,
    volume_id: int = DEFAULT_VOLUME_ID,
    dos_date: int = DEFAULT_DOS_DATE,
    dos_time: int = DEFAULT_DOS_TIME,
) -> bytes:
    """Build a deterministic 1,474,560-byte FAT12 image containing one file."""
    size = len(file_bytes)
    if size <= 0:
        raise ValueError("File payload cannot be empty.")
    clusters_needed = math.ceil(size / SECTOR_SIZE)
    if size > MAX_FILE_BYTES or clusters_needed > DATA_SECTORS:
        raise ValueError(
            f"Payload overflow: {size} bytes ({clusters_needed} clusters) exceeds "
            f"FAT12 capacity of {MAX_FILE_BYTES} bytes ({DATA_SECTORS} clusters)."
        )

    name_83 = format_83_name(filename)
    label_11 = volume_label.upper().ljust(11)[:11].encode("ascii")

    img = bytearray(IMAGE_SIZE)

    # Sector 0: BIOS Parameter Block (no boot code)
    boot = bytearray(SECTOR_SIZE)
    boot[0:3] = b"\xEB\x3C\x90"
    boot[3:11] = b"KANTIFLP"
    struct.pack_into("<H", boot, 11, SECTOR_SIZE)
    boot[13] = 1  # sectors per cluster
    struct.pack_into("<H", boot, 14, RESERVED_SECTORS)
    boot[16] = NUM_FATS
    struct.pack_into("<H", boot, 17, ROOT_ENTRIES)
    struct.pack_into("<H", boot, 19, TOTAL_SECTORS)
    boot[21] = MEDIA_DESCRIPTOR
    struct.pack_into("<H", boot, 22, SECTORS_PER_FAT)
    struct.pack_into("<H", boot, 24, 18)  # sectors per track
    struct.pack_into("<H", boot, 26, 2)  # heads
    struct.pack_into("<I", boot, 28, 0)  # hidden sectors
    struct.pack_into("<I", boot, 32, 0)  # large total sectors
    boot[36] = 0x00  # drive number
    boot[37] = 0x00  # reserved
    boot[38] = 0x29  # extended boot signature
    struct.pack_into("<I", boot, 39, volume_id)
    boot[43:54] = label_11
    boot[54:62] = b"FAT12   "
    # Boot code area (bytes 62..509) stays zeroed (no boot code)
    boot[510:512] = b"\x55\xAA"
    img[0:SECTOR_SIZE] = boot

    # FAT1 and FAT2 (9 sectors each)
    fat = bytearray(SECTORS_PER_FAT * SECTOR_SIZE)
    fat[0] = MEDIA_DESCRIPTOR
    fat[1] = 0xFF
    fat[2] = 0xFF
    for i in range(clusters_needed):
        cluster = 2 + i
        nxt = cluster + 1 if i + 1 < clusters_needed else 0xFFF
        _set_fat12_entry(fat, cluster, nxt)

    fat1_start = RESERVED_SECTORS * SECTOR_SIZE
    fat2_start = fat1_start + len(fat)
    img[fat1_start : fat1_start + len(fat)] = fat
    img[fat2_start : fat2_start + len(fat)] = fat

    # Root directory (sectors 19..32)
    root_start = (RESERVED_SECTORS + NUM_FATS * SECTORS_PER_FAT) * SECTOR_SIZE
    # Entry 0: Volume label
    vol_entry = bytearray(32)
    vol_entry[0:11] = label_11
    vol_entry[11] = 0x08  # volume label attribute
    struct.pack_into("<H", vol_entry, 22, dos_time)
    struct.pack_into("<H", vol_entry, 24, dos_date)
    img[root_start : root_start + 32] = vol_entry

    # Entry 1: The file
    file_entry = bytearray(32)
    file_entry[0:11] = name_83
    file_entry[11] = 0x20  # archive attribute
    struct.pack_into("<H", file_entry, 14, dos_time)  # creation time
    struct.pack_into("<H", file_entry, 16, dos_date)  # creation date
    struct.pack_into("<H", file_entry, 18, dos_date)  # last access date
    struct.pack_into("<H", file_entry, 22, dos_time)  # write time
    struct.pack_into("<H", file_entry, 24, dos_date)  # write date
    struct.pack_into("<H", file_entry, 26, 2)  # first cluster
    struct.pack_into("<I", file_entry, 28, size)
    img[root_start + 32 : root_start + 64] = file_entry

    # Data area (starting at sector 33 = cluster 2)
    data_start = DATA_START_SECTOR * SECTOR_SIZE
    img[data_start : data_start + size] = file_bytes

    return bytes(img)


@dataclass(frozen=True)
class ExtractedFile:
    filename: str
    volume_label: str
    volume_id: int
    size: int
    clusters: int
    free_clusters: int
    data: bytes


def extract_and_verify_fat12(
    img_bytes: bytes,
    expected_filename: str = "MONSTER.HTM",
) -> ExtractedFile:
    """Independently parse BPB, FAT1/FAT2, root directory, and cluster chain."""
    if len(img_bytes) != IMAGE_SIZE:
        raise ValueError(f"Expected {IMAGE_SIZE} bytes, got {len(img_bytes)}")

    # Verify BPB
    bps, spc, rsv, nfats, root_ent, tot_sec, media, spf = struct.unpack_from("<HBHBHHBH", img_bytes, 11)
    if (bps, spc, rsv, nfats, root_ent, tot_sec, media, spf) != (
        SECTOR_SIZE,
        1,
        RESERVED_SECTORS,
        NUM_FATS,
        ROOT_ENTRIES,
        TOTAL_SECTORS,
        MEDIA_DESCRIPTOR,
        SECTORS_PER_FAT,
    ):
        raise ValueError(f"Unexpected BPB geometry: {(bps, spc, rsv, nfats, root_ent, tot_sec, media, spf)}")
    if img_bytes[510:512] != b"\x55\xAA":
        raise ValueError("Missing boot sector signature 0x55AA")
    if any(img_bytes[62:510]):
        raise ValueError("Unexpected non-zero boot code in sector 0")

    vol_id = struct.unpack_from("<I", img_bytes, 39)[0]
    bpb_label = img_bytes[43:54].decode("ascii").rstrip()

    # Verify FAT1 == FAT2
    fat_bytes = spf * bps
    fat1_off = rsv * bps
    fat2_off = fat1_off + fat_bytes
    fat1 = img_bytes[fat1_off : fat1_off + fat_bytes]
    fat2 = img_bytes[fat2_off : fat2_off + fat_bytes]
    if fat1 != fat2:
        raise ValueError("FAT1 and FAT2 do not match")
    if fat1[0:3] != bytes([MEDIA_DESCRIPTOR, 0xFF, 0xFF]):
        raise ValueError("Invalid FAT media header")

    # Parse root directory
    root_off = fat2_off + fat_bytes
    root_size = root_ent * 32
    files: list[Tuple[str, int, int]] = []
    vol_label = bpb_label
    for i in range(root_ent):
        entry = img_bytes[root_off + i * 32 : root_off + (i + 1) * 32]
        first = entry[0]
        if first == 0x00:
            break
        if first == 0xE5:
            continue
        attr = entry[11]
        if attr == 0x0F:
            raise ValueError("Unexpected LFN entry in FAT12 root directory")
        if attr & 0x08:
            vol_label = entry[0:11].decode("ascii").rstrip()
            continue
        if attr & 0x10:
            raise ValueError("Unexpected subdirectory in root")
        base = entry[0:8].decode("ascii").rstrip()
        ext = entry[8:11].decode("ascii").rstrip()
        fname = f"{base}.{ext}" if ext else base
        start_cluster = struct.unpack_from("<H", entry, 26)[0]
        file_size = struct.unpack_from("<I", entry, 28)[0]
        files.append((fname, start_cluster, file_size))

    if len(files) != 1:
        raise ValueError(f"Expected exactly 1 file in root directory, found {len(files)}: {files}")
    fname, start_cluster, file_size = files[0]
    if fname != expected_filename.upper():
        raise ValueError(f"Expected {expected_filename.upper()}, found {fname}")
    if file_size == 0 or file_size > MAX_FILE_BYTES:
        raise ValueError(f"Invalid file size in directory entry: {file_size}")

    # Follow FAT12 cluster chain
    max_cluster = 2 + DATA_SECTORS - 1
    expected_clusters = math.ceil(file_size / bps)
    visited = set()
    chain = []
    cur = start_cluster
    while True:
        if cur < 2 or cur > max_cluster:
            raise ValueError(f"Cluster out of range in FAT chain: {cur}")
        if cur in visited:
            raise ValueError(f"Cycle detected in FAT chain at cluster {cur}")
        visited.add(cur)
        chain.append(cur)
        nxt = _get_fat12_entry(fat1, cur)
        if nxt >= 0xFF8:
            break
        if nxt == 0x000 or (0xFF0 <= nxt <= 0xFF7):
            raise ValueError(f"Broken or bad cluster entry {nxt:#x} at cluster {cur}")
        cur = nxt

    if len(chain) != expected_clusters:
        raise ValueError(f"Cluster chain length {len(chain)} != expected {expected_clusters}")

    # Ensure no orphaned allocated clusters
    for cl in range(2, max_cluster + 1):
        if cl not in visited:
            val = _get_fat12_entry(fat1, cl)
            if val != 0x000:
                raise ValueError(f"Orphaned non-zero FAT entry {val:#x} at cluster {cl}")

    # Extract payload bytes
    data_off = root_off + root_size
    out = bytearray()
    for cl in chain:
        sec_off = data_off + (cl - 2) * bps
        out.extend(img_bytes[sec_off : sec_off + bps])
    payload = bytes(out[:file_size])

    return ExtractedFile(
        filename=fname,
        volume_label=vol_label,
        volume_id=vol_id,
        size=file_size,
        clusters=len(chain),
        free_clusters=DATA_SECTORS - len(chain),
        data=payload,
    )
