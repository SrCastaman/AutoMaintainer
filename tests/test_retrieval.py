from contextlib import closing
from importlib.util import find_spec
from pathlib import Path

import pytest

from automaintainer.domain import Issue
from automaintainer.retrieval import Index, chunks, evaluate_cases
from automaintainer.workflow import Store, execute

requires_index = pytest.mark.skipif(
    find_spec("chromadb") is None, reason="Optional retrieval backend"
)


def vectors(texts: list[str]) -> list[list[float]]:
    return [[1.0, 0.0] if "subtract" in s or "difference" in s else [0.0, 1.0] for s in texts]


@requires_index
def test_incremental(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    git = root / ".git"
    git.mkdir()
    (git / "HEAD").write_text("a" * 40)
    path = root / "ops.py"
    source = "import maths\nclass Calc:\n    def subtract(self,x,y): return x-y\n"
    path.write_text(source)
    index = Index(root, tmp_path / "db", vectors, "fake")
    assert index.sync()["embedded"] == 2
    assert index.sync()["embedded"] == 0
    hit = index.search("difference", "semantic", "function")[0]
    assert (hit.symbol, hit.start, hit.dependencies) == ("Calc.subtract", 3, ["maths"])
    assert index.search("Calc", "lexical", "class")[0].symbol == "Calc"
    (git / "HEAD").write_text("b" * 40)
    path.write_text("\n" + source)
    stats = index.sync()
    assert stats["metadata_updated"] == 2 and stats["embedded"] == 0
    assert all(c.commit == "b" * 40 for c in index.items.values())
    path.write_text(source.replace("x-y", "x+y"))
    assert index.sync()["embedded"] == 2
    path.rename(root / "new.py")
    assert index.sync()["removed"] == 2
    assert index.search("subtract")[0].path == "new.py"
    (root / "new.py").unlink()
    assert index.sync()["removed"] == 2 and not index.search("difference")
    assert index.collection.count() == 0


@requires_index
def test_isolation(tmp_path: Path) -> None:
    for folder in ["one", "two"]:
        root = tmp_path / folder
        root.mkdir()
        (root / "same.py").write_text(f"def {folder}(): return 1")
        index = Index(root, tmp_path / "db", vectors, "fake")
        assert index.sync()["embedded"] == 1
        assert index.collection.count() == 1
        assert index.search(folder)[0].symbol == folder
    with pytest.raises(ValueError):
        Index(root, root / "cache", vectors)


def test_exclusions(tmp_path: Path) -> None:
    for path in [
        "vendor/a.py",
        ".env.py",
        "credentials.py",
        ".git/cache.py",
        "build/tool.py",
        "node_modules/app.py",
    ]:
        p = tmp_path / path
        p.parent.mkdir(exist_ok=True)
        p.write_text("def hidden(): return 1")
    (tmp_path / "config.py").write_text("def hidden():\n    password='example'\n")
    (tmp_path / "broken.py").write_text("def bad(:")
    (tmp_path / "binary.py").write_bytes(b"def binary(): pass\x00")
    assert not list(chunks(tmp_path, "fixture"))
    from automaintainer.research import research

    assert not research(Issue(title="hidden", body="hidden"), tmp_path)[1]


@requires_index
def test_baseline_does_not_inject_query(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "query.py").write_text("def query(): return 1")
    index = Index(root, tmp_path / "db", vectors, "fake")
    index.sync()
    cases = tmp_path / "cases.json"
    cases.write_text('[{"query":"unrelated","expected":"query.py"}]')
    assert evaluate_cases(index, cases)["baseline"]["ranks"] == [0]


@requires_index
def test_metrics(tmp_path: Path) -> None:
    index = Index(Path("examples/retrieval"), tmp_path / "db", vectors, "fake")
    index.sync()
    cases = tmp_path / "cases.json"
    cases.write_text('[{"query":"difference","expected":"maths.py"}]')
    metrics = evaluate_cases(index, cases)
    assert metrics["baseline"]["mrr"] == 0
    assert metrics["hybrid"]["hit_at_1"] == 1


@requires_index
def test_workflow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "automaintainer.retrieval.Index",
        lambda root, cache: Index(root, tmp_path / "db", vectors, "fake"),
    )
    with closing(Store(tmp_path / "runs.sqlite")) as db:
        state = execute(
            Issue(title="Bug", body="difference incorrect between two numbers"),
            db,
            Path("examples/retrieval"),
            hybrid=True,
        )
    assert state.plan and state.plan.files[0] == "maths.py"
    assert state.evidence[0].line_range == (1, 2)
    assert state.evidence[0].relevance


@requires_index
def test_lexical_without_model(tmp_path: Path) -> None:
    def offline(_: list[str]) -> list[list[float]]:
        raise AssertionError("Unexpected embedding call")

    index = Index(Path("examples/retrieval"), tmp_path / "cache", offline, "offline")
    assert index.sync(lexical_only=True)["embedded"] == 0
    assert index.search("fahrenheit", "lexical")[0].symbol == "celsius_to_fahrenheit"


def test_missing_optional_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    monkeypatch.setitem(sys.modules, "chromadb", None)
    with pytest.raises(RuntimeError, match="Optional retrieval"):
        Index(tmp_path, tmp_path.parent / "index", vectors)
