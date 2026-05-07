-- ============================================================
-- InterviewOS — auth user → profile trigger + storage policies
-- ============================================================

-- Auto-create a profiles row whenever a new auth.users row is inserted
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer set search_path = public
as $$
begin
  insert into public.profiles (id, email, full_name)
  values (
    new.id,
    new.email,
    coalesce(new.raw_user_meta_data->>'full_name', '')
  )
  on conflict (id) do nothing;
  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

-- ============================================================
-- Storage bucket policies
-- (run after creating the buckets via the dashboard)
-- ============================================================

-- portfolios bucket
drop policy if exists "portfolios_owner_select" on storage.objects;
create policy "portfolios_owner_select"
  on storage.objects for select
  using (
    bucket_id = 'portfolios'
    and (storage.foldername(name))[1] = auth.uid()::text
  );

drop policy if exists "portfolios_owner_insert" on storage.objects;
create policy "portfolios_owner_insert"
  on storage.objects for insert
  with check (
    bucket_id = 'portfolios'
    and (storage.foldername(name))[1] = auth.uid()::text
  );

drop policy if exists "portfolios_owner_delete" on storage.objects;
create policy "portfolios_owner_delete"
  on storage.objects for delete
  using (
    bucket_id = 'portfolios'
    and (storage.foldername(name))[1] = auth.uid()::text
  );

-- artifacts bucket
drop policy if exists "artifacts_owner_select" on storage.objects;
create policy "artifacts_owner_select"
  on storage.objects for select
  using (
    bucket_id = 'artifacts'
    and (storage.foldername(name))[1] = auth.uid()::text
  );

drop policy if exists "artifacts_owner_insert" on storage.objects;
create policy "artifacts_owner_insert"
  on storage.objects for insert
  with check (
    bucket_id = 'artifacts'
    and (storage.foldername(name))[1] = auth.uid()::text
  );

drop policy if exists "artifacts_owner_delete" on storage.objects;
create policy "artifacts_owner_delete"
  on storage.objects for delete
  using (
    bucket_id = 'artifacts'
    and (storage.foldername(name))[1] = auth.uid()::text
  );
