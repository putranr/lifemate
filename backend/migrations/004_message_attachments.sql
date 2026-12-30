-- LifeMate DEV: persist document attachments on assistant messages.
-- Run this migration against the DEV Neon database before deploying the Worker.

CREATE TABLE IF NOT EXISTS public.message_attachments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id UUID NOT NULL
        REFERENCES public.messages(id) ON DELETE CASCADE,
    document_id UUID NOT NULL
        REFERENCES public.documents(id) ON DELETE CASCADE,
    user_id UUID NOT NULL
        REFERENCES public.users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT message_attachments_message_document_unique
        UNIQUE (message_id, document_id)
);

CREATE INDEX IF NOT EXISTS idx_message_attachments_user_message
    ON public.message_attachments (user_id, message_id);

CREATE INDEX IF NOT EXISTS idx_message_attachments_document
    ON public.message_attachments (document_id);
