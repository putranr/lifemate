-- LifeMate DEV migration 005
-- Expand accepted document MIME types to include CSV.
-- Safe to re-run: only replaces the known MIME constraint.

BEGIN;

ALTER TABLE public.documents
DROP CONSTRAINT IF EXISTS documents_mime_type_check;

ALTER TABLE public.documents
ADD CONSTRAINT documents_mime_type_check
CHECK (
    mime_type IN (
        'application/pdf',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'text/plain',
        'text/csv'
    )
);

COMMIT;
