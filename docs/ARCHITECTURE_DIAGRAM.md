# Architecture diagram (D-3)

Two views of the evaluation system:
1. **Components:** what runs where, and where the core ends and the option begins.
2. **One evaluation run:** the flow from start to verdict.

GitHub renders both Mermaid diagrams. The text design, with the reasons behind it, is
in `ARCHITECTURE.md`.

## 1. Components, and where the core ends

```mermaid
flowchart LR
  subgraph clients["Clients"]
    UI["Dashboard<br/>React · Render static site"]
    CLI["ai-eval CLI<br/>exit 0 / 1 / 2"]
  end

  subgraph render["Render, free plan"]
    subgraph api["ai-eval-api · FastAPI backend"]
      direction TB
      ROUTES["api/<br/>routes · operator key on writes"]
      SERVICES["services/<br/>datasets · runs · policies"]
      PERSIST["persistence/<br/>SQLAlchemy models"]
      subgraph core["core/ · application-agnostic"]
        ORCH["orchestrator<br/>calls, timeouts, latency"]
        AGG["aggregation<br/>N/A excluded · bootstrap · p50/p95"]
        CERT["certification<br/>gates → decision"]
        REG["registry · contracts · hashing"]
      end
      subgraph plugins["Application plugins"]
        RAG["Option A<br/>RAG connector and retrieval checks"]
        CHAT["Option B<br/>Streaming connector and dialogue checks"]
        CREDIT["Option C<br/>Prediction connector and classifier checks"]
      end
      ROUTES --> SERVICES
      SERVICES --> PERSIST
      SERVICES --> ORCH
      ORCH --> AGG --> CERT
      ORCH -. "Connector and check contracts" .-> RAG
      ORCH -. "Connector and check contracts" .-> CHAT
      ORCH -. "Connector and check contracts" .-> CREDIT
    end
    BOT["clef-rag-bot<br/>BM25 over 38 handbook documents"]
    subgraph targets["Combined B/C target service"]
      FAQ["Scoped bank FAQ assistant"]
      MODEL["Logistic regression and random forest"]
    end
  end

  DB[("Neon PostgreSQL<br/>runs · observations · results<br/>metrics · decisions · datasets")]
  LLM["OpenRouter<br/>openai/gpt-4o-mini-2024-07-18"]
  POLICY["Versioned YAML release policies"]

  UI -- "HTTPS JSON" --> ROUTES
  CLI -- "HTTPS JSON" --> ROUTES
  UI -. "wake-up GET /health" .-> BOT
  CLI -. "wake-up GET /health" .-> BOT
  POLICY -- "loaded at startup" --> SERVICES
  PERSIST --> DB
  RAG -- "POST /query + bearer token" --> BOT
  CHAT -- "POST /v1/chat/completions + bearer token" --> FAQ
  CREDIT -- "POST /predict/logistic or /predict/forest" --> MODEL
  BOT -- "excerpts + question" --> LLM
  FAQ -- "FAQ scope + dialogue history" --> LLM
```

**Reading it:**
- **The core** (`backend/app/core`) knows test cases, observations, check results,
  metrics, policies and decisions. It has no idea what a RAG bot is. It imports only
  the standard library and Pydantic, which
  `backend/tests/architecture/test_import_boundaries.py` enforces.
- **The plugins** supply HTTP connectors and case or run checks through
  `core/contracts.py`. The registry loads all three.
- **The targets** are separate FastAPI applications. The evaluator calls them
  over HTTP. Its import boundary tests protect the separation.
- **The LLM** generates responses in A and B. Checks compute scores in code.
- **The wake-up requests** come from the client, not the backend: on Render, a
  request from inside Render did not wake a sleeping free service (AI_LOG W-16).

## 2. One evaluation run with Option A

```mermaid
sequenceDiagram
  autonumber
  actor Op as Operator (CLI or dashboard)
  participant Bot as RAG bot (under test)
  participant API as API + run service
  participant DB as PostgreSQL
  participant Core as Core (orchestrator, aggregation)
  participant RAG as RAG plugin (connector + checks)
  participant LLM as OpenRouter LLM

  Op->>Bot: GET /health, to wake it from outside Render
  Op->>API: POST /runs {application, published version, policy, seed}
  API->>DB: run QUEUED, with frozen copies of the config and the policy
  API-->>Op: 202, run id
  API->>DB: claim QUEUED → RUNNING (compare-and-set), load the cases
  API->>Bot: warm-up GET, retried for up to 120 s, outcome stored
  API->>Core: RunSpec (cases, dataset checksum, checks, seed)
  Core->>Core: refuse unless the cases match the published checksum
  par each case, bounded concurrency, timeout
    Core->>RAG: connector.execute(case)
    RAG->>Bot: POST /query {question, top_k}
    Bot->>LLM: top-k excerpts + question
    LLM-->>Bot: {answerable, answer, cited_chunk_ids}
    Bot-->>RAG: answer + ranked chunks
    RAG-->>Core: observation, timed by the core
  end
  loop each observation × each check
    Core->>RAG: check.evaluate(case, observation)
    RAG-->>Core: PASS / FAIL / NOT_APPLICABLE, reason, evidence
  end
  Note over Core: a failed call becomes ERROR results without calling the checks
  Core->>Core: aggregate: N/A excluded, ERROR counts as failure, Wilson or bootstrap intervals, p50/p95
  Core-->>API: RunResult
  API->>API: certify the metrics against the stored policy copy
  API->>DB: store observations, results, metrics and decision in one transaction, only if still RUNNING
  Op->>API: GET /runs/{id} until finished
  API-->>Op: decision, gates, failing cases → exit code 0 / 1
```

**Where each object is stored** (invariant 4): observations, check results, metrics
and the decision are separate tables. The report reaches a failing case and its
evidence in two clicks (R-12): Runs → run → case.

Options B and C use the same run sequence and stores. The conversation connector
posts a seeded multi-turn history, records streaming replies and measures the
first visible delta at each turn. The classifier connector posts one feature
object per case. Its run checks use all predictions for calibration, fairness
and PSI. The operator publishes a digest-reviewed dataset version before
queuing either pattern. [Published datasets and stored reports](RELEASE_RESULTS.md)
