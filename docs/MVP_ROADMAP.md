# InterviewOS — MVP Roadmap (8 Weeks)

> **Goal:** A user can sign up, upload a portfolio, create a company application, run a 10-question interview that visibly references their projects, and see weakness tags after 3 sessions. Beta-deployed to real domain.
>
> **Cadence:** 1-week sprints. Each week ends with a demoable slice.

---

## Week 0 — Pre-flight (½ day)

- [ ] Create both Supabase projects: `interviewos-dev` and (later) `interviewos-prod`. Follow [SUPABASE_SETUP.md](SUPABASE_SETUP.md) §1–§9 for dev only.
- [ ] Provision OpenAI key, Cohere key, (optional) Firecrawl key.
- [ ] Set up empty repo: `apps/web`, `apps/api`, `infra/`, `docs/`, `.env.example`.
- [ ] Create Vercel project (linked to repo) and Fly.io app placeholder (`fly launch --no-deploy`).

---

## Week 1 — Foundations

**Theme:** Auth + DB + skeleton apps boot. No interview features yet.

### Backend (FastAPI)
- [ ] `apps/api` skeleton: `main.py`, `core/config.py` (pydantic-settings), `/health` endpoint.
- [ ] Async DB layer: `asyncpg` pool + `repositories/base.py` with helper that sets `request.jwt.claims` per request.
- [ ] JWT verification middleware: fetch Supabase JWKS, verify RS256, extract `sub`, attach `user_id` to request state.
- [ ] `GET /me` endpoint that returns the authenticated user (smoke test for the JWT path).
- [ ] Alembic init wired to `DATABASE_URL`. First migration mirrors the SQL from [SUPABASE_SETUP.md](SUPABASE_SETUP.md) §4 + §5.
- [ ] structlog JSON logging; `/metrics` Prometheus endpoint stub.

### Frontend (Next.js)
- [ ] `apps/web` scaffold with App Router, Tailwind, shadcn/ui.
- [ ] Supabase auth helpers (`@supabase/ssr`): `lib/supabase/{client,server}.ts`.
- [ ] `/login` page (magic link or email/password) + `/auth/callback` route handler.
- [ ] Protected `(app)/layout.tsx` redirecting to `/login` if no session.
- [ ] Empty `(app)/applications/page.tsx` — just shows "Hello, {email}".

### Verification
- Sign up via UI → see profile row created via the §6 trigger.
- Hit `GET /me` from FastAPI with the Supabase JWT → returns user.
- Two-user RLS isolation test still passes after Alembic ran.

---

## Week 2 — Document Ingestion

**Theme:** Upload PDF → searchable chunks in Postgres.

### Backend
- [ ] `POST /api/v1/documents` (multipart, max 20 MB). Compute sha256, upload to Storage `portfolios/<userId>/<sha256>.pdf`, insert `documents` row, enqueue Arq job. Return 202 + `document_id`.
- [ ] Arq worker:
  - PDF parser using PyMuPDF (`rag/parsers/pdf.py`); preserve headings via font-size delta.
  - Heading-aware chunker (`rag/chunker.py`): 500-token target, 15% overlap, never cross H1/H2.
  - Embedder (`rag/embedder.py`): `text-embedding-3-small`, batch=100, retry+jitter on 429.
  - Insert `chunks` + `chunk_embeddings`. Update `documents.parsed_at`.
- [ ] `GET /api/v1/documents/{id}/status` (returns `parsed_at` + chunk count).
- [ ] `GET /api/v1/documents` list endpoint.

### Frontend
- [ ] `(app)/library/page.tsx`: drag-and-drop upload (shadcn `<Dropzone />`), progress bar, status poll on `/status`.
- [ ] Chunk preview modal: paginated chunks for one document, showing `heading_path` + content snippet.

### Verification
- Upload a real portfolio PDF → see N chunks in DB; cosine search returns sane results.
- Re-upload same file → idempotent (sha256 dedupe), no duplicate chunks.

---

## Week 3 — Applications & Company Research

**Theme:** Per-company workspaces + first agent (CompanyResearchAgent).

### Backend
- [ ] CRUD for `applications`: list / create / get / archive.
- [ ] `POST /applications/{id}/research`: enqueue research job; return 202.
- [ ] `CompanyResearchAgent` node:
  - Scrape homepage with Firecrawl (or fallback fetch + readability).
  - Take JD text from `applications.jd_raw`.
  - Single LLM call (gpt-4o-mini, JSON-schema response): produce `CompanyProfile`.
  - Upsert `company_profiles` row.
- [ ] Storage convention: scraped homepage MD goes to `artifacts/<userId>/<applicationId>/homepage.md` and is embedded as a `documents` row (`source_type='homepage'`) — reuses Week 2 ingestion pipeline.
- [ ] Embed JD as `source_type='jd'` document.

### Frontend
- [ ] `(app)/applications/page.tsx`: list + "New application" dialog (company, role, JD textarea, homepage URL).
- [ ] `(app)/applications/[id]/page.tsx`: shows CompanyProfile when ready, with refresh button.

### Verification
- Create application "OpenAI / MTS"; trigger research; see `company_profiles` populated within ~30 s with sensible tech_stack/values/priorities.

---

## Week 4 — Interview Core (no hybrid retrieval yet)

**Theme:** End-to-end Q&A loop with naive dense-only retrieval. SSE streaming working.

### Backend
- [ ] LangGraph skeleton in `agents/graphs/interview_graph.py`:
  - Nodes: `retriever` (dense-only for now), `interviewer`, `evaluator`, `followup_router`, `summary`.
  - Conditional edge: follow-up vs new question.
  - Checkpoint into `interview_sessions.graph_checkpoint` after each node.
- [ ] `InterviewerAgent`: gpt-4o-mini, picks category, asks 1 question. Streams tokens.
- [ ] `EvaluatorAgent`: STAR (behavioral) or PREP (technical) JSON-schema output.
- [ ] `FollowUpAgent`: `{should_follow_up, reason, question?}`.
- [ ] `POST /sessions` and `POST /sessions/{id}/answer` (SSE).
- [ ] Persist `session_turns` row including `retrieved_chunk_ids`.

### Frontend
- [ ] `(app)/applications/[id]/interview/page.tsx`:
  - Chat UI (shadcn): message bubbles, input, send button, streaming-token rendering.
  - Evaluation panel slides in after each answer (`<ScoreRadar/>` + `<ImprovedAnswerCard/>`).
- [ ] SSE consumer in `lib/sse.ts` (handles `retrieval_done`, `evaluation`, `question_token`, `question_done`).

### Verification
- Run a 5-question session against the OpenAI application. Each Q references at least one chunk from the user's portfolio. Each A produces a non-empty `evaluation`.

---

## Week 5 — Hybrid RAG

**Theme:** Retrieval quality leap.

### Backend
- [ ] `rag/retriever.py`:
  - BM25 path: `to_tsquery` against `chunks.content_tsv` with rank.
  - Dense path: pgvector cosine with filters and `probes=10`.
  - RRF merge (`k_const=60`).
  - `rag/reranker.py`: Cohere Rerank API; top_n=8.
- [ ] Diversity pass: dedup by `document_id`, ensure mix of `portfolio`/`jd`/`history`.
- [ ] Retrieval node uses composite query (intent + company priorities + top weakness tags — even if empty for now).

### Verification
- Same session as Week 4, but every question now visibly threads in JD priorities and exact framework names from the portfolio (not just paraphrased gist).
- Retrieval p95 < 300 ms with 1 k chunks seeded.

---

## Week 6 — Memory + Weaknesses

**Theme:** The system "remembers" across sessions.

### Backend
- [ ] After session ends: embed each `session_turn` as a `documents` row (`source_type='history'`) so future retrieval can fetch them.
- [ ] `WeaknessAnalyzerAgent` (worker job, also runs on `POST /sessions/{id}/end`):
  - Read last N session evaluations.
  - Map weaknesses → tags; upsert `weakness_profile` (increment count, append example, refresh `last_seen_at`).
- [ ] `GET /applications/{id}/weaknesses` endpoint.
- [ ] Retriever now pulls top 2 weakness exemplars + 1 weakness summary into the context bundle.

### Frontend
- [ ] `(app)/applications/[id]/weaknesses/page.tsx`: weakness cards with count, recency, click → linked turn.
- [ ] InterviewerAgent system prompt updated to reference recurring weaknesses.

### Verification
- Run 3 sessions on the same application. The 4th session asks at least one question explicitly designed to retest a recurring weakness (manual eval).

---

## Week 7 — Resume Tailor + Notion

**Theme:** Output you can show on a job board, plus a richer ingestion source.

### Backend
- [ ] `ResumeTailorAgent`: input = `CompanyProfile` + retrieved portfolio chunks + canonical resume text. Output = full markdown resume + `diff_summary`. Insert `resume_versions`.
- [ ] `POST /applications/{id}/resume/tailor` and `GET /applications/{id}/resume`.
- [ ] Notion connector: OAuth or stored token (encrypted via `pgcrypto`). `POST /documents/notion {page_id}` → fetch via Notion API → MD → existing ingestion pipeline.
- [ ] Notion blocks: convert databases as one chunk per row.

### Frontend
- [ ] `(app)/applications/[id]/resume/page.tsx`: list versions, view as MD, side-by-side diff vs canonical.
- [ ] Notion import dialog in `library` page.
- [ ] `(app)/settings`: Notion connect button.

### Verification
- Tailor resume against OpenAI application → MD output mentions concrete projects + matches priorities.
- Import a Notion page → chunks created with same structure as PDF.

---

## Week 8 — Polish + Deploy

**Theme:** Beta-ready.

### Quality
- [ ] Pytest suite: unit tests for chunker, retriever, RRF, RLS isolation.
- [ ] Playwright e2e: signup → upload → create app → 3-question session.
- [ ] Langfuse wired: see traces for every agent call.
- [ ] Sentry on both apps.
- [ ] Rate limits: 50 questions/day free, 1 application; Redis token bucket on `/sessions/*/answer`.

### Deploy
- [ ] Production Supabase project (`interviewos-prod`); run migrations + RLS + bucket policies.
- [ ] Fly.io app: API + worker + Upstash Redis.
- [ ] Vercel production deployment with prod env vars.
- [ ] Custom domains: `app.interviewos.dev` (Vercel), `api.interviewos.dev` (Fly).
- [ ] GitHub Actions: lint + test + Vercel/Fly deploy on push to `main`.
- [ ] Run two-user RLS isolation test against prod.

### Beta launch
- [ ] Onboarding doc for first 5 testers.
- [ ] Bug-report channel (Linear or GitHub Issues).

---

## Out-of-scope for MVP (deferred)
- Real-time / voice interviews
- GitHub repo analysis
- English-language toggle
- System design interviews
- Mock panel mode (multiple personas)
- Stripe / paid plans (gate the upgrade path but defer billing integration)

---

## Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Cohere rerank quota overrun | Med | Med | Cache rerank by `(query_hash, candidate_set_hash)` for 1 h |
| pgvector ivfflat slow on first user with many docs | Low | Med | Pre-warm `lists` size after bulk insert; switch to HNSW path is documented |
| Firecrawl flakiness on company sites | High | Low | Fallback to plain fetch + readability-py; allow user to paste content manually |
| OpenAI tier rate limits | Med | High | Exponential backoff + per-user concurrency cap of 1 streaming session |
| LLM hallucinating projects the user doesn't have | Med | High | Strict system-prompt rule + grounding check via retrieved chunks; flag in evaluator |
| RLS misconfiguration leaks data | Low | Critical | Automated isolation test in CI against staging Supabase |
