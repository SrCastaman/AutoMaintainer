import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from automaintainer.domain import Issue
from automaintainer.retrieval import Index, chunks, evaluate_cases
from automaintainer.workflow import Store, execute


def vectors(texts: list[str]) -> list[list[float]]:
    return [[1.0, 0.0] if "subtract" in s or "difference" in s else [0.0, 1.0] for s in texts]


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
    with closing(sqlite3.connect(index.path)) as db:
        assert db.execute("SELECT COUNT(*) FROM symbols").fetchone() == (0,)


def test_isolation(tmp_path: Path) -> None:
    for folder in ["one", "two"]:
        root = tmp_path / folder
        root.mkdir()
        (root / "same.py").write_text(f"def {folder}(): return 1")
        index = Index(root, tmp_path / "db", vectors, "fake")
        assert index.sync()["embedded"] == 1
        with closing(sqlite3.connect(index.path)) as db:
            assert db.execute("SELECT COUNT(*) FROM symbols").fetchone() == (1,)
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


def test_baseline_does_not_inject_query(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "query.py").write_text("def query(): return 1")
    index = Index(root, tmp_path / "db", vectors, "fake")
    index.sync()
    cases = tmp_path / "cases.json"
    cases.write_text('[{"query":"unrelated","expected":"query.py"}]')
    assert evaluate_cases(index, cases)["baseline"]["ranks"] == [0]


def test_metrics(tmp_path: Path) -> None:
    index = Index(Path("examples/retrieval"), tmp_path / "db", vectors, "fake")
    index.sync()
    cases = tmp_path / "cases.json"
    cases.write_text('[{"query":"difference","expected":"maths.py"}]')
    metrics = evaluate_cases(index, cases)
    assert metrics["baseline"]["mrr"] == 0
    assert metrics["hybrid"]["hit_at_1"] == 1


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


def test_lexical_without_model(tmp_path: Path) -> None:
    def offline(_: list[str]) -> list[list[float]]:
        raise AssertionError("Unexpected embedding call")

    index = Index(Path("examples/retrieval"), tmp_path / "cache", offline, "offline")
    assert index.sync(lexical_only=True)["embedded"] == 0
    assert index.search("fahrenheit", "lexical")[0].symbol == "celsius_to_fahrenheit"

    assert not index.path.exists()


def test_cache_persistence_and_model_isolation(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "sample.py").write_text("def subtract(x,y): return x-y")
    cache = tmp_path / "db"
    initial = Index(root, cache, vectors, "one")
    assert initial.sync()["embedded"] == 1
    reopened = Index(root, cache, vectors, "one")
    assert reopened.sync()["embedded"] == 0
    assert reopened.search("difference", "semantic")[0].similarity == 1
    other = Index(root, cache, vectors, "two")
    assert other.path != initial.path and other.sync()["embedded"] == 1
    assert b"return x-y" not in initial.path.read_bytes()


@pytest.mark.parametrize("bad", [[], [0, 0], [float("inf"), 1], [float("nan"), 1], [1, 2, 3]])
def test_transaction_rolls_back_bad_vectors(tmp_path: Path, bad: list[float]) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    path = root / "ops.py"
    source = "def subtract(x,y): return x-y\ndef add(x,y): return x+y"
    path.write_text(source)
    index = Index(root, tmp_path / "db", vectors)
    index.sync()
    path.write_text(source.replace("x-y", "y-x"))
    broken = Index(root, tmp_path / "db", lambda texts: [bad])
    with pytest.raises(ValueError):
        broken.sync()
    path.write_text(source)
    assert index.sync()["embedded"] == 0


def test_exact_cosine_and_link_guard(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "ops.py").write_text("def scale(): return 42")

    def encoder(texts: list[str]) -> list[list[float]]:
        return [[30, 40] if text == "query" else [5, 0] for text in texts]

    index = Index(root, tmp_path / "cache", encoder)
    index.sync()
    assert index.search("query", "semantic")[0].similarity == 0.6
    (root / "linked.sqlite").hardlink_to(index.path)
    with pytest.raises(ValueError, match="Linked"):
        index.sync()
