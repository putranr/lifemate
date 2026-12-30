CREATE TABLE IF NOT EXISTS public.documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    user_id UUID NOT NULL
        REFERENCES public.users(id) ON DELETE CASCADE,

    conversation_id UUID NULL
        REFERENCES public.conversations(id) ON DELETE SET NULL,

    original_filename VARCHAR(255) NOT NULL
        CHECK (char_length(original_filename) BETWEEN 1 AND 255),

    storage_key TEXT NOT NULL UNIQUE,

    mime_type TEXT NOT NULL
        CHECK (mime_type IN (
            'application/pdf',
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            'text/plain'
        )),

    file_size BIGINT NOT NULL
        CHECK (file_size BETWEEN 1 AND 10485760),

    sha256 TEXT NOT NULL
        CHECK (sha256 ~ '^[a-f0-9]{64}$'),

    category TEXT NOT NULL DEFAULT 'other'
        CHECK (category IN ('study', 'work', 'personal', 'other')),

    processing_status TEXT NOT NULL DEFAULT 'uploaded'
        CHECK (processing_status IN (
            'uploaded',
            'processing',
            'ready',
            'failed'
        )),

    extracted_text TEXT NULL,

    summary TEXT NULL,

    extraction_data JSONB NOT NULL DEFAULT '{}'::jsonb,

    extraction_error TEXT NULL,

    page_count INTEGER NULL
        CHECK (page_count IS NULL OR page_count >= 1),

    search_vector TSVECTOR GENERATED ALWAYS AS (
        to_tsvector(
            'simple'::regconfig,
            coalesce(original_filename, '') || ' ' ||
            coalesce(summary, '') || ' ' ||
            coalesce(extracted_text, '')
        )
    ) STORED,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    processed_at TIMESTAMPTZ NULL,

    CONSTRAINT documents_id_user_unique UNIQUE (id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_documents_user_created
ON public.documents (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_documents_user_status
ON public.documents (user_id, processing_status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_documents_user_hash
ON public.documents (user_id, sha256);

CREATE INDEX IF NOT EXISTS idx_documents_search
ON public.documents USING GIN (search_vector);

CREATE TABLE IF NOT EXISTS public.document_tasks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    document_id UUID NOT NULL,

    user_id UUID NOT NULL,

    task_type TEXT NOT NULL DEFAULT 'assignment'
        CHECK (task_type IN (
            'assignment',
            'exam',
            'reading',
            'project',
            'meeting',
            'other'
        )),

    title VARCHAR(300) NOT NULL
        CHECK (char_length(title) BETWEEN 1 AND 300),

    description TEXT NOT NULL DEFAULT '',

    subject VARCHAR(200) NULL,

    deadline_date DATE NULL,

    deadline_text TEXT NULL,

    priority TEXT NOT NULL DEFAULT 'normal'
        CHECK (priority IN ('low', 'normal', 'high')),

    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN (
            'pending',
            'in_progress',
            'completed',
            'cancelled'
        )),

    confidence NUMERIC(4,3) NOT NULL DEFAULT 0.8
        CHECK (confidence >= 0 AND confidence <= 1),

    source_excerpt TEXT NULL,

    source_page INTEGER NULL
        CHECK (source_page IS NULL OR source_page >= 1),

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    completed_at TIMESTAMPTZ NULL,

    CONSTRAINT document_tasks_document_user_fk
        FOREIGN KEY (document_id, user_id)
        REFERENCES public.documents (id, user_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_document_tasks_user_deadline
ON public.document_tasks (user_id, deadline_date)
WHERE status NOT IN ('completed', 'cancelled');

CREATE INDEX IF NOT EXISTS idx_document_tasks_document
ON public.document_tasks (document_id, created_at DESC);