-- Sponsorship Scout UK — Signals & Closing-Date Expiry Migration
-- Safe to run multiple times (fully idempotent).
-- Paste into Supabase SQL Editor and click "Run".

ALTER TABLE public.jobs
  ADD COLUMN IF NOT EXISTS sponsorship_confirmed BOOLEAN DEFAULT FALSE;

ALTER TABLE public.jobs
  ADD COLUMN IF NOT EXISTS closing_date DATE;

CREATE INDEX IF NOT EXISTS idx_jobs_closing_date
  ON public.jobs (closing_date)
  WHERE closing_date IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_jobs_sponsorship_confirmed
  ON public.jobs (sponsorship_confirmed)
  WHERE sponsorship_confirmed = TRUE;
