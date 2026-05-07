# Supabase Setup — First-Time User Walkthrough

> **Audience:** This guide is written for someone who has **never used Supabase before**. Every step is explicit. Read it linearly. By the end you will have a working Supabase project with pgvector enabled, the InterviewOS schema migrated, RLS turned on, Storage buckets ready, and your `.env` filled in.
>
> **Time estimate:** 30–45 minutes.

---

## 0. What is Supabase, and why are we using it?

Supabase is a "Backend-as-a-Service" built on top of **Postgres**. It bundles five things you'd otherwise wire up yourself:

| What you'd build manually | Supabase gives you |
|---|---|
| Postgres database | Managed Postgres |
| User signup/login + JWT | Supabase Auth |
| File storage (PDFs, etc.) | Supabase Storage |
| Per-user data isolation | Row-Level Security (RLS) policies |
| Vector search (RAG) | pgvector extension already installed |

For InterviewOS we use **all five**. That's why the architecture document calls Supabase "the source of truth."

> **Mental model:** Supabase ≈ Postgres + Auth + Storage in one dashboard. Anything you can do in plain SQL, you can do in Supabase.

---

## 1. Create a Supabase account & project

### 1.1 Sign up
1. Go to **https://supabase.com**.
2. Click **Start your project** → sign up with GitHub (recommended) or email.
3. After signing in you land on the **dashboard**: `https://supabase.com/dashboard`.

### 1.2 Create a new project
1. Click **New project**.
2. Fill in:
   - **Organization:** create one (e.g. `personal`) on first use.
   - **Project name:** `interviewos-dev` (we'll create a separate `interviewos-prod` later).
   - **Database password:** click **Generate** and **save it in a password manager**. You'll need it for migrations.
   - **Region:** pick the one closest to you (e.g. `Northeast Asia (Seoul)` if you're in Korea, `US East (N. Virginia)` if US East Coast).
   - **Pricing plan:** **Free** is fine for development.
3. Click **Create new project**. Provisioning takes ~2 minutes.

> ⚠️ **Save the DB password now.** It is shown **once**. You'll need it for `psql` and Alembic migrations.

---

## 2. Find your project keys

Once the project is ready, click the **gear icon** (Project Settings) in the left sidebar, then **API**. Three values matter:

| Key | What it is | Where it goes |
|---|---|---|
| **Project URL** | `https://<project-ref>.supabase.co` | `SUPABASE_URL` |
| **anon public** key | Safe to expose in browser; respects RLS | `NEXT_PUBLIC_SUPABASE_ANON_KEY` |
| **service_role** key | **Bypasses RLS — never put in the browser** | `SUPABASE_SERVICE_ROLE_KEY` (FastAPI only) |

Also under **Project Settings → Database**, copy the **Connection string** (URI mode):
```
postgresql://postgres:<DB-PASSWORD>@db.<project-ref>.supabase.co:5432/postgres
```
This is your `DATABASE_URL`. There are also **Pooler** strings (port 6543) — we'll use those from FastAPI in production for connection pooling. For local migrations the direct port 5432 string is fine.

---

## 3. Enable the `pgvector` extension

Supabase ships pgvector pre-installed but it must be **enabled** for your project.

### Via the dashboard (easiest)
1. Left sidebar → **Database** → **Extensions**.
2. Search for `vector`.
3. Toggle it **ON**. (If it's already on, you'll see "Enabled".)

### Via SQL (alternative)
Open **SQL Editor** (left sidebar, the `</>` icon) and run:
```sql
create extension if not exists vector;
create extension if not exists pgcrypto;  -- for encrypting Notion tokens later
```

Verify:
```sql
select extname from pg_extension where extname in ('vector','pgcrypto');
-- expected 2 rows
```

---

## 4. Apply the InterviewOS schema

You have two options for running migrations. Pick **one** and stick with it.

### Option A — Quick start: paste SQL into the dashboard
Use this for the very first migration to confirm everything works. Open the **SQL Editor**, paste the block below, click **Run**.

```sql
-- ============================================================
-- InterviewOS schema (initial migration)
-- ============================================================

-- 0. Extensions (idempotent)
create extension if not exists vector;
create extension if not exists pgcrypto;

-- 1. profiles ------------------------------------------------
create table if not exists profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  email text,
  full_name text,
  plan text not null default 'free',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 2. applications --------------------------------------------
create table if not exists applications (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  company_name text not null,
  role_title text not null,
  homepage_url text,
  jd_raw text,
  status text not null default 'active',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, company_name, role_title)
);

-- 3. documents -----------------------------------------------
create table if not exists documents (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  application_id uuid references applications(id) on delete cascade,
  source_type text not null check (source_type in ('portfolio','notion','jd','homepage','history')),
  storage_path text,
  origin_url text,
  sha256 text not null,
  parsed_at timestamptz,
  created_at timestamptz not null default now(),
  unique (user_id, sha256)
);

-- 4. chunks --------------------------------------------------
create table if not exists chunks (
  id uuid primary key default gen_random_uuid(),
  document_id uuid not null references documents(id) on delete cascade,
  user_id uuid not null,
  application_id uuid,
  source_type text not null,
  heading_path text,
  content text not null,
  content_tsv tsvector generated always as (to_tsvector('english', content)) stored,
  token_count int,
  ord int not null,
  created_at timestamptz not null default now()
);
create index if not exists chunks_tsv_idx on chunks using gin(content_tsv);
create index if not exists chunks_filter_idx on chunks (user_id, application_id, source_type);

-- 5. chunk_embeddings ----------------------------------------
create table if not exists chunk_embeddings (
  chunk_id uuid primary key references chunks(id) on delete cascade,
  embedding vector(1536) not null,
  model text not null default 'text-embedding-3-small'
);
create index if not exists chunk_embeddings_ivfflat_idx
  on chunk_embeddings using ivfflat (embedding vector_cosine_ops)
  with (lists = 100);

-- 6. company_profiles ----------------------------------------
create table if not exists company_profiles (
  application_id uuid primary key references applications(id) on delete cascade,
  user_id uuid not null,
  tech_stack jsonb,
  values jsonb,
  priorities jsonb,
  raw_summary text,
  generated_at timestamptz
);

-- 7. interview_sessions --------------------------------------
create table if not exists interview_sessions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  application_id uuid not null references applications(id) on delete cascade,
  mode text not null,
  status text not null default 'active',
  started_at timestamptz not null default now(),
  ended_at timestamptz,
  graph_checkpoint jsonb
);

-- 8. session_turns -------------------------------------------
create table if not exists session_turns (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null references interview_sessions(id) on delete cascade,
  user_id uuid not null,
  application_id uuid not null,
  ord int not null,
  category text,
  question text not null,
  answer text,
  retrieved_chunk_ids uuid[],
  evaluation jsonb,
  created_at timestamptz not null default now()
);

-- 9. weakness_profile ----------------------------------------
create table if not exists weakness_profile (
  user_id uuid not null,
  application_id uuid,
  tag text not null,
  count int not null default 1,
  last_seen_at timestamptz not null default now(),
  examples uuid[] not null default '{}',
  primary key (user_id, application_id, tag)
);

-- 10. resume_versions ----------------------------------------
create table if not exists resume_versions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  application_id uuid references applications(id) on delete cascade,
  content_md text not null,
  diff_summary text,
  created_at timestamptz not null default now()
);

-- 11. external_connections -----------------------------------
create table if not exists external_connections (
  user_id uuid primary key references auth.users(id) on delete cascade,
  notion_token_encrypted text,
  notion_workspace_id text,
  updated_at timestamptz not null default now()
);
```

After clicking **Run** you should see "Success. No rows returned." Verify in **Table Editor** (left sidebar) — all 11 tables should appear.

### Option B — Reproducible: Supabase CLI + migration files
For team work and CI, use the CLI so migrations live in git.

```bash
# Install the Supabase CLI (one-time)
npm i -g supabase

# Inside the InterviewOS repo:
supabase init                 # creates ./supabase/
supabase login                # opens browser
supabase link --project-ref <project-ref>

# Create a migration from the SQL in Option A
supabase migration new initial_schema
# → opens supabase/migrations/<ts>_initial_schema.sql ; paste the SQL above

# Push to the cloud project
supabase db push
```

The CLI also lets you `supabase db reset` to wipe + reapply locally.

---

## 5. Turn on Row-Level Security (RLS)

By default, with the `anon` key your tables are **publicly readable** — that's a footgun. We turn on RLS *and* add owner-only policies. Run this in the SQL Editor:

```sql
-- ============================================================
-- Enable RLS + owner-only policies
-- ============================================================

-- profiles
alter table profiles enable row level security;
create policy "profiles_self" on profiles
  for all using (id = auth.uid()) with check (id = auth.uid());

-- applications
alter table applications enable row level security;
create policy "applications_owner" on applications
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- documents
alter table documents enable row level security;
create policy "documents_owner" on documents
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- chunks
alter table chunks enable row level security;
create policy "chunks_owner" on chunks
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- chunk_embeddings (no user_id column → check via chunks)
alter table chunk_embeddings enable row level security;
create policy "chunk_embeddings_owner" on chunk_embeddings
  for all using (
    exists (
      select 1 from chunks c
      where c.id = chunk_embeddings.chunk_id and c.user_id = auth.uid()
    )
  );

-- company_profiles
alter table company_profiles enable row level security;
create policy "company_profiles_owner" on company_profiles
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- interview_sessions
alter table interview_sessions enable row level security;
create policy "interview_sessions_owner" on interview_sessions
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- session_turns
alter table session_turns enable row level security;
create policy "session_turns_owner" on session_turns
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- weakness_profile
alter table weakness_profile enable row level security;
create policy "weakness_profile_owner" on weakness_profile
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- resume_versions
alter table resume_versions enable row level security;
create policy "resume_versions_owner" on resume_versions
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- external_connections
alter table external_connections enable row level security;
create policy "external_connections_owner" on external_connections
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());
```

> 🧠 **What just happened?** With RLS on, queries from the `anon` key now require `user_id = auth.uid()`. The Supabase JWT carries the user's UUID; the policy checks it. Any "leak" requires a bug in the policy itself, not just a missing `WHERE` in app code. The `service_role` key **bypasses RLS** — that's why it must never reach the browser.

---

## 6. Auto-create a `profiles` row when a user signs up

A common pattern: when Supabase Auth creates a row in `auth.users`, mirror it into `profiles` so the app can store extra fields.

```sql
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer set search_path = public
as $$
begin
  insert into public.profiles (id, email, full_name)
  values (new.id, new.email, coalesce(new.raw_user_meta_data->>'full_name', ''))
  on conflict (id) do nothing;
  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();
```

---

## 7. Configure Authentication

Left sidebar → **Authentication** → **Providers**.

**For development:**
- **Email** is on by default. Under **Settings**, you can disable "Confirm email" so test signups work without an email round-trip. **Re-enable it before production.**
- **Site URL** (under **URL Configuration**): set to `http://localhost:3000` for local dev. Add additional redirect URLs as needed.

**For production:** add the Vercel deployment URL (e.g. `https://app.interviewos.dev`) to the allowed redirect list.

> 🧠 **OAuth providers** (Google, GitHub, etc.) are toggles in the same panel. You'll need a client_id/secret from each provider — defer until after the MVP works with email login.

---

## 8. Create Storage buckets

Left sidebar → **Storage** → **Create a new bucket**.

Create **two** buckets:

| Bucket | Public? | Purpose |
|---|---|---|
| `portfolios` | **Private** | Uploaded resume / portfolio PDFs |
| `artifacts`  | **Private** | Scraped homepages, exported Notion MD, derived files |

After creation, open **Policies** for each bucket and run this SQL once (in the SQL Editor) to enforce per-user prefixes:

```sql
-- portfolios bucket
create policy "portfolios_owner_select"
  on storage.objects for select
  using (
    bucket_id = 'portfolios'
    and (storage.foldername(name))[1] = auth.uid()::text
  );

create policy "portfolios_owner_insert"
  on storage.objects for insert
  with check (
    bucket_id = 'portfolios'
    and (storage.foldername(name))[1] = auth.uid()::text
  );

create policy "portfolios_owner_delete"
  on storage.objects for delete
  using (
    bucket_id = 'portfolios'
    and (storage.foldername(name))[1] = auth.uid()::text
  );

-- repeat for the artifacts bucket
create policy "artifacts_owner_select"
  on storage.objects for select
  using (
    bucket_id = 'artifacts'
    and (storage.foldername(name))[1] = auth.uid()::text
  );

create policy "artifacts_owner_insert"
  on storage.objects for insert
  with check (
    bucket_id = 'artifacts'
    and (storage.foldername(name))[1] = auth.uid()::text
  );

create policy "artifacts_owner_delete"
  on storage.objects for delete
  using (
    bucket_id = 'artifacts'
    and (storage.foldername(name))[1] = auth.uid()::text
  );
```

> 🧠 **Convention:** files are stored at `<userId>/<applicationId>/<filename>`. The policy checks the first path segment is the caller's user id.

---

## 9. Wire it into `.env`

At the repo root, create `.env` (and add it to `.gitignore`). Use these keys — fill in the values from steps 2 and 4:

```env
# === Supabase ===
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_ANON_KEY=eyJhbGciOi...                  # safe in browser
SUPABASE_SERVICE_ROLE_KEY=eyJhbGciOi...           # FastAPI only — NEVER expose to FE
DATABASE_URL=postgresql://postgres:<DB-PASSWORD>@db.<project-ref>.supabase.co:5432/postgres

# === Next.js (browser-visible vars must start with NEXT_PUBLIC_) ===
NEXT_PUBLIC_SUPABASE_URL=https://<project-ref>.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=eyJhbGciOi...
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000

# === OpenAI ===
OPENAI_API_KEY=sk-...
OPENAI_CHAT_MODEL=gpt-4o-mini
OPENAI_EMBED_MODEL=text-embedding-3-small

# === Cohere (rerank) ===
COHERE_API_KEY=...
COHERE_RERANK_MODEL=rerank-english-v3.0

# === Firecrawl (homepage scraping) — optional at MVP ===
FIRECRAWL_API_KEY=...

# === Notion (per-user OAuth, fallback shared dev token) ===
NOTION_CLIENT_ID=...
NOTION_CLIENT_SECRET=...

# === Redis (Arq workers) ===
REDIS_URL=redis://localhost:6379/0
```

Also create `.env.example` (committed) with the **same keys but blank values** so teammates know what to fill in.

---

## 10. Smoke tests — confirm everything works

Before writing application code, run two quick tests.

### 10.1 Connect with `psql` and verify the schema
```bash
psql "$DATABASE_URL" -c "\dt"
# Expect to see: applications, chunk_embeddings, chunks, company_profiles,
# documents, external_connections, interview_sessions, profiles,
# resume_versions, session_turns, weakness_profile
```

### 10.2 Test pgvector
```sql
-- in SQL Editor or psql
select embedding <=> embedding as cosine_distance
from chunk_embeddings limit 1;
-- if no rows yet: insert a dummy then re-run
insert into chunks (document_id, user_id, source_type, content, ord)
values (gen_random_uuid(), gen_random_uuid(), 'portfolio', 'hello world', 0)
returning id;
-- then insert a dummy embedding (1536 zeros) for that chunk_id
```

### 10.3 Test RLS isolation (the important one)
```bash
# Sign up two test users via the Supabase dashboard (Authentication → Users → Add user).
# Get a JWT for each (Authentication → Users → click user → "Get JWT").

# As user A, insert a row using the anon key:
curl -X POST "$SUPABASE_URL/rest/v1/applications" \
  -H "apikey: $SUPABASE_ANON_KEY" \
  -H "Authorization: Bearer <USER_A_JWT>" \
  -H "Content-Type: application/json" \
  -d '{"company_name":"OpenAI","role_title":"MTS"}'

# As user B, list applications — must NOT see user A's row:
curl "$SUPABASE_URL/rest/v1/applications" \
  -H "apikey: $SUPABASE_ANON_KEY" \
  -H "Authorization: Bearer <USER_B_JWT>"
# Expect: []
```
If user B sees user A's row, **stop** — RLS isn't applied; re-check step 5.

### 10.4 Test from FastAPI (after the API skeleton exists)
```python
# apps/api/app/scripts/check_supabase.py
import os, asyncio, asyncpg

async def main():
    conn = await asyncpg.connect(os.environ["DATABASE_URL"])
    print(await conn.fetchval("select now()"))
    print(await conn.fetch("select count(*) from applications"))
    await conn.close()

asyncio.run(main())
```

---

## 11. Common first-time gotchas

| Symptom | Likely cause | Fix |
|---|---|---|
| `permission denied for table applications` from the anon key | RLS is enabled but no policy matches | Re-run §5 |
| Table is publicly readable to anyone | RLS not enabled | `alter table X enable row level security;` |
| `service_role` key leaked to browser | Used `NEXT_PUBLIC_…` prefix or hard-coded in JS | Rotate key in dashboard, replace with `SUPABASE_ANON_KEY` |
| `vector` type doesn't exist | Extension not enabled | `create extension vector;` |
| Connections dropped under load | Hitting Supabase pooler limits | Use **Pooler** connection string (port 6543) and `pgbouncer` mode `transaction` |
| Can't sign up — "Email not confirmed" | Email confirmation enabled in Auth settings | Toggle off for dev, leave on for prod |
| Storage upload denied | Bucket policy missing or path doesn't start with `auth.uid()` | Re-run §8 + verify upload key shape: `<userId>/<applicationId>/<file>` |

---

## 12. Production hardening checklist (do before launch, not before MVP)

- [ ] Create a **second** Supabase project: `interviewos-prod`. Re-run §3-§8 against it.
- [ ] Enable **email confirmation** in Auth settings.
- [ ] Add Vercel production domain to **URL Configuration**.
- [ ] Configure **Custom SMTP** so confirmation emails come from your own domain.
- [ ] Turn on **Point-in-Time Recovery** (paid plan).
- [ ] Set up **scheduled `pg_dump`** to S3/R2 (weekly).
- [ ] Tighten Storage bucket policies if any data is more sensitive than PDF resumes.
- [ ] Audit all places `SUPABASE_SERVICE_ROLE_KEY` is read from — must be FastAPI-side only.
- [ ] Re-run the §10.3 RLS isolation test against the prod project.

---

## 13. What's next?

You now have a Supabase project that:
- Has the full InterviewOS schema with pgvector,
- Enforces per-user isolation via RLS,
- Has Storage buckets for PDFs and artifacts,
- Is wired into your `.env`.

Next steps in the codebase:
1. Scaffold the Next.js app (`apps/web`) using the **Supabase auth helpers** for App Router.
2. Scaffold the FastAPI app (`apps/api`) with `asyncpg` and JWT verification against Supabase JWKS.
3. Begin Week 1 of [MVP_ROADMAP.md](MVP_ROADMAP.md).

For the architectural context behind every choice in this guide, see [ARCHITECTURE.md](ARCHITECTURE.md).
