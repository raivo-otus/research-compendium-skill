"""Read and edit the hand-written default.nix of a compendium."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set, Tuple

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
    args: Set[str] = field(default_factory=set)


_NAME = re.compile(r"[A-Za-z_][\w'-]*")
# Escapes inside an indented string ('' ... ''): ''' and ''$ and ''\x.
_IND_ESCAPES = ("'" * 3, "''$", "''\\")


def _string_end(text: str, i: int) -> int:
    """Index just after the string that starts at ``i`` ("..." or '' ... '')."""
    n = len(text)
    if text[i] == '"':
        j = i + 1
        while j < n and text[j] != '"':
            j += 2 if text[j] == "\\" else 1
        return min(j + 1, n)
    j = i + 2
    while j < n:
        if text.startswith(_IND_ESCAPES, j):
            j += 3
        elif text.startswith("''", j):
            return j + 2
        else:
            j += 1
    return n


def _strip_noise(text: str, keep_strings: bool = False) -> str:
    """Nix text without comments (``#`` and ``/* */``); every string is
    replaced by ``""`` unless ``keep_strings``. Newlines are kept, so line
    numbers hold."""
    out: List[str] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "#":
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            end = n if j < 0 else j + 2
            out.append("\n" * text.count("\n", i, end))
            i = end
        elif c == '"' or text.startswith("''", i):
            end = _string_end(text, i)
            out.append(text[i:end] if keep_strings
                       else '""' + "\n" * text.count("\n", i, end))
            i = end
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _function_header(t: str) -> Optional[Tuple[int, str]]:
    """(end, pattern) of a function header at the start of ``t``:
    ``{ ... }:``, ``name@{ ... }:`` or ``{ ... }@name:``; else None. ``t``
    has no comments or strings, so brackets can be counted."""
    m = re.match(r"\s*(?:%s\s*@\s*)?\{" % _NAME.pattern, t)
    if not m:
        return None
    start, depth = m.end() - 1, 0
    for i in range(start, len(t)):
        if t[i] == "{":
            depth += 1
        elif t[i] == "}":
            depth -= 1
            if depth == 0:
                after = re.match(r"\s*(?:@\s*%s\s*)?:" % _NAME.pattern, t[i + 1:])
                return (i + 1 + after.end(), t[start:i + 1]) if after else None
    return None


_TOKENS = re.compile(r"[{}\[\]()]|;|(?<![\w'-])(?:let|in)(?![\w'-])")


def _after_depth0(t: str, start: int, word: str) -> int:
    """Index just after the first ``word`` (``;`` or ``in``) from ``start``
    that is outside any bracket and any nested ``let ... in``; -1 if none."""
    depth = 0
    for tok in _TOKENS.finditer(t, start):
        k = tok.group(0)
        if depth == 0 and k == word:
            return tok.end()
        if k in "{[(" or k == "let":
            depth += 1
        elif k in "}])" or k == "in":
            depth -= 1
    return -1


def _result(body: str) -> str:
    """The expression a Nix file returns: what follows its leading
    ``with x;``, ``assert x;`` and ``let ... in`` (only leading ones: a let
    inside the result is not the file's)."""
    rest = body.lstrip()
    while True:
        m = re.match(r"(with|assert|let)(?![\w'-])", rest)
        if not m:
            return rest
        end = _after_depth0(rest, m.end(), "in" if m.group(1) == "let" else ";")
        if end < 0:
            return rest
        rest = rest[end:].lstrip()


def _top_level(braced: str) -> str:
    """The text inside ``{ ... }`` at that level only: nested brackets and
    their contents are dropped."""
    out: List[str] = []
    depth = 0
    for c in braced:
        if c in "{[(":
            depth += 1
        elif c in "}])":
            depth -= 1
        elif depth == 1:
            out.append(c)
    return "".join(out)


def _attr_names(braced: str) -> Set[str]:
    """Names an attribute set defines: ``inherit a b;``, ``inherit (x) a;``
    and ``a = ...;`` (``a.b = ...;`` defines a)."""
    names: Set[str] = set()
    for stmt in _top_level(braced).split(";"):
        stmt = stmt.strip()
        if re.match(r"inherit\b", stmt):
            names.update(n for n in stmt[len("inherit"):].split() if _NAME.fullmatch(n))
        else:
            m = re.match(r"(%s)(?:\s*\.\s*[\w'-]+)*\s*=" % _NAME.pattern, stmt)
            if m:
                names.add(m.group(1))
    return names


def env_shape(text: str) -> EnvShape:
    """Heuristic shape of a default.nix (a scanner, not a Nix parser).

    is_function: the file starts with a function header (``{ ... }:``,
    ``args@{ ... }:`` or ``{ ... }@args:``); args: the names it takes.
    exports: the top-level names of the attrset the file returns after its
    leading ``with``/``let ... in`` (inherited or bound; not those of a
    nested attrset). single_shell: that result is not an attrset
    (``in shell``, ``in pkgs.mkShell { ... }``); ``rec { ... }`` is one.
    """
    t = _strip_noise(text)
    header = _function_header(t)
    shape = EnvShape(is_function=header is not None)
    if header is not None:
        for part in _top_level(header[1]).split(","):
            name = part.split("?", 1)[0].strip()
            if _NAME.fullmatch(name):
                shape.args.add(name)
    rest = _result(t[header[0]:] if header is not None else t)
    attrs = re.match(r"(?:rec(?![\w'-])\s*)?(?=\{)", rest)
    shape.single_shell = attrs is None
    if attrs is not None:
        shape.exports = _attr_names(rest[attrs.end():])
    return shape
