-- ============================================================
-- InterviewOS — initial schema (Week 1)
-- ============================================================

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
create index if not exists applications_user_idx on applications (user_id, status);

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
create index if not exists documents_app_idx on documents (user_id, application_id, source_type);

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
create index if not exists interview_sessions_app_idx on interview_sessions (user_id, application_id, status);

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
create index if not exists session_turns_session_ord_idx on session_turns (session_id, ord);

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

-- ============================================================
-- updated_at trigger helper
-- ============================================================
create or replace function set_updated_at()
returns trigger language plpgsql as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists profiles_updated_at on profiles;
create trigger profiles_updated_at before update on profiles
  for each row execute function set_updated_at();

drop trigger if exists applications_updated_at on applications;
create trigger applications_updated_at before update on applications
  for each row execute function set_updated_at();

drop trigger if exists external_connections_updated_at on external_connections;
create trigger external_connections_updated_at before update on external_connections
  for each row execute function set_updated_at();
