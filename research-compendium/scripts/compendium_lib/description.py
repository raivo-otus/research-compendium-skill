"""Read and edit the DESCRIPTION file (Debian control format, as R uses it)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .sizes import SIZES

SIZE_FIELD = "Config/compendium/size"
_FIELD_RE = re.compile(r"^([^\s:][^:]*):(.*)$")


def read_dcf(path: Path) -> Dict[str, str]:
    """Parse DESCRIPTION into an ordered dict (see :func:`parse_dcf`)."""
    return parse_dcf(Path(path).read_text())


# Encoding field values (lower case) under which R reads DESCRIPTION as latin-1.
LATIN1_ENCODINGS = ("latin1", "latin-1", "iso-8859-1")


def declares_latin1(raw: bytes) -> bool:
    """Whether the DESCRIPTION bytes declare a latin-1 Encoding field."""
    value = parse_dcf(raw.decode("latin-1")).get("Encoding", "")
    return value.strip().lower() in LATIN1_ENCODINGS


def decode_description(raw: bytes) -> str:
    """DESCRIPTION text as R reads it: latin-1 when its Encoding field says
    so, else UTF-8 (UnicodeDecodeError when the bytes are not UTF-8)."""
    return raw.decode("latin-1") if declares_latin1(raw) else raw.decode("utf-8")


def parse_dcf(text: str) -> Dict[str, str]:
    """Parse DESCRIPTION text into an ordered dict.

    A field starts on a non-indented line (``Name: value``); lines starting with
    whitespace continue it. Continuation lines are stripped of leading whitespace
    and joined with ``\\n``. A field whose first line is empty gets a value that
    starts with ``\\n``.
    """
    fields: Dict[str, str] = {}
    current: Optional[str] = None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line[0] in " \t":
            if current is not None:
                fields[current] += "\n" + line.strip()
            continue
        m = _FIELD_RE.match(line)
        if m:
            current = m.group(1).strip()
            fields[current] = m.group(2).strip()
    return fields


def _field_lines(name: str, value: str) -> List[str]:
    parts = value.split("\n")
    out = ["%s: %s" % (name, parts[0]) if parts[0] else "%s:" % name]
    out.extend("    " + p for p in parts[1:])
    return out


def write_dcf(path: Path, fields: Dict[str, str]) -> None:
    """Write fields; continuation lines are indented 4 spaces."""
    lines: List[str] = []
    for name, value in fields.items():
        lines.extend(_field_lines(name, value))
    Path(path).write_text("\n".join(lines) + "\n")


def parse_pkg_list(value: str) -> List[str]:
    """Package names from an Imports/Suggests value; drops versions and ``R``."""
    names = []
    for item in value.split(","):
        name = re.sub(r"\(.*?\)", "", item).strip()
        if name and name != "R":
            names.append(name)
    return names


def _dedupe_sorted(pkgs: Iterable[str]) -> List[str]:
    seen: Dict[str, str] = {}
    for p in pkgs:
        p = p.strip()
        if p and p not in seen:
            seen[p] = p
    return sorted(seen, key=lambda s: (s.lower(), s))


def format_pkg_field(field: str, pkgs: Iterable[str]) -> str:
    """``"Suggests:\\n    a,\\n    b"`` (sorted case-insensitively); ``""`` if empty."""
    items = _dedupe_sorted(pkgs)
    if not items:
        return ""
    return "%s:\n    %s" % (field, ",\n    ".join(items))


def _split_lines(path: Path) -> List[str]:
    return Path(path).read_text().splitlines()


def _field_span(lines: List[str], field: str):
    """(start, end) line indices of a field, end exclusive; None if absent."""
    start = None
    for i, line in enumerate(lines):
        if line and line[0] not in " \t":
            m = _FIELD_RE.match(line)
            if start is not None:
                return start, i
            if m and m.group(1).strip() == field:
                start = i
    return (start, len(lines)) if start is not None else None


def _put_lines(path: Path, field: str, new: List[str]) -> None:
    lines = _split_lines(path)
    span = _field_span(lines, field)
    if span:
        lines[span[0]:span[1]] = new
    else:
        at = _field_span(lines, SIZE_FIELD)
        pos = at[0] if at and field != SIZE_FIELD else len(lines)
        lines[pos:pos] = new
    Path(path).write_text("\n".join(lines) + "\n")


def set_field(path: Path, field: str, value: str) -> None:
    """Replace a field in place, or append it (before the size field if present)."""
    _put_lines(path, field, _field_lines(field, value))


def get_size(path: Path) -> Optional[str]:
    return read_dcf(path).get(SIZE_FIELD)


def set_size(path: Path, size: str) -> None:
    if size not in SIZES:
        raise ValueError("unknown size %r (expected one of %s)" % (size, ", ".join(SIZES)))
    set_field(path, SIZE_FIELD, size)


def add_packages(path: Path, field: str, pkgs: Iterable[str]) -> List[str]:
    """Add packages to Imports/Suggests; returns the names added, sorted.

    A package already in Imports or Suggests is never added. Existing entries
    (with any version constraints) are kept; the field is rewritten in the
    multi-line format.
    """
    fields = read_dcf(path)
    known = set(parse_pkg_list(fields.get("Imports", ""))) | set(parse_pkg_list(fields.get("Suggests", "")))
    added = [p for p in _dedupe_sorted(pkgs) if p not in known]
    if not added:
        return []
    entries = [e.strip() for e in fields.get(field, "").split(",")]
    entries = [e for e in entries if e]
    merged = _dedupe_sorted(entries + added)
    _put_lines(path, field, format_pkg_field(field, merged).split("\n"))
    return added
