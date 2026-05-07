# InterviewOS

AI Interview Copilot SaaS — generates company-specific interview questions from your portfolio, evaluates answers with STAR / PREP, and tracks weaknesses across sessions.

## Architecture at a glance

- **Frontend:** Next.js 14 (App Router) · Tailwind · shadcn/ui — deployed to Vercel
- **Backend:** FastAPI + LangGraph multi-agent orchestrator + Arq workers — deployed to Fly.io
- **Database:** Supabase Postgres + pgvector + Auth + Storage + RLS
- **LLM:** OpenAI `gpt-4o-mini` · embeddings `text-embedding-3-small` · Cohere rerank

For the full design see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Repo layout

```
apps/
  web/   — Next.js frontend
  api/   — FastAPI backend + workers
infra/
  supabase/migrations/ — schema + RLS SQL
  docker/              — local dev compose
docs/   — architecture, Supabase setup, roadmap, prompts
```

## Getting started

1. **First time using Supabase?** Read [docs/SUPABASE_SETUP.md](docs/SUPABASE_SETUP.md) end-to-end and create your `interviewos-dev` project.
2. Copy `.env.example` to `.env` and fill in keys.
3. **Local Postgres + Redis (optional, alternative to Supabase for dev):**
   ```bash
   docker compose -f infra/docker/docker-compose.yml up -d
   ```
4. **Backend:**
   ```bash
   cd apps/api
   python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
   pip install -e .
   alembic upgrade head
   uvicorn app.main:app --reload --port 8000
   ```
5. **Frontend:**
   ```bash
   cd apps/web
   npm install
   npm run dev
   ```
6. Open http://localhost:3000 → log in with a Supabase user → land on the (empty) applications page.

## Roadmap

See [docs/MVP_ROADMAP.md](docs/MVP_ROADMAP.md). Currently delivered: **Week 1 (Foundations)**.
