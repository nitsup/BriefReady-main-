CREATE TABLE public.project_conversations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL
        REFERENCES public.projects (id) ON DELETE CASCADE,
    title text NOT NULL DEFAULT 'New conversation'
        CONSTRAINT project_conversations_title_nonempty
        CHECK (char_length(btrim(title)) BETWEEN 1 AND 200),
    status text NOT NULL DEFAULT 'active'
        CONSTRAINT project_conversations_status_allowed
        CHECK (status IN ('active', 'archived')),
    state jsonb NOT NULL DEFAULT
        '{"version":0,"confirmed":[],"unresolved_questions":[],"assumptions":[],"conflicts":[],"suggestions":[]}'::jsonb
        CONSTRAINT project_conversations_state_object
        CHECK (jsonb_typeof(state) = 'object'),
    version integer NOT NULL DEFAULT 0
        CONSTRAINT project_conversations_version_nonnegative
        CHECK (version >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.conversation_messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id uuid NOT NULL
        REFERENCES public.project_conversations (id) ON DELETE CASCADE,
    position integer NOT NULL
        CONSTRAINT conversation_messages_position_positive CHECK (position > 0),
    role text NOT NULL
        CONSTRAINT conversation_messages_role_allowed CHECK (role IN ('user', 'assistant')),
    content text NOT NULL
        CONSTRAINT conversation_messages_content_length
        CHECK (char_length(btrim(content)) BETWEEN 1 AND 10000),
    client_request_id uuid NOT NULL,
    state_version integer NOT NULL
        CONSTRAINT conversation_messages_version_positive CHECK (state_version > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT conversation_messages_position_unique
        UNIQUE (conversation_id, position),
    CONSTRAINT conversation_messages_request_role_unique
        UNIQUE (conversation_id, client_request_id, role)
);

CREATE INDEX project_conversations_project_updated_idx
    ON public.project_conversations (project_id, updated_at DESC);

CREATE INDEX project_conversations_project_status_idx
    ON public.project_conversations (project_id, status);

CREATE INDEX conversation_messages_conversation_position_idx
    ON public.conversation_messages (conversation_id, position);

CREATE FUNCTION public.set_project_conversations_updated_at()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog
AS $function$
BEGIN
    NEW.updated_at := pg_catalog.now();
    RETURN NEW;
END;
$function$;

CREATE TRIGGER project_conversations_set_updated_at
BEFORE UPDATE ON public.project_conversations
FOR EACH ROW
EXECUTE FUNCTION public.set_project_conversations_updated_at();

ALTER TABLE public.project_conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.conversation_messages ENABLE ROW LEVEL SECURITY;

CREATE POLICY project_conversations_select_owner
    ON public.project_conversations
    FOR SELECT
    TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.projects AS project
            WHERE project.id = project_conversations.project_id
              AND project.owner_id = (SELECT auth.uid())
        )
    );

CREATE POLICY project_conversations_insert_owner
    ON public.project_conversations
    FOR INSERT
    TO authenticated
    WITH CHECK (
        EXISTS (
            SELECT 1
            FROM public.projects AS project
            WHERE project.id = project_conversations.project_id
              AND project.owner_id = (SELECT auth.uid())
        )
    );

CREATE POLICY project_conversations_update_owner
    ON public.project_conversations
    FOR UPDATE
    TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.projects AS project
            WHERE project.id = project_conversations.project_id
              AND project.owner_id = (SELECT auth.uid())
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1
            FROM public.projects AS project
            WHERE project.id = project_conversations.project_id
              AND project.owner_id = (SELECT auth.uid())
        )
    );

CREATE POLICY conversation_messages_select_owner
    ON public.conversation_messages
    FOR SELECT
    TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.project_conversations AS conversation
            JOIN public.projects AS project
              ON project.id = conversation.project_id
            WHERE conversation.id = conversation_messages.conversation_id
              AND project.owner_id = (SELECT auth.uid())
        )
    );

REVOKE ALL ON TABLE public.project_conversations, public.conversation_messages
    FROM PUBLIC, anon, authenticated;

GRANT SELECT ON TABLE public.project_conversations TO authenticated;
GRANT INSERT (project_id, title) ON TABLE public.project_conversations TO authenticated;
GRANT UPDATE (title, status) ON TABLE public.project_conversations TO authenticated;
GRANT SELECT ON TABLE public.conversation_messages TO authenticated;

CREATE FUNCTION public.append_project_conversation_turn(
    p_project_id uuid,
    p_conversation_id uuid,
    p_client_request_id uuid,
    p_expected_version integer,
    p_user_message_id uuid,
    p_user_content text,
    p_assistant_content text,
    p_next_state jsonb
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, auth
AS $function$
DECLARE
    v_conversation public.project_conversations%ROWTYPE;
    v_user_message public.conversation_messages%ROWTYPE;
    v_assistant_message public.conversation_messages%ROWTYPE;
    v_next_version integer;
    v_next_position integer;
    v_next_state jsonb;
BEGIN
    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'Authentication is required.'
            USING ERRCODE = '42501';
    END IF;
    IF p_project_id IS NULL
       OR p_conversation_id IS NULL
       OR p_client_request_id IS NULL
       OR p_expected_version IS NULL
       OR p_expected_version < 0
       OR p_user_message_id IS NULL
       OR p_user_content IS NULL
       OR p_assistant_content IS NULL
       OR p_next_state IS NULL THEN
        RAISE EXCEPTION 'The conversation turn is invalid.'
            USING ERRCODE = '22023';
    END IF;

    SELECT conversation.*
      INTO v_conversation
      FROM public.project_conversations AS conversation
      JOIN public.projects AS project ON project.id = conversation.project_id
     WHERE conversation.id = p_conversation_id
       AND conversation.project_id = p_project_id
       AND project.owner_id = auth.uid()
     FOR UPDATE OF conversation;

    IF NOT FOUND THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;

    SELECT message.*
      INTO v_user_message
      FROM public.conversation_messages AS message
     WHERE message.conversation_id = p_conversation_id
       AND message.client_request_id = p_client_request_id
       AND message.role = 'user';

    IF FOUND THEN
        IF v_user_message.content <> p_user_content THEN
            RETURN jsonb_build_object('error', 'idempotency_conflict');
        END IF;

        SELECT message.*
          INTO v_assistant_message
          FROM public.conversation_messages AS message
         WHERE message.conversation_id = p_conversation_id
           AND message.client_request_id = p_client_request_id
           AND message.role = 'assistant';

        RETURN jsonb_build_object(
            'conversation', to_jsonb(v_conversation),
            'user_message', to_jsonb(v_user_message),
            'assistant_message', to_jsonb(v_assistant_message)
        );
    END IF;

    IF v_conversation.status <> 'active' THEN
        RETURN jsonb_build_object('error', 'archived');
    END IF;

    IF v_conversation.version <> p_expected_version THEN
        RETURN jsonb_build_object(
            'error', 'version_conflict',
            'current_version', v_conversation.version
        );
    END IF;

    IF jsonb_typeof(p_next_state) <> 'object'
       OR jsonb_typeof(p_next_state->'confirmed') <> 'array'
       OR jsonb_typeof(p_next_state->'unresolved_questions') <> 'array'
       OR jsonb_typeof(p_next_state->'assumptions') <> 'array'
       OR jsonb_typeof(p_next_state->'conflicts') <> 'array'
       OR jsonb_typeof(p_next_state->'suggestions') <> 'array' THEN
        RAISE EXCEPTION 'The discovery state is invalid.'
            USING ERRCODE = '22023';
    END IF;

    v_next_version := v_conversation.version + 1;
    v_next_state := jsonb_set(p_next_state, '{version}', to_jsonb(v_next_version), true);
    SELECT COALESCE(max(message.position), 0) + 1
      INTO v_next_position
      FROM public.conversation_messages AS message
     WHERE message.conversation_id = p_conversation_id;

    INSERT INTO public.conversation_messages (
        id,
        conversation_id,
        position,
        role,
        content,
        client_request_id,
        state_version
    )
    VALUES (
        p_user_message_id,
        p_conversation_id,
        v_next_position,
        'user',
        p_user_content,
        p_client_request_id,
        v_next_version
    )
    RETURNING * INTO v_user_message;

    UPDATE public.project_conversations
       SET state = v_next_state,
           version = v_next_version
     WHERE id = p_conversation_id
    RETURNING * INTO v_conversation;

    INSERT INTO public.conversation_messages (
        conversation_id,
        position,
        role,
        content,
        client_request_id,
        state_version
    )
    VALUES (
        p_conversation_id,
        v_next_position + 1,
        'assistant',
        p_assistant_content,
        p_client_request_id,
        v_next_version
    )
    RETURNING * INTO v_assistant_message;

    RETURN jsonb_build_object(
        'conversation', to_jsonb(v_conversation),
        'user_message', to_jsonb(v_user_message),
        'assistant_message', to_jsonb(v_assistant_message)
    );
END;
$function$;

CREATE FUNCTION public.decide_project_conversation_suggestion(
    p_project_id uuid,
    p_conversation_id uuid,
    p_suggestion_id uuid,
    p_status text,
    p_expected_version integer
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, auth
AS $function$
DECLARE
    v_conversation public.project_conversations%ROWTYPE;
    v_suggestion jsonb;
    v_suggestions jsonb;
    v_confirmed jsonb;
    v_next_state jsonb;
    v_next_version integer;
BEGIN
    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'Authentication is required.'
            USING ERRCODE = '42501';
    END IF;

    IF p_status IS NULL OR p_status NOT IN ('approved', 'rejected') THEN
        RAISE EXCEPTION 'The suggestion decision is invalid.'
            USING ERRCODE = '22023';
    END IF;
    IF p_project_id IS NULL
       OR p_conversation_id IS NULL
       OR p_suggestion_id IS NULL
       OR p_expected_version IS NULL
       OR p_expected_version < 0 THEN
        RAISE EXCEPTION 'The suggestion decision is invalid.'
            USING ERRCODE = '22023';
    END IF;

    SELECT conversation.*
      INTO v_conversation
      FROM public.project_conversations AS conversation
      JOIN public.projects AS project ON project.id = conversation.project_id
     WHERE conversation.id = p_conversation_id
       AND conversation.project_id = p_project_id
       AND project.owner_id = auth.uid()
     FOR UPDATE OF conversation;

    IF NOT FOUND THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;

    SELECT suggestion
      INTO v_suggestion
      FROM jsonb_array_elements(v_conversation.state->'suggestions') AS suggestion
     WHERE suggestion->>'id' = p_suggestion_id::text;

    IF NOT FOUND THEN
        RETURN jsonb_build_object('error', 'suggestion_not_found');
    END IF;

    IF v_suggestion->>'status' = p_status THEN
        RETURN jsonb_build_object('conversation', to_jsonb(v_conversation));
    END IF;

    IF v_suggestion->>'status' <> 'pending' THEN
        RETURN jsonb_build_object('error', 'decision_conflict');
    END IF;

    IF v_conversation.version <> p_expected_version THEN
        RETURN jsonb_build_object(
            'error', 'version_conflict',
            'current_version', v_conversation.version
        );
    END IF;

    SELECT jsonb_agg(
        CASE
            WHEN suggestion->>'id' = p_suggestion_id::text
                THEN jsonb_set(suggestion, '{status}', to_jsonb(p_status), true)
            ELSE suggestion
        END
        ORDER BY ordinal
    )
      INTO v_suggestions
      FROM jsonb_array_elements(v_conversation.state->'suggestions')
           WITH ORDINALITY AS entries(suggestion, ordinal);

    v_confirmed := v_conversation.state->'confirmed';
    IF p_status = 'approved'
       AND NOT EXISTS (
            SELECT 1
              FROM jsonb_array_elements(v_confirmed) AS confirmed
             WHERE confirmed->>'suggestion_id' = p_suggestion_id::text
       ) THEN
        v_confirmed := v_confirmed || jsonb_build_array(
            jsonb_build_object(
                'detail', v_suggestion->>'statement',
                'confirmation', 'user_approved',
                'evidence', '[]'::jsonb,
                'suggestion_id', p_suggestion_id
            )
        );
    END IF;

    v_next_version := v_conversation.version + 1;
    v_next_state := jsonb_set(v_conversation.state, '{suggestions}', v_suggestions, true);
    v_next_state := jsonb_set(v_next_state, '{confirmed}', v_confirmed, true);
    v_next_state := jsonb_set(v_next_state, '{version}', to_jsonb(v_next_version), true);

    UPDATE public.project_conversations
       SET state = v_next_state,
           version = v_next_version
     WHERE id = p_conversation_id
    RETURNING * INTO v_conversation;

    RETURN jsonb_build_object('conversation', to_jsonb(v_conversation));
END;
$function$;

REVOKE ALL ON FUNCTION public.append_project_conversation_turn(
    uuid, uuid, uuid, integer, uuid, text, text, jsonb
) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.decide_project_conversation_suggestion(
    uuid, uuid, uuid, text, integer
) FROM PUBLIC, anon;

GRANT EXECUTE ON FUNCTION public.append_project_conversation_turn(
    uuid, uuid, uuid, integer, uuid, text, text, jsonb
) TO authenticated;
GRANT EXECUTE ON FUNCTION public.decide_project_conversation_suggestion(
    uuid, uuid, uuid, text, integer
) TO authenticated;
