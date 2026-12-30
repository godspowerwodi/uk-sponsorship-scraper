-- Run once in the Supabase SQL editor of the jobs project, before the new code goes live.
-- Safe to run twice. Nothing existing is deleted.

create table if not exists public.job_sources (
  platform        text not null,
  slug            text not null,
  status          text not null default 'new' check (status in ('new', 'active', 'missing')),
  uk_jobs         integer not null default 0,
  last_ok_at      timestamptz,
  last_checked_at timestamptz,
  extra           jsonb not null default '{}'::jsonb,
  primary key (platform, slug)
);
create index if not exists job_sources_platform_status on public.job_sources (platform, status);

create table if not exists public.rejected_jobs (
  job_id        text primary key,
  url           text not null,
  reason        text not null,
  rules_version text not null,
  checked_at    timestamptz not null default now()
);
create index if not exists rejected_jobs_checked_at on public.rejected_jobs (checked_at);

-- Track rotating 28-day advert re-reads on stored jobs without touching created_at.
alter table public.jobs add column if not exists advert_checked_at timestamptz;
alter table public.jobs add column if not exists advert_reread_attempted_at timestamptz;

-- Only the scraper's service key may read or write these.
alter table public.job_sources   enable row level security;
alter table public.rejected_jobs enable row level security;
revoke all on public.job_sources, public.rejected_jobs from public, anon, authenticated;
grant all on public.job_sources, public.rejected_jobs to service_role;

-- Two new kinds of source.
do $$
declare c text;
begin
  for c in select conname from pg_constraint
           where conrelid = 'public.scraper_sources'::regclass and contype = 'c'
             and pg_get_constraintdef(oid) ilike '%source_kind%'
  loop
    execute format('alter table public.scraper_sources drop constraint %I', c);
  end loop;
end $$;
alter table public.scraper_sources add constraint scraper_sources_source_kind_check
  check (source_kind in ('priority', 'workable', 'mapping', 'workday', 'teamtailor', 'oracle'));
