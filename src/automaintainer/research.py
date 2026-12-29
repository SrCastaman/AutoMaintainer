import os
import re
from collections.abc import Iterator
from pathlib import Path

from .domain import Evidence, Issue, Plan, Repository

EXCLUDED = {
    "node_modules",
    "vendor",
    "dist",
    "build",
    "venv",
    "__pycache__",
    "secrets",
    "credentials",
    "env",
    "target",
}


def safe(path: Path) -> bool:
    return not (path.is_symlink() or path.is_junction())


def read(root: Path, relative: Path, limit: int) -> str:
    if relative.anchor or ".." in relative.parts or ":" in str(relative):
        raise ValueError("Invalid relative path")
    path = root
    for part in relative.parts:
        path = path / part
        if not safe(path):
            raise ValueError("Linked path")
    if not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_size > limit:
        return ""
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    return data.decode("utf8", errors="replace") if len(data) <= limit and b"\0" not in data else ""


def revision(root: Path) -> str | None:
    head = read(root, Path(".git/HEAD"), 512).strip()
    if re.fullmatch(r"ref: refs/heads/[\w./-]+", head):
        head = read(root, Path(".git") / head[5:], 128).strip()
    return head if re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", head) else None


def raise_walk_error(error: OSError) -> None:
    raise error


def research(issue: Issue, root: Path, budget: int = 250000) -> tuple[Repository, list[Evidence]]:
    if not root.is_dir() or not safe(root):
        raise ValueError("Invalid repository")
    root = root.resolve()
    terms = set(re.findall(r"[a-z_]\w{2,}", issue.text.lower())) - {
        "the",
        "and",
        "should",
        "for",
        "but",
        "return",
        "returns",
        "this",
        "that",
        "with",
        "from",
        "all",
        "add",
    }
    results = []
    for rel, content in sources(root, budget):
        path = rel
        symbols = re.findall(
            r"^\s*(?:async +)?(?:def|class|function) +(\w+)", content, re.MULTILINE
        )
        words = set(re.findall(r"\w+", content.lower()))
        hits = terms & (words | {path.stem.lower()})
        if hits:
            score = (
                len(hits)
                + 5 * len(terms & {s.lower() for s in symbols})
                + 3 * (path.stem.lower() in terms)
            )
            results.append(
                Evidence(
                    path=rel.as_posix(),
                    symbols=symbols[:20],
                    matches=sorted(hits)[:15],
                    score=score,
                )
            )
    return Repository(root=root, revision=revision(root)), sorted(
        results, key=lambda e: (-e.score, e.path)
    )[:8]


def sources(root: Path, budget: int, python_only: bool = False) -> Iterator[tuple[Path, str]]:
    count = 0
    for folder, dirs, files in os.walk(root, onerror=raise_walk_error):
        base = Path(folder)
        dirs[:] = sorted(
            d
            for d in dirs
            if not d.startswith(".") and d.lower() not in EXCLUDED and safe(base / d)
        )
        count += 1
        if count > 2000 or budget <= 0:
            break
        for name in sorted(files):
            path = base / name
            if (
                name.startswith(".")
                or (python_only and path.suffix != ".py")
                or path.suffix.lower() not in {".py", ".md", ".js", ".ts", ".toml", ".txt"}
                or re.search("secret|credential|password|token|private", name, re.IGNORECASE)
                or not safe(path)
            ):
                continue
            rel = path.relative_to(root)
            content = read(root, rel, min(64000, budget))
            if not content:
                continue
            budget -= len(content.encode())
            if re.search(
                r"PRIVATE KEY|(?:password|secret|token|api[_-]?key)['\x22]?\s*[:=]|(?:gh[pousr]_|sk-|AKIA)[a-zA-Z0-9]{16}",
                content,
                re.I,
            ):
                continue
            yield rel, content


def targets(items: list[Evidence]) -> list[Evidence]:
    return [
        e
        for e in items
        if e.path.endswith((".py", ".js", ".ts"))
        and not Path(e.path).name.startswith("test_")
        and "tests" not in Path(e.path).parts
    ]


def architect(issue: Issue, items: list[Evidence]) -> Plan:
    primary = targets(items)[0]
    tests = [e.path for e in items if e not in targets(items) and e.path.endswith(".py")]
    return Plan(
        files=[primary.path, *tests],
        steps=[
            f"Reproduce: {issue.body}",
            f"Inspect {primary.path} ({', '.join(primary.symbols) or 'module scope'}) and implement the requested behavior with minimal changes.",
        ],
        tests=[
            f"Add a regression assertion for {issue.body}",
            *["Run " + p for p in tests],
        ],
        risk="Check existing callers and boundary inputs",
        rollback="Revert the isolated patch",
        approvals=["Owner approval before edits"],
    )
