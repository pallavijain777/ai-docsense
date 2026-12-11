# Architecture

## Request flow: Ask

1. **Session.** One-click demo login creates an anonymous user and a signed httpOnly cookie. The web app proxies `/api` to FastAPI, so the cookie is first-party.
2. **Access.** `workspace_access` resolves the workspace and the visitor's role. Sample workspaces are read-only, and sandboxes are owner-only.
3. **Small workspaces are read in full.** Up to about 40,000 characters, every document goes to the model and steps 4–6
   are skipped, so vague questions work and lists are complete.
4. **Scope.** If the question names a document, search is limited to it ([decision 3](decisions.md)).
5. **Retrieve.**
   - The question is embedded locally (bge-small).
   - Vector search (pgvector HNSW, top 30 child chunks) and full-text search (top 30) run.
   - The two lists are merged with reciprocal rank fusion (k = 60).
   - Each chunk carries a context line (document title and section heading), which is embedded with it, searched by
     full-text search and seen by the reranker ([decision 11](decisions.md)).
   - The top 20 are reranked with a local cross-encoder.
   - Results are grouped into their parent sections (~1,500 tokens), and the top 5 become sources.
6. **Extracted fields for list questions.** "Which…/how many…/list…" questions not about one document also get every
   document's extracted fields as compact sources, so the model can check all documents ([decision 12](decisions.md)).
7. **Refusal gate.** In the shared samples, if the best rerank score is below the threshold (and no fields were added),
   the answer is "not found" with no AI call.
8. **Generate.** The gateway checks the spending caps, then streams from Claude Haiku 5.5 (or Azure OpenAI).
   - Sources are wrapped in `<source>` tags.
   - The model is told that content inside them is data, not instructions.
   - The first characters are held back until it is clear the reply isn't `NOT_FOUND`.
9. **Verify and save.** Citation markers are validated and mapped to page and character ranges (for a fields source:
   where that value was found). The answer, timings and cost are saved, and an audit event is written. The browser
   receives `stage`, `token`, `citations` and `done` server-sent events.
10. **Feedback.** Each answer has thumbs up/down (one rating per person, optional comment on a thumbs down). The admin
    page shows counts only; `python -m app.feedback_report` lists the answers rated down, for the operator.

## Request flow: Extract

1. Load the workspace's field schema and the document's pages.
2. One structured-output call (JSON schema enforced) returns, per field: `found`, `value`, `quote`, `page`, `certainty`.
3. For each value, the server:
   - normalises it by type,
   - locates the quote in the document (whitespace and case tolerant),
   - sets confidence = certainty, +0.08 if the quote is found, ×0.5 if not,
   - marks it `auto_accepted` at or above the review threshold (0.75), otherwise `needs_review`.
4. The values are saved, and the run's cost is recorded.

## Ingestion

PDF, DOCX or TXT is processed as follows:
- **Parse.** Page texts are joined with a fixed separator, so every chunk, citation and value has stable character offsets.
- **Chunk.** Parents are split at clause and section headings where possible. Children (~250 tokens) overlap slightly.
- **Context.** Each child gets a context line: the document title and the nearest section heading above it.
- **Embed.** Children are embedded locally with their context line (free).
- **Store.** Everything is stored under the workspace.
- **Deduplicate.** Files are deduplicated by SHA-256 per workspace.

## Data model (Postgres 16)

| Group | Tables |
|---|---|
| Platform (no RLS; API-checked) | `workspaces`, `users`, `memberships`, `ai_calls` (cost ledger, with scope public/admin), `audit_log` |
| Workspace (RLS) | `field_definitions`, `documents`, `document_pages`, `chunks` (tsvector + vector(384)), `answers`, `extraction_runs`, `extracted_values`, `reviews`, `eval_sets`, `eval_items`, `eval_runs`, `eval_results` |

## Hosting (live)

| Part | Service |
|---|---|
| Web + API | Azure Container Apps, consumption plan: one app, the API runs as a sidecar; scales to zero, local models load at start-up |
| Database | Neon serverless Postgres with pgvector |
| Container images | GitHub Container Registry, one tag per release |
| Deployment | ARM template plus `infra/deploy/azure_deploy.ps1` |
| Cost guard | Spending caps in the model gateway, plus an Azure budget alert |

Diagram: [images/architecture.png](images/architecture.png) (source: [architecture/ai-docsense-architecture.html](architecture/ai-docsense-architecture.html)).
