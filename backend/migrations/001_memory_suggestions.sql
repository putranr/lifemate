CREATE TABLE IF NOT EXISTS public.memory_suggestions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    user_id UUID NOT NULL,
    conversation_id UUID NULL,

    action TEXT NOT NULL
        CHECK (action IN ('create', 'update', 'conflict', 'duplicate')),

    target_memory_id UUID NULL,

    category TEXT NOT NULL
        CHECK (category IN (
            'profile',
            'preference',
            'project',
            'goal',
            'fact',
            'other'
        )),

    content TEXT NOT NULL
        CHECK (char_length(content) BETWEEN 1 AND 2000),

    previous_content TEXT NULL,

    reason TEXT NOT NULL DEFAULT '',

    confidence DOUBLE PRECISION NOT NULL DEFAULT 1.0
        CHECK (confidence >= 0 AND confidence <= 1),

    dedupe_key TEXT NOT NULL,

    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN (
            'pending',
            'approved',
            'rejected',
            'duplicate'
        )),

    resolved_memory_id UUID NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    resolved_at TIMESTAMPTZ NULL,

    CONSTRAINT memory_suggestions_action_target_check
    CHECK (
        (action = 'create' AND target_memory_id IS NULL)
        OR
        (action IN ('update', 'conflict', 'duplicate')
         AND target_memory_id IS NOT NULL)
    ),

    CONSTRAINT memory_suggestions_update_snapshot_check
    CHECK (
        (action IN ('update', 'conflict') AND previous_content IS NOT NULL)
        OR
        (action IN ('create', 'duplicate') AND previous_content IS NULL)
    ),

    CONSTRAINT memory_suggestions_duplicate_status_check
    CHECK (
        (action = 'duplicate' AND status = 'duplicate')
        OR
        (action <> 'duplicate' AND status <> 'duplicate')
    )
);

CREATE INDEX IF NOT EXISTS idx_memory_suggestions_user_created
ON public.memory_suggestions (
    user_id,
    created_at DESC
);

CREATE INDEX IF NOT EXISTS idx_memory_suggestions_user_status
ON public.memory_suggestions (
    user_id,
    status,
    created_at DESC
);

CREATE INDEX IF NOT EXISTS idx_memory_suggestions_target
ON public.memory_suggestions (
    user_id,
    target_memory_id
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_memory_suggestions_pending_dedupe
ON public.memory_suggestions (
    user_id,
    dedupe_key
)
WHERE status = 'pending';
