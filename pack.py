#!/usr/bin/env python3
"""Pack 1 to 3 public-domain English books + Kanti Tiny 1.0.1 into MONSTER.HTM and MONSTER.IMG.

Reproducible, offline-ready build with exact byte accounting and FAT12 verification.
Supports both the canonical Three Monsters edition (sources.json) and custom Disk Two manifests.
"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import sys
import tarfile
from pathlib import Path
from typing import Any, Dict, List

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import fat12
import headers
import parse_books as pb

REQUIRED_NOTICES = ("NOTICE", "LICENSE", "CMUDICT-LICENSE")
EXPECTED_NPM_SHA512_B64 = (
    "WCmJGDjwhzLkkGyDftinby3SBrrVOnK9unICn4vWX03T1megiSY6ANKGGeCt+AV2wCC4wsU/gNjpK/9f9uQgBQ=="
)


def extract_voice_runtime(npm_tarball: Path, skip_hash_check: bool = False) -> tuple[str, str, str]:
    """Read Kanti Tiny 1.0.1 JS runtime, WASM payload, and required notices from npm tarball."""
    raw = npm_tarball.read_bytes()
    sha512_b64 = base64.b64encode(hashlib.sha512(raw).digest()).decode("ascii")
    if not skip_hash_check and sha512_b64 != EXPECTED_NPM_SHA512_B64:
        raise ValueError(
            f"Unexpected kanti-tts tarball SHA-512: {sha512_b64} != {EXPECTED_NPM_SHA512_B64}"
        )

    with tarfile.open(npm_tarball, "r:gz") as tar:
        names = set(tar.getnames())
        for req in REQUIRED_NOTICES:
            if f"package/{req}" not in names:
                raise ValueError(f"Missing required notice file in voice package: package/{req}")

        def pkg(name: str) -> str:
            member = tar.extractfile(f"package/{name}")
            if member is None:
                raise ValueError(f"Missing package/{name} in {npm_tarball}")
            return member.read().decode("utf-8")

        pkg_json = json.loads(pkg("package.json"))
        version = pkg_json.get("version", "")
        if version != "1.0.1":
            raise ValueError(f"Expected kanti-tts 1.0.1, got {version!r}")

        notices = (
            "Kanti Tiny 1.0.1 (public tag v1.0.1, npm kanti-tts@1.0.1).\n"
            "Modified for local single-file offline playback and lookahead synthesis.\n\n"
            + "\n\n".join(pkg(n).strip() for n in REQUIRED_NOTICES)
        )

        voice = json.loads(pkg("voice.js").removeprefix("export default "))
        core = pkg("core.js").replace("export ", "")
        index_js = pkg("index.js")
        worker_tail = index_js.split("export const workerSource = source + ")[1].split("let workerURL")[0]
        payload = voice.split('atob("')[1].split('"')[0]
        runtime = (
            voice.replace('"' + payload + '"', "payload").replace("run(listen, send)", "run(listen, send, payload)")
        )
        worker_clean = worker_tail.strip().replace(
            "run(resolve, (v, t) => self.postMessage(v, t))",
            "run(resolve, (v, t) => self.postMessage(v, t), payload)",
        )
        audio_js = (HERE / "audio.js").read_text(encoding="utf-8")
        code = (
            runtime
            + "\n"
            + core
            + "\n"
            + audio_js.replace("WORKER_TAIL", worker_clean)
            + "\nloadVoice("
            + json.dumps(payload)
            + ")"
        )
        return code, notices, sha512_b64


def pack_books(manifest: Dict[str, Any], sources_dir: Path) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Parse, validate, and gzip-compress books listed in manifest."""
    special_parsers = {
        "dracula": pb.parse_dracula,
        "frankenstein": pb.parse_frankenstein,
        "jekyll": pb.parse_jekyll,
    }
    packed_books: List[Dict[str, Any]] = []
    accounting: List[Dict[str, Any]] = []

    for entry in manifest["books"]:
        book_id = entry["id"]
        title = entry["title"]
        author = entry["author"]
        year = entry.get("year", "")
        rights = entry.get("rights", "")
        if not rights.strip():
            raise ValueError(f"Missing rights record for book {title!r}")

        src_path = Path(entry["source_file"])
        if not src_path.is_absolute():
            src_path = sources_dir / src_path
        if not src_path.is_file():
            raise FileNotFoundError(f"Missing source text for {title!r}: {src_path}")

        expected_sha = entry.get("sha256")
        if expected_sha:
            pb.verify_sha256(src_path, expected_sha)
        actual_sha = hashlib.sha256(src_path.read_bytes()).hexdigest()

        if book_id in special_parsers and expected_sha:
            sections = special_parsers[book_id](src_path, expected_sha)
        else:
            raw_text = src_path.read_text(encoding="utf-8-sig")
            if "project gutenberg" in raw_text.lower():
                raise ValueError(
                    f"Source file {src_path.name} still contains Project Gutenberg wrapper text; "
                    "remove provider wrappers before packing."
                )
            sections = pb.parse_plain_book(raw_text, title)

        opener_cfg = entry.get("opener")
        if opener_cfg and opener_cfg.get("starts_with"):
            s_idx, p_idx, opener_text = pb.locate_opener(
                sections, opener_cfg["section_title"], opener_cfg["starts_with"]
            )
        else:
            s_idx, p_idx = 0, 0
            opener_text = pb.split_passages(sections[0][1])[0]

        raw_json = json.dumps(sections, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        gz_bytes = gzip.compress(raw_json, compresslevel=9, mtime=0)
        b64_str = base64.b64encode(gz_bytes).decode("ascii")

        total_passages = sum(len(pb.split_passages(body)) for _, body in sections)
        packed_books.append(
            {
                "id": book_id,
                "title": title,
                "author": author,
                "year": year,
                "rights": rights,
                "opener": {"section": s_idx, "passage": p_idx},
                "gz": b64_str,
            }
        )
        accounting.append(
            {
                "id": book_id,
                "title": title,
                "author": author,
                "source_sha256": actual_sha,
                "sections": len(sections),
                "passages": total_passages,
                "raw_utf8_json_bytes": len(raw_json),
                "gzip_bytes": len(gz_bytes),
                "base64_bytes": len(b64_str),
                "opener_section": s_idx,
                "opener_passage": p_idx,
                "opener_text": opener_text,
            }
        )

    return packed_books, accounting


def build_edition(
    manifest_path: Path,
    sources_dir: Path,
    npm_tarball: Path,
    art_path: Path,
    out_dir: Path,
    filename: str = "MONSTER.HTM",
    image_name: str = "MONSTER.IMG",
    volume_label: str = fat12.DEFAULT_VOLUME_LABEL,
    emit_middleware: bool = True,
) -> Dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    audio_code, notices, voice_sha512 = extract_voice_runtime(npm_tarball)
    packed_books, accounting = pack_books(manifest, sources_dir)

    art_bytes = art_path.read_bytes()
    art_ext = art_path.suffix.lower().lstrip(".")
    mime = "image/webp" if art_ext == "webp" else ("image/png" if art_ext == "png" else "image/jpeg")
    art_uri = f"data:{mime};base64," + base64.b64encode(art_bytes).decode("ascii")

    edition_payload = {
        "edition": manifest.get("edition", "custom-disk"),
        "title": manifest.get("title", "Talking Floppy"),
        "file": filename,
        "image": image_name,
        "books": packed_books,
    }
    edition_json = (
        json.dumps(edition_payload, ensure_ascii=False, separators=(",", ":"))
        .replace("<", r"\u003c")
        .replace("&", r"\u0026")
    )

    page_title = manifest.get("page_title", "Three monsters on one floppy | Kanti AI")
    page_desc = manifest.get(
        "page_desc",
        "Dracula, Frankenstein, and Dr Jekyll and Mr Hyde with an offline English narrator in one 1.44 MB floppy disk image. Runs in your browser from the disk file.",
    )
    heading = manifest.get("title", "Three monsters on one floppy")

    template = (HERE / "reader.html").read_text(encoding="utf-8")
    # Protect against stray comment closers in notices
    safe_notices = notices.replace("--", "- -")
    page = (
        template.replace("PAGE_TITLE", page_title)
        .replace("PAGE_DESC", page_desc)
        .replace("EDITION_HEADING", heading)
        .replace("DISK_ART_DATA_URI", art_uri)
        .replace("<!--CREDITS-->", f"<!--\n{safe_notices}\n-->")
        .replace("EDITION_DATA", edition_json)
        .replace("/*AUDIO*/", audio_code)
    )

    if page.count("00000000BYTES") != 1:
        raise RuntimeError(f"Expected 1 byte-count placeholder, found {page.count('00000000BYTES')}")
    html_len = len(page.encode("utf-8"))
    page = page.replace("00000000BYTES", f"{html_len:08d}BYTES", 1)
    html_bytes = page.encode("utf-8")
    assert len(html_bytes) == html_len

    # Ensure zero em dashes in outer HTML copy
    if "\u2014" in page:
        raise RuntimeError("Em dash found in rendered HTML shell")

    img_bytes = fat12.build_fat12_image(html_bytes, filename=filename, volume_label=volume_label)
    verified = fat12.extract_and_verify_fat12(img_bytes, expected_filename=filename)
    if verified.data != html_bytes:
        raise RuntimeError("Extracted FAT12 payload differs from built HTML")

    out_dir.mkdir(parents=True, exist_ok=True)
    htm_out = out_dir / filename
    img_out = out_dir / image_name
    htm_out.write_bytes(html_bytes)
    img_out.write_bytes(img_bytes)

    csp_policy = None
    if emit_middleware:
        csp_policy = headers.build_middleware(htm_out, out_dir / "_middleware.js", route="floppy")

    report = {
        "edition": edition_payload["edition"],
        "filename": filename,
        "image_name": image_name,
        "volume_label": volume_label,
        "html_bytes": len(html_bytes),
        "html_sha256": hashlib.sha256(html_bytes).hexdigest(),
        "image_bytes": len(img_bytes),
        "image_sha256": hashlib.sha256(img_bytes).hexdigest(),
        "fat12_usable_bytes": fat12.MAX_FILE_BYTES,
        "fat12_free_bytes": fat12.MAX_FILE_BYTES - len(html_bytes),
        "fat12_clusters_used": verified.clusters,
        "fat12_clusters_free": verified.free_clusters,
        "art_bytes": len(art_bytes),
        "art_data_uri_bytes": len(art_uri),
        "voice_npm_sha512_b64": voice_sha512,
        "books": accounting,
        "csp": csp_policy,
    }
    (out_dir / "accounting.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Pack books + Kanti Tiny 1.0.1 into a 1.44 MB FAT12 floppy image.")
    ap.add_argument("--manifest", type=Path, default=HERE / "sources.json")
    ap.add_argument("--sources-dir", type=Path, required=True)
    ap.add_argument("--voice-tarball", type=Path, required=True)
    ap.add_argument("--art", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--filename", default="MONSTER.HTM")
    ap.add_argument("--image-name", default="MONSTER.IMG")
    ap.add_argument("--volume-label", default=fat12.DEFAULT_VOLUME_LABEL)
    ap.add_argument("--no-middleware", action="store_true")
    args = ap.parse_args(argv)

    report = build_edition(
        manifest_path=args.manifest,
        sources_dir=args.sources_dir,
        npm_tarball=args.voice_tarball,
        art_path=args.art,
        out_dir=args.out,
        filename=args.filename,
        image_name=args.image_name,
        volume_label=args.volume_label,
        emit_middleware=not args.no_middleware,
    )
    print(
        f"Packed {report['filename']} ({report['html_bytes']:,} bytes) -> "
        f"{report['image_name']} ({report['image_bytes']:,} bytes, "
        f"{report['fat12_clusters_used']}/2847 clusters, {report['fat12_free_bytes']:,} data bytes free)"
    )
    print(f"HTML SHA-256: {report['html_sha256']}")
    print(f"IMG  SHA-256: {report['image_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
