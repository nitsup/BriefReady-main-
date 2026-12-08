CREATE TABLE public.projects (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id uuid NOT NULL DEFAULT auth.uid()
        REFERENCES auth.users (id),
    title text NOT NULL
        CONSTRAINT projects_title_nonempty CHECK (char_length(btrim(title)) > 0),
    description text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT 'draft'
        CONSTRAINT projects_status_allowed
        CHECK (status IN ('draft', 'active', 'completed', 'archived')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.analysis_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL
        REFERENCES public.projects (id) ON DELETE CASCADE,
    original_text text NOT NULL
        CONSTRAINT analysis_runs_original_text_length
        CHECK (char_length(btrim(original_text)) BETWEEN 1 AND 20000),
    preset text NOT NULL
        CONSTRAINT analysis_runs_preset_allowed
        CHECK (preset IN ('website', 'mobile_app', 'ui_ux_design', 'general')),
    result jsonb NOT NULL
        CONSTRAINT analysis_runs_result_object
        CHECK (jsonb_typeof(result) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX projects_owner_created_at_idx
    ON public.projects (owner_id, created_at DESC);

CREATE INDEX projects_owner_status_idx
    ON public.projects (owner_id, status);

CREATE INDEX analysis_runs_project_created_at_idx
    ON public.analysis_runs (project_id, created_at DESC);

CREATE FUNCTION public.set_projects_updated_at()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog
AS $function$
BEGIN
    NEW.updated_at := pg_catalog.now();
    RETURN NEW;
END;
$function$;

CREATE TRIGGER projects_set_updated_at
BEFORE UPDATE ON public.projects
FOR EACH ROW
EXECUTE FUNCTION public.set_projects_updated_at();

ALTER TABLE public.projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.analysis_runs ENABLE ROW LEVEL SECURITY;

CREATE POLICY projects_select_owner
    ON public.projects
    FOR SELECT
    TO authenticated
    USING (owner_id = (SELECT auth.uid()));

CREATE POLICY projects_insert_owner
    ON public.projects
    FOR INSERT
    TO authenticated
    WITH CHECK (owner_id = (SELECT auth.uid()));

CREATE POLICY projects_update_owner
    ON public.projects
    FOR UPDATE
    TO authenticated
    USING (owner_id = (SELECT auth.uid()))
    WITH CHECK (owner_id = (SELECT auth.uid()));

CREATE POLICY projects_delete_owner
    ON public.projects
    FOR DELETE
    TO authenticated
    USING (owner_id = (SELECT auth.uid()));

CREATE POLICY analysis_runs_select_project_owner
    ON public.analysis_runs
    FOR SELECT
    TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.projects AS project
            WHERE project.id = analysis_runs.project_id
              AND project.owner_id = (SELECT auth.uid())
        )
    );

CREATE POLICY analysis_runs_insert_project_owner
    ON public.analysis_runs
    FOR INSERT
    TO authenticated
    WITH CHECK (
        EXISTS (
            SELECT 1
            FROM public.projects AS project
            WHERE project.id = analysis_runs.project_id
              AND project.owner_id = (SELECT auth.uid())
        )
    );

CREATE POLICY analysis_runs_update_project_owner
    ON public.analysis_runs
    FOR UPDATE
    TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.projects AS project
            WHERE project.id = analysis_runs.project_id
              AND project.owner_id = (SELECT auth.uid())
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1
            FROM public.projects AS project
            WHERE project.id = analysis_runs.project_id
              AND project.owner_id = (SELECT auth.uid())
        )
    );

CREATE POLICY analysis_runs_delete_project_owner
    ON public.analysis_runs
    FOR DELETE
    TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.projects AS project
            WHERE project.id = analysis_runs.project_id
              AND project.owner_id = (SELECT auth.uid())
        )
    );

REVOKE ALL ON TABLE public.projects, public.analysis_runs
    FROM PUBLIC, anon, authenticated;

GRANT SELECT, DELETE ON TABLE public.projects TO authenticated;
GRANT INSERT (title, description, status) ON TABLE public.projects TO authenticated;
GRANT UPDATE (title, description, status) ON TABLE public.projects TO authenticated;

GRANT SELECT, DELETE ON TABLE public.analysis_runs TO authenticated;
GRANT INSERT (project_id, original_text, preset, result)
    ON TABLE public.analysis_runs TO authenticated;
GRANT UPDATE (project_id, original_text, preset, result)
    ON TABLE public.analysis_runs TO authenticated;
