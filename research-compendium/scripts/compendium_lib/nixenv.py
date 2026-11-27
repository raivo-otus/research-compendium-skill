"""Read and edit the hand-written default.nix of a compendium."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Set

RPKGS_BEGIN = "# compendium:rpkgs-begin"
RPKGS_END = "# compendium:rpkgs-end"

# R package name -> nixpkgs attribute, for names the `.` -> `_` rule gets wrong.
NAME_EXCEPTIONS: Dict[str, str] = {}


def r_to_nix(name: str) -> str:
    if name in NAME_EXCEPTIONS:
        return NAME_EXCEPTIONS[name]
    return name.replace(".", "_")


@dataclass
class RPkgs:
    names: List[str] = field(default_factory=list)
    marked: bool = False


class NoMarkers(Exception):
    """default.nix has no compendium:rpkgs-begin/end markers."""


def _marker_lines(lines: List[str]):
    b = e = None
    for i, line in enumerate(lines):
        s = line.strip()
        if s == RPKGS_BEGIN and b is None:
            b = i
        elif s == RPKGS_END and b is not None:
            e = i
            break
    return (b, e) if b is not None and e is not None else None


def _names_in(chunk: str) -> List[str]:
    names = []
    for line in chunk.splitlines():
        line = line.split("#", 1)[0]
        names.extend(line.split())
    return names


# inherit (pkgs.rPackages) ...; and the same from any set named rPackages: a
# patched one (rPackages = pkgs.rPackages.override { ... }) or an overlay's
# final.rPackages.
_INHERIT_RPKGS = re.compile(r"inherit\s*\(\s*(?:[\w'-]+\.)*rPackages\s*\)(.*?);", re.S)


def read_rpkgs(text: str) -> RPkgs:
    """Names between the markers, else (marked=False) the union, in first-seen
    order, of every ``inherit (pkgs.rPackages) ... ;`` block (or one that
    inherits from another set named ``rPackages``)."""
    lines = text.splitlines()
    span = _marker_lines(lines)
    if span:
        return RPkgs(_names_in("\n".join(lines[span[0] + 1:span[1]])), True)
    names: List[str] = []
    # Drop comments first so a `;` inside one cannot end the block early.
    uncommented = "\n".join(re.sub(r"(^|\s)#.*", "", ln) for ln in text.splitlines())
    for m in _INHERIT_RPKGS.finditer(uncommented):
        for n in _names_in(m.group(1)):
            if n not in names:
                names.append(n)
    return RPkgs(names, False)


def _sorted_unique(names: Iterable[str]) -> List[str]:
    return sorted(set(names), key=lambda s: (s.lower(), s))


def format_rpkgs_block(nix_names: Iterable[str], indent: str = "      ") -> str:
    return "\n".join(indent + n for n in _sorted_unique(nix_names))


def add_rpkgs(text: str, nix_names: Iterable[str]) -> str:
    """Insert names between the markers, keeping the list sorted and unique.

    Raises NoMarkers if the markers are absent. Returns ``text`` unchanged when
    every name is already present.
    """
    lines = text.split("\n")
    span = _marker_lines(lines)
    if span is None:
        raise NoMarkers("no %s / %s markers" % (RPKGS_BEGIN, RPKGS_END))
    b, e = span
    current = _names_in("\n".join(lines[b + 1:e]))
    new = [n for n in nix_names if n not in current]
    if not new:
        return text
    begin = lines[b]
    indent = begin[:len(begin) - len(begin.lstrip())]
    block = format_rpkgs_block(current + new, indent).split("\n")
    lines[b + 1:e] = block
    return "\n".join(lines)


@dataclass
class EnvShape:
    is_function: bool = False
    exports: Set[str] = field(default_factory=set)
    single_shell: bool = False


_HEADER = re.compile(r"^\s*\{(?:[^{}]|\{[^{}]*\})*\}\s*:")


def _strip_noise(text: str) -> str:
    text = re.sub(r"''.*?''", '""', text, flags=re.S)
    text = re.sub(r'"(?:\\.|[^"\\])*"', '""', text)
    return "\n".join(re.sub(r"(^|\s)#.*", "", ln) for ln in text.splitlines())


def env_shape(text: str) -> EnvShape:
    """Heuristic, regex-level shape of a default.nix (not a Nix parser).

    is_function: the file starts with a ``{ ... }:`` header.
    exports: names in the last ``inherit ...;`` after the outermost ``let ... in``.
    single_shell: the expression after that ``in`` is not an attrset
    (``in shell``, ``in pkgs.mkShell { ... }``).
    """
    t = _strip_noise(text)
    m = _HEADER.match(t)
    body = t[m.end():] if m else t
    depth, last_in = 0, None
    for tok in re.finditer(r"\b(let|in)\b", body):
        if tok.group(1) == "let":
            depth += 1
        else:
            depth -= 1
            if depth == 0:
                last_in = tok.end()
    rest = (body[last_in:] if last_in is not None else body).strip()
    shape = EnvShape(is_function=bool(m), single_shell=not rest.startswith("{"))
    inherits = re.findall(r"\binherit\b([^;]*);", rest) if rest.startswith("{") else []
    if inherits:
        names = re.sub(r"\([^)]*\)", " ", inherits[-1]).split()
        shape.exports = set(names)
    return shape
