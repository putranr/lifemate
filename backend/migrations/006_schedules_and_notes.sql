-- LifeMate DEV migration 006
-- Add general-purpose schedules and notes.
-- Review before applying to the Neon database.
-- Safe to re-run for table/index creation; does not modify existing tables.

BEGIN;

CREATE TABLE IF NOT EXISTS public.schedules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    title VARCHAR(300) NOT NULL
        CHECK (char_length(btrim(title)) BETWEEN 1 AND 300),
    description TEXT NOT NULL DEFAULT '',
    starts_at TIMESTAMPTZ NOT NULL,
    ends_at TIMESTAMPTZ NULL,
    timezone TEXT NOT NULL DEFAULT 'Asia/Jakarta'
        CHECK (char_length(btrim(timezone)) BETWEEN 1 AND 64),
    is_all_day BOOLEAN NOT NULL DEFAULT FALSE,
    location TEXT NULL,
    priority TEXT NOT NULL DEFAULT 'normal'
        CHECK (priority IN ('low', 'normal', 'high')),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'in_progress', 'completed', 'cancelled')),
    reminder_at TIMESTAMPTZ NULL,
    completed_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT schedules_valid_time_range_check
        CHECK (ends_at IS NULL OR ends_at >= starts_at)
);

CREATE INDEX IF NOT EXISTS idx_schedules_user_start
    ON public.schedules (user_id, starts_at ASC);

CREATE INDEX IF NOT EXISTS idx_schedules_user_status_start
    ON public.schedules (user_id, status, starts_at ASC);

CREATE INDEX IF NOT EXISTS idx_schedules_user_reminder
    ON public.schedules (user_id, reminder_at ASC)
    WHERE reminder_at IS NOT NULL
      AND status NOT IN ('completed', 'cancelled');

CREATE TABLE IF NOT EXISTS public.notes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    title VARCHAR(300) NOT NULL
        CHECK (char_length(btrim(title)) BETWEEN 1 AND 300),
    content TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'other'
        CHECK (category IN ('personal', 'study', 'work', 'idea', 'other')),
    is_pinned BOOLEAN NOT NULL DEFAULT FALSE,
    is_archived BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_notes_user_updated
    ON public.notes (user_id, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_notes_user_category_updated
    ON public.notes (user_id, category, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_notes_user_pinned_updated
    ON public.notes (user_id, updated_at DESC)
    WHERE is_pinned = TRUE AND is_archived = FALSE;

COMMIT;
