"""Find osac calls on the CI setup path.

Walks the CI setup playbooks (setup-bmc, setup-bmaas, setup-vmaas, setup-caas,
setup-storage, which cover setup-full and prepare-suite) through roles:,
include_role/import_role (tasks_from picks tasks/<X>.yml, otherwise main.yml)
and include_tasks/import_tasks, then greps the reached files. Comment lines are
ignored. Collection roles (dotted names) are external and skipped; a local role
or file that is referenced but missing is an error.

Usage: ci_setup_no_osac_calls.py [--list] [--scan FILE...]
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NETRIS = ROOT / "infra" / "netris"
ROLES = NETRIS / "roles"
START = ["setup-bmc", "setup-bmaas", "setup-vmaas", "setup-caas", "setup-storage"]

PATTERNS = [
    r"/api/private/",
    r"fulfillment-internal-api",
    r"fulfillment-api",
    r"/api/controller/v2/job_templates",
    r"\bosac\s+(--tenant|--private|get|create|delete|edit|login|describe)\b",
    r"^\s*-\s+['\"]?osac['\"]?\s*$",  # argv list item
    r"\[\s*['\"]?osac['\"]?\s*[,\]]",  # [osac, ...]
]
COMPILED = [re.compile(p) for p in PATTERNS]

ROLE_ITEM = re.compile(r"^(\s*)-\s+(?:(?:role|name):\s*)?([A-Za-z0-9_.\-]+)\s*$")
INCLUDE_ROLE = re.compile(r"^(\s*)(?:[\w.]*\.)?(?:include|import)_role:\s*(.*)$")
INCLUDE_TASKS = re.compile(r"^\s*(?:[\w.]*\.)?(?:include|import)_tasks:\s*(?:file:\s*)?(\S.*?)\s*$")
IMPORT_PLAYBOOK = re.compile(r"^\s*(?:[\w.]*\.)?import_playbook:\s*(\S+)\s*$")


class GuardError(Exception):
    pass


def is_comment(line: str) -> bool:
    return line.lstrip().startswith("#")


def indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def role_tasks_file(role: str, tasks_from: str | None) -> Path | None:
    if "." in role:
        return None  # external collection role
    base = ROLES / role
    if not base.is_dir():
        raise GuardError(f"referenced role does not exist: {role}")
    path = base / "tasks" / f"{tasks_from or 'main'}.yml"
    if not path.is_file():
        raise GuardError(f"referenced role file does not exist: {path.relative_to(ROOT)}")
    return path


def references(path: Path) -> list[Path]:
    """Files directly referenced from one playbook or task file."""
    out: list[Path] = []
    lines = path.read_text().splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if is_comment(line):
            i += 1
            continue
        if re.match(r"^\s*roles:\s*$", line):
            base = indent(line)
            j = i + 1
            while j < len(lines):
                nxt = lines[j]
                if nxt.strip() and not is_comment(nxt) and indent(nxt) <= base and not nxt.lstrip().startswith("-"):
                    break
                m = ROLE_ITEM.match(nxt)
                if m and not is_comment(nxt):
                    target = role_tasks_file(m.group(2), None)
                    if target:
                        out.append(target)
                j += 1
            i = j
            continue
        m = INCLUDE_ROLE.match(line)
        if m:
            base, rest = len(m.group(1)), m.group(2)
            block = [rest] if rest else []
            j = i + 1
            while j < len(lines) and (not lines[j].strip() or indent(lines[j]) > base):
                block.append(lines[j])
                j += 1
            text = "\n".join(block)
            name = re.search(r"(?:^|\s)(?:name|role)[:=]\s*['\"]?([A-Za-z0-9_.\-]+)", text)
            tf = re.search(r"tasks_from[:=]\s*['\"]?([A-Za-z0-9_.\-]+)", text)
            if not name:
                raise GuardError(f"cannot parse include_role at {path.relative_to(ROOT)}:{i + 1}")
            target = role_tasks_file(name.group(1), tf.group(1) if tf else None)
            if target:
                out.append(target)
            i += 1
            continue
        m = INCLUDE_TASKS.match(line) or IMPORT_PLAYBOOK.match(line)
        if m:
            rel = m.group(1).strip("'\"")
            if "{{" in rel:
                raise GuardError(f"dynamic include cannot be walked: {path.relative_to(ROOT)}:{i + 1}: {rel}")
            target = path.parent / rel
            if not target.is_file():
                raise GuardError(f"referenced file does not exist: {path.relative_to(ROOT)}:{i + 1}: {rel}")
            out.append(target)
        i += 1
    return out


def walk() -> list[Path]:
    seen: list[Path] = []
    queue: list[Path] = []
    for name in START:
        p = NETRIS / "playbooks" / f"{name}.yml"
        if not p.is_file():
            raise GuardError(f"setup playbook does not exist: {p.relative_to(ROOT)}")
        queue.append(p)
    while queue:
        p = queue.pop(0)
        if p in seen:
            continue
        seen.append(p)
        queue.extend(references(p))
    return seen


def scan(files: list[Path]) -> list[str]:
    hits: list[str] = []
    for f in files:
        rel = f.relative_to(ROOT) if f.is_relative_to(ROOT) else f
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if is_comment(line):
                continue
            for pat in COMPILED:
                if pat.search(line):
                    hits.append(f"{rel}:{n}: {line.strip()}   [pattern: {pat.pattern}]")
                    break
    return hits


def main(argv: list[str]) -> int:
    try:
        if argv and argv[0] == "--scan":
            hits = scan([Path(a).resolve() for a in argv[1:]])
        else:
            files = walk()
            print("scanned files:")
            for f in files:
                print(f"  {f.relative_to(ROOT)}")
            if argv and argv[0] == "--list":
                return 0
            hits = scan(files)
    except GuardError as err:
        print(f"ERROR: {err}", file=sys.stderr)
        return 2
    for h in hits:
        print(h)
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
