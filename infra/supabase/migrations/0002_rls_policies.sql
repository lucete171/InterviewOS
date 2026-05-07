-- ============================================================
-- InterviewOS — Row-Level Security policies (Week 1)
-- ============================================================

-- profiles
alter table profiles enable row level security;
drop policy if exists "profiles_self" on profiles;
create policy "profiles_self" on profiles
  for all using (id = auth.uid()) with check (id = auth.uid());

-- applications
alter table applications enable row level security;
drop policy if exists "applications_owner" on applications;
create policy "applications_owner" on applications
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- documents
alter table documents enable row level security;
drop policy if exists "documents_owner" on documents;
create policy "documents_owner" on documents
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- chunks
alter table chunks enable row level security;
drop policy if exists "chunks_owner" on chunks;
create policy "chunks_owner" on chunks
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- chunk_embeddings (no user_id directly → check via chunks)
alter table chunk_embeddings enable row level security;
drop policy if exists "chunk_embeddings_owner" on chunk_embeddings;
create policy "chunk_embeddings_owner" on chunk_embeddings
  for all using (
    exists (
      select 1 from chunks c
      where c.id = chunk_embeddings.chunk_id and c.user_id = auth.uid()
    )
  );

-- company_profiles
alter table company_profiles enable row level security;
drop policy if exists "company_profiles_owner" on company_profiles;
create policy "company_profiles_owner" on company_profiles
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- interview_sessions
alter table interview_sessions enable row level security;
drop policy if exists "interview_sessions_owner" on interview_sessions;
create policy "interview_sessions_owner" on interview_sessions
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- session_turns
alter table session_turns enable row level security;
drop policy if exists "session_turns_owner" on session_turns;
create policy "session_turns_owner" on session_turns
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- weakness_profile
alter table weakness_profile enable row level security;
drop policy if exists "weakness_profile_owner" on weakness_profile;
create policy "weakness_profile_owner" on weakness_profile
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- resume_versions
alter table resume_versions enable row level security;
drop policy if exists "resume_versions_owner" on resume_versions;
create policy "resume_versions_owner" on resume_versions
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

-- external_connections
alter table external_connections enable row level security;
drop policy if exists "external_connections_owner" on external_connections;
create policy "external_connections_owner" on external_connections
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());
