# AI DocSense: Phase 1 design (for approval)

## Phase 1 scope

The Phase 1 smaller version includes:
- **Platform core:** workspaces, demo login, model gateway, cost ledger, audit log, spending caps.
- **Contracts workspace:** built from CUAD.
- **Ask:** streamed answers with citations, or "not found in your documents".
- **Extract:** schema-driven fields with a confidence score and the source quote and page. The review *table* exists in Phase 1; the full review queue UI comes in Phase 2.
- **Evals:** an eval set built from CUAD labels, run from the command line, with results shown on an eval page.

**Not in Phase 1:**
- Invoices and Tenders workspaces
- Compare
- Agents
- Roles UI
- Azure Document Intelligence (scans)
- Hosting

Hosting is the last step of Phase 1 and needs a separate go-ahead, because it creates cloud resources.

## 1. Repository layout

```
ai-docsense/
├─ BRIEF.md
├─ README.md
├─ docker-compose.yml          # postgres (pgvector), api, web
├─ .env.example                # every setting documented; real .env is git-ignored
├─ apps/
│  ├─ api/                     # Python 3.12 · FastAPI
│  │  ├─ app/
│  │  │  ├─ main.py            # app factory, routers, middleware
│  │  │  ├─ config.py          # pydantic-settings
│  │  │  ├─ db/                # SQLAlchemy models, session (sets workspace for RLS)
│  │  │  ├─ auth/              # demo login, signed cookie, membership checks
│  │  │  ├─ ingest/            # parse (PyMuPDF, python-docx) → pages → parent/child chunks → embed
│  │  │  ├─ search/            # vector, full-text, rank fusion, rerank
│  │  │  ├─ ask/               # answer pipeline, citations, refusal decision, SSE
│  │  │  ├─ extract/           # field schema → structured output → confidence + source
│  │  │  ├─ gateway/           # one interface; providers: anthropic, azure_openai, fake (tests)
│  │  │  ├─ ledger/            # AI call logging, pricing table, budget guard
│  │  │  ├─ audit/             # audit log writer
│  │  │  ├─ evals/             # dataset builder, runner, metrics, LLM judge
│  │  │  └─ routes/            # HTTP routers
│  │  ├─ alembic/              # migrations (incl. RLS policies)
│  │  ├─ tests/                # unit + data-separation tests
│  │  └─ pyproject.toml
│  └─ web/                     # Next.js 15 · TypeScript · Tailwind
│     ├─ app/
│     │  ├─ page.tsx           # landing: what it is, pick a demo workspace
│     │  ├─ w/[slug]/ask/      # chat with citations + source viewer
│     │  ├─ w/[slug]/documents/
│     │  ├─ w/[slug]/extract/  # documents × fields table
│     │  └─ admin/             # costs, AI calls, audit, evals
│     ├─ components/  lib/
│     └─ package.json
├─ data/
│  ├─ scripts/fetch_cuad.py    # downloads CUAD, picks ~40 contracts, keeps licence + credit
│  └─ evalsets/                # generated eval items (jsonl)
└─ docs/
   ├─ PHASE1_DESIGN.md
   ├─ architecture.md          # diagram + flow
   └─ decisions/               # short ADRs: one per key decision (feeds the case study)
```

## 2. Key technical choices for Phase 1

| Area | Choice | Why |
|---|---|---|
| Parsing | PyMuPDF (PDF) and python-docx; text kept per page with character offsets | CUAD contracts are text PDFs. Offsets make exact source highlighting possible. Scans come in Phase 2 |
| Chunking | Parent sections (~1,500 tokens, split on headings and clauses where possible); child chunks (~250 tokens) for search | Precise matching, enough context for the model |
| Embeddings | Local `bge-small-en-v1.5` (384-dim) via fastembed (ONNX, no GPU, free); Azure embeddings optional | Zero cost per document, fast on CPU, easy to host |
| Search | pgvector (HNSW) + Postgres full-text (`tsvector`, GIN) → reciprocal rank fusion → local cross-encoder rerank (fastembed); Cohere optional | Postgres only: one database, nothing else to host |
| Refusal | Answers only from the retrieved sections. It refuses when the top rerank score is under a threshold, or when the model reports the answer is not supported. The threshold is tuned on unanswerable eval items | "Not found" is measured, not hoped for |
| Citations | Model returns claims with chunk IDs; the server checks each ID was actually retrieved and maps it to document, page and quote | No invented sources |
| Extraction | Fields come from the workspace schema. The model returns JSON (value, quote, chunk ID, self-rated certainty). Confidence combines certainty, whether the quote is found verbatim, and retrieval score. Below threshold → `needs_review` | Configurable for any document type |
| Model gateway | `generate(tier="fast"\|"strong", messages, schema=None, stream=False)`. Providers: Anthropic (Haiku = fast, Sonnet = strong) and Azure OpenAI (mini = fast, full = strong). Default provider is set per workspace and switchable in admin | One interface, easy switch, every call metered |
| Data separation | Postgres row-level security on every workspace table. The API sets `app.workspace_id` per request and connects as a non-owner role. A test proves workspace B cannot read workspace A, even with a bad query | Separation enforced by the database, not by remembering a filter |
| Auth (demo) | One-click demo login creates a session cookie (signed, httpOnly) for a demo user with viewer or editor access to that workspace | Simple now; real sign-up later |
| Spend control | Before every AI call, check the global daily and monthly caps, the per-session token cap, and input size. Fail closed. Featured sample questions serve saved answers (no AI cost) | Public demo can't run up a bill |
| Rate limiting | Postgres-backed counters (no Redis in Phase 1) | Fewer moving parts |

## 3. Database schema

All IDs are UUIDs. Every table with a `workspace_id` has an RLS policy.

**Workspaces and access**
- `workspaces`: id, slug, name, doc_type, description, settings jsonb (default provider, refusal threshold, review threshold), created_at
- `users`: id, email (nullable for demo users), display_name, is_demo, created_at
- `memberships`: user_id, workspace_id, role (`owner` | `editor` | `viewer`). Role-based document access arrives in Phase 3.
- `field_definitions`: id, workspace_id, key, label, type (`text` | `date` | `money` | `number` | `boolean` | `enum` | `duration`), instructions, required, enum_values jsonb, position

**Documents and search**
- `documents`: id, workspace_id, title, filename, mime, sha256 (dedupe), page_count, status (`uploaded` | `processing` | `ready` | `failed`), error, source, licence, uploaded_by, created_at
- `document_pages`: document_id, workspace_id, page_no, text
- `chunks`: id, workspace_id, document_id, parent_id (null for parents), kind (`parent` | `child`), page_start, page_end, char_start, char_end, text, token_count, `tsv` tsvector (generated), `embedding` vector(384)

**Ask**
- `answers`: id, workspace_id, user_id, question, answer_text, status (`answered` | `not_found` | `blocked` | `error`), citations jsonb (document, page, quote, chunk ID), timings jsonb (embed, search, rerank, generate ms), provider, model, cost_usd, is_featured, created_at

**Extract**
- `extraction_runs`: id, workspace_id, document_id, status, provider, model, cost_usd, created_at
- `extracted_values`: id, run_id, workspace_id, document_id, field_id, value jsonb, confidence, page, quote, char_start, char_end, status (`auto_accepted` | `needs_review` | `approved` | `corrected` | `rejected`)
- `reviews`: id, value_id, workspace_id, reviewer_id, action, old_value, new_value, note, created_at. The table exists now; its UI comes in Phase 2.

**Production layer**
- `ai_calls`: id, workspace_id, user_id, purpose (`answer` | `extract` | `judge` | `embed` | `rerank`), provider, model, input_tokens, output_tokens, cost_usd, latency_ms, status, error, request_id, created_at
- `spend_limits`: scope (`global` | `workspace` | `session`), period (`day` | `month`), limit_usd. Limits are checked against sums from `ai_calls`.
- `audit_log`: id, workspace_id, actor_id, action, entity_type, entity_id, details jsonb, created_at

**Evals**
- `eval_sets`: id, workspace_id, name, version, source
- `eval_items`: id, set_id, category (`fact` | `multi_step` | `unanswerable` | `extraction`), question, expected_answer, expected_document_id, expected_spans jsonb
- `eval_runs`: id, set_id, config jsonb (search mode, reranker on/off, provider/model), metrics jsonb, cost_usd, created_at
- `eval_results`: run_id, item_id, answer, retrieved jsonb, scores jsonb

## 4. API endpoints (`/api/v1`)

**Auth**
- `POST /auth/demo-login` with `{workspace}`: sets the session cookie
- `GET /me`
- `POST /auth/logout`

**Workspaces**
- `GET /workspaces`: list of public demo workspaces
- `GET /w/{slug}`: details plus field definitions
- `PUT /w/{slug}/fields`: edit the field schema (owner only; locked in the public demo)

**Documents**
- `GET /w/{slug}/documents`
- `POST /w/{slug}/documents`: upload (limits on size, pages and count per session)
- `GET /w/{slug}/documents/{id}`: metadata and status
- `GET /w/{slug}/documents/{id}/pages/{n}`: page text, for the source viewer
- `GET /w/{slug}/documents/{id}/file`: original PDF

**Ask**
- `POST /w/{slug}/ask`: **SSE stream** with events `stage` (searching / reranking / writing), `token`, `citations`, `done` (status, cost, timings)
- `GET /w/{slug}/answers`: history for this session
- `GET /w/{slug}/answers/featured`: saved answers to the sample questions
- `GET /w/{slug}/answers/{id}`

**Extract**
- `POST /w/{slug}/documents/{id}/extract`
- `GET /w/{slug}/extractions/table`: documents × fields, with value, confidence and status
- `GET /w/{slug}/extractions/values/{id}`: value with source quote and page

**Admin (owner)**
- `GET /admin/costs?range=`: totals, per purpose, per model, cost per answer
- `GET /admin/ai-calls`
- `GET /admin/audit`
- `GET /admin/budget`: spend against caps
- `PUT /admin/provider`: switch the default model provider

**Evals and health**
- `GET /w/{slug}/evals/runs`
- `GET /w/{slug}/evals/runs/{id}`. Runs start from the command line only (`python -m app.evals run`), never from the public site.
- `GET /health`

## 5. Contracts workspace

**Data:** about 40 CUAD contracts, credited as "CUAD v1, The Atticus Project, CC BY 4.0".

**Fields** (each maps to a CUAD label, so extraction accuracy can be measured):
- Parties
- Agreement date
- Effective date
- Expiration date
- Renewal term
- Notice period to terminate renewal
- Governing law
- Cap on liability
- Termination for convenience
- Exclusivity

**Eval set:** about 150 items built from CUAD labels.
- **Fact questions** asked about a specific contract, e.g. "What law governs the X agreement?"
- **Unanswerable items:** labels that are empty for that contract. These measure refusals honestly.
- **Extraction checks** against labelled spans.

**Metrics:**
- retrieval hit rate
- citation precision
- faithfulness (LLM judge)
- refusal accuracy
- field accuracy
- cost per answer
- P95 response time

**Before/after runs:**
- vector only
- hybrid
- hybrid + rerank

## 6. Estimated Phase 1 order (~30 h)

1. Repo setup, Docker Compose Postgres, schema and RLS, demo seed (4 h)
2. Ingestion and search, CUAD loader (6 h)
3. Gateway, ledger, spend guard (4 h)
4. Ask with streaming, citations and refusal (5 h)
5. Extract plus the documents × fields table (4 h)
6. Web UI: landing, ask, documents, extract, admin costs (5 h)
7. Eval builder and runner, eval page (3 h)
8. *Hosting, after a separate go-ahead* (in Phase 1 scope, outside the estimate)
