"""Parse public domain book texts into structured sections and sentence-aligned passages.

Preserves complete narrative text independently of speech normalization.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Dict, List, Tuple

ABBREV_RE = re.compile(
    r"\b(?:Mr|Mrs|Ms|Dr|St|Prof|Rev|Capt|Col|Gen|Sgt|Lt|Hon|No|Dec|Nov|Oct|Sept|Aug|Feb|Jan|etc|viz|vol|ch|p|pp|M\.D|D\.C\.L|L\.L\.D|F\.R\.S)\.$",
    re.I,
)

# Must match the JS splitPassages() function in reader.html identically.
def split_passages(section_text: str) -> List[str]:
    """Split a section's narrative text into sentence-boundary passages."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", section_text.strip()) if p.strip()]
    passages: List[str] = []

    for para in paragraphs:
        # Collapse single line wraps inside a paragraph
        clean = re.sub(r"\s+", " ", para).strip()
        if not clean:
            continue

        # Split into sentences at [.!?] followed by optional closing quote/paren and whitespace
        # while avoiding splits after common abbreviations like Mr., Dr., St.
        sents: List[str] = []
        start = 0
        for m in re.finditer(r'([.!?]+(?:["\'\u201d\u2019\)\]]*))(?:\s+|$)', clean):
            end = m.end(1)
            candidate = clean[start:end].strip()
            # Check for abbreviation at end of candidate (ignoring quotes)
            tail = candidate.rstrip('"\'\u201d\u2019)]')
            if ABBREV_RE.search(tail) and m.end() < len(clean):
                continue
            # Also don't split inside ellipsis followed by lowercase
            if tail.endswith("...") and m.end() < len(clean) and clean[m.end()].islower():
                continue
            sents.append(candidate)
            start = m.end()
        if start < len(clean):
            rem = clean[start:].strip()
            if rem:
                sents.append(rem)

        # Group or sub-split sentences so each passage is crisp for Kanti Tiny (~1-2 sentences, <=220 chars)
        # Never merge across a sentence that is already >= 75 chars, so dramatic sentences stay intact at passage start.
        buf = ""
        for sent in sents:
            if not sent:
                continue
            # If single sentence is very long (>260 chars), flush buffer then split on clause boundaries
            if len(sent) > 260:
                if buf:
                    passages.append(buf)
                    buf = ""
                for chunk in _split_long_sentence(sent, max_len=240):
                    passages.append(chunk)
                continue

            if not buf:
                buf = sent
            elif len(buf) < 72 and len(buf) + 1 + len(sent) <= 185:
                buf = buf + " " + sent
            else:
                passages.append(buf)
                buf = sent
        if buf:
            passages.append(buf)

    # Filter out purely decorative dividers like "* * * * *" that contain no alphanumeric characters
    out = [p for p in passages if re.search(r"[A-Za-z0-9]", p)]
    return out


def _split_long_sentence(sent: str, max_len: int = 240) -> List[str]:
    parts: List[str] = []
    rest = sent.strip()
    while len(rest) > max_len:
        window = rest[:max_len]
        # Prefer splitting after ; or : or -- or em-dash, then comma, then space
        cut = -1
        for sep in ["; ", ": ", "--", "\u2014", ", "]:
            idx = window.rfind(sep)
            if idx >= 70:
                cut = idx + len(sep)
                break
        if cut == -1:
            idx = window.rfind(" ")
            cut = idx if idx >= 40 else max_len
        head = rest[:cut].strip()
        if head:
            parts.append(head)
        rest = rest[cut:].strip()
    if rest:
        parts.append(rest)
    return parts


def normalize_for_speech(text: str) -> str:
    """Prepare a passage for Kanti Tiny 1.0.1 synthesis without altering displayed text."""
    s = text
    # Strip italic underscores around words (_word_ -> word)
    s = re.sub(r"_([^_]+)_", r"\1", s)
    s = s.replace("\u2018", "'").replace("\u2019", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    # Replace double hyphens and em/en dashes with comma pause
    s = s.replace(":--", ": ").replace("--", ", ")
    s = s.replace("\u2014", ", ").replace("\u2013", ", ")
    # Old ligatures
    s = s.replace("\u00e6", "ae").replace("\u00c6", "Ae")
    s = s.replace("\u0153", "oe").replace("\u0152", "Oe")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _reflow_paragraphs(lines: List[str]) -> str:
    """Join wrapped lines inside paragraphs while preserving blank-line paragraph breaks."""
    paras: List[str] = []
    cur: List[str] = []
    for raw in lines:
        line = raw.strip()
        if not line:
            if cur:
                paras.append(" ".join(cur))
                cur = []
        else:
            # Skip decorative star lines
            if re.fullmatch(r"[\*\s\-]+", line):
                if cur:
                    paras.append(" ".join(cur))
                    cur = []
                continue
            cur.append(line)
    if cur:
        paras.append(" ".join(cur))
    return "\n\n".join(paras)


def verify_sha256(path: Path, expected_sha256: str) -> None:
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != expected_sha256:
        raise ValueError(
            f"Source hash mismatch for {path.name}: got {actual}, expected {expected_sha256}. "
            "Refusing to pack altered source pending review."
        )


def parse_dracula(path: Path, expected_sha256: str) -> List[Tuple[str, str]]:
    verify_sha256(path, expected_sha256)
    lines = path.read_text(encoding="utf-8-sig").splitlines()

    # Extract TOC titles for clean section labels (lines 43..69)
    toc_titles: Dict[str, str] = {}
    for i in range(38, 75):
        m = re.match(r"^(CHAPTER [IVXLCDM]+)\.\s*(.+)$", lines[i].strip())
        if m:
            chap_key = m.group(1)
            sub = m.group(2).replace("\u2014", " - ").replace("\u2019", "'")
            toc_titles[chap_key] = f"Chapter {chap_key.split()[1]}. {sub}"

    # Find actual body start (CHAPTER I after TOC, line ~90)
    body_start = next(i for i in range(75, len(lines)) if lines[i].strip() == "CHAPTER I")
    # Find THE END (before publisher adverts, line ~15410)
    end_idx = next(i for i in range(body_start, len(lines)) if lines[i].strip() == "THE END")

    body_lines = lines[body_start : end_idx + 1]

    # Locate section headers: CHAPTER I..XXVII and NOTE
    markers: List[Tuple[int, str]] = []
    for idx, line in enumerate(body_lines):
        s = line.strip()
        if re.fullmatch(r"CHAPTER [IVXLCDM]+", s):
            label = toc_titles.get(s, s.title())
            markers.append((idx, label))
        elif s == "NOTE" and idx > len(body_lines) - 80:
            markers.append((idx, "Closing Note"))

    assert len(markers) == 28, f"Expected 27 chapters + Closing Note in Dracula, found {len(markers)}"

    sections: List[Tuple[str, str]] = []
    for k, (start_i, label) in enumerate(markers):
        end_i = markers[k + 1][0] if k + 1 < len(markers) else len(body_lines)
        content_lines = body_lines[start_i + 1 : end_i]
        text = _reflow_paragraphs(content_lines)
        assert "gutenberg" not in text.lower(), f"Provider mention leaked in Dracula {label}"
        sections.append((label, text))

    assert "THE END" in sections[-1][1], "Dracula closing note missing THE END"
    return sections


def parse_frankenstein(path: Path, expected_sha256: str) -> List[Tuple[str, str]]:
    verify_sha256(path, expected_sha256)
    lines = path.read_text(encoding="utf-8-sig").splitlines()

    # Body starts at second occurrence of "Letter 1" (after CONTENTS)
    first_l1 = next(i for i, l in enumerate(lines) if l.strip() == "Letter 1")
    body_start = next(i for i in range(first_l1 + 1, len(lines)) if lines[i].strip() == "Letter 1")
    end_idx = next(i for i in range(body_start, len(lines)) if "*** END" in lines[i])

    body_lines = lines[body_start:end_idx]

    markers: List[Tuple[int, str]] = []
    for idx, line in enumerate(body_lines):
        s = line.strip()
        if re.fullmatch(r"Letter [1-4]", s) or re.fullmatch(r"Chapter \d+", s):
            markers.append((idx, s))
        elif s == "Walton, _in continuation._":
            markers.append((idx, "Walton, in continuation."))

    assert len(markers) == 29, f"Expected 4 Letters + 24 Chapters + Continuation in Frankenstein, found {len(markers)}"

    sections: List[Tuple[str, str]] = []
    for k, (start_i, label) in enumerate(markers):
        end_i = markers[k + 1][0] if k + 1 < len(markers) else len(body_lines)
        content_lines = body_lines[start_i + 1 : end_i]
        text = _reflow_paragraphs(content_lines)
        assert "gutenberg" not in text.lower(), f"Provider mention leaked in Frankenstein {label}"
        sections.append((label, text))

    assert sections[-1][1].endswith("lost in darkness and distance."), "Frankenstein ending mismatch"
    return sections


def parse_jekyll(path: Path, expected_sha256: str) -> List[Tuple[str, str]]:
    verify_sha256(path, expected_sha256)
    lines = path.read_text(encoding="utf-8-sig").splitlines()

    expected_headings = [
        ("STORY OF THE DOOR", "Story of the Door"),
        ("SEARCH FOR MR. HYDE", "Search for Mr. Hyde"),
        ("DR. JEKYLL WAS QUITE AT EASE", "Dr. Jekyll Was Quite at Ease"),
        ("THE CAREW MURDER CASE", "The Carew Murder Case"),
        ("INCIDENT OF THE LETTER", "Incident of the Letter"),
        ("INCIDENT OF DR. LANYON", "Incident of Dr. Lanyon"),
        ("INCIDENT AT THE WINDOW", "Incident at the Window"),
        ("THE LAST NIGHT", "The Last Night"),
        ("DR. LANYON\u2019S NARRATIVE", "Dr. Lanyon's Narrative"),
        ("HENRY JEKYLL\u2019S FULL STATEMENT OF THE CASE", "Henry Jekyll's Full Statement of the Case"),
    ]

    # Skip Contents (first occurrence of STORY OF THE DOOR is in Contents)
    first_h = next(i for i, l in enumerate(lines) if l.strip() == expected_headings[0][0])
    body_start = next(i for i in range(first_h + 1, len(lines)) if lines[i].strip() == expected_headings[0][0])
    end_idx = next(i for i in range(body_start, len(lines)) if "*** END" in lines[i])

    body_lines = lines[body_start:end_idx]
    heading_map = dict(expected_headings)

    markers: List[Tuple[int, str]] = []
    for idx, line in enumerate(body_lines):
        s = line.strip()
        if s in heading_map:
            markers.append((idx, heading_map[s]))

    assert len(markers) == 10, f"Expected 10 sections in Jekyll & Hyde, found {len(markers)}"

    sections: List[Tuple[str, str]] = []
    for k, (start_i, label) in enumerate(markers):
        end_i = markers[k + 1][0] if k + 1 < len(markers) else len(body_lines)
        content_lines = body_lines[start_i + 1 : end_i]
        text = _reflow_paragraphs(content_lines)
        assert "gutenberg" not in text.lower(), f"Provider mention leaked in Jekyll {label}"
        sections.append((label, text))

    assert sections[-1][1].endswith("I bring the life of that unhappy Henry Jekyll to an end."), "Jekyll ending mismatch"
    return sections


def parse_plain_book(text: str, default_title: str) -> List[Tuple[str, str]]:
    """Generic parser for independent Disk Two UTF-8 books (splits on Chapter headings or single section)."""
    lines = text.splitlines()
    chapter_re = re.compile(r"^(?:CHAPTER\s+[IVXLCDM0-9]+|Chapter\s+\d+|Part\s+[IVXLCDM0-9]+)\b.*$")
    markers: List[Tuple[int, str]] = []
    for idx, raw in enumerate(lines):
        s = raw.strip()
        if chapter_re.match(s) and len(s) <= 80:
            # Ensure blank line before or start of file
            if idx == 0 or not lines[idx - 1].strip():
                markers.append((idx, s))

    if len(markers) >= 2:
        sections: List[Tuple[str, str]] = []
        for k, (start_i, label) in enumerate(markers):
            end_i = markers[k + 1][0] if k + 1 < len(markers) else len(lines)
            body = _reflow_paragraphs(lines[start_i + 1 : end_i])
            if body:
                sections.append((label, body))
        if sections:
            return sections

    body = _reflow_paragraphs(lines)
    if not body:
        raise ValueError(f"Empty book text for {default_title!r}")
    return [(default_title, body)]


def locate_opener(sections: List[Tuple[str, str]], section_title: str, starts_with: str) -> Tuple[int, int, str]:
    """Find the exact (section_index, passage_index, passage_text) for an opening line."""
    for s_idx, (title, body) in enumerate(sections):
        if title == section_title:
            passages = split_passages(body)
            for p_idx, p_text in enumerate(passages):
                if p_text.startswith(starts_with):
                    return s_idx, p_idx, p_text
            raise ValueError(f"Opener {starts_with!r} not found at a passage start in {section_title!r}")
    raise ValueError(f"Section {section_title!r} not found")
