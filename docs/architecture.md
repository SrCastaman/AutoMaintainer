# Execution paths

## Planning and review

```mermaid
flowchart TD
  A[Untrusted issue JSON] --> B[CLI validation and policy ceiling]
  B --> C[LangGraph]
  C --> D{Sensitive request?}
  D -->|Yes| E[Wait for a human]
  D -->|No| F[FakeProvider or local Ollama]
  F --> G{Actionable?}
  G -->|No| H[Clarify or reject]
  G -->|Yes| I[Read static repository evidence]
  I --> J[Build plan and check policy]
  J --> K[Return plan]
  K -->|Explicit patch command| L[Temporary Git preview]
  L --> M[Return diff and discard workspace]
  K -->|Explicit review command| N[Trusted calculator QA and review]
  N --> O[Local decision only]
```

The graph writes checkpoints into SQLite. The user chooses a command before planning. A completed plan alone never starts QA. Policy enforces the maximum level, pinned configuration and path gates without consulting a provider. The optional GitHub App adapter follows a separate read-only webhook path.

## Data and trust boundaries

```mermaid
flowchart LR
  A[CLI workflow] -->|Snapshots| B[(Private SQLite)]
  A -->|Opt-in issue text| C[Loopback Ollama]
  A -->|Optional retrieval| D[(Private SQLite vectors)]
  B --> E[Local FastAPI monitor]
  F[Selected benchmark JSON] --> E
  E -->|HTTP Basic on loopback| G[Browser]
  G -->|Cancellation request| E
  E -->|Flag| B
  B -->|Next checkpoint| A
  B -->|Explicit metadata export| H[Configured Langfuse]
```

The dashboard reads the last 100 snapshots. A graph checkpoint serializes its state update with cancellation requests. The browser has no endpoint for editing a repository or approving a patch. Review [security boundaries](../SECURITY.md) before enabling any integration.
