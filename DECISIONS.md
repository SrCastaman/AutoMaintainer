# Decisions · 2026-12-29
- Phase 7 uses a per-target operator pin for reviewed configuration bytes instead of trusting the current checkout. The pin must be provisioned outside the candidate repository. A fixed local reviewer independently reconstructs the expected arithmetic diff. This keeps permission checks deterministic but limits automatic acceptance to the trusted fixture. Remote operations remain disabled at every level.
- Keep the CLI, contracts, retrieval and graph in one Python package. Separate services would require deployment before offline validation. This keeps local debugging simple and limits isolation to module boundaries.
- Use LangGraph for bounded routing and SQLite for local run snapshots with ordered transition history. PostgreSQL and a distributed queue would require infrastructure. Cancellation is cooperative.
- Start with lexical retrieval and a deterministic provider instead of embeddings or hosted inference. Offline tests remain reproducible. Semantic recall is limited. Optional Ollama is the first adapter because local inference needs no paid key.
- Use pip and a frozen Windows environment because uv is unavailable. Revalidate dependency resolution on Linux before claiming portability.
## 2026-12-30
Use local Ollama all-minilm with ChromaDB and Tree-sitter for optional Python retrieval. This reuses the installed inference server instead of loading a second ML runtime for sentence transformers. Rescanning bounded local files catches uncommitted changes. Only changed chunks need new vectors. Keep lexical planning as default until larger evaluations justify a change.
## Phase 12
Use local SQLite snapshots for structured stage telemetry and explicit human acceptance. Avoid automatic cloud tracing to keep issue content local. Export only selected metadata via opt-in Langfuse OTLP. Retention uses an explicit maintenance command to avoid silent deletion.
