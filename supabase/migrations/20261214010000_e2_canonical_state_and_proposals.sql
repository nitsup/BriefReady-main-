CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA extensions;

CREATE FUNCTION public.e2_sha256(p_data bytea)
RETURNS bytea
LANGUAGE plpgsql
IMMUTABLE
STRICT
SET search_path = pg_catalog
AS $function$
DECLARE
    v_extension_schema name;
    v_digest bytea;
BEGIN
    SELECT schema_name.nspname INTO v_extension_schema
    FROM pg_extension AS extension
    JOIN pg_namespace AS schema_name
      ON schema_name.oid = extension.extnamespace
    WHERE extension.extname = 'pgcrypto';
    IF v_extension_schema IS NULL THEN
        RAISE EXCEPTION 'The pgcrypto extension is unavailable.'
            USING ERRCODE = '0A000';
    END IF;
    EXECUTE format('SELECT %I.digest($1, $2)', v_extension_schema)
        INTO v_digest
        USING p_data, 'sha256';
    RETURN v_digest;
END;
$function$;

CREATE TABLE public.e2_project_states (
    project_id uuid PRIMARY KEY
        REFERENCES public.projects (id) ON DELETE CASCADE,
    version integer NOT NULL DEFAULT 0 CHECK (version >= 0),
    schema_version integer NOT NULL DEFAULT 1 CHECK (schema_version = 1),
    updated_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO public.e2_project_states (project_id)
SELECT id FROM public.projects
ON CONFLICT (project_id) DO NOTHING;

CREATE TABLE public.e2_evidence_sources (
    project_id uuid NOT NULL REFERENCES public.projects (id) ON DELETE CASCADE,
    id uuid NOT NULL,
    kind text NOT NULL CHECK (
        kind IN ('message', 'project_description', 'document', 'external_source')
    ),
    resource_id uuid NOT NULL,
    resource_version integer CHECK (resource_version IS NULL OR resource_version > 0),
    locator jsonb NOT NULL CHECK (jsonb_typeof(locator) = 'object'),
    quote text NOT NULL CHECK (char_length(btrim(quote)) BETWEEN 1 AND 10000),
    content_hash text NOT NULL CHECK (content_hash ~ '^[0-9a-fA-F]{64}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, id)
);

CREATE TABLE public.e2_state_entities (
    project_id uuid NOT NULL REFERENCES public.projects (id) ON DELETE CASCADE,
    id uuid NOT NULL,
    entity_type text NOT NULL CHECK (
        entity_type IN ('fact', 'question', 'conflict', 'recommendation')
    ),
    status text NOT NULL,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    valid_from_version integer NOT NULL CHECK (valid_from_version > 0),
    entity_version integer NOT NULL DEFAULT 1 CHECK (entity_version > 0),
    supersedes_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, id),
    FOREIGN KEY (project_id, supersedes_id)
        REFERENCES public.e2_state_entities (project_id, id),
    CHECK (
        (entity_type = 'fact' AND status IN ('current', 'superseded', 'rejected'))
        OR (entity_type = 'question' AND status IN ('open', 'answered', 'skipped', 'resolved'))
        OR (entity_type = 'conflict' AND status IN ('open', 'resolved', 'dismissed'))
        OR (entity_type = 'recommendation' AND status IN ('pending', 'accepted', 'rejected', 'superseded'))
    )
);

CREATE TABLE public.e2_state_entity_evidence (
    project_id uuid NOT NULL,
    entity_id uuid NOT NULL,
    evidence_id uuid NOT NULL,
    position integer NOT NULL CHECK (position > 0),
    PRIMARY KEY (project_id, entity_id, evidence_id),
    UNIQUE (project_id, entity_id, position),
    FOREIGN KEY (project_id, entity_id)
        REFERENCES public.e2_state_entities (project_id, id) ON DELETE CASCADE,
    FOREIGN KEY (project_id, evidence_id)
        REFERENCES public.e2_evidence_sources (project_id, id)
);

CREATE TABLE public.e2_state_entity_links (
    project_id uuid NOT NULL,
    entity_id uuid NOT NULL,
    linked_entity_id uuid NOT NULL,
    relation text NOT NULL CHECK (relation IN ('affected_fact')),
    PRIMARY KEY (project_id, entity_id, linked_entity_id, relation),
    FOREIGN KEY (project_id, entity_id)
        REFERENCES public.e2_state_entities (project_id, id) ON DELETE CASCADE,
    FOREIGN KEY (project_id, linked_entity_id)
        REFERENCES public.e2_state_entities (project_id, id)
);

CREATE TABLE public.e2_state_changes (
    project_id uuid NOT NULL REFERENCES public.projects (id) ON DELETE CASCADE,
    to_version integer NOT NULL CHECK (to_version > 0),
    from_version integer NOT NULL CHECK (from_version >= 0),
    idempotency_key uuid NOT NULL,
    task_id uuid,
    actor_user_id uuid NOT NULL REFERENCES auth.users (id),
    patch jsonb NOT NULL CHECK (jsonb_typeof(patch) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, to_version),
    UNIQUE (project_id, idempotency_key),
    CHECK (to_version = from_version + 1)
);

CREATE TABLE public.e2_project_proposals (
    project_id uuid NOT NULL REFERENCES public.projects (id) ON DELETE CASCADE,
    id uuid NOT NULL,
    base_state_version integer NOT NULL CHECK (base_state_version >= 0),
    task_id uuid,
    initiated_by uuid NOT NULL REFERENCES auth.users (id),
    author_type text NOT NULL CHECK (author_type IN ('model', 'user', 'system')),
    proposal_body jsonb NOT NULL CHECK (jsonb_typeof(proposal_body) = 'object'),
    proposal_digest text NOT NULL CHECK (proposal_digest ~ '^sha256:[0-9a-f]{64}$'),
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected', 'superseded')),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, id)
);

CREATE TABLE public.e2_project_creation_requests (
    owner_user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    client_request_id uuid NOT NULL,
    request_digest text NOT NULL CHECK (request_digest ~ '^sha256:[0-9a-f]{64}$'),
    project_id uuid NOT NULL UNIQUE
        REFERENCES public.projects (id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner_user_id, client_request_id)
);

CREATE TABLE public.e2_proposal_decisions (
    project_id uuid NOT NULL,
    proposal_id uuid NOT NULL,
    actor_user_id uuid NOT NULL REFERENCES auth.users (id),
    decision text NOT NULL CHECK (decision IN ('approve', 'reject')),
    rationale text CHECK (
        rationale IS NULL OR char_length(btrim(rationale)) BETWEEN 1 AND 4000
    ),
    expected_state_version integer NOT NULL CHECK (expected_state_version >= 0),
    proposal_digest text NOT NULL CHECK (proposal_digest ~ '^sha256:[0-9a-f]{64}$'),
    resulting_state_version integer CHECK (resulting_state_version IS NULL OR resulting_state_version > 0),
    decided_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, proposal_id),
    FOREIGN KEY (project_id, proposal_id)
        REFERENCES public.e2_project_proposals (project_id, id) ON DELETE CASCADE,
    CHECK (
        (decision = 'reject' AND resulting_state_version IS NULL)
        OR (decision = 'approve' AND resulting_state_version IS NOT NULL)
    )
);

CREATE INDEX e2_state_entities_project_type_version_idx
    ON public.e2_state_entities (project_id, entity_type, valid_from_version, id);
CREATE INDEX e2_state_changes_project_version_idx
    ON public.e2_state_changes (project_id, to_version DESC);
CREATE INDEX e2_project_proposals_project_status_idx
    ON public.e2_project_proposals (project_id, status, created_at DESC);

CREATE FUNCTION public.e2_canonical_json(p_value jsonb)
RETURNS text
LANGUAGE sql
IMMUTABLE
PARALLEL SAFE
SET search_path = pg_catalog
AS $function$
    SELECT CASE jsonb_typeof(p_value)
        WHEN 'object' THEN
            '{' || COALESCE((
                SELECT string_agg(
                    to_json(entry.key)::text || ':' || public.e2_canonical_json(entry.value),
                    ',' ORDER BY entry.key COLLATE "C"
                )
                FROM jsonb_each(p_value) AS entry
            ), '') || '}'
        WHEN 'array' THEN
            '[' || COALESCE((
                SELECT string_agg(
                    public.e2_canonical_json(entry.value),
                    ',' ORDER BY entry.ordinality
                )
                FROM jsonb_array_elements(p_value) WITH ORDINALITY AS entry(value, ordinality)
            ), '') || ']'
        ELSE p_value::text
    END
$function$;

ALTER TABLE public.e2_project_states ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_evidence_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_state_entities ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_state_entity_evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_state_entity_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_state_changes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_project_proposals ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_project_creation_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.e2_proposal_decisions ENABLE ROW LEVEL SECURITY;

CREATE POLICY e2_project_states_owner_select
    ON public.e2_project_states FOR SELECT TO authenticated
    USING (EXISTS (
        SELECT 1 FROM public.projects AS project
        WHERE project.id = e2_project_states.project_id
          AND project.owner_id = (SELECT auth.uid())
    ));

CREATE POLICY e2_evidence_sources_owner_select
    ON public.e2_evidence_sources FOR SELECT TO authenticated
    USING (EXISTS (
        SELECT 1 FROM public.projects AS project
        WHERE project.id = e2_evidence_sources.project_id
          AND project.owner_id = (SELECT auth.uid())
    ));

CREATE POLICY e2_state_entities_owner_select
    ON public.e2_state_entities FOR SELECT TO authenticated
    USING (EXISTS (
        SELECT 1 FROM public.projects AS project
        WHERE project.id = e2_state_entities.project_id
          AND project.owner_id = (SELECT auth.uid())
    ));

CREATE POLICY e2_state_entity_evidence_owner_select
    ON public.e2_state_entity_evidence FOR SELECT TO authenticated
    USING (EXISTS (
        SELECT 1 FROM public.projects AS project
        WHERE project.id = e2_state_entity_evidence.project_id
          AND project.owner_id = (SELECT auth.uid())
    ));

CREATE POLICY e2_state_entity_links_owner_select
    ON public.e2_state_entity_links FOR SELECT TO authenticated
    USING (EXISTS (
        SELECT 1 FROM public.projects AS project
        WHERE project.id = e2_state_entity_links.project_id
          AND project.owner_id = (SELECT auth.uid())
    ));

CREATE POLICY e2_state_changes_owner_select
    ON public.e2_state_changes FOR SELECT TO authenticated
    USING (EXISTS (
        SELECT 1 FROM public.projects AS project
        WHERE project.id = e2_state_changes.project_id
          AND project.owner_id = (SELECT auth.uid())
    ));

CREATE POLICY e2_project_proposals_owner_select
    ON public.e2_project_proposals FOR SELECT TO authenticated
    USING (EXISTS (
        SELECT 1 FROM public.projects AS project
        WHERE project.id = e2_project_proposals.project_id
          AND project.owner_id = (SELECT auth.uid())
    ));

CREATE POLICY e2_proposal_decisions_owner_select
    ON public.e2_proposal_decisions FOR SELECT TO authenticated
    USING (EXISTS (
        SELECT 1 FROM public.projects AS project
        WHERE project.id = e2_proposal_decisions.project_id
          AND project.owner_id = (SELECT auth.uid())
    ));

REVOKE ALL ON TABLE
    public.e2_project_states,
    public.e2_project_creation_requests,
    public.e2_evidence_sources,
    public.e2_state_entities,
    public.e2_state_entity_evidence,
    public.e2_state_entity_links,
    public.e2_state_changes,
    public.e2_project_proposals,
    public.e2_proposal_decisions
FROM PUBLIC, anon, authenticated;

GRANT SELECT ON TABLE
    public.e2_project_states,
    public.e2_evidence_sources,
    public.e2_state_entities,
    public.e2_state_entity_evidence,
    public.e2_state_entity_links,
    public.e2_state_changes,
    public.e2_project_proposals,
    public.e2_proposal_decisions
TO authenticated;

CREATE FUNCTION public.e2_project_state_view(p_project_id uuid)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, auth
AS $function$
DECLARE
    v_state public.e2_project_states%ROWTYPE;
    v_result jsonb;
BEGIN
    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'Authentication is required.' USING ERRCODE = '42501';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.projects AS project
        WHERE project.id = p_project_id AND project.owner_id = auth.uid()
    ) THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;

    INSERT INTO public.e2_project_states (project_id)
    VALUES (p_project_id)
    ON CONFLICT (project_id) DO NOTHING;

    SELECT state.* INTO v_state
    FROM public.e2_project_states AS state
    WHERE state.project_id = p_project_id;

    SELECT jsonb_build_object(
        'project_id', p_project_id,
        'version', v_state.version,
        'schema_version', v_state.schema_version,
        'facts', COALESCE((
            SELECT jsonb_agg(
                entity.payload || jsonb_build_object(
                    'id', entity.id,
                    'project_id', entity.project_id,
                    'status', entity.status,
                    'valid_from_version', entity.valid_from_version,
                    'entity_version', entity.entity_version,
                    'supersedes_id', entity.supersedes_id,
                    'evidence_ids', COALESCE((
                        SELECT jsonb_agg(link.evidence_id ORDER BY link.position)
                        FROM public.e2_state_entity_evidence AS link
                        WHERE link.project_id = entity.project_id
                          AND link.entity_id = entity.id
                    ), '[]'::jsonb)
                ) ORDER BY entity.valid_from_version, entity.id
            )
            FROM public.e2_state_entities AS entity
            WHERE entity.project_id = p_project_id
              AND entity.entity_type = 'fact'
        ), '[]'::jsonb),
        'questions', COALESCE((
            SELECT jsonb_agg(
                entity.payload || jsonb_build_object(
                    'id', entity.id,
                    'project_id', entity.project_id,
                    'status', entity.status,
                    'created_version', entity.valid_from_version,
                    'entity_version', entity.entity_version,
                    'evidence_ids', COALESCE((
                        SELECT jsonb_agg(link.evidence_id ORDER BY link.position)
                        FROM public.e2_state_entity_evidence AS link
                        WHERE link.project_id = entity.project_id
                          AND link.entity_id = entity.id
                    ), '[]'::jsonb)
                ) ORDER BY entity.valid_from_version, entity.id
            )
            FROM public.e2_state_entities AS entity
            WHERE entity.project_id = p_project_id
              AND entity.entity_type = 'question'
        ), '[]'::jsonb),
        'conflicts', COALESCE((
            SELECT jsonb_agg(
                entity.payload || jsonb_build_object(
                    'id', entity.id,
                    'project_id', entity.project_id,
                    'status', entity.status,
                    'created_version', entity.valid_from_version,
                    'entity_version', entity.entity_version,
                    'evidence_ids', COALESCE((
                        SELECT jsonb_agg(link.evidence_id ORDER BY link.position)
                        FROM public.e2_state_entity_evidence AS link
                        WHERE link.project_id = entity.project_id
                          AND link.entity_id = entity.id
                    ), '[]'::jsonb),
                    'affected_fact_ids', COALESCE((
                        SELECT jsonb_agg(link.linked_entity_id ORDER BY link.linked_entity_id)
                        FROM public.e2_state_entity_links AS link
                        WHERE link.project_id = entity.project_id
                          AND link.entity_id = entity.id
                          AND link.relation = 'affected_fact'
                    ), '[]'::jsonb)
                ) ORDER BY entity.valid_from_version, entity.id
            )
            FROM public.e2_state_entities AS entity
            WHERE entity.project_id = p_project_id
              AND entity.entity_type = 'conflict'
        ), '[]'::jsonb),
        'recommendations', COALESCE((
            SELECT jsonb_agg(
                entity.payload || jsonb_build_object(
                    'id', entity.id,
                    'project_id', entity.project_id,
                    'status', entity.status,
                    'source_state_version', entity.valid_from_version - 1,
                    'entity_version', entity.entity_version,
                    'evidence_ids', COALESCE((
                        SELECT jsonb_agg(link.evidence_id ORDER BY link.position)
                        FROM public.e2_state_entity_evidence AS link
                        WHERE link.project_id = entity.project_id
                          AND link.entity_id = entity.id
                    ), '[]'::jsonb)
                ) ORDER BY entity.valid_from_version, entity.id
            )
            FROM public.e2_state_entities AS entity
            WHERE entity.project_id = p_project_id
              AND entity.entity_type = 'recommendation'
        ), '[]'::jsonb),
        'decisions', COALESCE((
            SELECT jsonb_agg(
                jsonb_build_object(
                    'id', decision.proposal_id,
                    'project_id', decision.project_id,
                    'actor_user_id', decision.actor_user_id,
                    'choice', decision.decision,
                    'rationale', decision.rationale,
                    'proposal_id', decision.proposal_id,
                    'evidence_ids', '[]'::jsonb,
                    'approved_at', decision.decided_at,
                    'state_version', COALESCE(
                        decision.resulting_state_version,
                        decision.expected_state_version
                    )
                ) ORDER BY decision.decided_at, decision.proposal_id
            )
            FROM public.e2_proposal_decisions AS decision
            WHERE decision.project_id = p_project_id
              AND decision.decision = 'approve'
        ), '[]'::jsonb)
    ) INTO v_result;

    RETURN v_result;
END;
$function$;

CREATE FUNCTION public.e2_create_project(
    p_client_request_id uuid,
    p_project jsonb
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, auth
AS $function$
DECLARE
    v_actor uuid := auth.uid();
    v_existing public.e2_project_creation_requests%ROWTYPE;
    v_project public.projects%ROWTYPE;
    v_request_digest text;
BEGIN
    IF v_actor IS NULL THEN
        RAISE EXCEPTION 'Authentication is required.' USING ERRCODE = '42501';
    END IF;
    IF p_client_request_id IS NULL
       OR p_project IS NULL
       OR COALESCE(jsonb_typeof(p_project), '') <> 'object'
       OR NOT (p_project ?& ARRAY[
           'title', 'description', 'status', 'project_type', 'custom_project_type'
       ])
       OR p_project - ARRAY[
           'title', 'description', 'status', 'project_type', 'custom_project_type'
       ] <> '{}'::jsonb
       OR COALESCE(jsonb_typeof(p_project->'title'), '') <> 'string'
       OR COALESCE(jsonb_typeof(p_project->'description'), '') <> 'string'
       OR COALESCE(jsonb_typeof(p_project->'status'), '') <> 'string'
       OR COALESCE(jsonb_typeof(p_project->'project_type'), '') <> 'string'
       OR jsonb_typeof(p_project->'custom_project_type') NOT IN ('string', 'null')
       OR char_length(btrim(COALESCE(p_project->>'title', ''))) NOT BETWEEN 1 AND 200
       OR char_length(COALESCE(p_project->>'description', '')) > 10000
       OR p_project->>'status' NOT IN ('draft', 'active', 'completed', 'archived')
       OR p_project->>'project_type' NOT IN (
           'software_development', 'website_development', 'mobile_applications',
           'ai_ml', 'data_science', 'game_development', 'automation_robotics',
           'hardware_engineering', 'scientific_research', 'academic_study',
           'business_startup', 'marketing', 'content_creation', 'graphic_design',
           'ui_ux_design', 'product_development', 'event_planning',
           'career_development', 'personal_goals', 'education_teaching',
           'finance_budget_planning', 'community_projects', 'writing_publishing',
           'other'
       )
       OR (
           p_project->>'custom_project_type' IS NOT NULL
           AND (
               p_project->>'project_type' <> 'other'
               OR char_length(btrim(p_project->>'custom_project_type')) NOT BETWEEN 1 AND 120
           )
       ) THEN
        RAISE EXCEPTION 'The project request is invalid.' USING ERRCODE = '22023';
    END IF;

    v_request_digest := 'sha256:' || encode(
        public.e2_sha256(
            convert_to(public.e2_canonical_json(p_project), 'UTF8')
        ),
        'hex'
    );
    PERFORM pg_advisory_xact_lock(
        hashtextextended(v_actor::text || ':' || p_client_request_id::text, 0)
    );

    SELECT request.* INTO v_existing
    FROM public.e2_project_creation_requests AS request
    WHERE request.owner_user_id = v_actor
      AND request.client_request_id = p_client_request_id
    FOR UPDATE;
    IF FOUND THEN
        IF v_existing.request_digest <> v_request_digest THEN
            RETURN jsonb_build_object('error', 'idempotency_conflict');
        END IF;
        SELECT project.* INTO v_project
        FROM public.projects AS project
        WHERE project.id = v_existing.project_id
          AND project.owner_id = v_actor;
        IF NOT FOUND THEN
            RETURN jsonb_build_object('error', 'not_found');
        END IF;
        RETURN jsonb_build_object('project', to_jsonb(v_project));
    END IF;

    INSERT INTO public.projects (
        owner_id, title, description, status, project_type, custom_project_type
    )
    VALUES (
        v_actor,
        p_project->>'title',
        p_project->>'description',
        p_project->>'status',
        p_project->>'project_type',
        p_project->>'custom_project_type'
    )
    RETURNING * INTO v_project;

    INSERT INTO public.e2_project_creation_requests (
        owner_user_id, client_request_id, request_digest, project_id
    )
    VALUES (
        v_actor, p_client_request_id, v_request_digest, v_project.id
    );

    RETURN jsonb_build_object('project', to_jsonb(v_project));
END;
$function$;

CREATE FUNCTION public.e2_validate_state_evidence(
    p_project_id uuid,
    p_evidence jsonb
)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, auth
AS $function$
DECLARE
    v_evidence jsonb;
BEGIN
    IF p_project_id IS NULL
       OR p_evidence IS NULL
       OR jsonb_typeof(p_evidence) <> 'array'
       OR jsonb_array_length(p_evidence) > 500 THEN
        RAISE EXCEPTION 'Evidence is invalid or unsupported.'
            USING ERRCODE = '22023';
    END IF;

    FOR v_evidence IN SELECT value FROM jsonb_array_elements(p_evidence)
    LOOP
        IF COALESCE(v_evidence->>'project_id', '') <> p_project_id::text
           OR COALESCE(v_evidence->>'kind', '') NOT IN ('message', 'project_description')
           OR v_evidence->>'id' IS NULL
           OR v_evidence->>'resource_id' IS NULL
           OR v_evidence->>'resource_version' IS NOT NULL
           OR COALESCE(v_evidence->>'content_hash', '') !~ '^[0-9a-fA-F]{64}$'
           OR COALESCE(jsonb_typeof(v_evidence->'locator'), '') <> 'object'
           OR char_length(btrim(COALESCE(v_evidence->>'quote', ''))) NOT BETWEEN 1 AND 10000 THEN
            RAISE EXCEPTION 'Evidence is invalid or unsupported.'
                USING ERRCODE = '22023';
        END IF;

        IF v_evidence->>'kind' = 'project_description' THEN
            IF v_evidence->>'resource_id' <> p_project_id::text
               OR NOT EXISTS (
                    SELECT 1 FROM public.projects AS project
                    WHERE project.id = p_project_id
                      AND position(v_evidence->>'quote' IN project.description) > 0
                      AND lower(v_evidence->>'content_hash') = encode(
                          public.e2_sha256(convert_to(project.description, 'UTF8')),
                          'hex'
                      )
               ) THEN
                RAISE EXCEPTION 'Project-description evidence is not verifiable.'
                    USING ERRCODE = '22023';
            END IF;
        ELSE
            IF NOT EXISTS (
                SELECT 1
                FROM public.e2_messages AS message
                JOIN public.e2_conversations AS conversation
                  ON conversation.id = message.conversation_id
                WHERE conversation.project_id = p_project_id
                  AND message.project_id = p_project_id
                  AND message.id = (v_evidence->>'resource_id')::uuid
                  AND message.role = 'user'
                  AND v_evidence->>'resource_version' IS NULL
                  AND (v_evidence->'locator'->>'message_position')::integer
                      = message.position
                  AND position(v_evidence->>'quote' IN message.content) > 0
                  AND lower(v_evidence->>'content_hash') = message.content_hash
            ) THEN
                RAISE EXCEPTION 'E2 message evidence is not verifiable.'
                    USING ERRCODE = '22023';
            END IF;
        END IF;

        IF EXISTS (
            SELECT 1
            FROM public.e2_evidence_sources AS source
            WHERE source.project_id = p_project_id
              AND source.id = (v_evidence->>'id')::uuid
              AND (
                  source.kind IS DISTINCT FROM v_evidence->>'kind'
                  OR source.resource_id IS DISTINCT FROM (v_evidence->>'resource_id')::uuid
                  OR source.resource_version IS DISTINCT FROM NULLIF(
                      v_evidence->>'resource_version', ''
                  )::integer
                  OR source.locator IS DISTINCT FROM v_evidence->'locator'
                  OR source.quote IS DISTINCT FROM v_evidence->>'quote'
                  OR source.content_hash IS DISTINCT FROM lower(v_evidence->>'content_hash')
              )
        ) THEN
            RAISE EXCEPTION 'Evidence identity conflicts with persisted provenance.'
                USING ERRCODE = '22023';
        END IF;
    END LOOP;
END;
$function$;

CREATE FUNCTION public.e2_apply_state_patch(
    p_project_id uuid,
    p_base_state_version integer,
    p_task_id uuid,
    p_idempotency_key uuid,
    p_operations jsonb,
    p_evidence jsonb
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, auth
AS $function$
DECLARE
    v_state public.e2_project_states%ROWTYPE;
    v_existing public.e2_state_changes%ROWTYPE;
    v_actor uuid := auth.uid();
    v_next_version integer;
    v_operation jsonb;
    v_evidence jsonb;
    v_entity_id uuid;
    v_entity_type text;
    v_status text;
    v_payload jsonb;
    v_evidence_id uuid;
    v_evidence_position integer;
    v_fact_id uuid;
    v_fact_count integer;
    v_patch jsonb;
    v_evidence_ids jsonb;
BEGIN
    IF v_actor IS NULL THEN
        RAISE EXCEPTION 'Authentication is required.' USING ERRCODE = '42501';
    END IF;
    IF p_project_id IS NULL
       OR p_base_state_version IS NULL
       OR p_base_state_version < 0
       OR p_idempotency_key IS NULL
       OR p_operations IS NULL
       OR jsonb_typeof(p_operations) <> 'array'
       OR jsonb_array_length(p_operations) NOT BETWEEN 1 AND 100
       OR p_evidence IS NULL
       OR jsonb_typeof(p_evidence) <> 'array'
       OR jsonb_array_length(p_evidence) > 500 THEN
        RAISE EXCEPTION 'The state patch is invalid.' USING ERRCODE = '22023';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.projects AS project
        WHERE project.id = p_project_id AND project.owner_id = v_actor
    ) THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;

    INSERT INTO public.e2_project_states (project_id)
    VALUES (p_project_id)
    ON CONFLICT (project_id) DO NOTHING;

    SELECT state.* INTO v_state
    FROM public.e2_project_states AS state
    WHERE state.project_id = p_project_id
    FOR UPDATE;

    v_patch := jsonb_build_object(
        'base_state_version', p_base_state_version,
        'task_id', p_task_id,
        'operations', p_operations,
        'evidence', p_evidence
    );

    SELECT change.* INTO v_existing
    FROM public.e2_state_changes AS change
    WHERE change.project_id = p_project_id
      AND change.idempotency_key = p_idempotency_key;
    IF FOUND THEN
        IF v_existing.patch <> v_patch THEN
            RETURN jsonb_build_object('error', 'idempotency_conflict');
        END IF;
        RETURN jsonb_build_object(
            'state', public.e2_project_state_view(p_project_id),
            'change', to_jsonb(v_existing)
        );
    END IF;

    IF p_task_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM public.e2_tasks AS task
        WHERE task.id = p_task_id
          AND task.project_id = p_project_id
          AND task.initiating_user_id = v_actor
    ) THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;

    IF v_state.version <> p_base_state_version THEN
        RETURN jsonb_build_object(
            'error', 'state_version_conflict',
            'current_version', v_state.version
        );
    END IF;
    v_next_version := v_state.version + 1;

    PERFORM public.e2_validate_state_evidence(p_project_id, p_evidence);
    FOR v_evidence IN SELECT value FROM jsonb_array_elements(p_evidence)
    LOOP
        INSERT INTO public.e2_evidence_sources (
            project_id, id, kind, resource_id, resource_version, locator, quote, content_hash
        )
        VALUES (
            p_project_id,
            (v_evidence->>'id')::uuid,
            v_evidence->>'kind',
            (v_evidence->>'resource_id')::uuid,
            NULLIF(v_evidence->>'resource_version', '')::integer,
            v_evidence->'locator',
            v_evidence->>'quote',
            lower(v_evidence->>'content_hash')
        )
        ON CONFLICT (project_id, id) DO NOTHING;

        IF NOT EXISTS (
            SELECT 1 FROM public.e2_evidence_sources AS source
            WHERE source.project_id = p_project_id
              AND source.id = (v_evidence->>'id')::uuid
              AND source.kind = v_evidence->>'kind'
              AND source.resource_id = (v_evidence->>'resource_id')::uuid
              AND source.resource_version
                  IS NOT DISTINCT FROM NULLIF(v_evidence->>'resource_version', '')::integer
              AND source.quote = v_evidence->>'quote'
              AND source.content_hash = lower(v_evidence->>'content_hash')
              AND source.locator = v_evidence->'locator'
        ) THEN
            RAISE EXCEPTION 'Evidence identity conflicts with persisted provenance.'
                USING ERRCODE = '22023';
        END IF;
    END LOOP;

    FOR v_operation IN SELECT value FROM jsonb_array_elements(p_operations)
    LOOP
        v_entity_id := NULL;
        v_payload := '{}'::jsonb;
        v_evidence_ids := COALESCE(v_operation->'evidence_ids', '[]'::jsonb);
        IF COALESCE(jsonb_typeof(v_evidence_ids), '') <> 'array'
           OR jsonb_array_length(v_evidence_ids) > 100 THEN
            RAISE EXCEPTION 'Operation evidence references are invalid.'
                USING ERRCODE = '22023';
        END IF;
        FOR v_evidence_id IN
            SELECT (value #>> '{}')::uuid
            FROM jsonb_array_elements(v_evidence_ids)
        LOOP
            IF NOT EXISTS (
                SELECT 1 FROM public.e2_evidence_sources AS source
                WHERE source.project_id = p_project_id AND source.id = v_evidence_id
            ) THEN
                RAISE EXCEPTION 'Operation evidence is missing or cross-project.'
                    USING ERRCODE = '22023';
            END IF;
        END LOOP;

        CASE v_operation->>'operation'
            WHEN 'add_fact' THEN
                IF char_length(btrim(COALESCE(v_operation->>'category', ''))) NOT BETWEEN 1 AND 100
                   OR char_length(btrim(COALESCE(v_operation->>'field_key', ''))) NOT BETWEEN 1 AND 150
                   OR char_length(btrim(COALESCE(v_operation->>'detail', ''))) NOT BETWEEN 1 AND 4000
                   OR COALESCE(v_operation->>'epistemic_class', '') NOT IN (
                       'user_stated', 'extracted', 'inferred', 'assumption',
                       'placeholder', 'contradictory', 'ignored'
                   )
                   OR jsonb_array_length(v_evidence_ids) < 1 THEN
                    RAISE EXCEPTION 'Fact operation is invalid.' USING ERRCODE = '22023';
                END IF;
                v_entity_type := 'fact';
                v_status := 'current';
                v_entity_id := (v_operation->>'fact_id')::uuid;
                v_payload := jsonb_build_object(
                    'category', v_operation->>'category',
                    'field_key', v_operation->>'field_key',
                    'detail', v_operation->>'detail',
                    'epistemic_class', v_operation->>'epistemic_class',
                    'supersedes_id', NULL
                );
            WHEN 'correct_fact' THEN
                IF char_length(btrim(COALESCE(v_operation->>'category', ''))) NOT BETWEEN 1 AND 100
                   OR char_length(btrim(COALESCE(v_operation->>'field_key', ''))) NOT BETWEEN 1 AND 150
                   OR char_length(btrim(COALESCE(v_operation->>'detail', ''))) NOT BETWEEN 1 AND 4000
                   OR COALESCE(v_operation->>'epistemic_class', '') NOT IN (
                       'user_stated', 'extracted', 'inferred', 'assumption',
                       'placeholder', 'contradictory', 'ignored'
                   )
                   OR jsonb_array_length(v_evidence_ids) < 1 THEN
                    RAISE EXCEPTION 'Fact correction is invalid.' USING ERRCODE = '22023';
                END IF;
                v_entity_type := 'fact';
                v_status := 'current';
                v_entity_id := (v_operation->>'fact_id')::uuid;
                v_fact_id := (v_operation->>'supersedes_fact_id')::uuid;
                UPDATE public.e2_state_entities AS previous
                   SET status = 'superseded',
                       entity_version = previous.entity_version + 1
                 WHERE previous.project_id = p_project_id
                   AND previous.id = v_fact_id
                   AND previous.entity_type = 'fact'
                   AND previous.status = 'current'
                   AND previous.payload->>'category' = v_operation->>'category'
                   AND previous.payload->>'field_key' = v_operation->>'field_key';
                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Correction must target a current fact with the same field.'
                        USING ERRCODE = '22023';
                END IF;
                v_payload := jsonb_build_object(
                    'category', v_operation->>'category',
                    'field_key', v_operation->>'field_key',
                    'detail', v_operation->>'detail',
                    'epistemic_class', v_operation->>'epistemic_class',
                    'supersedes_id', v_fact_id
                );
            WHEN 'open_question' THEN
                IF char_length(btrim(COALESCE(v_operation->>'question', ''))) NOT BETWEEN 1 AND 2000
                   OR char_length(btrim(COALESCE(v_operation->>'why_it_matters', ''))) NOT BETWEEN 1 AND 2000
                   OR COALESCE((v_operation->>'priority')::integer, 0) NOT BETWEEN 1 AND 5 THEN
                    RAISE EXCEPTION 'Question operation is invalid.' USING ERRCODE = '22023';
                END IF;
                v_entity_type := 'question';
                v_status := 'open';
                v_entity_id := (v_operation->>'question_id')::uuid;
                v_payload := jsonb_build_object(
                    'question', v_operation->>'question',
                    'why_it_matters', v_operation->>'why_it_matters',
                    'priority', (v_operation->>'priority')::integer
                );
            WHEN 'resolve_question' THEN
                v_entity_id := (v_operation->>'question_id')::uuid;
                v_status := v_operation->>'resolution';
                UPDATE public.e2_state_entities AS question
                   SET status = v_status,
                       entity_version = question.entity_version + 1
                 WHERE question.project_id = p_project_id
                   AND question.id = v_entity_id
                   AND question.entity_type = 'question'
                   AND question.status = 'open'
                   AND v_status IN ('answered', 'skipped', 'resolved');
                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Only an open question can be resolved.'
                        USING ERRCODE = '22023';
                END IF;
                v_entity_type := NULL;
            WHEN 'record_conflict' THEN
                IF char_length(btrim(COALESCE(v_operation->>'description', ''))) NOT BETWEEN 1 AND 2000 THEN
                    RAISE EXCEPTION 'Conflict operation is invalid.' USING ERRCODE = '22023';
                END IF;
                v_entity_type := 'conflict';
                v_status := 'open';
                v_entity_id := (v_operation->>'conflict_id')::uuid;
                v_payload := jsonb_build_object(
                    'description', v_operation->>'description',
                    'resolution', NULL
                );
                IF jsonb_typeof(v_operation->'affected_fact_ids') <> 'array'
                   OR jsonb_array_length(v_operation->'affected_fact_ids') < 2
                   OR jsonb_array_length(v_operation->'affected_fact_ids') > 50
                   OR jsonb_array_length(v_evidence_ids) < 2 THEN
                    RAISE EXCEPTION 'Conflicts require multiple facts and evidence.'
                        USING ERRCODE = '22023';
                END IF;
                SELECT count(DISTINCT (value #>> '{}')::uuid)
                  INTO v_fact_count
                  FROM jsonb_array_elements(v_operation->'affected_fact_ids');
                IF v_fact_count <> jsonb_array_length(v_operation->'affected_fact_ids')
                   OR EXISTS (
                       SELECT 1
                       FROM jsonb_array_elements(v_operation->'affected_fact_ids') AS fact_id
                       WHERE NOT EXISTS (
                           SELECT 1 FROM public.e2_state_entities AS fact
                           WHERE fact.project_id = p_project_id
                             AND fact.id = (fact_id.value #>> '{}')::uuid
                             AND fact.entity_type = 'fact'
                             AND fact.status = 'current'
                       )
                   ) THEN
                    RAISE EXCEPTION 'Conflict fact references are invalid.'
                        USING ERRCODE = '22023';
                END IF;
            WHEN 'create_recommendation' THEN
                IF char_length(btrim(COALESCE(v_operation->>'title', ''))) NOT BETWEEN 1 AND 200
                   OR char_length(btrim(COALESCE(v_operation->>'recommendation', ''))) NOT BETWEEN 1 AND 4000
                   OR char_length(btrim(COALESCE(v_operation->>'rationale', ''))) NOT BETWEEN 1 AND 4000
                   OR COALESCE(jsonb_typeof(v_operation->'alternatives'), 'array') <> 'array'
                   OR jsonb_array_length(COALESCE(v_operation->'alternatives', '[]'::jsonb)) > 20
                   OR COALESCE(jsonb_typeof(v_operation->'tradeoffs'), 'array') <> 'array'
                   OR jsonb_array_length(COALESCE(v_operation->'tradeoffs', '[]'::jsonb)) > 20
                   OR EXISTS (
                       SELECT 1
                       FROM jsonb_array_elements(
                           COALESCE(v_operation->'alternatives', '[]'::jsonb)
                       ) AS item
                       WHERE jsonb_typeof(item.value) <> 'string'
                   )
                   OR EXISTS (
                       SELECT 1
                       FROM jsonb_array_elements(
                           COALESCE(v_operation->'tradeoffs', '[]'::jsonb)
                       ) AS item
                       WHERE jsonb_typeof(item.value) <> 'string'
                   ) THEN
                    RAISE EXCEPTION 'Recommendation operation is invalid.' USING ERRCODE = '22023';
                END IF;
                v_entity_type := 'recommendation';
                v_status := 'pending';
                v_entity_id := (v_operation->>'recommendation_id')::uuid;
                v_payload := jsonb_build_object(
                    'title', v_operation->>'title',
                    'recommendation', v_operation->>'recommendation',
                    'rationale', v_operation->>'rationale',
                    'alternatives', COALESCE(v_operation->'alternatives', '[]'::jsonb),
                    'tradeoffs', COALESCE(v_operation->'tradeoffs', '[]'::jsonb)
                );
            ELSE
                RAISE EXCEPTION 'Unsupported state operation.'
                    USING ERRCODE = '22023';
        END CASE;

        IF v_entity_type IS NOT NULL THEN
            IF v_entity_id IS NULL OR NOT jsonb_typeof(v_payload) = 'object' THEN
                RAISE EXCEPTION 'State entity is invalid.' USING ERRCODE = '22023';
            END IF;
            INSERT INTO public.e2_state_entities (
                project_id, id, entity_type, status, payload,
                valid_from_version, entity_version, supersedes_id
            )
            VALUES (
                p_project_id,
                v_entity_id,
                v_entity_type,
                v_status,
                v_payload,
                v_next_version,
                1,
                NULLIF(v_payload->>'supersedes_id', '')::uuid
            );

            v_evidence_position := 0;
            FOR v_evidence_id IN
                SELECT (value #>> '{}')::uuid
                FROM jsonb_array_elements(v_evidence_ids)
            LOOP
                v_evidence_position := v_evidence_position + 1;
                INSERT INTO public.e2_state_entity_evidence (
                    project_id, entity_id, evidence_id, position
                )
                VALUES (p_project_id, v_entity_id, v_evidence_id, v_evidence_position);
            END LOOP;

            IF v_entity_type = 'conflict' THEN
                FOR v_fact_id IN
                    SELECT (value #>> '{}')::uuid
                    FROM jsonb_array_elements(v_operation->'affected_fact_ids')
                LOOP
                    INSERT INTO public.e2_state_entity_links (
                        project_id, entity_id, linked_entity_id, relation
                    )
                    VALUES (p_project_id, v_entity_id, v_fact_id, 'affected_fact');
                END LOOP;
            END IF;
        ELSIF v_operation->>'operation' = 'resolve_question' THEN
            v_evidence_position := (
                SELECT COALESCE(max(link.position), 0)
                FROM public.e2_state_entity_evidence AS link
                WHERE link.project_id = p_project_id AND link.entity_id = v_entity_id
            );
            FOR v_evidence_id IN
                SELECT (value #>> '{}')::uuid
                FROM jsonb_array_elements(v_evidence_ids)
            LOOP
                v_evidence_position := v_evidence_position + 1;
                INSERT INTO public.e2_state_entity_evidence (
                    project_id, entity_id, evidence_id, position
                )
                VALUES (p_project_id, v_entity_id, v_evidence_id, v_evidence_position)
                ON CONFLICT (project_id, entity_id, evidence_id) DO NOTHING;
            END LOOP;
        END IF;
    END LOOP;

    INSERT INTO public.e2_state_changes (
        project_id, to_version, from_version, idempotency_key,
        task_id, actor_user_id, patch
    )
    VALUES (
        p_project_id, v_next_version, v_state.version,
        p_idempotency_key, p_task_id, v_actor, v_patch
    );

    UPDATE public.e2_project_states
       SET version = v_next_version,
           updated_at = now()
     WHERE project_id = p_project_id;

    RETURN jsonb_build_object(
        'state', public.e2_project_state_view(p_project_id),
        'change', jsonb_build_object(
            'project_id', p_project_id,
            'from_version', v_state.version,
            'to_version', v_next_version,
            'idempotency_key', p_idempotency_key,
            'task_id', p_task_id,
            'actor_user_id', v_actor,
            'patch', v_patch
        )
    );
END;
$function$;

CREATE FUNCTION public.e2_create_project_proposal(
    p_project_id uuid,
    p_proposal jsonb
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, auth
AS $function$
DECLARE
    v_actor uuid := auth.uid();
    v_state public.e2_project_states%ROWTYPE;
    v_existing public.e2_project_proposals%ROWTYPE;
    v_proposal_id uuid;
    v_base_version integer;
    v_expected_digest text;
BEGIN
    IF v_actor IS NULL THEN
        RAISE EXCEPTION 'Authentication is required.' USING ERRCODE = '42501';
    END IF;
    IF p_project_id IS NULL
       OR p_proposal IS NULL
       OR jsonb_typeof(p_proposal) <> 'object'
       OR COALESCE(p_proposal->>'author_type', '') <> 'user'
       OR COALESCE(p_proposal->>'project_id', '') <> p_project_id::text
       OR COALESCE(p_proposal->>'initiated_by', '') <> v_actor::text
       OR COALESCE(p_proposal->>'proposal_digest', '') !~ '^sha256:[0-9a-f]{64}$'
       OR COALESCE(jsonb_typeof(p_proposal->'operations'), '') <> 'array'
       OR jsonb_array_length(p_proposal->'operations') NOT BETWEEN 1 AND 100
       OR COALESCE(jsonb_typeof(p_proposal->'evidence'), '') <> 'array' THEN
        RAISE EXCEPTION 'The proposal is invalid.' USING ERRCODE = '22023';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.projects AS project
        WHERE project.id = p_project_id AND project.owner_id = v_actor
    ) THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;

    INSERT INTO public.e2_project_states (project_id)
    VALUES (p_project_id)
    ON CONFLICT (project_id) DO NOTHING;
    SELECT state.* INTO v_state
    FROM public.e2_project_states AS state
    WHERE state.project_id = p_project_id
    FOR UPDATE;

    v_base_version := (p_proposal->>'base_state_version')::integer;
    v_proposal_id := (p_proposal->>'proposal_id')::uuid;
    v_expected_digest := 'sha256:' || encode(
        public.e2_sha256(
            convert_to(
                public.e2_canonical_json(p_proposal - 'proposal_digest'),
                'UTF8'
            )
        ),
        'hex'
    );
    IF p_proposal->>'proposal_digest' <> v_expected_digest THEN
        RAISE EXCEPTION 'Proposal digest does not match its body.'
            USING ERRCODE = '22023';
    END IF;
    SELECT proposal.* INTO v_existing
    FROM public.e2_project_proposals AS proposal
    WHERE proposal.project_id = p_project_id
      AND proposal.id = v_proposal_id;
    IF FOUND THEN
        IF (v_existing.proposal_body - 'created_at' - 'proposal_digest')
           <> (p_proposal - 'created_at' - 'proposal_digest') THEN
            RETURN jsonb_build_object('error', 'idempotency_conflict');
        END IF;
        RETURN jsonb_build_object(
            'proposal', v_existing.proposal_body,
            'status', v_existing.status
        );
    END IF;
    IF NULLIF(p_proposal->>'task_id', '') IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM public.e2_tasks AS task
        WHERE task.id = (p_proposal->>'task_id')::uuid
          AND task.project_id = p_project_id
          AND task.initiating_user_id = v_actor
    ) THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;
    IF v_state.version <> v_base_version THEN
        RETURN jsonb_build_object(
            'error', 'state_version_conflict',
            'current_version', v_state.version
        );
    END IF;

    PERFORM public.e2_validate_state_evidence(
        p_project_id,
        p_proposal->'evidence'
    );

    INSERT INTO public.e2_project_proposals (
        project_id, id, base_state_version, task_id, initiated_by,
        author_type, proposal_body, proposal_digest
    )
    VALUES (
        p_project_id, v_proposal_id, v_base_version,
        NULLIF(p_proposal->>'task_id', '')::uuid,
        v_actor, 'user', p_proposal, p_proposal->>'proposal_digest'
    );

    RETURN jsonb_build_object(
        'proposal', p_proposal,
        'status', 'pending'
    );
END;
$function$;

CREATE FUNCTION public.e2_decide_project_proposal(
    p_project_id uuid,
    p_proposal_id uuid,
    p_decision text,
    p_expected_state_version integer,
    p_proposal_digest text,
    p_rationale text
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, auth
AS $function$
DECLARE
    v_actor uuid := auth.uid();
    v_state public.e2_project_states%ROWTYPE;
    v_proposal public.e2_project_proposals%ROWTYPE;
    v_existing public.e2_proposal_decisions%ROWTYPE;
    v_patch_result jsonb;
    v_resulting_version integer;
BEGIN
    IF v_actor IS NULL THEN
        RAISE EXCEPTION 'Authentication is required.' USING ERRCODE = '42501';
    END IF;
    IF p_decision NOT IN ('approve', 'reject')
       OR p_expected_state_version IS NULL
       OR p_expected_state_version < 0
       OR p_proposal_digest !~ '^sha256:[0-9a-f]{64}$'
       OR (
           p_rationale IS NOT NULL
           AND char_length(btrim(p_rationale)) NOT BETWEEN 1 AND 4000
       ) THEN
        RAISE EXCEPTION 'The proposal decision is invalid.' USING ERRCODE = '22023';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.projects AS project
        WHERE project.id = p_project_id AND project.owner_id = v_actor
    ) THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;

    SELECT state.* INTO v_state
    FROM public.e2_project_states AS state
    WHERE state.project_id = p_project_id
    FOR UPDATE;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;

    SELECT proposal.* INTO v_proposal
    FROM public.e2_project_proposals AS proposal
    WHERE proposal.project_id = p_project_id
      AND proposal.id = p_proposal_id
    FOR UPDATE;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('error', 'proposal_not_found');
    END IF;

    SELECT decision.* INTO v_existing
    FROM public.e2_proposal_decisions AS decision
    WHERE decision.project_id = p_project_id
      AND decision.proposal_id = p_proposal_id;
    IF FOUND THEN
        IF v_existing.decision <> p_decision
           OR v_existing.proposal_digest <> p_proposal_digest
           OR v_existing.expected_state_version <> p_expected_state_version
           OR v_existing.rationale IS DISTINCT FROM NULLIF(btrim(p_rationale), '') THEN
            RETURN jsonb_build_object('error', 'decision_conflict');
        END IF;
        RETURN jsonb_build_object(
            'decision', to_jsonb(v_existing),
            'state', public.e2_project_state_view(p_project_id)
        );
    END IF;

    IF v_proposal.status <> 'pending'
       OR v_proposal.proposal_digest <> p_proposal_digest
       OR v_proposal.base_state_version <> p_expected_state_version THEN
        RETURN jsonb_build_object('error', 'proposal_digest_or_status_conflict');
    END IF;
    IF v_state.version <> p_expected_state_version THEN
        RETURN jsonb_build_object(
            'error', 'state_version_conflict',
            'current_version', v_state.version
        );
    END IF;

    v_resulting_version := NULL;
    IF p_decision = 'approve' THEN
        v_patch_result := public.e2_apply_state_patch(
            p_project_id,
            p_expected_state_version,
            NULLIF(v_proposal.proposal_body->>'task_id', '')::uuid,
            p_proposal_id,
            v_proposal.proposal_body->'operations',
            v_proposal.proposal_body->'evidence'
        );
        IF v_patch_result ? 'error' THEN
            RETURN v_patch_result;
        END IF;
        v_resulting_version := p_expected_state_version + 1;
    END IF;

    INSERT INTO public.e2_proposal_decisions (
        project_id, proposal_id, actor_user_id, decision,
        rationale, expected_state_version, proposal_digest, resulting_state_version
    )
    VALUES (
        p_project_id, p_proposal_id, v_actor, p_decision,
        NULLIF(btrim(p_rationale), ''),
        p_expected_state_version, p_proposal_digest, v_resulting_version
    )
    RETURNING * INTO v_existing;

    UPDATE public.e2_project_proposals
       SET status = CASE p_decision
           WHEN 'approve' THEN 'approved'
           ELSE 'rejected'
       END
     WHERE project_id = p_project_id AND id = p_proposal_id;

    RETURN jsonb_build_object(
        'decision', to_jsonb(v_existing),
        'state', public.e2_project_state_view(p_project_id)
    );
END;
$function$;

REVOKE ALL ON FUNCTION public.e2_project_state_view(uuid)
    FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.e2_validate_state_evidence(uuid, jsonb)
    FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.e2_sha256(bytea)
    FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.e2_create_project(uuid, jsonb)
    FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.e2_apply_state_patch(uuid, integer, uuid, uuid, jsonb, jsonb)
    FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.e2_create_project_proposal(uuid, jsonb)
    FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.e2_decide_project_proposal(uuid, uuid, text, integer, text, text)
    FROM PUBLIC, anon;

GRANT EXECUTE ON FUNCTION public.e2_project_state_view(uuid)
    TO authenticated;
GRANT EXECUTE ON FUNCTION public.e2_create_project(uuid, jsonb)
    TO authenticated;
GRANT EXECUTE ON FUNCTION public.e2_apply_state_patch(uuid, integer, uuid, uuid, jsonb, jsonb)
    TO authenticated;
GRANT EXECUTE ON FUNCTION public.e2_create_project_proposal(uuid, jsonb)
    TO authenticated;
GRANT EXECUTE ON FUNCTION public.e2_decide_project_proposal(uuid, uuid, text, integer, text, text)
    TO authenticated;
