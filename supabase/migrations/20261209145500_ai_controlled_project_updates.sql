CREATE FUNCTION public.append_project_conversation_turn_v2(
    p_project_id uuid,
    p_conversation_id uuid,
    p_client_request_id uuid,
    p_expected_version integer,
    p_user_message_id uuid,
    p_user_content text,
    p_assistant_content text,
    p_next_state jsonb,
    p_generated_title text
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
    v_existing_user public.conversation_messages%ROWTYPE;
    v_existing_assistant public.conversation_messages%ROWTYPE;
    v_next_version integer;
    v_next_position integer;
    v_next_state jsonb;
    v_title text;
BEGIN
    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'Authentication is required.' USING ERRCODE = '42501';
    END IF;
    IF p_project_id IS NULL
       OR p_conversation_id IS NULL
       OR p_client_request_id IS NULL
       OR p_expected_version IS NULL
       OR p_expected_version < 0
       OR p_user_message_id IS NULL
       OR p_user_content IS NULL
       OR char_length(btrim(p_user_content)) NOT BETWEEN 1 AND 10000
       OR p_assistant_content IS NULL
       OR char_length(btrim(p_assistant_content)) NOT BETWEEN 1 AND 10000
       OR p_next_state IS NULL
       OR (p_generated_title IS NOT NULL
           AND char_length(btrim(p_generated_title)) NOT BETWEEN 1 AND 200) THEN
        RAISE EXCEPTION 'The conversation turn is invalid.' USING ERRCODE = '22023';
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

    SELECT message.* INTO v_existing_user
      FROM public.conversation_messages AS message
     WHERE message.conversation_id = p_conversation_id
       AND message.client_request_id = p_client_request_id
       AND message.role = 'user';
    IF FOUND THEN
        IF v_existing_user.content <> p_user_content THEN
            RETURN jsonb_build_object('error', 'idempotency_conflict');
        END IF;
        SELECT message.* INTO v_existing_assistant
          FROM public.conversation_messages AS message
         WHERE message.conversation_id = p_conversation_id
           AND message.client_request_id = p_client_request_id
           AND message.role = 'assistant';
        IF NOT FOUND THEN
            RETURN jsonb_build_object('error', 'incomplete_turn');
        END IF;
        RETURN jsonb_build_object(
            'conversation', to_jsonb(v_conversation),
            'user_message', to_jsonb(v_existing_user),
            'assistant_message', to_jsonb(v_existing_assistant)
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
        RAISE EXCEPTION 'The discovery state is invalid.' USING ERRCODE = '22023';
    END IF;

    v_next_version := v_conversation.version + 1;
    v_next_state := jsonb_set(p_next_state, '{version}', to_jsonb(v_next_version), true);
    SELECT COALESCE(max(message.position), 0) + 1
      INTO v_next_position
      FROM public.conversation_messages AS message
     WHERE message.conversation_id = p_conversation_id;
    v_title := v_conversation.title;
    IF v_next_position = 1
       AND lower(btrim(v_conversation.title)) IN ('new conversation', 'new chat')
       AND p_generated_title IS NOT NULL THEN
        v_title := btrim(p_generated_title);
    END IF;

    INSERT INTO public.conversation_messages (
        id, conversation_id, position, role, content, client_request_id, state_version
    ) VALUES (
        p_user_message_id, p_conversation_id, v_next_position, 'user',
        p_user_content, p_client_request_id, v_next_version
    ) RETURNING * INTO v_user_message;

    UPDATE public.project_conversations
       SET state = v_next_state, version = v_next_version, title = v_title
     WHERE id = p_conversation_id
    RETURNING * INTO v_conversation;

    INSERT INTO public.conversation_messages (
        conversation_id, position, role, content, client_request_id, state_version
    ) VALUES (
        p_conversation_id, v_next_position + 1, 'assistant',
        p_assistant_content, p_client_request_id, v_next_version
    ) RETURNING * INTO v_assistant_message;

    RETURN jsonb_build_object(
        'conversation', to_jsonb(v_conversation),
        'user_message', to_jsonb(v_user_message),
        'assistant_message', to_jsonb(v_assistant_message)
    );
END;
$function$;

CREATE FUNCTION public.decide_project_conversation_suggestion_v2(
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
    v_project public.projects%ROWTYPE;
    v_suggestion jsonb;
    v_suggestions jsonb;
    v_confirmed jsonb;
    v_project_update jsonb;
    v_based_on jsonb;
    v_next_state jsonb;
    v_next_version integer;
BEGIN
    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'Authentication is required.' USING ERRCODE = '42501';
    END IF;
    IF p_status IS NULL OR p_status NOT IN ('approved', 'rejected')
       OR p_project_id IS NULL OR p_conversation_id IS NULL
       OR p_suggestion_id IS NULL OR p_expected_version IS NULL
       OR p_expected_version < 0 THEN
        RAISE EXCEPTION 'The suggestion decision is invalid.' USING ERRCODE = '22023';
    END IF;

    SELECT project.* INTO v_project
      FROM public.projects AS project
     WHERE project.id = p_project_id AND project.owner_id = auth.uid()
     FOR UPDATE;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;

    SELECT conversation.* INTO v_conversation
      FROM public.project_conversations AS conversation
     WHERE conversation.id = p_conversation_id
       AND conversation.project_id = p_project_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('error', 'not_found');
    END IF;

    SELECT suggestion INTO v_suggestion
      FROM jsonb_array_elements(
          COALESCE(v_conversation.state->'suggestions', '[]'::jsonb)
      ) AS suggestion
     WHERE suggestion->>'id' = p_suggestion_id::text;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('error', 'suggestion_not_found');
    END IF;
    IF v_suggestion->>'status' = p_status THEN
        RETURN jsonb_build_object(
            'conversation', to_jsonb(v_conversation),
            'project', to_jsonb(v_project)
        );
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

    v_project_update := v_suggestion->'project_update';
    IF p_status = 'approved'
       AND v_project_update IS NOT NULL
       AND jsonb_typeof(v_project_update) = 'object' THEN
        v_based_on := v_project_update->'based_on';
        IF v_based_on IS NULL
           OR v_project.title IS DISTINCT FROM v_based_on->>'title'
           OR v_project.description IS DISTINCT FROM v_based_on->>'description'
           OR v_project.project_type IS DISTINCT FROM v_based_on->>'project_type'
           OR v_project.custom_project_type IS DISTINCT FROM v_based_on->>'custom_project_type' THEN
            RETURN jsonb_build_object('error', 'project_changed');
        END IF;
        IF v_project_update->>'title' IS NOT NULL
           AND char_length(btrim(v_project_update->>'title')) NOT BETWEEN 1 AND 200 THEN
            RAISE EXCEPTION 'The proposed project title is invalid.' USING ERRCODE = '22023';
        END IF;
        IF v_project_update ? 'description'
           AND v_project_update->'description' <> 'null'::jsonb
           AND char_length(v_project_update->>'description') > 10000 THEN
            RAISE EXCEPTION 'The proposed project description is invalid.' USING ERRCODE = '22023';
        END IF;
        UPDATE public.projects
           SET title = CASE
                   WHEN v_project_update->>'title' IS NOT NULL
                   THEN btrim(v_project_update->>'title') ELSE title END,
               description = CASE
                   WHEN v_project_update ? 'description'
                        AND v_project_update->'description' <> 'null'::jsonb
                   THEN v_project_update->>'description' ELSE description END,
               project_type = CASE
                   WHEN v_project_update->>'project_type' IS NOT NULL
                   THEN v_project_update->>'project_type' ELSE project_type END,
               custom_project_type = CASE
                   WHEN v_project_update->>'project_type' IS NOT NULL
                        AND v_project_update->>'project_type' <> 'other'
                   THEN NULL
                   WHEN v_project_update ? 'custom_project_type'
                        AND v_project_update->'custom_project_type' <> 'null'::jsonb
                   THEN v_project_update->>'custom_project_type'
                   ELSE custom_project_type END
         WHERE id = p_project_id AND owner_id = auth.uid()
        RETURNING * INTO v_project;
    END IF;

    SELECT jsonb_agg(
        CASE WHEN suggestion->>'id' = p_suggestion_id::text
             THEN jsonb_set(suggestion, '{status}', to_jsonb(p_status), true)
             ELSE suggestion END
        ORDER BY ordinal
    ) INTO v_suggestions
      FROM jsonb_array_elements(
          COALESCE(v_conversation.state->'suggestions', '[]'::jsonb)
      ) WITH ORDINALITY AS entries(suggestion, ordinal);

    v_confirmed := COALESCE(v_conversation.state->'confirmed', '[]'::jsonb);
    IF p_status = 'approved'
       AND NOT EXISTS (
           SELECT 1 FROM jsonb_array_elements(v_confirmed) AS confirmed
            WHERE confirmed->>'suggestion_id' = p_suggestion_id::text
       ) THEN
        v_confirmed := v_confirmed || jsonb_build_array(jsonb_build_object(
            'detail', v_suggestion->>'statement',
            'confirmation', 'user_approved',
            'evidence', '[]'::jsonb,
            'suggestion_id', p_suggestion_id
        ));
    END IF;

    v_next_version := v_conversation.version + 1;
    v_next_state := jsonb_set(v_conversation.state, '{suggestions}', v_suggestions, true);
    v_next_state := jsonb_set(v_next_state, '{confirmed}', v_confirmed, true);
    v_next_state := jsonb_set(v_next_state, '{version}', to_jsonb(v_next_version), true);
    UPDATE public.project_conversations
       SET state = v_next_state, version = v_next_version
     WHERE id = p_conversation_id
    RETURNING * INTO v_conversation;

    RETURN jsonb_build_object(
        'conversation', to_jsonb(v_conversation),
        'project', to_jsonb(v_project)
    );
END;
$function$;

REVOKE ALL ON FUNCTION public.append_project_conversation_turn_v2(
    uuid, uuid, uuid, integer, uuid, text, text, jsonb, text
) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.append_project_conversation_turn_v2(
    uuid, uuid, uuid, integer, uuid, text, text, jsonb, text
) TO authenticated;

REVOKE ALL ON FUNCTION public.decide_project_conversation_suggestion_v2(
    uuid, uuid, uuid, text, integer
) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.decide_project_conversation_suggestion_v2(
    uuid, uuid, uuid, text, integer
) TO authenticated;
