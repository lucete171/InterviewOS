# InterviewOS — Architecture Document

> **Product:** AI Interview Copilot SaaS that produces deeply personalized, company-specific interview prep by combining a candidate's portfolio, the target company's JD/site, and their accumulated interview history (incl. recurring weaknesses).
>
> **Locked tech decisions:**
> - **Vector DB:** pgvector inside Supabase Postgres
> - **LLM:** OpenAI `gpt-4o-mini` primary; embeddings `text-embedding-3-small` (1536-d)
> - **Reranker:** Cohere Rerank API (`rerank-english-v3.0`) — pluggable to local `bge-reranker-base` later
> - **Multi-tenancy:** Shared DB + Row-Level Security
> - **Auth/Infra:** Supabase (Auth + Postgres + pgvector + Storage + RLS) + Next.js on Vercel + FastAPI on Fly.io / Railway
> - **Agent framework:** LangGraph (Python)

---

## Table of Contents

1. [High-Level System Architecture](#1-high-level-system-architecture)
2. [Detailed Backend Architecture](#2-detailed-backend-architecture)
3. [RAG Pipeline Architecture](#3-rag-pipeline-architecture)
4. [Multi-Agent Workflow Architecture](#4-multi-agent-workflow-architecture-langgraph)
5. [Database Schema Design](#5-database-schema-design)
6. [API Design](#6-api-design)
7. [Folder Structure](#7-folder-structure)
8. [SaaS Multi-Tenant Strategy](#8-saas-multi-tenant-strategy)
9. [Vector DB Structure](#9-vector-db-structure-pgvector-specifics)
10. [Interview Memory Design](#10-interview-memory-design)
11. [Retrieval Strategy](#11-retrieval-strategy)
12. [Prompt Engineering Strategy](#12-prompt-engineering-strategy)
13. [Sequence Diagrams](#13-sequence-diagrams)
14. [MVP Roadmap (summary)](#14-mvp-roadmap-summary)
15. [Scalability Considerations](#15-scalability-considerations)
16. [Security Considerations](#16-security-considerations)
17. [Recommended Deployment Architecture](#17-recommended-deployment-architecture)
18. [Example Interview Workflow](#18-example-interview-workflow)
19. [Example Retrieval Flow](#19-example-retrieval-flow)
20. [Example Evaluation Flow](#20-example-evaluation-flow)

---

## 1. High-Level System Architecture

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                              Client (Browser)                                 │
│   Next.js 14 App Router · Tailwind · shadcn/ui · React Server Components      │
└───────────────┬──────────────────────────────────────────────────────────────┘
                │ HTTPS (JWT from Supabase)
                ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│                       Edge / API Gateway (Vercel)                            │
│   - Next.js Route Handlers (auth-gated proxy + light mutations)              │
│   - Streams chat/SSE responses from FastAPI back to client                   │
└───────────────┬──────────────────────────────────────────────────────────────┘
                │ Service-to-service JWT (verified via Supabase JWKS)
                ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│                      FastAPI Orchestrator (Fly.io / Railway)                 │
│   ┌─────────────────────┐   ┌──────────────────────┐  ┌──────────────────┐  │
│   │ HTTP API (REST/SSE) │   │ LangGraph Multi-Agent│  │ Worker (Arq)     │  │
│   │ /apps /sessions ... │──▶│  Interviewer / Eval. │  │ ingestion, embed │  │
│   │                     │   │  Researcher / Tailor │  │ heavy summariz.  │  │
│   └─────────────────────┘   └──────────────────────┘  └──────────────────┘  │
└──────┬───────────────────────────┬──────────────────────────┬────────────────┘
       │                           │                          │
       ▼                           ▼                          ▼
┌──────────────┐          ┌──────────────────┐       ┌────────────────────┐
│ Supabase     │          │ OpenAI API       │       │ Cohere Rerank API  │
│  Postgres    │          │  gpt-4o-mini     │       │  rerank-english-v3 │
│  pgvector    │          │  embedding-3-s   │       └────────────────────┘
│  Auth (JWT)  │          └──────────────────┘
│  Storage     │          ┌──────────────────┐
│  RLS         │          │ Notion API       │
└──────────────┘          └──────────────────┘
                          ┌──────────────────┐
                          │ Firecrawl        │
                          │ (homepage scrape)│
                          └──────────────────┘
```

**Layered responsibilities**

| Layer | Responsibility |
|---|---|
| **Next.js (Vercel)** | Presentation, auth UI, chat surface, SSE consumer. *No business logic beyond input validation.* |
| **FastAPI (Fly.io)** | Orchestration, agent graphs, RAG pipeline, ingestion workers, evaluation logic. |
| **Supabase Postgres** | Source of truth — users, applications, sessions, turns, chunks, embeddings, weaknesses, resume versions. |
| **Supabase Storage** | Raw PDF / Notion / HTML artifact storage. |
| **External APIs** | LLM (OpenAI), embeddings (OpenAI), reranker (Cohere), scraping (Firecrawl), Notion. |

**Why this split?** Next.js gives us best-in-class DX for the Linear/Notion-style UI; FastAPI gives Python-native LangGraph / embedding ergonomics. Supabase removes ~4 weeks of auth + DB + RLS + storage plumbing.

---

## 2. Detailed Backend Architecture

### 2.1 Process model
- **API process** (FastAPI + Uvicorn): synchronous request/response + SSE streaming.
- **Worker process** (Arq, Redis-backed): async ingestion (PDF parse, chunk, embed, scrape) — anything > 2 s.
- **Scheduler** (Arq cron): nightly weakness-trend recomputation, embedding compaction.

### 2.2 Backend layers
```
app/
├── api/            # FastAPI routers (HTTP edge)
├── services/       # Business logic, transaction boundary
├── agents/         # LangGraph graphs + agent nodes
├── rag/            # Ingestion, chunking, embedding, retrieval, rerank
├── repositories/   # Async DB access (asyncpg / SQLAlchemy 2.0)
├── models/         # Pydantic schemas + ORM models
├── core/           # Config, security, dependencies, errors, logging
└── workers/        # Arq job definitions
```

### 2.3 Critical cross-cutting concerns
- **Auth.** Supabase issues JWT (RS256). FastAPI verifies via JWKS, extracts `sub` → `user_id`. Every request carries `user_id`; RLS does the rest.
- **Tenancy enforcement.** Repository layer either:
  1. Sets `SET LOCAL request.jwt.claims = $jwt` on the connection so RLS policies apply, **or**
  2. Uses Supabase service role *only* in admin/worker contexts with explicit `WHERE user_id = $1`.
- **Streaming.** All interview responses use Server-Sent Events. LangGraph nodes emit incremental tokens through an `asyncio.Queue` → SSE.
- **Idempotency.** Ingestion jobs keyed by `sha256(file_bytes)` to dedupe re-uploads.
- **Error model.** RFC 7807 `application/problem+json`. LLM errors retried with exponential backoff (max 3, jittered).

### 2.4 Observability
| Concern | Tool |
|---|---|
| Logs | structlog → JSON → Logtail / Axiom |
| Traces | OpenTelemetry → Honeycomb (free tier). One span per agent node, embedding call, retrieval. |
| LLM tracing | Langfuse (managed at MVP) for prompt/response/eval audit |
| Metrics | `/metrics` Prometheus → Grafana Cloud free tier |

---

## 3. RAG Pipeline Architecture

### 3.1 Ingestion → Embedding flow
```
upload  ─▶  Storage (PDF/HTML/MD)
   │
   ▼
parse  ─▶  PyMuPDF (PDF) | Notion API → MD | Firecrawl → MD
   │
   ▼
heading-aware split  ─▶  blocks (H1/H2/H3 boundaries preserved)
   │
   ▼
semantic chunking  ─▶  ~500 tokens, 15% overlap, respect block boundaries
   │
   ▼
metadata enrichment  ─▶  {source_type, application_id, user_id,
                          heading_path, page, project_name?, doc_id}
   │
   ▼
embed (text-embedding-3-small, batch=100)  ─▶  1536-d vectors
   │
   ▼
upsert  ─▶  documents + chunks + chunk_embeddings (pgvector ivfflat)
```

### 3.2 Retrieval flow (Hybrid + Rerank)
```
query (interview-aware composite)
        │
        ├─▶ BM25 (Postgres ts_rank over tsvector)  ──┐
        │                                            ├─▶ RRF merge (k=60)
        └─▶ Dense (pgvector cosine, ivfflat probes) ─┘
                                                     │
                                          top_k=40 candidates
                                                     │
                                       Cohere Rerank (rerank-english-v3.0)
                                                     │
                                              top_n=8 final
                                                     │
                                       inject as <context> into agent prompt
```

**Why hybrid + RRF + rerank?** BM25 catches exact terms (frameworks, company names, error codes); dense catches semantics. RRF (Reciprocal Rank Fusion) needs no score normalization. Rerank fixes the 30%+ of cases where top-1 dense is topically right but practically wrong.

### 3.3 Chunking strategy details
| Source | Strategy |
|---|---|
| **PDF** | PyMuPDF with layout preservation. Detect headings via font-size delta + bold. Tables → markdown. |
| **Notion** | Native blocks → MD. Preserve `database` rows as separate chunks. |
| **Homepage** | Firecrawl → MD; strip nav/footer; one chunk per `<section>` / H2. |
| **JD** | Treat as one document; sectionize on "Requirements / Responsibilities / Nice-to-have". |
| **Interview history** | Each `(question, answer, evaluation)` is one chunk — see §10. |

### 3.4 Index configuration (pgvector)
- `ivfflat` with `lists = ceil(sqrt(n_rows))`; rebuild nightly when row count doubles.
- `probes = 10` at query time (tunable via env).
- Migrate to `hnsw` once a tenant exceeds ~500 k chunks.

### 3.5 Scoped retrieval
Every query carries `application_id`. SQL filter `WHERE application_id = $1` runs *before* ANN, so each company application has its own retrieval universe.

---

## 4. Multi-Agent Workflow Architecture (LangGraph)

### 4.1 Agents

| Agent | Responsibility | Inputs | Outputs |
|---|---|---|---|
| **CompanyResearchAgent** | One-shot per application: scrape JD + homepage, extract tech stack, values, priorities | `jd_text`, `homepage_url` | `CompanyProfile` JSON |
| **InterviewerAgent** | Generate next question; pick category (technical / behavioral / CS / pressure / project); adapt difficulty | session state, retrieval ctx | question + metadata |
| **FollowUpAgent** | Decide if user's answer warrants a probe; generate it | last turn, evaluation | follow-up Q or null |
| **EvaluatorAgent** | Score answer; STAR (behavioral) or PREP (technical); detect vagueness | Q, A, rubric, retrieval ctx | rubric scores + diagnosis |
| **ResumeTailorAgent** | Rewrite resume sections aligned to `CompanyProfile` | resume chunks, profile | tailored MD |
| **WeaknessAnalyzerAgent** | Run nightly: cluster recurring weaknesses across sessions | last N evaluations | `WeaknessProfile` |

### 4.2 Interview session graph (LangGraph)

```
            ┌─────────────────────────┐
            │    START (session_id)   │
            └──────────┬──────────────┘
                       ▼
              ┌────────────────┐
              │  Retriever     │  ← hybrid+rerank over portfolio+JD+history
              └───────┬────────┘
                      ▼
              ┌────────────────┐
              │ Interviewer    │  ← decides category + asks question
              └───────┬────────┘
                      ▼
                 [user answers]
                      ▼
              ┌────────────────┐
              │  Evaluator     │  ← STAR/PREP + scores + improved answer
              └───────┬────────┘
                      ▼
              ┌────────────────┐
              │ FollowUpRouter │
              └─┬─────────────┬┘
                │follow-up    │new question
                ▼             ▼
        ┌──────────────┐  ┌──────────────┐
        │ Interviewer  │  │ Interviewer  │
        │ (probe mode) │  │ (next topic) │
        └──────┬───────┘  └──────┬───────┘
               └───────┬─────────┘
                       ▼
                 (loop until N questions
                  or user ends session)
                       │
                       ▼
              ┌────────────────┐
              │ Session Summary│  ← roll up scores → weakness signals
              └────────┬───────┘
                       ▼
                      END
```

`SessionState = (messages, retrieved_ctx, last_evaluation, question_count, weakness_signals)`. Persisted to `interview_sessions.graph_checkpoint` after every node, so we can resume.

### 4.3 Why LangGraph (not raw chains)
- Cyclic graph (follow-ups loop back).
- Per-node observability via Langfuse.
- Checkpointing → "resume my interview tomorrow" works for free.
- Conditional edges express the FollowUpRouter cleanly.

---

## 5. Database Schema Design

All tables include `id uuid pk`, `created_at timestamptz default now()`, `updated_at`. RLS enabled on every user-owned table.

```sql
-- 1. Users (mirror of auth.users for app-side data)
profiles (
  id uuid pk references auth.users(id),
  email text, full_name text, plan text default 'free'
)

-- 2. Applications: one company target per row
applications (
  id uuid pk,
  user_id uuid not null references auth.users,
  company_name text not null,
  role_title text not null,
  homepage_url text,
  jd_raw text,
  status text default 'active',  -- active|archived
  unique (user_id, company_name, role_title)
)

-- 3. Documents: any uploaded artifact
documents (
  id uuid pk,
  user_id uuid not null,
  application_id uuid references applications,  -- nullable: portfolio shared
  source_type text not null,  -- portfolio|notion|jd|homepage|history
  storage_path text,
  origin_url text,
  sha256 text not null,
  parsed_at timestamptz,
  unique (user_id, sha256)
)

-- 4. Chunks
chunks (
  id uuid pk,
  document_id uuid references documents,
  user_id uuid not null,
  application_id uuid,            -- denormalized for fast filter + RLS
  source_type text not null,
  heading_path text,              -- "Experience > OpenAI > Summarizer"
  content text not null,
  content_tsv tsvector generated always as (to_tsvector('english', content)) stored,
  token_count int,
  ord int                         -- chunk order in source doc
)
create index on chunks using gin(content_tsv);
create index on chunks (user_id, application_id, source_type);

-- 5. Embeddings (separate so we can rebuild without touching chunks)
chunk_embeddings (
  chunk_id uuid pk references chunks on delete cascade,
  embedding vector(1536) not null,
  model text not null
)
create index on chunk_embeddings using ivfflat (embedding vector_cosine_ops)
  with (lists = 100);

-- 6. Company profile (output of CompanyResearchAgent)
company_profiles (
  application_id uuid pk references applications,
  user_id uuid not null,
  tech_stack jsonb,    -- ["Python","Postgres","React"]
  values jsonb,        -- ["customer-obsessed", "ship-fast"]
  priorities jsonb,
  raw_summary text,
  generated_at timestamptz
)

-- 7. Sessions
interview_sessions (
  id uuid pk,
  user_id uuid not null,
  application_id uuid not null references applications,
  mode text not null,           -- mixed|technical|behavioral|pressure|cs|project
  status text default 'active', -- active|completed|abandoned
  started_at timestamptz default now(),
  ended_at timestamptz,
  graph_checkpoint jsonb         -- LangGraph state for resume
)

-- 8. Turns: one Q+A+eval per row
session_turns (
  id uuid pk,
  session_id uuid not null references interview_sessions on delete cascade,
  user_id uuid not null,
  application_id uuid not null,
  ord int not null,
  category text,              -- technical|behavioral|cs|pressure|project|followup
  question text not null,
  answer text,
  retrieved_chunk_ids uuid[],
  evaluation jsonb,           -- {scores:{star:{}, prep:{}}, weaknesses:[], improved:'..'}
  created_at timestamptz default now()
)

-- 9. Weaknesses (rolled up)
weakness_profile (
  user_id uuid not null,
  application_id uuid,        -- null = global
  tag text not null,          -- "vague_impact", "no_metrics", "shallow_tradeoffs"
  count int default 1,
  last_seen_at timestamptz,
  examples uuid[],            -- session_turns.id
  primary key (user_id, application_id, tag)
)

-- 10. Resume versions
resume_versions (
  id uuid pk,
  user_id uuid not null,
  application_id uuid references applications,  -- null = canonical
  content_md text not null,
  diff_summary text,          -- "tightened impact metrics in Project A"
  created_at timestamptz default now()
)

-- 11. Notion / external integrations
external_connections (
  user_id uuid pk,
  notion_token_encrypted text,
  notion_workspace_id text
)
```

### RLS policies (template)
```sql
alter table applications enable row level security;
create policy app_owner on applications
  for all using (user_id = auth.uid())
  with check (user_id = auth.uid());
-- repeat for documents, chunks, sessions, turns,
-- weakness_profile, resume_versions, external_connections, company_profiles.
```

`chunk_embeddings` has no `user_id` directly → policy goes through `chunks`:
```sql
create policy emb_owner on chunk_embeddings
  for all using (
    exists(select 1 from chunks c
           where c.id = chunk_embeddings.chunk_id
             and c.user_id = auth.uid())
  );
```

---

## 6. API Design

REST + SSE. All paths under `/api/v1`. JWT in `Authorization: Bearer ...`.

| Method | Path | Purpose |
|---|---|---|
| POST   | `/applications` | Create application (company + role + JD + homepage) |
| GET    | `/applications` | List user's applications |
| GET    | `/applications/{id}` | Detail incl. company profile + counts |
| DELETE | `/applications/{id}` | Archive |
| POST   | `/applications/{id}/research` | Trigger CompanyResearchAgent (async job → 202) |
| POST   | `/documents` | Multipart upload (PDF). `application_id?` |
| POST   | `/documents/notion` | Body `{page_id}`, uses stored Notion token |
| GET    | `/documents` | List by `application_id` or global portfolio |
| DELETE | `/documents/{id}` | Cascades to chunks/embeddings |
| GET    | `/documents/{id}/status` | Ingestion job status |
| POST   | `/sessions` | Create session `{application_id, mode}` → returns id |
| GET    | `/sessions/{id}` | Session detail + turn history |
| POST   | `/sessions/{id}/answer` | Stream eval + next question (SSE) |
| POST   | `/sessions/{id}/end` | Finalize, run roll-up |
| GET    | `/sessions` | List filtered by application |
| GET    | `/applications/{id}/weaknesses` | Aggregated weakness profile |
| POST   | `/applications/{id}/resume/tailor` | Run ResumeTailorAgent → resume_version |
| GET    | `/applications/{id}/resume` | List resume versions |
| POST   | `/integrations/notion/connect` | OAuth-style hand-off |

### SSE event format on `/sessions/{id}/answer`
```
event: retrieval_done   data: {"chunks": 8}
event: evaluation       data: {"scores":{...},"weaknesses":[...]}
event: question_token   data: {"delta":"What "}
event: question_token   data: {"delta":"trade-off..."}
event: question_done    data: {"turn_id":"...","category":"technical"}
```

---

## 7. Folder Structure

```
InterviewOS/
├── apps/
│   ├── web/                          # Next.js 14 (App Router)
│   │   ├── app/
│   │   │   ├── (auth)/login/
│   │   │   ├── (app)/
│   │   │   │   ├── applications/
│   │   │   │   │   ├── page.tsx         # list + create
│   │   │   │   │   └── [id]/
│   │   │   │   │       ├── page.tsx     # overview
│   │   │   │   │       ├── interview/   # chat session UI
│   │   │   │   │       ├── weaknesses/
│   │   │   │   │       └── resume/
│   │   │   │   ├── library/             # global portfolio docs
│   │   │   │   └── settings/
│   │   │   └── api/                     # thin BFF proxies (optional)
│   │   ├── components/
│   │   │   ├── ui/                      # shadcn primitives
│   │   │   ├── chat/                    # ChatStream, MessageBubble
│   │   │   ├── upload/
│   │   │   └── eval/                    # ScoreRadar, ImprovedAnswerCard
│   │   ├── lib/
│   │   │   ├── supabase/{client,server}.ts
│   │   │   ├── api.ts                   # fetcher
│   │   │   └── sse.ts
│   │   └── tailwind.config.ts
│   │
│   └── api/                          # FastAPI
│       ├── app/
│       │   ├── main.py
│       │   ├── core/{config,security,deps,errors,logging}.py
│       │   ├── api/v1/
│       │   │   ├── applications.py
│       │   │   ├── documents.py
│       │   │   ├── sessions.py
│       │   │   ├── resume.py
│       │   │   └── integrations.py
│       │   ├── services/
│       │   │   ├── application_service.py
│       │   │   ├── ingestion_service.py
│       │   │   ├── session_service.py
│       │   │   └── resume_service.py
│       │   ├── agents/
│       │   │   ├── graphs/interview_graph.py
│       │   │   ├── nodes/{interviewer,evaluator,followup,researcher,tailor,weakness}.py
│       │   │   ├── prompts/             # versioned prompt templates
│       │   │   └── state.py             # SessionState TypedDict
│       │   ├── rag/
│       │   │   ├── parsers/{pdf,notion,web}.py
│       │   │   ├── chunker.py
│       │   │   ├── embedder.py
│       │   │   ├── retriever.py         # hybrid + RRF + rerank
│       │   │   └── reranker.py
│       │   ├── repositories/            # asyncpg-based
│       │   ├── models/                  # Pydantic + SQLAlchemy
│       │   ├── workers/{ingest,research,weakness}.py
│       │   └── tests/
│       ├── alembic/                     # migrations
│       └── pyproject.toml
│
├── docs/
│   ├── ARCHITECTURE.md                  # this file
│   ├── SUPABASE_SETUP.md                # first-time-user walkthrough
│   ├── MVP_ROADMAP.md
│   └── PROMPTS.md                       # canonical prompt library
│
├── infra/
│   ├── supabase/
│   │   ├── migrations/                  # SQL: schema + RLS
│   │   └── seed.sql
│   ├── docker/
│   │   ├── api.Dockerfile
│   │   └── docker-compose.yml           # local: postgres+pgvector+redis
│   └── fly/                             # fly.toml, deploy scripts
│
├── packages/
│   └── shared-types/                    # zod / pydantic-mirrored types
│
├── .env.example
├── README.md
└── turbo.json
```

---

## 8. SaaS Multi-Tenant Strategy

- **Identity.** Supabase Auth issues JWT containing `sub` (user uuid). All app tables reference `auth.users(id)`.
- **Isolation.** RLS at the row level. Every user-owned table has policy `user_id = auth.uid()`. We rely on Supabase's PostgREST + signed JWT *or* set `request.jwt.claims` from FastAPI before each query.
- **FastAPI ↔ Supabase.** Two connection paths:
  1. **User-scoped** asyncpg pool with `SET LOCAL ROLE authenticated; SET LOCAL request.jwt.claims = $1` — RLS enforces.
  2. **Service-role** pool reserved for workers/admin. Workers must always pass `user_id` in `WHERE`.
- **Application-level isolation.** Within a user, each `application_id` is its own retrieval universe. Service code adds `WHERE application_id = $1` on every chunk query.
- **Plans / limits.** Enforced in `application_service` (free: 1 application, 50 questions/day; pro: 10 applications, unlimited).
- **Storage isolation.** Supabase Storage bucket policies — path prefix `userId/applicationId/...` plus a bucket policy `owner = auth.uid()`.

---

## 9. Vector DB Structure (pgvector specifics)

- **Single table `chunk_embeddings`**, partitioned logically by filtering on `chunks.user_id` + `application_id`. Pre-filter with B-tree index on `(user_id, application_id, source_type)` — Postgres can combine a bitmap scan with the ANN, which works correctly with `ivfflat` only if filter selectivity is low; for high selectivity we issue *two* queries and union (see retriever).
- **Index.** `ivfflat(embedding vector_cosine_ops) with (lists = ceil(sqrt(N)))`. Re-`ANALYZE` after bulk loads. `probes` defaults 10.
- **HNSW migration trigger.** `n_chunks_per_tenant > 500_000` or p95 retrieval latency > 250 ms.
- **Embedding model.** `text-embedding-3-small` (1536 d, $0.02 / M tokens). Store the model name with each row so we can reindex on upgrade.
- **Re-embed strategy.** Background job re-embeds in shadow column `embedding_v2`; swap once 100 % backfilled.

---

## 10. Interview Memory Design

Memory = **explicit DB rows**, not implicit "chat history in context window."

**Three memory layers**

1. **Episodic memory (`session_turns`).** Every Q/A/eval is a row. Embedded after the session ends — becomes retrievable in *future* sessions ("last time you struggled to quantify impact on Project X").
2. **Semantic memory (`weakness_profile`).** Rolled-up tags. Updated by `WeaknessAnalyzerAgent` after each session and nightly. Tags like `vague_impact`, `no_metrics`, `shallow_tradeoffs`, `weak_star_situation`.
3. **Procedural memory (`company_profiles`, `resume_versions`).** Stable facts the agents reuse across sessions.

**Retrieval-aware composition.** When `InterviewerAgent` picks the next question, the retriever fetches:
- 3 portfolio chunks relevant to the *next intended topic*,
- 2 JD/homepage chunks pinning company priorities,
- 2 prior weakness exemplars (low-score answers from earlier sessions on similar topics),
- 1 weakness-tag summary.

This is the heart of the differentiation: questions probe the *intersection* of the user's experience and their own historical weaknesses.

---

## 11. Retrieval Strategy

### Composite query construction
```python
intent = InterviewerAgent.plan_next()      # {category, topic, target_skill}

dense_query = f"""
Topic: {intent.topic}
Skill: {intent.target_skill}
Company: {company_profile.summary}
User profile signals: {top_3_tags_from_weakness_profile}
"""

bm25_query = " ".join([intent.topic, intent.target_skill,
                       *company_profile.tech_stack[:5]])
```

### Pipeline (pseudocode)
```python
dense_hits = pgvector_search(embed(dense_query), filters, k=40)
bm25_hits  = bm25_search(bm25_query, filters, k=40)
fused      = rrf_merge(dense_hits, bm25_hits, k_const=60)[:40]
reranked   = cohere_rerank(query=intent.full_text, docs=fused, top_n=8)
return reranked
```

### Filter
`user_id = $1 AND application_id = $2 AND source_type IN ('portfolio','jd','homepage','history')`. We never cross application boundaries.

### Diversity
After rerank we de-dup by `document_id` (keep highest-scoring chunk per doc) and ensure at least 1 chunk from each of `portfolio`, `jd`, `history` if available.

---

## 12. Prompt Engineering Strategy

### 12.1 Principles
- Versioned prompts in `app/agents/prompts/*.md`, loaded once with hash logged per call.
- **Structured output via JSON schema** (OpenAI `response_format={type:"json_schema"}`) for evaluator + researcher.
- **Few-shot, not many-shot.** 2 high-quality exemplars per agent, drawn from a curated set.
- **System / Developer / User separation:** identity in system, hard rules in developer, dynamic context (retrieved chunks, prior turns) in user.
- **Prompt caching** via OpenAI's automatic cache: keep the static company profile + rubric blob *first* in the user message so it can be cached across turns of a session.

### 12.2 Per-agent prompt skeletons

**InterviewerAgent (system):**
> You are a senior interviewer at {company_name} for the {role_title} role. Ask one focused question at a time. Match company priorities: {priorities}. Adapt difficulty to the candidate's recent answers. Avoid generic questions; reference the candidate's actual project context provided below.

**EvaluatorAgent (system) — JSON-schema enforced:**
> Evaluate the candidate's answer using {STAR if behavioral else PREP}. Output JSON: `{star:{situation,task,action,result}|prep:{point,reason,example,point2}, scores:{logic,depth,clarity,impact,problem_solving}, vagueness_signals:[...], weaknesses:[...], improved_answer:"..."}`. Each score 1-5 with one-line justification.

**FollowUpAgent:** Decide `{should_follow_up: bool, reason: string, question: string?}`.

**CompanyResearchAgent:** Returns `CompanyProfile` JSON; runs once, cached in `company_profiles`.

**ResumeTailorAgent:** Output unified-diff style or full markdown; `diff_summary` ≤ 200 chars.

### 12.3 Guardrails
- Length cap on user-supplied JD/homepage to avoid context bombs (truncate to 8 k tokens with summarization fallback).
- Refuse to fabricate experience the user doesn't have — explicit rule in every agent's system prompt.
- PII redaction pass on retrieved chunks before sending to LLM (emails, phone numbers).

---

## 13. Sequence Diagrams

### 13.1 Document ingestion
```
User      Web      FastAPI    Worker   Storage   OpenAI   Postgres
 │  upload │         │          │         │         │         │
 │────────▶│         │          │         │         │         │
 │         │ POST    │          │         │         │         │
 │         │ /docs   │          │         │         │         │
 │         │────────▶│          │         │         │         │
 │         │         │ put obj  │         │         │         │
 │         │         │─────────▶│         │         │         │
 │         │         │ insert document row             │     │
 │         │         │──────────────────────────────────────▶│
 │         │         │ enqueue ingest                  │     │
 │         │         │─────────▶│         │         │         │
 │         │ 202 id  │          │         │         │         │
 │         │◀────────│          │         │         │         │
 │                            parse PDF                       │
 │                            chunk + headings                │
 │                            embed (batch)─────────▶│        │
 │                            insert chunks + emb ───────────▶│
 │                            mark document parsed ──────────▶│
```

### 13.2 Interview turn (SSE)
```
User      Web      FastAPI       LangGraph        Retriever   OpenAI   Cohere   Postgres
 │ submit │         │                │                │         │        │         │
 │───────▶│ POST    │                │                │         │        │         │
 │        │/answer  │                │                │         │        │         │
 │        │────────▶│                │                │         │        │         │
 │        │         │ load checkpoint───────────────────────────────────────▶      │
 │        │         │ run graph step │                │         │        │         │
 │        │         │───────────────▶│ retriever node │         │        │         │
 │        │         │                │───────────────▶│ hybrid  │        │         │
 │        │         │                │                │ rerank ─────────▶│         │
 │        │         │                │ ◀─────── 8 chunks         │        │         │
 │        │ SSE retrieval_done                       │         │        │         │
 │        │◀────────│                │                │         │        │         │
 │        │         │ evaluator node │                │         │        │         │
 │        │         │                │ chat.completions json ──▶│        │         │
 │        │ SSE evaluation                                       │        │         │
 │        │◀────────│                │                │         │        │         │
 │        │         │ followup router│                │         │        │         │
 │        │         │ interviewer    │ chat.completions stream ▶│        │         │
 │        │ SSE question_token (×N)                              │        │         │
 │        │◀────────│                │                │         │        │         │
 │        │         │ persist turn + checkpoint ─────────────────────────────────▶ │
 │        │ SSE question_done                                                        │
 │        │◀────────│
```

---

## 14. MVP Roadmap (summary)

See [docs/MVP_ROADMAP.md](MVP_ROADMAP.md) for ticket-level breakdown.

| Week | Theme | Deliverables |
|---|---|---|
| 1 | Foundations | Supabase project, schema + RLS migration, FastAPI skeleton, Next.js auth, login UI |
| 2 | Ingestion | PDF upload, parser, heading-aware chunker, embedding pipeline, basic chunk viewer |
| 3 | Applications & company research | CRUD applications, JD + homepage scrape, CompanyResearchAgent → `company_profiles` |
| 4 | Interview core | LangGraph skeleton, InterviewerAgent + EvaluatorAgent, SSE chat UI, session persistence |
| 5 | Hybrid RAG | BM25 + dense + RRF + Cohere rerank wired into retriever node |
| 6 | Memory + weaknesses | `session_turns` embedded, WeaknessAnalyzerAgent, weakness UI |
| 7 | Resume tailor + Notion | ResumeTailorAgent, Notion connector, resume diff UI |
| 8 | Polish + deploy | Tests, observability, plan limits, prod deploy to Vercel + Fly.io, beta-launch |

**MVP exit criteria.** A new user can sign up, upload a portfolio, create an OpenAI application, run a 10-question interview that visibly references their projects, and see weakness tags after 3 sessions.

---

## 15. Scalability Considerations

| Bottleneck | Threshold | Mitigation |
|---|---|---|
| pgvector ANN | ~500 k chunks/tenant or p95 > 250 ms | ivfflat → HNSW; partition `chunks` by `application_id`; consider Qdrant for hot tenants |
| Embedding cost | $0.02 / M tokens × heavy users | Dedupe by sha256; chunk-level dedupe across re-uploads; cache JD/homepage parses |
| LLM latency | gpt-4o-mini ~1-3 s | Stream everything; pre-fetch retrieval in parallel with evaluation; cache static prefix per session |
| Concurrent sessions | FastAPI workers | Horizontal scale on Fly.io; session graph state in DB so any worker can resume |
| Postgres connections | Supabase pooler 200 conns | PgBouncer transaction mode; asyncpg `min_size=2,max_size=10` per pod |
| Worker queues | Redis backlog | Multiple Arq worker pods; ingestion idempotent on sha256 |
| Storage | Supabase 100 GB free | Move cold raw PDFs to R2 after 30 days |

**Scaling path.** Vertical Postgres → read replica for analytics → partition `chunks` / `session_turns` by `user_id` once > 50 M rows → migrate hot vector workloads to Qdrant via the `VectorStore` interface.

---

## 16. Security Considerations

- **AuthN.** Supabase JWT, RS256; FastAPI verifies via JWKS, rotates on key change.
- **AuthZ.** RLS on every table. Worker code uses service role *and* explicit `WHERE user_id` — defense in depth.
- **Secrets.** `.env` only in dev; Fly.io secrets / Vercel env in prod. Never commit `service_role` key.
- **PII.** Redact emails/phones from chunks before LLM; encrypt Notion tokens at rest with `pgcrypto` (`pgp_sym_encrypt`).
- **Prompt injection.** Treat scraped homepage and JD as *untrusted*; wrap in `<context-untrusted>` tags; system prompt instructs the model to ignore embedded instructions inside context.
- **Storage.** Supabase Storage bucket policy `(storage.foldername(name))[1] = auth.uid()::text`.
- **Rate limiting.** Vercel edge middleware (per-IP) + FastAPI per-user (Redis token bucket) on `/sessions/*/answer`.
- **Logging hygiene.** Never log full PDFs, retrieved chunks, or user answers at INFO. Redact at logger-formatter level.
- **Backups.** Supabase PITR; weekly `pg_dump` to R2.
- **GDPR / data deletion.** `DELETE FROM applications WHERE id = $1` cascades to documents/chunks/embeddings/sessions. Storage cleanup via trigger.

---

## 17. Recommended Deployment Architecture

```
┌────────────────────────┐       ┌──────────────────────────┐
│ Vercel                 │       │ Fly.io (or Railway)      │
│  Next.js 14            │       │  FastAPI (2× shared-cpu) │
│  Edge middleware       │  ───▶ │  Arq workers (1× small)  │
└─────────┬──────────────┘       │  Redis (Upstash)         │
          │                      └──────────┬───────────────┘
          │                                 │
          ▼                                 ▼
  ┌──────────────────────────────────────────────┐
  │ Supabase (managed)                           │
  │  Postgres + pgvector + Auth + Storage + RLS  │
  └──────────────────────────────────────────────┘
          ▲                                 ▲
          │                                 │
   OpenAI API                       Cohere Rerank API
                                    Firecrawl (scraping)
                                    Notion API
```

- **DNS.** `app.interviewos.dev` → Vercel; `api.interviewos.dev` → Fly.io.
- **Env config.** See [SUPABASE_SETUP.md](SUPABASE_SETUP.md) for the `.env` matrix.
- **CI/CD.** GitHub Actions — lint/test/build → Vercel preview + Fly deploy on `main`.
- **Local dev.** `docker-compose up` boots Postgres + pgvector + Redis; FastAPI hot-reload; Next.js `dev`. Supabase CLI for migration parity.

---

## 18. Example Interview Workflow

### Setup
1. User signs up → Supabase Auth.
2. Uploads `portfolio.pdf` → `documents` row → ingest worker chunks (47 chunks) + embeds.
3. Creates application "OpenAI / Member of Technical Staff", pastes JD, homepage URL `https://openai.com/careers/...`.
4. `POST /applications/{id}/research` → CompanyResearchAgent scrapes + summarizes → `company_profiles` row populated:
   ```json
   {
     "tech_stack": ["Python", "PyTorch", "Triton"],
     "values": ["concentrate compute", "scale safely"],
     "priorities": ["distributed training", "RLHF", "alignment"]
   }
   ```

### Session
5. User starts session (`mode=mixed`, target 10 questions).
6. Turn 1 — InterviewerAgent retrieves portfolio chunks about "distributed training" + JD priorities → asks: *"In Project Atlas you mention scaling a RAG system to 30 M docs. Walk me through how you'd adapt that pipeline if the company suddenly required cross-region replication with strong consistency."*
7. User answers (text). EvaluatorAgent scores via PREP, flags `vague_impact` (no latency numbers).
8. FollowUpAgent: yes → probe: *"What latency target did your design hit, and what was the trade-off vs. the previous baseline?"*
9. Turn persisted; weakness tag `vague_impact` ++ in `weakness_profile`.
10. … (loop through 10 turns mixing technical / behavioral / CS).

### Wrap-up
11. Session ends → roll-up: 3 weakness tags identified, rubric averages computed.
12. User opens `/weaknesses`: sees `vague_impact (5×)`, `weak_star_situation (3×)` with example links.
13. User clicks "Tailor resume" → ResumeTailorAgent uses CompanyProfile + portfolio chunks → produces v2 with quantified impact and OpenAI-aligned framing → stored as `resume_versions` row.

### Next session (a week later)
14. InterviewerAgent now retrieves *prior weakness exemplars* and crafts questions specifically designed to retest `vague_impact`. The user feels the system "remembers" — because the DB does.

---

## 19. Example Retrieval Flow

**Trigger:** `/sessions/abc/answer` after user answers turn 4.

```
1. SessionService.load_state(session_id)
   → graph_checkpoint, last_turn

2. LangGraph: retriever_node(state)
   intent = {category:"technical", topic:"distributed training",
             target_skill:"sharding strategy"}

3. retriever.search(intent, application_id, user_id):
     dense_q  = compose_dense(intent, company_profile, top_weakness_tags)
     bm25_q   = "distributed training sharding PyTorch FSDP"
     filters  = (user_id, application_id, source_types in {portfolio,jd,homepage,history})
     dense    = pgvector(embed(dense_q), filters, k=40)         # ~50 ms
     bm25     = ts_rank_search(bm25_q, filters, k=40)           # ~30 ms
     fused    = rrf(dense, bm25)[:40]
     reranked = cohere_rerank(intent.full_text, fused, top_n=8) # ~200 ms
     diversified = dedup_by_doc(reranked); ensure_mix(reranked)
   → 8 chunks (4 portfolio, 2 jd, 2 history)

4. evaluator_node uses retrieval as <context> for grounding the rubric.
5. interviewer_node uses retrieval to craft the next question.
6. Persist turn with retrieved_chunk_ids[] for audit / future analytics.
```

---

## 20. Example Evaluation Flow

**Input:** `Q="How did you reduce p95 latency in your RAG pipeline?"`, `A="We added caching and it got faster."`

```
1. EvaluatorAgent input bundle:
   - rubric: PREP for technical
   - retrieved chunks: 3 portfolio chunks about user's actual RAG project
   - prior weakness summary
```

**Structured JSON output:**
```json
{
  "framework": "PREP",
  "prep": {
    "point":   { "present": true,  "quality": 2 },
    "reason":  { "present": false, "quality": 1 },
    "example": { "present": false, "quality": 1 },
    "point2":  { "present": false, "quality": 1 }
  },
  "scores": {
    "logical_structure": 2,
    "technical_depth":   1,
    "communication":     3,
    "quantified_impact": 1,
    "problem_solving":   1
  },
  "vagueness_signals": [
    "no metric ('faster' instead of latency number)",
    "no cache type/strategy specified",
    "no baseline comparison"
  ],
  "weaknesses": ["vague_impact", "shallow_tradeoffs", "no_metrics"],
  "what_was_weak": "Answer asserts an outcome with no evidence and no mechanism.",
  "why_it_was_weak": "Interviewers can't distinguish surface understanding from depth without the *what changed*, *by how much*, and *why that worked*.",
  "how_to_improve": "Use PREP: state the result with a number, give the cause, give a concrete example with the before/after metric, restate the takeaway.",
  "improved_answer": "We cut p95 latency from 1.8 s to 420 ms (-77%) by adding a two-tier cache: (1) an in-memory LRU on embeddings keyed by query hash, hitting ~60% of traffic, and (2) a Redis cache on reranker results with a 10-min TTL, since reranker output dominated tail latency. The trade-off was ~120 MB extra memory per pod and a 5-min staleness window on reranking — acceptable because our corpus updates daily. The lesson was that latency in a hybrid pipeline is dominated by the slowest stage, so caching only the final stage gave us most of the win for the least complexity."
}
```

```
3. Persist into session_turns.evaluation; bump weakness_profile counts.
4. Stream evaluation block to client via SSE; render in <ScoreRadar/> + <ImprovedAnswerCard/>.
```

---

## Verification Plan (post-implementation)

1. **Local boot.** `docker compose up` → FastAPI `/health` 200, Next.js `/login` renders.
2. **Auth.** Sign up + sign in via Supabase; JWT round-trip verified by `/me` endpoint.
3. **Ingestion.** Upload sample PDF → check `documents.parsed_at`, count chunks > 0, count embeddings = chunks.
4. **RLS smoke test.** Create two users, confirm user A cannot read user B's documents (`set local request.jwt.claims` test in `psql`).
5. **Retrieval e2e.** Seed 50 chunks, query → assert filter respects `application_id`.
6. **Interview e2e.** Create application + session, post answer → SSE stream contains `evaluation` + `question_token` events; row in `session_turns`; LangGraph checkpoint saved.
7. **Weakness roll-up.** Run `WeaknessAnalyzerAgent` over 3 seeded sessions → expected tags appear.
8. **Resume tailor.** Run on canonical resume → diff produced; new `resume_versions` row.
9. **RLS in prod path.** Vercel preview + Fly preview; same two-user isolation test against staging Supabase.
