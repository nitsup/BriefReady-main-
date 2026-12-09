ALTER TABLE public.projects
    ADD COLUMN IF NOT EXISTS project_type text NOT NULL DEFAULT 'other'
        CONSTRAINT projects_project_type_allowed CHECK (project_type IN (
            'software_development','website_development','mobile_applications','ai_ml','data_science',
            'game_development','automation_robotics','hardware_engineering','scientific_research',
            'academic_study','business_startup','marketing','content_creation','graphic_design',
            'ui_ux_design','product_development','event_planning','career_development',
            'personal_goals','education_teaching','finance_budget_planning','community_projects',
            'writing_publishing','other'
        )),
    ADD COLUMN IF NOT EXISTS custom_project_type text
        CONSTRAINT projects_custom_project_type_bounded
        CHECK (custom_project_type IS NULL OR char_length(btrim(custom_project_type)) BETWEEN 1 AND 120);

ALTER TABLE public.projects
    ADD CONSTRAINT projects_custom_project_type_matches_other
    CHECK (custom_project_type IS NULL OR project_type = 'other');

ALTER TABLE public.conversation_messages
    ADD COLUMN IF NOT EXISTS provider text,
    ADD COLUMN IF NOT EXISTS provider_model text,
    ADD COLUMN IF NOT EXISTS provider_request_id text,
    ADD COLUMN IF NOT EXISTS provider_metadata jsonb;

ALTER TABLE public.project_conversations
    ALTER COLUMN state SET DEFAULT
        '{"version":0,"confirmed":[],"unresolved_questions":[],"assumptions":[],"conflicts":[],"suggestions":[],"understanding":null,"facts":[],"readiness":"needs_discovery","next_question_priority":null}'::jsonb;

UPDATE public.project_conversations
SET state =
    (state - 'project_understanding') ||
    jsonb_build_object(
        'understanding', COALESCE(state->'understanding', state->'project_understanding'),
        'facts', COALESCE(state->'facts', '[]'::jsonb),
        'readiness', COALESCE(state->'readiness', '"needs_discovery"'::jsonb),
        'next_question_priority', COALESCE(state->'next_question_priority', 'null'::jsonb)
    )
WHERE state ? 'project_understanding'
   OR NOT (state ? 'understanding');

ALTER TABLE public.project_conversations
    ADD CONSTRAINT project_conversations_id_project_unique UNIQUE (id, project_id);

CREATE TABLE public.project_plans (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    conversation_id uuid NOT NULL,
    revision integer NOT NULL CONSTRAINT project_plans_revision_positive CHECK (revision > 0),
    client_request_id uuid NOT NULL,
    status text NOT NULL CONSTRAINT project_plans_status_allowed CHECK (status IN ('provisional','ready_for_review')),
    domain text NOT NULL,
    output_format text NOT NULL,
    title text NOT NULL CONSTRAINT project_plans_title_nonempty CHECK (char_length(btrim(title)) BETWEEN 1 AND 200),
    objective text NOT NULL CONSTRAINT project_plans_objective_nonempty CHECK (char_length(btrim(objective)) BETWEEN 1 AND 2000),
    recommendation text NOT NULL,
    rationale text NOT NULL,
    relevant_alternatives jsonb NOT NULL DEFAULT '[]'::jsonb,
    resources jsonb NOT NULL DEFAULT '[]'::jsonb,
    tradeoffs jsonb NOT NULL DEFAULT '[]'::jsonb,
    risks jsonb NOT NULL DEFAULT '[]'::jsonb,
    dependencies jsonb NOT NULL DEFAULT '[]'::jsonb,
    assumptions jsonb NOT NULL DEFAULT '[]'::jsonb,
    success_criteria jsonb NOT NULL DEFAULT '[]'::jsonb,
    dynamic_sections jsonb NOT NULL DEFAULT '[]'::jsonb,
    conversation_version integer NOT NULL CONSTRAINT project_plans_conversation_version_nonnegative CHECK (conversation_version >= 0),
    provider text,
    provider_model text,
    provider_request_id text,
    provider_metadata jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(project_id, conversation_id, client_request_id),
    UNIQUE(project_id, conversation_id, revision),
    FOREIGN KEY (conversation_id, project_id)
        REFERENCES public.project_conversations(id, project_id) ON DELETE CASCADE
);

CREATE TABLE public.project_plan_milestones (
    id uuid PRIMARY KEY,
    plan_id uuid NOT NULL REFERENCES public.project_plans(id) ON DELETE CASCADE,
    position integer NOT NULL CONSTRAINT project_plan_milestones_position_positive CHECK (position > 0),
    title text NOT NULL,
    description text NOT NULL,
    acceptance_criteria jsonb NOT NULL DEFAULT '[]'::jsonb,
    UNIQUE(plan_id, position),
    UNIQUE(id, plan_id)
);

CREATE TABLE public.project_plan_tasks (
    id uuid PRIMARY KEY,
    plan_id uuid NOT NULL REFERENCES public.project_plans(id) ON DELETE CASCADE,
    milestone_id uuid NOT NULL,
    position integer NOT NULL CONSTRAINT project_plan_tasks_position_positive CHECK (position > 0),
    title text NOT NULL,
    description text NOT NULL,
    acceptance_criteria jsonb NOT NULL,
    effort text,
    evidence_quotes jsonb NOT NULL DEFAULT '[]'::jsonb,
    UNIQUE(plan_id, position),
    FOREIGN KEY (milestone_id, plan_id)
        REFERENCES public.project_plan_milestones(id, plan_id) ON DELETE CASCADE
);

CREATE INDEX project_plans_project_revision_idx ON public.project_plans(project_id, revision DESC);
CREATE INDEX project_plan_milestones_plan_position_idx ON public.project_plan_milestones(plan_id, position);
CREATE INDEX project_plan_tasks_plan_position_idx ON public.project_plan_tasks(plan_id, position);

ALTER TABLE public.project_plans ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.project_plan_milestones ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.project_plan_tasks ENABLE ROW LEVEL SECURITY;

CREATE POLICY project_plans_owner ON public.project_plans FOR ALL TO authenticated
USING (EXISTS (SELECT 1 FROM public.projects p WHERE p.id = project_plans.project_id AND p.owner_id=(SELECT auth.uid())))
WITH CHECK (EXISTS (SELECT 1 FROM public.projects p WHERE p.id = project_plans.project_id AND p.owner_id=(SELECT auth.uid())));

CREATE POLICY project_plan_milestones_owner ON public.project_plan_milestones FOR ALL TO authenticated
USING (EXISTS (
    SELECT 1 FROM public.project_plans plan JOIN public.projects p ON p.id=plan.project_id
    WHERE plan.id=project_plan_milestones.plan_id AND p.owner_id=(SELECT auth.uid())
)) WITH CHECK (EXISTS (
    SELECT 1 FROM public.project_plans plan JOIN public.projects p ON p.id=plan.project_id
    WHERE plan.id=project_plan_milestones.plan_id AND p.owner_id=(SELECT auth.uid())
));

CREATE POLICY project_plan_tasks_owner ON public.project_plan_tasks FOR ALL TO authenticated
USING (EXISTS (
    SELECT 1 FROM public.project_plans plan JOIN public.projects p ON p.id=plan.project_id
    WHERE plan.id=project_plan_tasks.plan_id AND p.owner_id=(SELECT auth.uid())
)) WITH CHECK (EXISTS (
    SELECT 1 FROM public.project_plans plan JOIN public.projects p ON p.id=plan.project_id
    WHERE plan.id=project_plan_tasks.plan_id AND p.owner_id=(SELECT auth.uid())
));

REVOKE ALL ON TABLE public.project_plans, public.project_plan_milestones, public.project_plan_tasks FROM PUBLIC, anon, authenticated;
GRANT SELECT ON TABLE public.project_plans, public.project_plan_milestones, public.project_plan_tasks TO authenticated;

CREATE POLICY conversation_messages_update_owner
    ON public.conversation_messages
    FOR UPDATE TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.project_conversations AS conversation
            JOIN public.projects AS project ON project.id = conversation.project_id
            WHERE conversation.id = conversation_messages.conversation_id
              AND project.owner_id = (SELECT auth.uid())
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1
            FROM public.project_conversations AS conversation
            JOIN public.projects AS project ON project.id = conversation.project_id
            WHERE conversation.id = conversation_messages.conversation_id
              AND project.owner_id = (SELECT auth.uid())
        )
    );

REVOKE ALL ON TABLE public.conversation_messages FROM PUBLIC, anon;
GRANT UPDATE (provider, provider_model, provider_request_id, provider_metadata) ON public.conversation_messages TO authenticated;
GRANT UPDATE (title, description, status, project_type, custom_project_type) ON public.projects TO authenticated;
GRANT INSERT (title, description, status, project_type, custom_project_type) ON public.projects TO authenticated;

CREATE FUNCTION public.create_project_plan_revision(
    p_project_id uuid,
    p_conversation_id uuid,
    p_expected_version integer,
    p_client_request_id uuid,
    p_plan jsonb
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path=pg_catalog, public, auth
AS $function$
DECLARE
    v_owner boolean;
    v_conversation public.project_conversations%ROWTYPE;
    v_existing public.project_plans%ROWTYPE;
    v_plan_id uuid;
    v_revision integer;
    v_milestone jsonb;
    v_task jsonb;
BEGIN
    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'Authentication is required.' USING ERRCODE='42501';
    END IF;
    SELECT EXISTS(SELECT 1 FROM public.projects p WHERE p.id=p_project_id AND p.owner_id=auth.uid())
      INTO v_owner;
    IF NOT v_owner THEN RETURN jsonb_build_object('error','not_found'); END IF;

    SELECT * INTO v_conversation FROM public.project_conversations
     WHERE id=p_conversation_id AND project_id=p_project_id
     FOR UPDATE;
    IF NOT FOUND THEN RETURN jsonb_build_object('error','not_found'); END IF;

    SELECT * INTO v_existing FROM public.project_plans
     WHERE project_id=p_project_id AND conversation_id=p_conversation_id
       AND client_request_id=p_client_request_id;
    IF FOUND THEN
        IF v_existing.conversation_version <> p_expected_version THEN
            RETURN jsonb_build_object('error','idempotency_conflict');
        END IF;
        RETURN jsonb_build_object('plan',to_jsonb(v_existing));
    END IF;
    IF v_conversation.version <> p_expected_version THEN
        RETURN jsonb_build_object('error','version_conflict','current_version',v_conversation.version);
    END IF;

    SELECT COALESCE(MAX(revision),0)+1 INTO v_revision FROM public.project_plans
     WHERE project_id=p_project_id AND conversation_id=p_conversation_id;
    v_plan_id := COALESCE((p_plan->>'id')::uuid, gen_random_uuid());

    INSERT INTO public.project_plans(
      id,project_id,conversation_id,revision,client_request_id,status,domain,output_format,
      title,objective,
      recommendation,rationale,relevant_alternatives,resources,tradeoffs,risks,dependencies,
      assumptions,success_criteria,dynamic_sections,conversation_version,provider,
      provider_model,provider_request_id,provider_metadata
    ) VALUES (
      v_plan_id,p_project_id,p_conversation_id,v_revision,p_client_request_id,
      p_plan->>'status',p_plan->>'domain',p_plan->>'output_format',
      p_plan->>'title',p_plan->>'objective',
      p_plan->>'recommendation',p_plan->>'rationale',
      COALESCE(p_plan->'relevant_alternatives','[]'),COALESCE(p_plan->'resources','[]'),
      COALESCE(p_plan->'tradeoffs','[]'),COALESCE(p_plan->'risks','[]'),
      COALESCE(p_plan->'dependencies','[]'),COALESCE(p_plan->'assumptions','[]'),
      COALESCE(p_plan->'success_criteria','[]'),COALESCE(p_plan->'dynamic_sections','[]'),
      p_expected_version,p_plan->>'provider',p_plan->>'provider_model',
      p_plan->>'provider_request_id',p_plan->'provider_metadata'
    );

    FOR v_milestone IN SELECT * FROM jsonb_array_elements(COALESCE(p_plan->'milestones','[]')) LOOP
        INSERT INTO public.project_plan_milestones(
          id,plan_id,position,title,description,acceptance_criteria
        ) VALUES (
          COALESCE((v_milestone->>'id')::uuid,gen_random_uuid()),v_plan_id,
          COALESCE((v_milestone->>'position')::integer,1),
          v_milestone->>'title',v_milestone->>'description',
          COALESCE(v_milestone->'acceptance_criteria','[]')
        );
    END LOOP;

    FOR v_task IN SELECT * FROM jsonb_array_elements(COALESCE(p_plan->'tasks','[]')) LOOP
        INSERT INTO public.project_plan_tasks(
          id,plan_id,milestone_id,position,title,description,acceptance_criteria,effort,evidence_quotes
        ) VALUES (
          COALESCE((v_task->>'id')::uuid,gen_random_uuid()),v_plan_id,
          (v_task->>'milestone_id')::uuid,COALESCE((v_task->>'position')::integer,1),
          v_task->>'title',v_task->>'description',
          COALESCE(v_task->'acceptance_criteria','[]'),v_task->>'effort',
          COALESCE(v_task->'evidence_quotes','[]')
        );
    END LOOP;

    SELECT * INTO v_existing FROM public.project_plans WHERE id=v_plan_id;
    RETURN jsonb_build_object('plan',to_jsonb(v_existing));
END;
$function$;

REVOKE ALL ON FUNCTION public.create_project_plan_revision(uuid,uuid,integer,uuid,jsonb) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.create_project_plan_revision(uuid,uuid,integer,uuid,jsonb) TO authenticated;
