"""Template rendering, dot- file naming and atomic multi-file writes."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

# Names start with a lower-case letter or `_` and may contain digits
# (`nixpkgs_sha256`); `{{< ... >}}` (Quarto) and `${...}` (Nix) never match.
_PLACEHOLDER = re.compile(r"\{\{([a-z_][a-z0-9_]*)\}\}")
_ONLY_PLACEHOLDER = re.compile(r"^\s*\{\{([a-z_][a-z0-9_]*)\}\}\s*$")


class UnknownPlaceholder(KeyError):
    """A template uses a placeholder with no value."""


class ConflictError(Exception):
    """Destination files already exist."""

    def __init__(self, paths: List[Path]):
        self.paths = list(paths)
        super().__init__("existing files: " + ", ".join(str(p) for p in self.paths))


def _lookup(name: str, values: Dict[str, str]) -> str:
    if name not in values:
        raise UnknownPlaceholder(name)
    return values[name]


def render_text(text: str, values: Dict[str, str]) -> str:
    out: List[str] = []
    for line in text.splitlines(keepends=True):
        m = _ONLY_PLACEHOLDER.match(line)
        if m and _lookup(m.group(1), values) == "":
            continue
        out.append(_PLACEHOLDER.sub(lambda mm: _lookup(mm.group(1), values), line))
    return "".join(out)


def dest_name(rel_path: str) -> str:
    parts = rel_path.split("/")
    return "/".join("." + p[4:] if p.startswith("dot-") else p for p in parts)


@dataclass
class PlannedFile:
    src: Path
    dest: Path
    content: bytes
    executable: bool


def plan_layer(template_dir: Path, dest_root: Path, values: Dict[str, str]) -> List[PlannedFile]:
    template_dir = Path(template_dir)
    plan: List[PlannedFile] = []
    for src in sorted(template_dir.rglob("*")):
        if not src.is_file():
            continue
        raw = src.read_bytes()
        try:
            content = render_text(raw.decode("utf-8"), values).encode("utf-8")
        except UnicodeDecodeError:
            content = raw
        rel = src.relative_to(template_dir).as_posix()
        plan.append(PlannedFile(
            src=src,
            dest=Path(dest_root) / dest_name(rel),
            content=content,
            executable=bool(os.stat(src).st_mode & 0o100),
        ))
    return plan


def merge_plans(*plans: List[PlannedFile]) -> List[PlannedFile]:
    merged: Dict[Path, PlannedFile] = {}
    for plan in plans:
        for pf in plan:
            merged[pf.dest] = pf
    return list(merged.values())


def apply_plan(plan: List[PlannedFile], *, skip_existing: bool = False) -> Tuple[List[Path], List[Path]]:
    existing = [pf.dest for pf in plan if pf.dest.exists()]
    if existing and not skip_existing:
        raise ConflictError(sorted(existing))
    written: List[Path] = []
    skipped: List[Path] = []
    for pf in plan:
        if pf.dest in existing:
            skipped.append(pf.dest)
            continue
        pf.dest.parent.mkdir(parents=True, exist_ok=True)
        pf.dest.write_bytes(pf.content)
        mode = os.stat(pf.dest).st_mode
        if pf.executable:
            mode |= 0o111 & ((mode & 0o444) >> 2)
        os.chmod(pf.dest, mode)
        written.append(pf.dest)
    return written, skipped
