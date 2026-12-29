# Decisions · 2026-12-29
- Keep the CLI, contracts, retrieval and graph in one Python package. Separate services would require deployment before offline validation. This keeps local debugging simple and limits isolation to module boundaries.
- Use LangGraph for bounded routing and SQLite for local run snapshots with ordered transition history. PostgreSQL and a distributed queue would require infrastructure. Cancellation is cooperative.
- Start with lexical retrieval and a deterministic provider instead of embeddings or hosted inference. Offline tests remain reproducible. Semantic recall is limited. Optional Ollama is the first adapter because local inference needs no paid key.
- Use pip and a frozen Windows environment because uv is unavailable. Revalidate dependency resolution on Linux before claiming portability.
