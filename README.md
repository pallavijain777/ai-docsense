# AI DocSense
### _Cited answers • Reviewed extraction • AI agents_

<p>
<a href="https://pallavijain.com/docsense/"><img src="https://img.shields.io/badge/Live%20Demo-0078D4?style=for-the-badge&logo=googlechrome&logoColor=white" alt="Live demo" /></a> <img src="https://img.shields.io/badge/Claude-D97757?style=for-the-badge&logo=anthropic&logoColor=white" alt="Claude" /> <img src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" /> <img src="https://img.shields.io/badge/Next.js-000000?style=for-the-badge&logo=nextdotjs&logoColor=white" alt="Next.js" /> <img src="https://img.shields.io/badge/Postgres%20%2B%20pgvector-4169E1?style=for-the-badge&logo=postgresql&logoColor=white" alt="Postgres + pgvector" /> <img src="https://img.shields.io/badge/Azure%20Container%20Apps-0078D4?style=for-the-badge" alt="Azure" />
</p>

![AI DocSense](docs/images/landing.png)

## Overview
**AI DocSense** is a multi-tenant **document AI platform** that turns business documents into **answers you can verify** and **data you can trust**. It works with any PDF or Word file: set up a workspace for any document type with your own fields and checks (or let Claude suggest them from a sample), or start from the three ready-made workspaces (contracts, invoices and tenders) that show every feature end to end.

- **Ask** a question about any document and get an answer where every sentence cites the exact passage and page, or a clear "the documents don't say".
- **Extract** the fields each document type needs into a table, with a confidence score and source quote for every value, **business-rule checks**, and a **human review queue** with an audit trail. Fields and rules are configuration, not code.
- **Run AI agents** that turn a tender into a verified compliance checklist and show every step they took.

It is built the way production AI should be: **data separated per customer by the database itself**, **hard spending caps on every AI call**, **prompt-injection defence**, and **quality measured on an expert-labelled test set**, not claimed.

> _The live demo is a self-initiated portfolio project. Contracts are public [CUAD v1](https://www.atticusprojectai.org/cuad) documents (The Atticus Project, CC BY 4.0); invoices and tenders are synthetic, from fictional companies. Not legal advice._

---

## 🌟 Key Capabilities

| 🤖 Feature | 💡 Description |
|:--|:--|
| **Ask with citations** | Answers stream as they are written. Every factual sentence cites `[S1]…[Sn]`, which opens the exact page with the passage highlighted. Citations are **verified by the server**, not trusted from the model. |
| **Honest refusals** | In the large sample workspace, a relevance check refuses before any AI call when nothing matches. Small workspaces are read in full. Either way the model answers `NOT_FOUND` when the sources don't support an answer. |
| **Any document type** | Create a workspace for leases, CVs, purchase orders, reports or anything else. Define its fields and checks on the **Fields & checks** page, or upload a sample and **Claude suggests the fields** (about $0.0005). No code, no redeploy. |
| **Configurable extraction** | Each workspace defines its own fields (money, dates, choices, text). Every value carries a verbatim quote that the server locates in the document; confidence combines model certainty with whether the quote really exists. |
| **Business-rule checks** | Rules are configuration, not code, and editable in the app: totals add up, dates in order, required fields, duplicates across documents, amounts far above a supplier's usual. |
| **Human review & audit trail** | A queue of uncertain values and failed checks. Approve, correct or reject; every decision is logged (old value, new value, note) and checks re-run immediately. Export to CSV. |
| **Compare** | The same fields side by side across 2–6 documents, with missing, differing and unusual values flagged. |
| **Checklist agent** | A LangGraph agent maps a tender's sections, extracts each requirement, **verifies it word-for-word against the document**, and compiles a checklist and deadline timeline. Every step is shown in an agent trace. |
| **Query planner** | Multi-part questions are split into focused searches only when the question needs it. |
| **Contextual retrieval** | Every search chunk carries a context line (document title and section heading) that is embedded with it, searched by keyword search and seen by the reranker. Free: no AI call. |
| **Complete list answers** | "Which contracts renew automatically?" can't be answered from five search results. List questions also get **every document's extracted fields**, so the model checks all of them; each citation opens the passage the value came from. |
| **Answer feedback** | Thumbs up or down on every answer, with an optional comment. Counts appear on the admin page; answers rated down are listed for the operator to fix. |

---

## 🛡️ Built for Production

| Concern | How it's handled |
|:--|:--|
| **Tenant isolation** | Postgres **row-level security** on every workspace table, with `FORCE ROW LEVEL SECURITY`. The API connects as a role that **cannot bypass it**; with no workspace set, queries return nothing. |
| **Group-based access** | Documents can be restricted to groups (e.g. Legal-only contracts). Enforced in the database, least privilege by default — switch "Viewing as" between Sales and Legal to see it. |
| **Prompt injection** | Three layers: detect on ingest, redact before any prompt, verify outputs. A planted attack in one sample tender is caught and removed; the agent never sees it. |
| **Cost control** | One model gateway for every AI call, with hard caps checked **before** each call (per visitor, per day, per month) that **fail closed**, plus a full cost ledger. |
| **Accounts** | Guest mode or free accounts. Passwords stored only as **Argon2id** hashes, sign-in rate limiting per email and network, no account enumeration. |
| **Evaluation** | An eval harness built from CUAD expert labels (153 items) for retrieval, answers, refusals and extraction. |

---

## 📊 Measured Results

Retrieval on 113 answerable CUAD questions across 14 clause types — does a top-5 section contain the expert-labelled clause?

| Search configuration | Hit rate | MRR |
|:--|:--|:--|
| Vector only | 65.5% | 0.45 |
| Hybrid (vector + keyword, RRF) | 58.4% | 0.39 |
| Hybrid + cross-encoder rerank | 73.5% | 0.56 |
| Hybrid + rerank + document scoping | 87.6% | 0.64 |
| **+ context line on every chunk (title and section heading)** | **95.6%** | **0.82** |

Hybrid alone was *worse* than vector-only: questions name a contract, and keyword search matched generic contract words across every contract. **Scoping the search to the named document** fixed it ([decision 3](docs/decisions.md)). Adding a **context line** to each chunk took the right section from 99 to 108 of 113 questions; most of the gain comes from the reranker seeing the line ([decision 11](docs/decisions.md)). The scoping and context rows were measured on the same day; the earlier rows are from the first build.

**List questions.** On 8 questions such as "Which agreements are governed by New York law?", scored against the CUAD expert labels for all 39 contracts, answers named **22 of 80** matching contracts before and **53 of 80** (average of 3 runs) after adding the extracted fields (precision 79% → 85%). The rest are mostly values the extraction got wrong or missed ([decision 12](docs/decisions.md)). Run it with `python -m app.evals.lists`.

On the synthetic invoices, the business-rule checks catch **all 6 planted problems with zero false alarms** against exact ground truth. Answer and extraction quality with real models will be published here once measured — only measured numbers are published.

---

## 🖼️ Screens

| Sample workspaces | Prompt-injection flagged on ingest | Costs & measured quality |
|:--:|:--:|:--:|
| ![Workspaces](docs/images/workspaces.png) | ![Tenders](docs/images/tenders-documents.png) | ![Costs and quality](docs/images/admin-quality.png) |

---

## 🏗️ System Architecture

![AI DocSense architecture](docs/images/architecture.png)

<sub>Diagram source: [docs/architecture/ai-docsense-architecture.html](docs/architecture/ai-docsense-architecture.html)</sub>

**Ask flow**
1. Small workspace? Read every document. Otherwise scope the question to the document(s) it names
2. Hybrid search over chunks with context lines: pgvector + Postgres full-text, fused with Reciprocal Rank Fusion
3. Rerank with a local cross-encoder (ONNX, free); list questions also get every document's extracted fields
4. Redact any prompt-injection text from the sources
5. Gateway checks the spending caps, then streams the answer from Claude
6. Server verifies every `[S#]` citation and records cost and latency

More detail: [docs/architecture.md](docs/architecture.md) · 10 architecture decisions: [docs/decisions.md](docs/decisions.md)

---

## ⚙️ Tech Stack

| Layer | Technologies |
|:--|:--|
| **AI Reasoning** | Anthropic Claude (Haiku 5.5 fast, Sonnet 5.5 strong), Azure OpenAI (switchable per workspace) |
| **Agents** | LangGraph (StateGraph, parallel fan-out, deterministic verify step) |
| **Retrieval** | pgvector (HNSW), Postgres full-text, RRF, fastembed ONNX (`bge-small-en-v1.5`, `ms-marco-MiniLM` reranker) |
| **Backend** | Python 3.12, FastAPI, SQLAlchemy (async), Alembic, SSE streaming |
| **Frontend** | Next.js 15, React 19, Tailwind CSS 4, light/dark theme |
| **Database** | Postgres 16 with row-level security |
| **Documents** | PyMuPDF, python-docx |
| **Security** | Argon2id, signed session cookies, RLS, prompt-injection detection |
| **Hosting** | Azure Container Apps (scale to zero), Neon serverless Postgres, GitHub Container Registry |

---

## 🧪 Demo Workspaces

| Workspace | Data | Shows |
|:--|:--|:--|
| **Contracts** | 39 CUAD contracts (CC BY 4.0) | Ask with citations, refusals, extraction, compare, Legal-only documents |
| **Invoices** | 24 synthetic invoices in 3 layouts, with planted problems and exact ground truth | Extraction, checks, review queue, compare, CSV export |
| **Tenders** | 4 synthetic public-sector tenders; one hides a prompt-injection attack | Checklist agent with step trace, deadlines, injection defence |

These are examples, not limits. Visitors can open a **private copy** of any sample, or create a private workspace for **any other document type**: upload a sample, accept or edit the fields Claude suggests, and Extract, Review, Compare and checks all work on it. Ask works on any uploaded document straight away.

---

## 🚀 Run Locally

Prerequisites: Docker Desktop, Python 3.12, Node 20 and pnpm.

```bash
cp .env.example .env            # add ANTHROPIC_API_KEY (or Azure OpenAI settings)
docker compose up -d            # Postgres 16 + pgvector on port 5544

cd apps/api
python -m venv .venv && .venv/Scripts/pip install -e ".[dev]"   # macOS/Linux: .venv/bin/...
alembic upgrade head            # schema + row-level security
python -m app.seed              # sample workspaces and their fields
python -I ../../data/scripts/fetch_cuad.py --count 40   # downloads CUAD (101 MB)
python -m app.load_cuad         # parse, chunk, embed (local models, free)
python ../../data/scripts/make_invoices.py && python -m app.load_invoices
python ../../data/scripts/make_tenders.py && python -m app.load_tenders
python -m app.seed              # again: marks the Legal-only contracts now that they are loaded
uvicorn app.main:app --port 8000

cd ../web && pnpm install && pnpm dev   # http://localhost:3000
```

**Tests:** `cd apps/api && pytest` — 43 tests covering data separation, the spending guard, citation checking, highlights and refusals, extraction scoring, the API flow, the invoice checks (exactly the 6 planted problems, zero false alarms), the agent, prompt-injection defence, group access, accounts, and custom workspaces (field and check validation, AI suggestions, values kept or cleared correctly when fields change, owner-only editing), and saved sample answers (served with no AI call, and never citing documents the viewer may not see). All run against a fake model provider, so they cost nothing. GitHub Actions runs them on every push to `main` and every pull request.

**Evals:** `python -m app.evals build | retrieval | answers --label v1 | extraction --label v1`

---

## ☁️ Deploy (Azure Container Apps)

One Container App runs two containers in the same replica: the Next.js site (public) and the FastAPI API (localhost only). It scales to zero when idle and is capped at one replica, so a demo costs close to nothing.

1. **Database** — create a Postgres database (e.g. Neon) and put its owner connection string in `.env.deploy` as `NEON_OWNER_URL`, then:
   ```bash
   apps/api/.venv/Scripts/python.exe infra/deploy/neon_setup.py
   ```
   This creates the non-owner app role (no RLS bypass), runs the migrations and copies the sample data.
2. **Images** — build and push:
   ```bash
   docker build -f apps/api/Dockerfile -t ghcr.io/<you>/docsense-api:<tag> .
   docker build -f apps/web/Dockerfile -t ghcr.io/<you>/docsense-web:<tag> .
   ```
3. **Deploy** — ARM template, no CLI extension needed:
   ```powershell
   infra/deploy/azure_deploy.ps1 -Tag <tag> -Registry ghcr.io/<you>
   ```
   Secrets go from `.env.deploy` (git-ignored) straight into Container App secrets.

---

## 📁 Project Layout

```
apps/api     FastAPI · ingest/ search/ ask/ extract/ review/ compare/ agents/ security/ gateway/ evals/ routes/
             alembic/ (schema + RLS) · tests/
apps/web     Next.js 15 · landing, auth, workspaces, Ask, Checklist agent, Extract, Review, Compare, Documents, Costs
data/        scripts to fetch CUAD and generate the synthetic invoices and tenders (downloads are git-ignored)
docs/        architecture, decisions, Phase 1 design
infra/       Postgres init (non-owner app role) · deploy/ (Neon setup, ARM template, deploy script)
```

---

## 👤 Author
**Pallavi Jain** — Engineering Leader • Full-Stack Architect • Applied AI  
LinkedIn: https://linkedin.com/in/pallavijain7 · Upwork: https://www.upwork.com/freelancers/~014829cdf53bdcf5f4

> _Document AI you can check, not just trust: every answer cited, every value reviewed, every AI call capped and measured._
