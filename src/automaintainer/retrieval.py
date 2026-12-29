"""Optional local Python retrieval. Chroma stores vectors and metadata, not source text."""

import ast
import hashlib
import json
import os
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx

from .domain import Evidence, Issue, Model, Repository
from .research import research, revision, safe, sources

Embed = Callable[[list[str]], list[list[float]]]


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def embed(texts: list[str]) -> list[list[float]]:
    try:
        with httpx.Client(timeout=90, trust_env=False) as client:
            response = client.post(
                "http://127.0.0.1:11434/api/embed", json={"model": "all-minilm", "input": texts}
            )
            response.raise_for_status()
            vectors = response.json()["embeddings"]
            if not isinstance(vectors, list) or len(vectors) != len(texts):
                raise ValueError
            return vectors
    except (httpx.HTTPError, KeyError, ValueError) as error:
        raise RuntimeError("Start local Ollama and run ollama pull all-minilm") from error


class Chunk(Model):
    repository: str
    commit: str
    path: str
    language: str = "python"
    symbol: str
    kind: str
    start: int
    end: int
    content_hash: str
    dependencies: list[str]
    text: str


class Hit(Model):
    path: str
    symbol: str
    start: int
    end: int
    score: float
    similarity: float
    dependencies: list[str]


def chunks(root: Path, identity: str) -> Iterator[Chunk]:
    import tree_sitter_python
    from tree_sitter import Language, Parser

    parser = Parser(Language(tree_sitter_python.language()))
    sha = revision(root) or "unversioned"
    for path, content in sources(root, 250000, python_only=True):
        if re.search(
            r"PRIVATE KEY|(?:password|secret|token|api[_-]?key)['\x22]?\s*[:=]|(?:gh[pousr]_|sk-|AKIA)[a-zA-Z0-9]{16}",
            content,
            re.I,
        ):
            continue
        raw = content.encode()
        tree = parser.parse(raw)
        if tree.root_node.has_error:
            continue
        try:
            module = ast.parse(content)
        except (SyntaxError, RecursionError):
            continue
        deps = sorted(
            {
                name.name
                for item in module.body
                if isinstance(item, ast.Import)
                for name in item.names
            }
            | {
                item.module
                for item in module.body
                if isinstance(item, ast.ImportFrom) and item.module
            }
        )
        stack = [(tree.root_node, "")]
        while stack:
            node, prefix = stack.pop()
            if node.type in {"function_definition", "class_definition"}:
                name = node.child_by_field_name("name")
                if name is None:
                    continue
                symbol = prefix + raw[name.start_byte : name.end_byte].decode()
                text = raw[node.start_byte : node.end_byte].decode()
                yield Chunk(
                    repository=identity,
                    commit=sha,
                    path=path.as_posix(),
                    symbol=symbol,
                    kind=node.type.split("_")[0],
                    start=node.start_point.row + 1,
                    end=node.end_point.row + 1,
                    content_hash=digest(text),
                    dependencies=deps,
                    text=text,
                )
                prefix = symbol + "."
            stack.extend(
                (child, prefix)
                for child in reversed(node.named_children)
                if child.type
                in {"function_definition", "class_definition", "decorated_definition", "block"}
            )


class Index:
    def __init__(
        self, root: Path, cache: Path, encoder: Embed = embed, model: str = "all-minilm-v1"
    ):
        import chromadb
        from chromadb.config import Settings

        if not root.is_dir() or not safe(root) or cache.resolve().is_relative_to(root.resolve()):
            raise ValueError("Use a regular repository and an external index directory")
        self.root = root.resolve()
        self.identity = digest(os.path.normcase(str(self.root)))
        self.encoder = encoder
        self.client = chromadb.PersistentClient(
            path=str(cache.resolve()), settings=Settings(anonymized_telemetry=False)
        )
        self.collection: Any = self.client.get_or_create_collection(
            "am-" + digest(self.identity + model),
            embedding_function=None,
            metadata={"hnsw:space": "cosine"},
        )
        self.items: dict[str, Chunk] = {}

    def sync(self, *, lexical_only: bool = False) -> dict[str, int]:
        current = {}
        for item in chunks(self.root, self.identity):
            key = digest(json.dumps([item.path, item.symbol, item.content_hash]))
            if key in current:
                key = digest(key + str(item.start))
            current[key] = item
            if len(current) > 1500:
                raise ValueError("Symbol limit exceeded")
        if lexical_only:
            self.items = current
            return {"indexed": len(current), "embedded": 0, "removed": 0, "metadata_updated": 0}
        previous = self.collection.get(include=["metadatas"])
        old = dict(zip(previous["ids"], previous["metadatas"], strict=True))
        meta = {
            k: {
                **c.model_dump(exclude={"text", "dependencies"}),
                "dependencies": json.dumps(c.dependencies),
            }
            for k, c in current.items()
        }
        new = sorted(current.keys() - old.keys())
        removed = sorted(old.keys() - current.keys())
        updated = [k for k in current.keys() & old.keys() if old[k] != meta[k]]
        for i in range(0, len(new), 32):
            keys = new[i : i + 32]
            vectors = self.encoder(
                [f"{current[k].symbol.replace('_', ' ')}\n{current[k].text[:1800]}" for k in keys]
            )
            self.collection.upsert(ids=keys, embeddings=vectors, metadatas=[meta[k] for k in keys])
        if updated:
            self.collection.update(ids=updated, metadatas=[meta[k] for k in updated])
        if removed:
            self.collection.delete(ids=removed)
        self.items = current
        return {
            "indexed": len(current),
            "embedded": len(new),
            "removed": len(removed),
            "metadata_updated": len(updated),
        }

    def search(self, query: str, mode: str = "hybrid", kind: str | None = None) -> list[Hit]:
        if not self.items:
            return []
        eligible = {k: c for k, c in self.items.items() if not kind or c.kind == kind}
        if not eligible:
            return []
        scores: dict[str, float] = {}
        if mode != "lexical":
            result = self.collection.query(
                query_embeddings=self.encoder([query]),
                n_results=min(40, len(eligible)),
                where={"kind": kind} if kind else None,
                include=["distances"],
            )
            scores = {
                k: 1 - float(d)
                for k, d in zip(result["ids"][0], result["distances"][0], strict=True)
                if k in eligible
            }
        terms = set(re.findall(r"[a-z_]\w{2,}", query.lower())) - {
            "the",
            "and",
            "for",
            "return",
            "should",
            "between",
            "from",
            "with",
        }
        ranks = {}
        for key, c in eligible.items():
            words = set(re.findall(r"\w+", c.text.lower()))
            hits = terms & (words | {part for word in words for part in word.split("_")})
            lexical = min(1, len(hits) / max(1, len(terms)) + 0.5 * (c.symbol.lower() in terms))
            similarity = scores.get(key, 0.0)
            score = (
                lexical
                if mode == "lexical"
                else similarity
                if mode == "semantic"
                else 0.55 * lexical + 0.45 * similarity
            )
            if score > 0:
                ranks[key] = score
        if mode == "hybrid" and ranks:
            deps = {
                d.split(".")[-1] for d in eligible[max(ranks, key=ranks.__getitem__)].dependencies
            }
            for k, c in eligible.items():
                if Path(c.path).stem in deps:
                    ranks[k] = ranks.get(k, 0) + 0.03
        return [
            Hit(
                path=eligible[k].path,
                symbol=eligible[k].symbol,
                start=eligible[k].start,
                end=eligible[k].end,
                score=round(ranks[k], 5),
                similarity=round(scores.get(k, 0), 5),
                dependencies=eligible[k].dependencies,
            )
            for k in sorted(ranks, key=lambda k: (-ranks[k], k))[:8]
        ]


def cache_path() -> Path:
    return Path(os.getenv("AM_INDEX", str(Path.home() / ".automaintainer-index")))


class Case(Model):
    query: str
    expected: str


def evaluate_cases(index: Index, path: Path) -> dict[str, Any]:
    from pydantic import TypeAdapter

    cases = TypeAdapter(list[Case]).validate_json(path.read_bytes())
    if not 1 <= len(cases) <= 100:
        raise ValueError("Expected 1-100 cases")
    scores: dict[str, list[int]] = {m: [] for m in ("baseline", "lexical", "semantic", "hybrid")}
    for case in cases:
        _, base = research(Issue(title="Query", body=case.query), index.root)
        for mode, values in scores.items():
            paths = (
                [e.path for e in base]
                if mode == "baseline"
                else [h.path for h in index.search(case.query, mode)]
            )
            unique = list(dict.fromkeys(paths))
            values.append(unique.index(case.expected) + 1 if case.expected in unique else 0)
    return {
        m: {
            "ranks": v,
            "hit_at_1": v.count(1) / len(v),
            "recall_at_3": sum(0 < r <= 3 for r in v) / len(v),
            "mrr": sum(1 / r for r in v if r) / len(v),
        }
        for m, v in scores.items()
    }


def hybrid_research(issue: Issue, root: Path) -> tuple[Repository, list[Evidence]]:
    index = Index(root, cache_path())
    index.sync()
    repo, baseline = research(issue, root)
    results: dict[str, Evidence] = {}
    for hit in index.search(issue.text):
        if hit.score >= 0.12 and hit.path not in results:
            results[hit.path] = Evidence(
                path=hit.path,
                symbols=[hit.symbol],
                matches=[],
                score=round(hit.score * 100),
                line_range=(hit.start, hit.end),
                relevance=hit.score,
            )
    for evidence in baseline:
        results.setdefault(evidence.path, evidence)
    return repo, list(results.values())[:8]
