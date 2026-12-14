CREATE TABLE public.e2_conversations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL REFERENCES public.projects (id) ON DELETE CASCADE,
    created_by uuid NOT NULL REFERENCES auth.users (id),
    client_request_id uuid NOT NULL,
    request_digest text NOT NULL CHECK (request_digest ~ '^sha256:[0-9a-f]{64}$'),
    title text NOT NULL CHECK (char_length(btrim(title)) BETWEEN 1 AND 200),
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    message_count integer NOT NULL DEFAULT 0 CHECK (message_count >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (project_id, created_by, client_request_id)
);

CREATE TABLE public.e2_tasks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL REFERENCES public.projects (id) ON DELETE CASCADE,
    conversation_id uuid REFERENCES public.e2_conversations (id) ON DELETE SET NULL,
    initiating_user_id uuid NOT NULL REFERENCES auth.users (id),
    task_type text NOT NULL CHECK (task_type IN (
        'understand_project', 'answer_discovery', 'generate_recommendation',
        'generate_plan', 'process_document', 'compare_documents',
        'execute_approved_action'
    )),
    idempotency_key uuid NOT NULL,
    request_digest text NOT NULL CHECK (request_digest ~ '^sha256:[0-9a-f]{64}$'),
    expected_state_version integer CHECK (
        expected_state_version IS NULL OR expected_state_version >= 0
    ),
    input_payload jsonb NOT NULL CHECK (
        jsonb_typeof(input_payload) = 'object'
        AND octet_length(input_payload::text) <= 65536
    ),
    status text NOT NULL DEFAULT 'queued' CHECK (status IN (
        'queued', 'running', 'waiting_approval', 'cancel_requested',
        'completed', 'failed', 'cancelled'
    )),
    attempt_number integer NOT NULL DEFAULT 0 CHECK (attempt_number >= 0),
    fencing_token bigint NOT NULL DEFAULT 0 CHECK (fencing_token >= 0),
    lease_owner_id uuid,
    lease_expires_at timestamptz,
    cancellation_requested boolean NOT NULL DEFAULT false,
    next_event_id bigint NOT NULL DEFAULT 1 CHECK (next_event_id >= 1),
    error_code text CHECK (error_code IS NULL OR char_length(error_code) <= 100),
    error_detail text CHECK (error_detail IS NULL OR char_length(error_detail) <= 500),
    next_attempt_at timestamptz NOT NULL DEFAULT now(),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    UNIQUE (initiating_user_id, idempotency_key),
    CHECK (
        (status IN ('running', 'cancel_requested')
            AND lease_owner_id IS NOT NULL AND lease_expires_at IS NOT NULL
            AND attempt_number > 0 AND fencing_token > 0)
        OR
        (status NOT IN ('running', 'cancel_requested')
            AND lease_owner_id IS NULL AND lease_expires_at IS NULL)
    ),
    CHECK (
        (task_type IN ('generate_plan', 'generate_recommendation')
            AND expected_state_version IS NOT NULL)
        OR task_type NOT IN ('generate_plan', 'generate_recommendation')
    )
);

CREATE TABLE public.e2_messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL REFERENCES public.projects (id) ON DELETE CASCADE,
    conversation_id uuid NOT NULL REFERENCES public.e2_conversations (id) ON DELETE CASCADE,
    task_id uuid REFERENCES public.e2_tasks (id) ON DELETE SET NULL,
    author_user_id uuid NOT NULL REFERENCES auth.users (id),
    position integer NOT NULL CHECK (position > 0),
    role text NOT NULL CHECK (role IN ('user', 'assistant')),
    content text NOT NULL CHECK (
        char_length(content) BETWEEN 1 AND 10000
        AND char_length(btrim(content)) >= 1
    ),
    client_request_id uuid NOT NULL,
    content_hash text NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
    request_digest text NOT NULL CHECK (request_digest ~ '^sha256:[0-9a-f]{64}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (conversation_id, position),
    UNIQUE (conversation_id, author_user_id, client_request_id, role)
);

CREATE TABLE public.e2_task_attempts (
    task_id uuid NOT NULL REFERENCES public.e2_tasks (id) ON DELETE CASCADE,
    attempt_number integer NOT NULL CHECK (attempt_number > 0),
    fencing_token bigint NOT NULL CHECK (fencing_token > 0),
    worker_id uuid NOT NULL,
    status text NOT NULL CHECK (status IN (
        'claimed', 'running', 'succeeded', 'failed', 'lease_expired', 'cancelled'
    )),
    lease_expires_at timestamptz,
    started_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    error_code text CHECK (error_code IS NULL OR char_length(error_code) <= 100),
    PRIMARY KEY (task_id, attempt_number),
    UNIQUE (task_id, fencing_token),
    CHECK (completed_at IS NULL OR completed_at >= started_at)
);

CREATE TABLE public.e2_task_events (
    task_id uuid NOT NULL REFERENCES public.e2_tasks (id) ON DELETE CASCADE,
    project_id uuid NOT NULL REFERENCES public.projects (id) ON DELETE CASCADE,
    event_id bigint NOT NULL CHECK (event_id > 0),
    event_type text NOT NULL CHECK (char_length(event_type) BETWEEN 1 AND 100),
    occurred_at timestamptz NOT NULL DEFAULT now(),
    attempt integer NOT NULL DEFAULT 0 CHECK (attempt >= 0),
    stage text NOT NULL CHECK (char_length(stage) BETWEEN 1 AND 100),
    payload jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(payload) = 'object'),
    PRIMARY KEY (task_id, event_id)
);

CREATE TABLE public.e2_task_outbox (
    task_id uuid NOT NULL,
    event_id bigint NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    delivery_status text NOT NULL DEFAULT 'pending'
        CHECK (delivery_status IN ('pending', 'delivered', 'failed')),
    delivery_attempts integer NOT NULL DEFAULT 0 CHECK (delivery_attempts >= 0),
    delivered_at timestamptz,
    PRIMARY KEY (task_id, event_id),
    FOREIGN KEY (task_id, event_id)
        REFERENCES public.e2_task_events (task_id, event_id) ON DELETE CASCADE
);

CREATE TABLE public.e2_ai_request_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_id uuid UNIQUE REFERENCES public.e2_tasks (id) ON DELETE SET NULL,
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    ip_fingerprint text NOT NULL CHECK (ip_fingerprint ~ '^[0-9a-f]{64}$'),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.e2_usage_reservations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id uuid NOT NULL,
    attempt_number integer NOT NULL CHECK (attempt_number > 0),
    user_id uuid NOT NULL REFERENCES auth.users (id),
    amount_usd numeric(18, 8) NOT NULL CHECK (amount_usd > 0),
    period_start date NOT NULL,
    period_end date NOT NULL CHECK (period_end > period_start),
    status text NOT NULL CHECK (status IN (
        'reserved', 'settled', 'released', 'expired'
    )),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL CHECK (expires_at > created_at),
    reconciled_at timestamptz,
    UNIQUE (task_id, attempt_number)
);

CREATE TABLE public.e2_provider_usage (
    task_id uuid NOT NULL,
    attempt_number integer NOT NULL CHECK (attempt_number > 0),
    user_id uuid NOT NULL REFERENCES auth.users (id),
    provider text NOT NULL CHECK (char_length(provider) BETWEEN 1 AND 100),
    model text CHECK (model IS NULL OR char_length(model) <= 200),
    request_id text CHECK (request_id IS NULL OR char_length(request_id) <= 200),
    status text NOT NULL CHECK (status IN (
        'reserved', 'pending', 'reported', 'estimated', 'unknown',
        'reconciled', 'failed_before_dispatch'
    )),
    input_tokens bigint CHECK (input_tokens IS NULL OR input_tokens >= 0),
    output_tokens bigint CHECK (output_tokens IS NULL OR output_tokens >= 0),
    cost_amount numeric(18, 8) CHECK (cost_amount IS NULL OR cost_amount >= 0),
    cost_unit text CHECK (cost_unit IS NULL OR cost_unit IN ('usd', 'provider_credit')),
    observed_at timestamptz NOT NULL DEFAULT now(),
    reconciled_at timestamptz,
    PRIMARY KEY (task_id, attempt_number),
    CHECK ((cost_amount IS NULL) = (cost_unit IS NULL)),
    CHECK (
        (status = 'reconciled' AND reconciled_at IS NOT NULL)
        OR (status <> 'reconciled' AND reconciled_at IS NULL)
    ),
    CHECK (
        status <> 'failed_before_dispatch'
        OR (input_tokens IS NULL AND output_tokens IS NULL AND cost_amount IS NULL)
    )
);

CREATE TABLE public.e2_concurrency_leases (
    task_id uuid PRIMARY KEY,
    attempt_number integer NOT NULL CHECK (attempt_number > 0),
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    user_slot integer NOT NULL CHECK (user_slot BETWEEN 1 AND 2),
    global_slot integer NOT NULL CHECK (global_slot BETWEEN 1 AND 10),
    lease_expires_at timestamptz NOT NULL,
    UNIQUE (user_id, user_slot),
    UNIQUE (global_slot)
);

CREATE TABLE public.e2_documents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL REFERENCES public.projects (id) ON DELETE CASCADE,
    uploaded_by uuid NOT NULL REFERENCES auth.users (id),
    client_request_id uuid NOT NULL,
    request_digest text NOT NULL CHECK (request_digest ~ '^sha256:[0-9a-f]{64}$'),
    filename text NOT NULL CHECK (char_length(btrim(filename)) BETWEEN 1 AND 255),
    media_type text NOT NULL CHECK (char_length(media_type) BETWEEN 1 AND 200),
    format text NOT NULL CHECK (format IN ('pdf', 'docx', 'txt', 'markdown', 'csv', 'xlsx')),
    byte_size bigint NOT NULL CHECK (byte_size BETWEEN 1 AND 10485760),
    content_hash text NOT NULL CHECK (content_hash ~ '^[0-9a-fA-F]{64}$'),
    storage_path text NOT NULL UNIQUE,
    extraction_status text NOT NULL DEFAULT 'upload_pending' CHECK (
        extraction_status IN (
            'upload_pending', 'queued', 'extracting', 'indexing',
            'ready', 'failed', 'unsupported'
        )
    ),
    ocr_used boolean NOT NULL DEFAULT false CHECK (ocr_used = false),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (project_id, uploaded_by, client_request_id)
);

CREATE TABLE public.e2_document_blocks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL REFERENCES public.projects (id) ON DELETE CASCADE,
    document_id uuid NOT NULL REFERENCES public.e2_documents (id) ON DELETE CASCADE,
    document_version integer NOT NULL DEFAULT 1 CHECK (document_version > 0),
    block_type text NOT NULL CHECK (
        block_type IN ('heading', 'paragraph', 'table', 'cell', 'other')
    ),
    block_order integer NOT NULL CHECK (block_order >= 0),
    text_content text NOT NULL CHECK (
        char_length(btrim(text_content)) BETWEEN 1 AND 20000
    ),
    locator jsonb NOT NULL CHECK (jsonb_typeof(locator) = 'object'),
    extractor text NOT NULL CHECK (char_length(extractor) BETWEEN 1 AND 100),
    extractor_version text NOT NULL CHECK (
        char_length(extractor_version) BETWEEN 1 AND 100
    ),
    ocr_derived boolean NOT NULL DEFAULT false CHECK (ocr_derived = false),
    content_hash text NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (document_id, document_version, block_order)
);

CREATE TABLE public.e2_memories (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    client_request_id uuid NOT NULL,
    request_digest text NOT NULL CHECK (request_digest ~ '^sha256:[0-9a-f]{64}$'),
    scope text NOT NULL CHECK (scope IN ('user', 'project', 'conversation')),
    project_id uuid REFERENCES public.projects (id) ON DELETE CASCADE,
    conversation_id uuid REFERENCES public.e2_conversations (id) ON DELETE CASCADE,
    memory_type text NOT NULL CHECK (
        memory_type IN ('preference', 'fact', 'decision', 'summary')
    ),
    content text NOT NULL CHECK (char_length(btrim(content)) BETWEEN 1 AND 4000),
    epistemic_class text NOT NULL DEFAULT 'user_assertion'
        CHECK (epistemic_class = 'user_assertion'),
    source_id uuid NOT NULL,
    source_kind text NOT NULL DEFAULT 'user_submission'
        CHECK (source_kind = 'user_submission'),
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
    version integer NOT NULL DEFAULT 1 CHECK (version > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (owner_user_id, client_request_id),
    CHECK (
        (scope = 'user' AND project_id IS NULL AND conversation_id IS NULL)
        OR (scope = 'project' AND project_id IS NOT NULL AND conversation_id IS NULL)
        OR (scope = 'conversation' AND project_id IS NOT NULL AND conversation_id IS NOT NULL)
    )
);

CREATE TABLE public.e2_research_records (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL REFERENCES public.projects (id) ON DELETE CASCADE,
    created_by uuid NOT NULL REFERENCES auth.users (id),
    client_request_id uuid NOT NULL,
    request_digest text NOT NULL CHECK (request_digest ~ '^sha256:[0-9a-f]{64}$'),
    source_url text NOT NULL CHECK (char_length(source_url) BETWEEN 1 AND 2048),
    title text NOT NULL CHECK (char_length(btrim(title)) BETWEEN 1 AND 500),
    excerpt text NOT NULL CHECK (char_length(btrim(excerpt)) BETWEEN 1 AND 10000),
    content_hash text NOT NULL CHECK (content_hash ~ '^[0-9a-fA-F]{64}$'),
    evidence_locator jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(evidence_locator) = 'object'),
    epistemic_class text NOT NULL DEFAULT 'user_assertion'
        CHECK (epistemic_class = 'user_assertion'),
    verification_status text NOT NULL DEFAULT 'user_supplied_unverified'
        CHECK (verification_status = 'user_supplied_unverified'),
    freshness_status text NOT NULL DEFAULT 'unknown'
        CHECK (freshness_status = 'unknown'),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (project_id, created_by, client_request_id)
);

CREATE INDEX e2_conversations_project_updated_idx
    ON public.e2_conversations (project_id, updated_at DESC, id DESC);
CREATE INDEX e2_messages_conversation_position_idx
    ON public.e2_messages (conversation_id, position DESC);
CREATE INDEX e2_tasks_project_created_idx
    ON public.e2_tasks (project_id, created_at DESC, id DESC);
CREATE INDEX e2_tasks_claim_idx
    ON public.e2_tasks (status, next_attempt_at, lease_expires_at, created_at);
CREATE INDEX e2_task_events_replay_idx
    ON public.e2_task_events (task_id, event_id);
CREATE INDEX e2_ai_request_events_user_time_idx
    ON public.e2_ai_request_events (user_id, created_at DESC);
CREATE INDEX e2_ai_request_events_ip_time_idx
    ON public.e2_ai_request_events (ip_fingerprint, created_at DESC);
CREATE INDEX e2_usage_reservations_period_idx
    ON public.e2_usage_reservations (user_id, period_start, status);
CREATE INDEX e2_document_blocks_lookup_idx
    ON public.e2_document_blocks (project_id, document_id, document_version, block_order);
CREATE INDEX e2_document_blocks_fts_idx
    ON public.e2_document_blocks USING gin (to_tsvector('simple', text_content));
CREATE INDEX e2_memories_scope_updated_idx
    ON public.e2_memories (owner_user_id, scope, project_id, conversation_id, updated_at DESC);
CREATE INDEX e2_memories_fts_idx
    ON public.e2_memories USING gin (to_tsvector('simple', content));
CREATE INDEX e2_research_project_created_idx
    ON public.e2_research_records (project_id, created_at DESC);

ALTER TABLE public.e2_conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_task_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_task_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_task_outbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_ai_request_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_usage_reservations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_provider_usage ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_concurrency_leases ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_document_blocks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_memories ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_research_records ENABLE ROW LEVEL SECURITY;

CREATE POLICY e2_conversations_owner_select ON public.e2_conversations
    FOR SELECT TO authenticated USING (EXISTS (
        SELECT 1 FROM public.projects AS p
        WHERE p.id = e2_conversations.project_id AND p.owner_id = (SELECT auth.uid())
    ));
CREATE POLICY e2_tasks_owner_select ON public.e2_tasks
    FOR SELECT TO authenticated USING (EXISTS (
        SELECT 1 FROM public.projects AS p
        WHERE p.id = e2_tasks.project_id AND p.owner_id = (SELECT auth.uid())
    ));
CREATE POLICY e2_messages_owner_select ON public.e2_messages
    FOR SELECT TO authenticated USING (EXISTS (
        SELECT 1 FROM public.projects AS p
        WHERE p.id = e2_messages.project_id AND p.owner_id = (SELECT auth.uid())
    ));
CREATE POLICY e2_task_attempts_owner_select ON public.e2_task_attempts
    FOR SELECT TO authenticated USING (EXISTS (
        SELECT 1 FROM public.e2_tasks AS t
        JOIN public.projects AS p ON p.id = t.project_id
        WHERE t.id = e2_task_attempts.task_id AND p.owner_id = (SELECT auth.uid())
    ));
CREATE POLICY e2_task_events_owner_select ON public.e2_task_events
    FOR SELECT TO authenticated USING (EXISTS (
        SELECT 1 FROM public.projects AS p
        WHERE p.id = e2_task_events.project_id AND p.owner_id = (SELECT auth.uid())
    ));
CREATE POLICY e2_task_outbox_owner_select ON public.e2_task_outbox
    FOR SELECT TO authenticated USING (EXISTS (
        SELECT 1 FROM public.e2_tasks AS t
        JOIN public.projects AS p ON p.id = t.project_id
        WHERE t.id = e2_task_outbox.task_id AND p.owner_id = (SELECT auth.uid())
    ));
CREATE POLICY e2_usage_reservations_owner_select ON public.e2_usage_reservations
    FOR SELECT TO authenticated USING (user_id = (SELECT auth.uid()));
CREATE POLICY e2_provider_usage_owner_select ON public.e2_provider_usage
    FOR SELECT TO authenticated USING (user_id = (SELECT auth.uid()));
CREATE POLICY e2_documents_owner_select ON public.e2_documents
    FOR SELECT TO authenticated USING (EXISTS (
        SELECT 1 FROM public.projects AS p
        WHERE p.id = e2_documents.project_id AND p.owner_id = (SELECT auth.uid())
    ));
CREATE POLICY e2_document_blocks_owner_select ON public.e2_document_blocks
    FOR SELECT TO authenticated USING (EXISTS (
        SELECT 1 FROM public.projects AS p
        WHERE p.id = e2_document_blocks.project_id AND p.owner_id = (SELECT auth.uid())
    ));
CREATE POLICY e2_memories_owner_select ON public.e2_memories
    FOR SELECT TO authenticated USING (
        owner_user_id = (SELECT auth.uid())
        AND (
            scope = 'user'
            OR EXISTS (
                SELECT 1 FROM public.projects AS p
                WHERE p.id = e2_memories.project_id AND p.owner_id = (SELECT auth.uid())
            )
        )
    );
CREATE POLICY e2_research_owner_select ON public.e2_research_records
    FOR SELECT TO authenticated USING (EXISTS (
        SELECT 1 FROM public.projects AS p
        WHERE p.id = e2_research_records.project_id AND p.owner_id = (SELECT auth.uid())
    ));

INSERT INTO storage.buckets (
    id, name, public, file_size_limit, allowed_mime_types
) VALUES (
    'briefready-e2-documents',
    'briefready-e2-documents',
    false,
    10485760,
    ARRAY[
        'application/pdf',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'text/plain',
        'text/markdown',
        'text/csv',
        'application/csv',
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    ]
)
ON CONFLICT (id) DO NOTHING;

DO $block$
DECLARE
    v_is_public boolean;
    v_file_size_limit bigint;
    v_allowed_mime_types text[];
BEGIN
    SELECT public, file_size_limit, allowed_mime_types
      INTO v_is_public, v_file_size_limit, v_allowed_mime_types
      FROM storage.buckets
     WHERE id = 'briefready-e2-documents'
     FOR UPDATE;
    IF NOT FOUND OR v_is_public
       OR v_file_size_limit IS DISTINCT FROM 10485760
       OR v_allowed_mime_types IS DISTINCT FROM ARRAY[
            'application/pdf',
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            'text/plain',
            'text/markdown',
            'text/csv',
            'application/csv',
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
       ]::text[] THEN
        RAISE EXCEPTION
            'The E2 document bucket must be private with a 10 MiB size limit.';
    END IF;
END;
$block$;

CREATE POLICY e2_private_document_objects_insert
    ON storage.objects FOR INSERT TO authenticated
    WITH CHECK (
        bucket_id = 'briefready-e2-documents'
        AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
        AND EXISTS (
            SELECT 1
              FROM public.e2_documents AS document
              JOIN public.projects AS project ON project.id = document.project_id
             WHERE document.storage_path = storage.objects.name
               AND project.owner_id = (SELECT auth.uid())
        )
    );

CREATE POLICY e2_private_document_objects_select
    ON storage.objects FOR SELECT TO authenticated
    USING (
        bucket_id = 'briefready-e2-documents'
        AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
        AND EXISTS (
            SELECT 1
              FROM public.e2_documents AS document
              JOIN public.projects AS project ON project.id = document.project_id
             WHERE document.storage_path = storage.objects.name
               AND project.owner_id = (SELECT auth.uid())
        )
    );

REVOKE ALL ON public.e2_conversations, public.e2_tasks, public.e2_messages,
    public.e2_task_attempts, public.e2_task_events, public.e2_task_outbox,
    public.e2_ai_request_events, public.e2_usage_reservations, public.e2_provider_usage,
    public.e2_concurrency_leases, public.e2_documents, public.e2_document_blocks,
    public.e2_memories, public.e2_research_records FROM anon, authenticated;
GRANT SELECT ON public.e2_conversations, public.e2_tasks, public.e2_messages,
    public.e2_task_attempts, public.e2_task_events, public.e2_usage_reservations,
    public.e2_provider_usage, public.e2_documents, public.e2_document_blocks,
    public.e2_memories, public.e2_research_records TO authenticated;

CREATE FUNCTION public.e2_interaction_emit_event(
    p_task_id uuid,
    p_event_type text,
    p_stage text,
    p_payload jsonb DEFAULT '{}'::jsonb
)
RETURNS bigint
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_event_id bigint;
    v_project_id uuid;
    v_attempt integer;
BEGIN
    UPDATE public.e2_tasks
       SET next_event_id = next_event_id + 1,
           updated_at = pg_catalog.now()
     WHERE id = p_task_id
     RETURNING next_event_id - 1, project_id, attempt_number
          INTO v_event_id, v_project_id, v_attempt;
    IF v_event_id IS NULL THEN
        RAISE EXCEPTION 'Task not found.' USING ERRCODE = 'P0002';
    END IF;
    INSERT INTO public.e2_task_events (
        task_id, project_id, event_id, event_type, attempt, stage, payload
    ) VALUES (
        p_task_id, v_project_id, v_event_id, p_event_type, v_attempt, p_stage,
        COALESCE(p_payload, '{}'::jsonb)
    );
    INSERT INTO public.e2_task_outbox (task_id, event_id)
    VALUES (p_task_id, v_event_id);
    RETURN v_event_id;
END;
$function$;

CREATE FUNCTION public.e2_hmac_sha256(p_key bytea, p_data bytea)
RETURNS bytea
LANGUAGE plpgsql
STABLE
STRICT
SET search_path = pg_catalog
AS $function$
DECLARE
    v_extension_schema name;
    v_digest bytea;
BEGIN
    SELECT schema_name.nspname INTO v_extension_schema
    FROM pg_catalog.pg_extension AS extension
    JOIN pg_catalog.pg_namespace AS schema_name
      ON schema_name.oid = extension.extnamespace
    WHERE extension.extname = 'pgcrypto';
    IF v_extension_schema IS NULL THEN
        RAISE EXCEPTION 'The pgcrypto extension is unavailable.'
            USING ERRCODE = '0A000';
    END IF;
    EXECUTE format('SELECT %I.hmac($1, $2, $3)', v_extension_schema)
        INTO v_digest
        USING p_data, p_key, 'sha256';
    RETURN v_digest;
END;
$function$;

CREATE FUNCTION public.e2_interaction_verify_rate_identity(
    p_actor uuid,
    p_ip_fingerprint text,
    p_request_signature text
)
RETURNS boolean
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_key text := NULLIF(current_setting('app.e2_rate_limit_hmac_key', true), '');
    v_expected bytea;
    v_supplied bytea;
    v_mismatch_count integer;
BEGIN
    IF p_actor IS NULL OR p_ip_fingerprint IS NULL
       OR p_ip_fingerprint !~ '^[0-9a-f]{64}$'
       OR p_request_signature IS NULL
       OR p_request_signature !~ '^[0-9a-f]{64}$'
       OR v_key IS NULL THEN
        RETURN false;
    END IF;
    v_expected := public.e2_hmac_sha256(
        convert_to(v_key, 'UTF8'),
        convert_to(p_actor::text || ':' || p_ip_fingerprint, 'UTF8')
    );
    v_supplied := decode(p_request_signature, 'hex');
    IF octet_length(v_expected) <> octet_length(v_supplied) THEN
        RETURN false;
    END IF;
    SELECT sum(
        CASE WHEN get_byte(v_expected, byte_index) = get_byte(v_supplied, byte_index)
            THEN 0 ELSE 1 END
    ) INTO v_mismatch_count
      FROM generate_series(0, octet_length(v_expected) - 1) AS indices(byte_index);
    RETURN v_mismatch_count = 0;
END;
$function$;

CREATE FUNCTION public.e2_interaction_create_conversation(
    p_project_id uuid,
    p_client_request_id uuid,
    p_title text
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_actor uuid := auth.uid();
    v_digest text;
    v_record public.e2_conversations%ROWTYPE;
BEGIN
    IF v_actor IS NULL THEN
        RETURN jsonb_build_object('error', 'unauthorized');
    END IF;
    IF p_client_request_id IS NULL OR p_title IS NULL
       OR char_length(btrim(p_title)) NOT BETWEEN 1 AND 200 THEN
        RETURN jsonb_build_object('error', 'invalid_request');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.projects
        WHERE id = p_project_id AND owner_id = v_actor
    ) THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;
    v_digest := 'sha256:' || encode(
        public.e2_sha256(convert_to(p_title, 'UTF8')), 'hex'
    );
    PERFORM pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtext('e2-conversation:' || v_actor::text),
        pg_catalog.hashtext(p_client_request_id::text)
    );
    SELECT * INTO v_record
      FROM public.e2_conversations
     WHERE project_id = p_project_id
       AND created_by = v_actor
       AND client_request_id = p_client_request_id;
    IF FOUND THEN
        IF v_record.request_digest <> v_digest THEN
            RETURN jsonb_build_object('error', 'idempotency_conflict');
        END IF;
        RETURN to_jsonb(v_record) || jsonb_build_object('duplicate', true);
    END IF;
    INSERT INTO public.e2_conversations (
        project_id, created_by, client_request_id, request_digest, title
    ) VALUES (
        p_project_id, v_actor, p_client_request_id, v_digest, btrim(p_title)
    ) RETURNING * INTO v_record;
    RETURN to_jsonb(v_record) || jsonb_build_object('duplicate', false);
END;
$function$;

CREATE FUNCTION public.e2_interaction_insert_task(
    p_actor uuid,
    p_project_id uuid,
    p_conversation_id uuid,
    p_task_type text,
    p_idempotency_key uuid,
    p_expected_state_version integer,
    p_input_payload jsonb,
    p_ip_fingerprint text,
    p_request_signature text,
    p_count_ai_request boolean
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_digest text;
    v_existing public.e2_tasks%ROWTYPE;
    v_task public.e2_tasks%ROWTYPE;
    v_now timestamptz := pg_catalog.clock_timestamp();
    v_user_count integer;
    v_ip_count integer;
    v_retry_after integer;
    v_current_state_version integer;
BEGIN
    IF p_actor IS NULL THEN
        RETURN jsonb_build_object('error', 'unauthorized');
    END IF;
    IF p_idempotency_key IS NULL THEN
        RETURN jsonb_build_object('error', 'invalid_request');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.projects
        WHERE id = p_project_id AND owner_id = p_actor
    ) THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;
    IF p_task_type IS NULL OR p_input_payload IS NULL OR p_task_type NOT IN (
        'understand_project', 'answer_discovery', 'generate_recommendation',
        'generate_plan', 'process_document', 'compare_documents',
        'execute_approved_action'
    ) OR jsonb_typeof(p_input_payload) <> 'object'
       OR octet_length(p_input_payload::text) > 65536 THEN
        RETURN jsonb_build_object('error', 'invalid_request');
    END IF;
    IF p_task_type = 'execute_approved_action' THEN
        RETURN jsonb_build_object('error', 'invalid_request');
    END IF;
    IF p_task_type IN ('generate_plan', 'generate_recommendation')
       AND p_expected_state_version IS NULL THEN
        RETURN jsonb_build_object('error', 'invalid_request');
    END IF;
    IF p_conversation_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM public.e2_conversations
        WHERE id = p_conversation_id AND project_id = p_project_id
          AND created_by = p_actor AND status = 'active'
    ) THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;
    v_digest := 'sha256:' || encode(public.e2_sha256(convert_to(
        public.e2_canonical_json(jsonb_build_object(
            'project_id', p_project_id,
            'conversation_id', p_conversation_id,
            'task_type', p_task_type,
            'expected_state_version', p_expected_state_version,
            'input_payload', p_input_payload
        )), 'UTF8')), 'hex');
    PERFORM pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtext('e2-task:' || p_actor::text),
        pg_catalog.hashtext(p_idempotency_key::text)
    );
    SELECT * INTO v_existing FROM public.e2_tasks
     WHERE initiating_user_id = p_actor AND idempotency_key = p_idempotency_key;
    IF FOUND THEN
        IF v_existing.request_digest <> v_digest THEN
            RETURN jsonb_build_object('error', 'idempotency_conflict');
        END IF;
        RETURN jsonb_build_object('task', to_jsonb(v_existing), 'duplicate', true);
    END IF;
    IF p_expected_state_version IS NOT NULL THEN
        INSERT INTO public.e2_project_states (project_id)
        VALUES (p_project_id)
        ON CONFLICT (project_id) DO NOTHING;
        SELECT version INTO v_current_state_version
          FROM public.e2_project_states
         WHERE project_id = p_project_id
         FOR SHARE;
        IF v_current_state_version IS DISTINCT FROM p_expected_state_version THEN
            RETURN jsonb_build_object(
                'error', 'state_version_conflict',
                'current_state_version', v_current_state_version
            );
        END IF;
    END IF;
    IF p_count_ai_request THEN
        IF NOT public.e2_interaction_verify_rate_identity(
            p_actor, p_ip_fingerprint, p_request_signature
        ) THEN
            RETURN jsonb_build_object('error', 'usage_control_unavailable');
        END IF;
        PERFORM pg_catalog.pg_advisory_xact_lock(
            pg_catalog.hashtext('e2-user:' || p_actor::text), 0
        );
        PERFORM pg_catalog.pg_advisory_xact_lock(
            pg_catalog.hashtext('e2-ip:' || p_ip_fingerprint), 0
        );
        SELECT count(*), min(created_at) INTO v_user_count, v_now
          FROM public.e2_ai_request_events
         WHERE user_id = p_actor AND created_at > pg_catalog.clock_timestamp() - interval '60 seconds';
        IF v_user_count >= 10 THEN
            v_retry_after := greatest(
                1, ceil(60 - extract(epoch FROM (pg_catalog.clock_timestamp() - v_now)))::integer
            );
            RETURN jsonb_build_object('error', 'rate_limited', 'retry_after', v_retry_after);
        END IF;
        SELECT count(*), min(created_at) INTO v_ip_count, v_now
          FROM public.e2_ai_request_events
         WHERE ip_fingerprint = p_ip_fingerprint
           AND created_at > pg_catalog.clock_timestamp() - interval '60 seconds';
        IF v_ip_count >= 20 THEN
            v_retry_after := greatest(
                1, ceil(60 - extract(epoch FROM (pg_catalog.clock_timestamp() - v_now)))::integer
            );
            RETURN jsonb_build_object('error', 'rate_limited', 'retry_after', v_retry_after);
        END IF;
    END IF;
    INSERT INTO public.e2_tasks (
        project_id, conversation_id, initiating_user_id, task_type,
        idempotency_key, request_digest, expected_state_version, input_payload
    ) VALUES (
        p_project_id, p_conversation_id, p_actor, p_task_type,
        p_idempotency_key, v_digest, p_expected_state_version, p_input_payload
    ) RETURNING * INTO v_task;
    IF p_count_ai_request THEN
        INSERT INTO public.e2_ai_request_events (task_id, user_id, ip_fingerprint)
        VALUES (v_task.id, p_actor, p_ip_fingerprint);
    END IF;
    PERFORM public.e2_interaction_emit_event(
        v_task.id, 'task.created', 'queued',
        jsonb_build_object('task_type', p_task_type)
    );
    SELECT * INTO v_task FROM public.e2_tasks WHERE id = v_task.id;
    RETURN jsonb_build_object('task', to_jsonb(v_task), 'duplicate', false);
END;
$function$;

CREATE FUNCTION public.e2_interaction_submit_task(
    p_project_id uuid,
    p_conversation_id uuid,
    p_task_type text,
    p_idempotency_key uuid,
    p_expected_state_version integer,
    p_input_payload jsonb,
    p_ip_fingerprint text,
    p_request_signature text
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
BEGIN
    IF auth.uid() IS NULL THEN
        RETURN jsonb_build_object('error', 'unauthorized');
    END IF;
    IF p_task_type NOT IN (
        'understand_project', 'answer_discovery',
        'generate_recommendation', 'generate_plan'
    ) THEN
        RETURN jsonb_build_object('error', 'invalid_request');
    END IF;
    RETURN public.e2_interaction_insert_task(
        auth.uid(), p_project_id, p_conversation_id, p_task_type,
        p_idempotency_key, p_expected_state_version, p_input_payload,
        p_ip_fingerprint, p_request_signature, true
    );
END;
$function$;

CREATE FUNCTION public.e2_interaction_submit_message(
    p_project_id uuid,
    p_conversation_id uuid,
    p_client_request_id uuid,
    p_content text,
    p_expected_state_version integer,
    p_action text,
    p_ip_fingerprint text,
    p_request_signature text
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_actor uuid := auth.uid();
    v_conversation public.e2_conversations%ROWTYPE;
    v_message public.e2_messages%ROWTYPE;
    v_task_result jsonb;
    v_task public.e2_tasks%ROWTYPE;
    v_message_id uuid := gen_random_uuid();
    v_hash text;
    v_digest text;
    v_position integer;
BEGIN
    IF v_actor IS NULL THEN
        RETURN jsonb_build_object('error', 'unauthorized');
    END IF;
    IF p_client_request_id IS NULL OR p_content IS NULL OR p_action IS NULL
       OR char_length(p_content) NOT BETWEEN 1 AND 10000
       OR char_length(btrim(p_content)) < 1
       OR p_expected_state_version IS NULL OR p_expected_state_version < 0
       OR p_action <> 'message' THEN
        RETURN jsonb_build_object('error', 'invalid_request');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.projects
        WHERE id = p_project_id AND owner_id = v_actor
    ) THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;
    SELECT * INTO v_conversation
      FROM public.e2_conversations
     WHERE id = p_conversation_id AND project_id = p_project_id
       AND created_by = v_actor AND status = 'active'
     FOR UPDATE;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;
    v_hash := encode(public.e2_sha256(convert_to(p_content, 'UTF8')), 'hex');
    v_digest := 'sha256:' || encode(public.e2_sha256(convert_to(
        public.e2_canonical_json(jsonb_build_object(
            'content_hash', v_hash,
            'expected_state_version', p_expected_state_version,
            'action', p_action
        )), 'UTF8')), 'hex');
    SELECT * INTO v_message
      FROM public.e2_messages
     WHERE conversation_id = p_conversation_id
       AND author_user_id = v_actor
       AND client_request_id = p_client_request_id
       AND role = 'user';
    IF FOUND THEN
        IF v_message.request_digest <> v_digest THEN
            RETURN jsonb_build_object('error', 'idempotency_conflict');
        END IF;
        SELECT * INTO v_task FROM public.e2_tasks WHERE id = v_message.task_id;
        RETURN jsonb_build_object(
            'user_message', to_jsonb(v_message),
            'task', to_jsonb(v_task),
            'duplicate', true
        );
    END IF;
    v_task_result := public.e2_interaction_insert_task(
        v_actor, p_project_id, p_conversation_id, 'answer_discovery',
        p_client_request_id, p_expected_state_version,
        jsonb_build_object(
            'message_id', v_message_id,
            'expected_state_version', p_expected_state_version,
            'action', p_action
        ),
        p_ip_fingerprint, p_request_signature, true
    );
    IF v_task_result ? 'error' THEN
        RETURN v_task_result;
    END IF;
    SELECT * INTO v_task
      FROM public.e2_tasks
     WHERE id = (v_task_result->'task'->>'id')::uuid;
    v_position := v_conversation.message_count + 1;
    INSERT INTO public.e2_messages (
        id, project_id, conversation_id, task_id, author_user_id, position,
        role, content, client_request_id, content_hash, request_digest
    ) VALUES (
        v_message_id, p_project_id, p_conversation_id, v_task.id, v_actor,
        v_position, 'user', p_content, p_client_request_id, v_hash, v_digest
    ) RETURNING * INTO v_message;
    UPDATE public.e2_conversations
       SET message_count = v_position, updated_at = pg_catalog.now()
     WHERE id = p_conversation_id;
    RETURN jsonb_build_object(
        'user_message', to_jsonb(v_message),
        'task', to_jsonb(v_task),
        'duplicate', false
    );
END;
$function$;

CREATE FUNCTION public.e2_interaction_cancel_task(p_task_id uuid)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_task public.e2_tasks%ROWTYPE;
BEGIN
    IF auth.uid() IS NULL THEN
        RETURN jsonb_build_object('error', 'unauthorized');
    END IF;
    SELECT t.* INTO v_task FROM public.e2_tasks AS t
    JOIN public.projects AS p ON p.id = t.project_id
    WHERE t.id = p_task_id AND p.owner_id = auth.uid()
    FOR UPDATE OF t;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;
    IF v_task.status = 'cancelled' THEN
        RETURN to_jsonb(v_task);
    ELSIF v_task.status = 'queued' THEN
        UPDATE public.e2_tasks SET status = 'cancelled',
            cancellation_requested = true, completed_at = pg_catalog.now(),
            updated_at = pg_catalog.now(), lease_owner_id = NULL,
            lease_expires_at = NULL
        WHERE id = p_task_id RETURNING * INTO v_task;
        PERFORM public.e2_interaction_emit_event(
            p_task_id, 'task.cancelled', 'cancelled', '{}'::jsonb
        );
    ELSIF v_task.status = 'running' THEN
        UPDATE public.e2_tasks SET status = 'cancel_requested',
            cancellation_requested = true, updated_at = pg_catalog.now()
        WHERE id = p_task_id RETURNING * INTO v_task;
        PERFORM public.e2_interaction_emit_event(
            p_task_id, 'task.cancel_requested', 'running', '{}'::jsonb
        );
    ELSIF v_task.status = 'waiting_approval' THEN
        UPDATE public.e2_tasks SET status = 'cancelled',
            cancellation_requested = true, completed_at = pg_catalog.now(),
            updated_at = pg_catalog.now()
        WHERE id = p_task_id RETURNING * INTO v_task;
        PERFORM public.e2_interaction_emit_event(
            p_task_id, 'task.cancelled', 'cancelled', '{}'::jsonb
        );
    ELSIF v_task.status IN ('completed', 'failed') THEN
        RETURN jsonb_build_object('error', 'task_terminal');
    END IF;
    SELECT * INTO v_task FROM public.e2_tasks WHERE id = p_task_id;
    RETURN to_jsonb(v_task);
END;
$function$;

CREATE FUNCTION public.e2_interaction_create_memory(
    p_client_request_id uuid,
    p_scope text,
    p_project_id uuid,
    p_conversation_id uuid,
    p_memory_type text,
    p_content text,
    p_source_id uuid
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_actor uuid := auth.uid();
    v_digest text;
    v_record public.e2_memories%ROWTYPE;
    v_existing public.e2_memories%ROWTYPE;
BEGIN
    IF v_actor IS NULL THEN
        RETURN jsonb_build_object('error', 'unauthorized');
    END IF;
    IF p_client_request_id IS NULL
       OR p_scope IS NULL OR p_memory_type IS NULL
       OR p_scope NOT IN ('user', 'project', 'conversation')
       OR p_memory_type NOT IN ('preference', 'fact', 'decision', 'summary')
       OR p_content IS NULL OR char_length(btrim(p_content)) NOT BETWEEN 1 AND 4000 THEN
        RETURN jsonb_build_object('error', 'invalid_request');
    END IF;
    IF p_scope = 'user' AND (p_project_id IS NOT NULL OR p_conversation_id IS NOT NULL) THEN
        RETURN jsonb_build_object('error', 'invalid_request');
    END IF;
    IF p_scope <> 'user' AND NOT EXISTS (
        SELECT 1 FROM public.projects
        WHERE id = p_project_id AND owner_id = v_actor
    ) THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;
    IF p_scope = 'project' AND p_conversation_id IS NOT NULL THEN
        RETURN jsonb_build_object('error', 'invalid_request');
    END IF;
    IF p_scope = 'conversation' AND NOT EXISTS (
        SELECT 1 FROM public.e2_conversations
        WHERE id = p_conversation_id AND project_id = p_project_id
          AND created_by = v_actor
    ) THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;
    IF p_scope = 'user' AND p_source_id IS NOT NULL THEN
        RETURN jsonb_build_object('error', 'invalid_request');
    END IF;
    IF p_scope = 'project' AND p_source_id IS NOT NULL
       AND NOT (
            EXISTS (
                SELECT 1 FROM public.e2_messages
                WHERE id = p_source_id AND project_id = p_project_id
                  AND role = 'user'
            )
            OR EXISTS (
                SELECT 1 FROM public.e2_documents
                WHERE id = p_source_id AND project_id = p_project_id
            )
            OR EXISTS (
                SELECT 1 FROM public.e2_research_records
                WHERE id = p_source_id AND project_id = p_project_id
            )
       ) THEN
        RETURN jsonb_build_object('error', 'invalid_request');
    END IF;
    IF p_scope = 'conversation' AND p_source_id IS NOT NULL
       AND NOT EXISTS (
            SELECT 1 FROM public.e2_messages
            WHERE id = p_source_id AND project_id = p_project_id
              AND conversation_id = p_conversation_id AND role = 'user'
       ) THEN
        RETURN jsonb_build_object('error', 'invalid_request');
    END IF;
    v_digest := 'sha256:' || encode(public.e2_sha256(convert_to(
        public.e2_canonical_json(jsonb_build_object(
            'scope', p_scope,
            'project_id', p_project_id,
            'conversation_id', p_conversation_id,
            'memory_type', p_memory_type,
            'content', btrim(p_content),
            'source_id', p_source_id
        )), 'UTF8')), 'hex');
    PERFORM pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtext('e2-memory:' || v_actor::text),
        pg_catalog.hashtext(p_client_request_id::text)
    );
    SELECT * INTO v_existing FROM public.e2_memories
     WHERE owner_user_id = v_actor AND client_request_id = p_client_request_id;
    IF FOUND THEN
        IF v_existing.request_digest <> v_digest THEN
            RETURN jsonb_build_object('error', 'idempotency_conflict');
        END IF;
        RETURN to_jsonb(v_existing) || jsonb_build_object('duplicate', true);
    END IF;
    INSERT INTO public.e2_memories (
        owner_user_id, client_request_id, request_digest, scope, project_id,
        conversation_id, memory_type, content, source_id
    ) VALUES (
        v_actor, p_client_request_id, v_digest, p_scope, p_project_id,
        p_conversation_id, p_memory_type, btrim(p_content),
        COALESCE(p_source_id, gen_random_uuid())
    ) RETURNING * INTO v_record;
    RETURN to_jsonb(v_record) || jsonb_build_object('duplicate', false);
END;
$function$;

CREATE FUNCTION public.e2_interaction_retrieve_memory(
    p_scope text,
    p_project_id uuid,
    p_conversation_id uuid,
    p_query text,
    p_limit integer
)
RETURNS SETOF public.e2_memories
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_actor uuid := auth.uid();
    v_query tsquery;
BEGIN
    IF v_actor IS NULL OR p_scope NOT IN ('user', 'project', 'conversation')
       OR p_query IS NULL OR char_length(btrim(p_query)) NOT BETWEEN 1 AND 2000
       OR p_limit NOT BETWEEN 1 AND 100 THEN
        RAISE EXCEPTION 'Invalid memory retrieval request.'
            USING ERRCODE = '22023';
    END IF;
    IF p_scope = 'project' AND NOT EXISTS (
        SELECT 1 FROM public.projects
        WHERE id = p_project_id AND owner_id = v_actor
    ) THEN
        RETURN;
    END IF;
    IF p_scope = 'conversation' AND NOT EXISTS (
        SELECT 1
          FROM public.e2_conversations AS conversation
          JOIN public.projects AS project ON project.id = conversation.project_id
         WHERE conversation.id = p_conversation_id
           AND conversation.project_id = p_project_id
           AND conversation.created_by = v_actor
           AND project.owner_id = v_actor
    ) THEN
        RETURN;
    END IF;
    v_query := plainto_tsquery('simple', p_query);
    RETURN QUERY
    SELECT m.*
      FROM public.e2_memories AS m
     WHERE m.owner_user_id = v_actor
       AND m.scope = p_scope
       AND m.status = 'active'
       AND (p_scope = 'user' OR m.project_id = p_project_id)
       AND (p_scope <> 'conversation' OR m.conversation_id = p_conversation_id)
       AND to_tsvector('simple', m.content) @@ v_query
     ORDER BY ts_rank(to_tsvector('simple', m.content), v_query) DESC,
              m.updated_at DESC, m.id
     LIMIT p_limit;
END;
$function$;

CREATE FUNCTION public.e2_interaction_retrieve_document_blocks(
    p_project_id uuid,
    p_document_id uuid,
    p_query text,
    p_after_order integer,
    p_limit integer
)
RETURNS SETOF public.e2_document_blocks
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_actor uuid := auth.uid();
    v_query tsquery;
BEGIN
    IF v_actor IS NULL OR p_query IS NULL
       OR char_length(btrim(p_query)) NOT BETWEEN 1 AND 2000
       OR p_after_order IS NULL OR p_after_order < -1
       OR p_limit IS NULL OR p_limit NOT BETWEEN 1 AND 101 THEN
        RAISE EXCEPTION 'Invalid document retrieval request.'
            USING ERRCODE = '22023';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.e2_documents AS d
        JOIN public.projects AS p ON p.id = d.project_id
        WHERE d.id = p_document_id AND d.project_id = p_project_id
          AND p.owner_id = v_actor AND d.extraction_status = 'ready'
    ) THEN
        RETURN;
    END IF;
    v_query := plainto_tsquery('simple', p_query);
    RETURN QUERY
    SELECT b.*
      FROM public.e2_document_blocks AS b
     WHERE b.project_id = p_project_id
       AND b.document_id = p_document_id
       AND b.block_order > p_after_order
       AND to_tsvector('simple', b.text_content) @@ v_query
     ORDER BY b.block_order
     LIMIT p_limit;
END;
$function$;

CREATE FUNCTION public.e2_interaction_create_research_record(
    p_project_id uuid,
    p_client_request_id uuid,
    p_source_url text,
    p_title text,
    p_excerpt text,
    p_content_hash text,
    p_evidence_locator jsonb
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_actor uuid := auth.uid();
    v_digest text;
    v_record public.e2_research_records%ROWTYPE;
    v_existing public.e2_research_records%ROWTYPE;
BEGIN
    IF v_actor IS NULL THEN
        RETURN jsonb_build_object('error', 'unauthorized');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.projects
        WHERE id = p_project_id AND owner_id = v_actor
    ) THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;
    IF p_client_request_id IS NULL
       OR p_source_url IS NULL OR p_title IS NULL OR p_excerpt IS NULL
       OR p_content_hash IS NULL OR p_evidence_locator IS NULL
       OR p_source_url !~* '^https://[^[:space:]]+$'
       OR char_length(p_title) NOT BETWEEN 1 AND 500
       OR char_length(p_excerpt) NOT BETWEEN 1 AND 10000
       OR p_content_hash !~ '^[0-9a-fA-F]{64}$'
       OR lower(p_content_hash) <> encode(
           public.e2_sha256(convert_to(p_excerpt, 'UTF8')), 'hex'
       )
       OR jsonb_typeof(p_evidence_locator) <> 'object' THEN
        RETURN jsonb_build_object('error', 'invalid_request');
    END IF;
    v_digest := 'sha256:' || encode(public.e2_sha256(convert_to(
        public.e2_canonical_json(jsonb_build_object(
            'source_url', p_source_url,
            'title', btrim(p_title),
            'excerpt', p_excerpt,
            'content_hash', lower(p_content_hash),
            'evidence_locator', p_evidence_locator
        )), 'UTF8')), 'hex');
    PERFORM pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtext('e2-research:' || v_actor::text),
        pg_catalog.hashtext(p_client_request_id::text)
    );
    SELECT * INTO v_existing FROM public.e2_research_records
     WHERE project_id = p_project_id AND created_by = v_actor
       AND client_request_id = p_client_request_id;
    IF FOUND THEN
        IF v_existing.request_digest <> v_digest THEN
            RETURN jsonb_build_object('error', 'idempotency_conflict');
        END IF;
        RETURN to_jsonb(v_existing) || jsonb_build_object('duplicate', true);
    END IF;
    INSERT INTO public.e2_research_records (
        project_id, created_by, client_request_id, request_digest,
        source_url, title, excerpt, content_hash, evidence_locator
    ) VALUES (
        p_project_id, v_actor, p_client_request_id, v_digest,
        p_source_url, btrim(p_title), p_excerpt, lower(p_content_hash),
        p_evidence_locator
    ) RETURNING * INTO v_record;
    RETURN to_jsonb(v_record) || jsonb_build_object('duplicate', false);
END;
$function$;

CREATE FUNCTION public.e2_interaction_usage_status()
RETURNS jsonb
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog
AS $function$
    SELECT jsonb_build_object(
        'period_start', date_trunc('month', pg_catalog.now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC',
        'period_end', (date_trunc('month', pg_catalog.now() AT TIME ZONE 'UTC')
            + interval '1 month') AT TIME ZONE 'UTC',
        'per_user_monthly_budget_usd', '0',
        'global_monthly_budget_usd', '0',
        'paid_execution_enabled', false,
        'accounting_status', 'blocked',
        'blocked_reason', 'Paid provider execution is disabled by the approved zero budgets.'
    )
$function$;

CREATE FUNCTION public.e2_interaction_reserve_usage(
    p_task_id uuid,
    p_attempt_number integer,
    p_amount_usd numeric,
    p_expires_at timestamptz
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
BEGIN
    IF p_amount_usd IS NULL OR p_amount_usd <= 0 THEN
        RETURN jsonb_build_object('error', 'known_positive_cost_required');
    END IF;
    RETURN jsonb_build_object(
        'error', 'paid_execution_disabled',
        'detail', 'Both approved monthly budgets are zero.'
    );
END;
$function$;

CREATE FUNCTION public.e2_interaction_create_document(
    p_project_id uuid,
    p_client_request_id uuid,
    p_filename text,
    p_media_type text,
    p_format text,
    p_byte_size bigint,
    p_content_hash text
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_actor uuid := auth.uid();
    v_digest text;
    v_record public.e2_documents%ROWTYPE;
    v_id uuid;
BEGIN
    IF v_actor IS NULL THEN
        RETURN jsonb_build_object('error', 'unauthorized');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.projects
        WHERE id = p_project_id AND owner_id = v_actor
    ) THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;
    IF p_client_request_id IS NULL OR p_format IS NULL OR p_media_type IS NULL OR p_filename IS NULL
       OR p_content_hash IS NULL
       OR p_format NOT IN ('pdf', 'docx', 'txt', 'markdown', 'csv', 'xlsx')
       OR p_byte_size NOT BETWEEN 1 AND 10485760
       OR p_content_hash !~ '^[0-9a-fA-F]{64}$'
       OR char_length(btrim(p_filename)) NOT BETWEEN 1 AND 255
       OR (p_format = 'pdf' AND p_media_type <> 'application/pdf')
       OR (p_format = 'docx' AND p_media_type <>
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
       OR (p_format = 'xlsx' AND p_media_type <>
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
       OR (p_format = 'txt' AND p_media_type <> 'text/plain')
       OR (p_format = 'markdown' AND p_media_type NOT IN ('text/markdown', 'text/plain'))
       OR (p_format = 'csv' AND p_media_type NOT IN ('text/csv', 'application/csv')) THEN
        RETURN jsonb_build_object('error', 'invalid_request');
    END IF;
    v_digest := 'sha256:' || encode(public.e2_sha256(convert_to(
        public.e2_canonical_json(jsonb_build_object(
            'project_id', p_project_id, 'filename', p_filename,
            'media_type', p_media_type, 'format', p_format,
            'byte_size', p_byte_size, 'content_hash', lower(p_content_hash)
        )), 'UTF8')), 'hex');
    PERFORM pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtext('e2-document:' || v_actor::text),
        pg_catalog.hashtext(p_client_request_id::text)
    );
    SELECT * INTO v_record FROM public.e2_documents
     WHERE project_id = p_project_id AND uploaded_by = v_actor
       AND client_request_id = p_client_request_id;
    IF FOUND THEN
        IF v_record.request_digest <> v_digest THEN
            RETURN jsonb_build_object('error', 'idempotency_conflict');
        END IF;
        RETURN to_jsonb(v_record) || jsonb_build_object('duplicate', true);
    END IF;
    v_id := gen_random_uuid();
    INSERT INTO public.e2_documents (
        id, project_id, uploaded_by, client_request_id, request_digest,
        filename, media_type, format, byte_size, content_hash, storage_path
    ) VALUES (
        v_id, p_project_id, v_actor, p_client_request_id, v_digest,
        btrim(p_filename), p_media_type, p_format, p_byte_size,
        lower(p_content_hash), v_actor::text || '/' || p_project_id::text || '/' || v_id::text
    ) RETURNING * INTO v_record;
    RETURN to_jsonb(v_record) || jsonb_build_object('duplicate', false);
END;
$function$;

CREATE FUNCTION public.e2_interaction_complete_document_upload(p_document_id uuid)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_actor uuid := auth.uid();
    v_document public.e2_documents%ROWTYPE;
    v_task_result jsonb;
    v_task public.e2_tasks%ROWTYPE;
BEGIN
    IF v_actor IS NULL THEN
        RETURN jsonb_build_object('error', 'unauthorized');
    END IF;
    SELECT d.* INTO v_document FROM public.e2_documents AS d
    JOIN public.projects AS p ON p.id = d.project_id
    WHERE d.id = p_document_id AND p.owner_id = v_actor
    FOR UPDATE OF d;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;
    IF v_document.extraction_status <> 'upload_pending' THEN
        SELECT * INTO v_task FROM public.e2_tasks
         WHERE initiating_user_id = v_actor
           AND idempotency_key = v_document.id;
        IF NOT FOUND THEN
            RETURN jsonb_build_object('error', 'task_conflict');
        END IF;
        RETURN jsonb_build_object(
            'document', to_jsonb(v_document),
            'task', to_jsonb(v_task),
            'duplicate', true
        );
    END IF;
    v_task_result := public.e2_interaction_insert_task(
        v_actor, v_document.project_id, NULL, 'process_document',
        v_document.id, NULL, jsonb_build_object('document_id', v_document.id),
        NULL, NULL, false
    );
    IF v_task_result ? 'error' THEN
        RETURN v_task_result;
    END IF;
    UPDATE public.e2_documents SET extraction_status = 'queued',
        updated_at = pg_catalog.now()
    WHERE id = p_document_id RETURNING * INTO v_document;
    RETURN jsonb_build_object(
        'document', to_jsonb(v_document),
        'task', v_task_result->'task',
        'duplicate', false
    );
END;
$function$;

CREATE FUNCTION public.e2_worker_assert_identity()
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog
AS $function$
DECLARE
    v_is_superuser boolean;
    v_bypasses_rls boolean;
    v_can_login boolean;
BEGIN
    SELECT rolsuper, rolbypassrls, rolcanlogin
      INTO v_is_superuser, v_bypasses_rls, v_can_login
      FROM pg_catalog.pg_roles
     WHERE rolname = session_user;
    IF NOT FOUND OR NOT v_can_login OR v_is_superuser OR v_bypasses_rls
       OR session_user IN (
            'postgres', 'supabase_admin', 'authenticator', 'anon',
            'authenticated', 'service_role'
       )
       OR auth.uid() IS NOT NULL
       OR NULLIF(current_setting('request.jwt.claim.role', true), '') IS NOT NULL THEN
        RAISE EXCEPTION 'A restricted direct worker database identity is required.'
            USING ERRCODE = '42501';
    END IF;
END;
$function$;

CREATE FUNCTION public.e2_worker_claim_task(
    p_worker_id uuid,
    p_lease_seconds integer
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_task public.e2_tasks%ROWTYPE;
    v_now timestamptz := pg_catalog.clock_timestamp();
    v_event_type text;
BEGIN
    PERFORM public.e2_worker_assert_identity();
    IF p_worker_id IS NULL OR p_lease_seconds NOT BETWEEN 10 AND 300 THEN
        RETURN jsonb_build_object('error', 'invalid_worker_request');
    END IF;
    SELECT * INTO v_task
      FROM public.e2_tasks
     WHERE (
            (status = 'queued' AND next_attempt_at <= v_now)
            OR (status IN ('running', 'cancel_requested')
                AND lease_expires_at <= v_now)
     )
     ORDER BY created_at, id
     FOR UPDATE SKIP LOCKED
     LIMIT 1;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;
    IF v_task.status IN ('running', 'cancel_requested') THEN
        UPDATE public.e2_task_attempts
           SET status = CASE
                   WHEN v_task.cancellation_requested
                        OR v_task.status = 'cancel_requested' THEN 'cancelled'
                   ELSE 'lease_expired'
               END,
               completed_at = v_now
         WHERE task_id = v_task.id
           AND attempt_number = v_task.attempt_number
           AND fencing_token = v_task.fencing_token
           AND worker_id = v_task.lease_owner_id
           AND status IN ('claimed', 'running');
        IF NOT FOUND THEN
            RAISE EXCEPTION 'The expired fenced task attempt is missing.'
                USING ERRCODE = '55000';
        END IF;
        DELETE FROM public.e2_concurrency_leases
         WHERE task_id = v_task.id
           AND attempt_number = v_task.attempt_number
           AND lease_expires_at <= v_now;
        IF NOT v_task.cancellation_requested
           AND v_task.status <> 'cancel_requested'
           AND v_task.attempt_number < 3 THEN
            PERFORM public.e2_interaction_emit_event(
                v_task.id, 'task.retry_scheduled', 'lease_recovery',
                jsonb_build_object('previous_attempt', v_task.attempt_number)
            );
        END IF;
    END IF;
    IF v_task.cancellation_requested OR v_task.status = 'cancel_requested' THEN
        UPDATE public.e2_tasks
           SET status = 'cancelled', lease_owner_id = NULL,
               lease_expires_at = NULL, completed_at = v_now,
               updated_at = v_now, error_code = NULL, error_detail = NULL
         WHERE id = v_task.id RETURNING * INTO v_task;
        PERFORM public.e2_interaction_emit_event(
            v_task.id, 'task.cancelled', 'recovery',
            jsonb_build_object('reason', 'lease_expired_after_cancel')
        );
        RETURN jsonb_build_object('claimed', false);
    END IF;
    IF v_task.attempt_number >= 3 THEN
        UPDATE public.e2_tasks
           SET status = 'failed', lease_owner_id = NULL,
               lease_expires_at = NULL, completed_at = v_now,
               updated_at = v_now, error_code = 'attempt_limit_exceeded',
               error_detail = 'The task exceeded its bounded retry policy.'
         WHERE id = v_task.id RETURNING * INTO v_task;
        PERFORM public.e2_interaction_emit_event(
            v_task.id, 'task.failed', 'recovery',
            jsonb_build_object('error_code', 'attempt_limit_exceeded')
        );
        RETURN jsonb_build_object('claimed', false);
    END IF;
    v_event_type := CASE
        WHEN v_task.task_type = 'process_document'
            THEN 'task.document_processing.started'
        ELSE 'task.model_execution.started'
    END;
    UPDATE public.e2_tasks
       SET status = 'running',
           attempt_number = attempt_number + 1,
           fencing_token = fencing_token + 1,
           lease_owner_id = p_worker_id,
           lease_expires_at = v_now + make_interval(secs => p_lease_seconds),
           error_code = NULL,
           error_detail = NULL,
           updated_at = v_now
     WHERE id = v_task.id RETURNING * INTO v_task;
    INSERT INTO public.e2_task_attempts (
        task_id, attempt_number, fencing_token, worker_id,
        status, lease_expires_at, started_at
    ) VALUES (
        v_task.id, v_task.attempt_number, v_task.fencing_token, p_worker_id,
        'running', v_task.lease_expires_at, v_now
    );
    PERFORM public.e2_interaction_emit_event(
        v_task.id, v_event_type, 'execution_started',
        jsonb_build_object('attempt', v_task.attempt_number)
    );
    SELECT * INTO v_task
      FROM public.e2_tasks
     WHERE id = v_task.id;
    RETURN jsonb_build_object(
        'claimed', true,
        'task', to_jsonb(v_task),
        'input_payload', v_task.input_payload
    );
END;
$function$;

CREATE FUNCTION public.e2_worker_reserve_usage(
    p_task_id uuid,
    p_attempt_number integer,
    p_amount_usd numeric,
    p_expires_at timestamptz
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
BEGIN
    PERFORM public.e2_worker_assert_identity();
    IF p_amount_usd IS NULL OR p_amount_usd <= 0
       OR p_attempt_number IS NULL OR p_attempt_number < 1
       OR p_expires_at IS NULL OR p_expires_at <= pg_catalog.now()
       OR NOT EXISTS (
            SELECT 1 FROM public.e2_tasks
            WHERE id = p_task_id AND attempt_number = p_attempt_number
              AND status = 'running'
              AND lease_expires_at > pg_catalog.now()
       ) THEN
        RETURN jsonb_build_object('error', 'invalid_worker_request');
    END IF;
    RETURN jsonb_build_object(
        'error', 'paid_execution_disabled',
        'detail', 'Both approved monthly budgets are zero.'
    );
END;
$function$;

CREATE FUNCTION public.e2_worker_finish_task(
    p_task_id uuid,
    p_worker_id uuid,
    p_fencing_token bigint,
    p_status text,
    p_error_code text DEFAULT NULL,
    p_error_detail text DEFAULT NULL,
    p_assistant_content text DEFAULT NULL,
    p_retryable boolean DEFAULT false
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_task public.e2_tasks%ROWTYPE;
    v_conversation public.e2_conversations%ROWTYPE;
    v_now timestamptz := pg_catalog.clock_timestamp();
    v_target_status text;
    v_event_type text;
    v_event_payload jsonb;
    v_position integer;
    v_digest text;
BEGIN
    PERFORM public.e2_worker_assert_identity();
    IF p_task_id IS NULL OR p_worker_id IS NULL
       OR p_fencing_token IS NULL OR p_fencing_token < 1
       OR p_status IS NULL OR p_status NOT IN ('completed', 'failed')
       OR p_retryable IS NULL
       OR (p_error_code IS NOT NULL
           AND (char_length(p_error_code) NOT BETWEEN 1 AND 100
                OR p_error_code !~ '^[a-z0-9_]+$'))
       OR (p_status = 'failed' AND p_error_code IS NULL)
       OR (p_assistant_content IS NOT NULL
           AND (
               char_length(p_assistant_content) NOT BETWEEN 1 AND 10000
               OR char_length(btrim(p_assistant_content)) < 1
           ))
       OR (p_error_detail IS NOT NULL AND char_length(p_error_detail) > 500) THEN
        RETURN jsonb_build_object('error', 'invalid_worker_request');
    END IF;
    SELECT * INTO v_task FROM public.e2_tasks
     WHERE id = p_task_id FOR UPDATE;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;
    IF v_task.fencing_token = p_fencing_token
       AND (
           v_task.status IN ('completed', 'failed', 'cancelled')
           OR (v_task.status = 'queued' AND v_task.attempt_number > 0)
       )
       AND EXISTS (
            SELECT 1 FROM public.e2_task_attempts AS attempt
            WHERE attempt.task_id = v_task.id
              AND attempt.fencing_token = p_fencing_token
              AND attempt.worker_id = p_worker_id
              AND attempt.status IN (
                  'succeeded', 'failed', 'lease_expired', 'cancelled'
              )
       ) THEN
        RETURN jsonb_build_object('task', to_jsonb(v_task), 'duplicate', true);
    END IF;
    IF v_task.status NOT IN ('running', 'cancel_requested')
       OR v_task.lease_owner_id <> p_worker_id
       OR v_task.fencing_token <> p_fencing_token
       OR v_task.lease_expires_at <= v_now THEN
        RETURN jsonb_build_object('error', 'fencing_conflict');
    END IF;
    IF v_task.cancellation_requested OR v_task.status = 'cancel_requested' THEN
        v_target_status := 'cancelled';
        v_event_type := 'task.cancelled';
        v_event_payload := jsonb_build_object('reason', 'cancel_requested');
    ELSE
        v_target_status := CASE
            WHEN p_status = 'failed' AND p_retryable
                 AND v_task.attempt_number < 3 THEN 'queued'
            ELSE p_status
        END;
        v_event_type := CASE
            WHEN v_target_status = 'queued' THEN 'task.retry_scheduled'
            WHEN p_status = 'completed' THEN 'task.completed'
            ELSE 'task.failed'
        END;
        v_event_payload := jsonb_build_object(
            'error_code', p_error_code,
            'retryable', p_retryable
        );
    END IF;
    IF v_target_status = 'completed' AND p_assistant_content IS NOT NULL
       AND v_task.conversation_id IS NOT NULL THEN
        SELECT * INTO v_conversation FROM public.e2_conversations
         WHERE id = v_task.conversation_id FOR UPDATE;
        v_position := v_conversation.message_count + 1;
        v_digest := 'sha256:' || encode(public.e2_sha256(convert_to(
            public.e2_canonical_json(jsonb_build_object(
                'task_id', v_task.id, 'content', p_assistant_content
            )), 'UTF8')), 'hex');
        INSERT INTO public.e2_messages (
            project_id, conversation_id, task_id, author_user_id, position,
            role, content, client_request_id, content_hash, request_digest
        ) VALUES (
            v_task.project_id, v_task.conversation_id, v_task.id,
            v_task.initiating_user_id, v_position, 'assistant',
            p_assistant_content, v_task.id,
            encode(public.e2_sha256(convert_to(p_assistant_content, 'UTF8')), 'hex'),
            v_digest
        );
        UPDATE public.e2_conversations
           SET message_count = v_position, updated_at = v_now
         WHERE id = v_task.conversation_id;
    END IF;
    UPDATE public.e2_tasks
       SET status = v_target_status,
           lease_owner_id = NULL,
           lease_expires_at = NULL,
           completed_at = CASE WHEN v_target_status = 'queued' THEN NULL ELSE v_now END,
           updated_at = v_now,
           next_attempt_at = CASE
               WHEN v_target_status = 'queued'
                   THEN v_now + make_interval(
                       secs => least(300, 5 * (2 ^ v_task.attempt_number)::integer)
                   )
               ELSE next_attempt_at
           END,
           error_code = CASE
               WHEN v_target_status IN ('failed', 'queued') THEN p_error_code
               ELSE NULL
           END,
           error_detail = CASE
               WHEN v_target_status IN ('failed', 'queued') THEN p_error_detail
               ELSE NULL
           END
     WHERE id = p_task_id RETURNING * INTO v_task;
    UPDATE public.e2_task_attempts
       SET status = CASE
            WHEN v_target_status = 'completed' THEN 'succeeded'
            WHEN v_target_status = 'cancelled' THEN 'cancelled'
            ELSE 'failed'
       END,
       completed_at = v_now,
       error_code = CASE WHEN v_target_status = 'failed' THEN p_error_code ELSE NULL END
     WHERE task_id = p_task_id
       AND attempt_number = v_task.attempt_number
       AND fencing_token = p_fencing_token
       AND worker_id = p_worker_id
       AND status IN ('claimed', 'running');
    IF NOT FOUND THEN
        RAISE EXCEPTION 'The active fenced task attempt is missing.'
            USING ERRCODE = '55000';
    END IF;
    DELETE FROM public.e2_concurrency_leases
     WHERE task_id = p_task_id AND attempt_number = v_task.attempt_number;
    PERFORM public.e2_interaction_emit_event(
        p_task_id, v_event_type, v_target_status, v_event_payload
    );
    SELECT * INTO v_task FROM public.e2_tasks WHERE id = p_task_id;
    RETURN jsonb_build_object('task', to_jsonb(v_task), 'duplicate', false);
END;
$function$;

REVOKE ALL ON FUNCTION public.e2_interaction_emit_event(uuid, text, text, jsonb)
    FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_hmac_sha256(bytea, bytea)
    FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_interaction_verify_rate_identity(uuid, text, text)
    FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_interaction_insert_task(
    uuid, uuid, uuid, text, uuid, integer, jsonb, text, text, boolean
) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_interaction_create_conversation(uuid, uuid, text)
    FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_interaction_submit_task(
    uuid, uuid, text, uuid, integer, jsonb, text, text
) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_interaction_submit_message(
    uuid, uuid, uuid, text, integer, text, text, text
) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_interaction_cancel_task(uuid)
    FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_interaction_create_memory(
    uuid, text, uuid, uuid, text, text, uuid
) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_interaction_retrieve_memory(
    text, uuid, uuid, text, integer
) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_interaction_retrieve_document_blocks(
    uuid, uuid, text, integer, integer
) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_interaction_create_research_record(
    uuid, uuid, text, text, text, text, jsonb
) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_interaction_usage_status()
    FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_interaction_reserve_usage(uuid, integer, numeric, timestamptz)
    FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_interaction_create_document(
    uuid, uuid, text, text, text, bigint, text
) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_interaction_complete_document_upload(uuid)
    FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_worker_assert_identity()
    FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_worker_claim_task(uuid, integer)
    FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_worker_reserve_usage(uuid, integer, numeric, timestamptz)
    FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_worker_finish_task(
    uuid, uuid, bigint, text, text, text, text, boolean
) FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION public.e2_interaction_create_conversation(uuid, uuid, text)
    TO authenticated;
GRANT EXECUTE ON FUNCTION public.e2_interaction_submit_task(
    uuid, uuid, text, uuid, integer, jsonb, text, text
) TO authenticated;
GRANT EXECUTE ON FUNCTION public.e2_interaction_submit_message(
    uuid, uuid, uuid, text, integer, text, text, text
) TO authenticated;
GRANT EXECUTE ON FUNCTION public.e2_interaction_cancel_task(uuid)
    TO authenticated;
GRANT EXECUTE ON FUNCTION public.e2_interaction_create_memory(
    uuid, text, uuid, uuid, text, text, uuid
) TO authenticated;
GRANT EXECUTE ON FUNCTION public.e2_interaction_retrieve_memory(
    text, uuid, uuid, text, integer
) TO authenticated;
GRANT EXECUTE ON FUNCTION public.e2_interaction_retrieve_document_blocks(
    uuid, uuid, text, integer, integer
) TO authenticated;
GRANT EXECUTE ON FUNCTION public.e2_interaction_create_research_record(
    uuid, uuid, text, text, text, text, jsonb
) TO authenticated;
GRANT EXECUTE ON FUNCTION public.e2_interaction_usage_status()
    TO authenticated;
GRANT EXECUTE ON FUNCTION public.e2_interaction_create_document(
    uuid, uuid, text, text, text, bigint, text
) TO authenticated;
GRANT EXECUTE ON FUNCTION public.e2_interaction_complete_document_upload(uuid)
    TO authenticated;
