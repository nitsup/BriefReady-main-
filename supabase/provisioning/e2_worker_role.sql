-- Manual provisioning template for the E2 worker capability role.
-- Confirm this is the E2 development project and apply both E2 migrations first.
-- This creates no login and contains no credentials; see E2_14_MIGRATION_NOTES.md.

BEGIN;

DO $provision$
BEGIN
    IF EXISTS (
        SELECT 1
          FROM pg_catalog.pg_roles
         WHERE rolname = 'briefready_e2_worker'
           AND (
               rolcanlogin
               OR rolsuper
               OR rolcreatedb
               OR rolcreaterole
               OR rolreplication
               OR rolbypassrls
               OR NOT rolinherit
           )
    ) THEN
        RAISE EXCEPTION
            'Existing briefready_e2_worker role has unsafe attributes.';
    END IF;

    IF NOT EXISTS (
        SELECT 1
          FROM pg_catalog.pg_roles
         WHERE rolname = 'briefready_e2_worker'
    ) THEN
        CREATE ROLE briefready_e2_worker
            NOLOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS;
    END IF;

    IF EXISTS (
        SELECT 1
          FROM pg_catalog.pg_auth_members AS membership
         WHERE membership.member = 'briefready_e2_worker'::regrole
    ) THEN
        RAISE EXCEPTION
            'The worker capability role must not inherit other roles.';
    END IF;

    IF EXISTS (
        SELECT 1
          FROM pg_catalog.pg_auth_members AS membership
          JOIN pg_catalog.pg_roles AS member_role
            ON member_role.oid = membership.member
         WHERE membership.roleid = 'briefready_e2_worker'::regrole
           AND (
               NOT member_role.rolcanlogin
               OR NOT member_role.rolinherit
               OR member_role.rolsuper
               OR member_role.rolcreatedb
               OR member_role.rolcreaterole
               OR member_role.rolreplication
               OR member_role.rolbypassrls
               OR member_role.rolname IN (
                   'postgres', 'supabase_admin', 'authenticator',
                   'anon', 'authenticated', 'service_role'
               )
               OR EXISTS (
                   SELECT 1
                     FROM pg_catalog.pg_auth_members AS other_membership
                    WHERE other_membership.member = member_role.oid
                      AND other_membership.roleid
                          <> 'briefready_e2_worker'::regrole
               )
           )
    ) THEN
        RAISE EXCEPTION
            'Worker members must be dedicated INHERIT, non-privileged login roles.';
    END IF;

    IF EXISTS (
        SELECT 1
          FROM pg_catalog.pg_auth_members AS membership
          JOIN pg_catalog.pg_roles AS member_role
            ON member_role.oid = membership.member
         WHERE membership.roleid = 'briefready_e2_worker'::regrole
           AND (
               EXISTS (
                   SELECT 1
                     FROM pg_catalog.pg_class AS object
                    WHERE object.relowner = member_role.oid
                       OR EXISTS (
                           SELECT 1
                             FROM pg_catalog.aclexplode(
                                 COALESCE(
                                     object.relacl,
                                     '{}'::pg_catalog.aclitem[]
                                 )
                             ) AS privilege
                            WHERE privilege.grantee = member_role.oid
                       )
               )
               OR EXISTS (
                   SELECT 1
                     FROM pg_catalog.pg_attribute AS column_acl
                     CROSS JOIN LATERAL pg_catalog.aclexplode(
                         COALESCE(
                             column_acl.attacl,
                             '{}'::pg_catalog.aclitem[]
                         )
                     ) AS privilege
                    WHERE column_acl.attnum > 0
                      AND privilege.grantee = member_role.oid
               )
               OR EXISTS (
                   SELECT 1
                     FROM pg_catalog.pg_proc AS routine
                    WHERE routine.proowner = member_role.oid
                       OR EXISTS (
                           SELECT 1
                             FROM pg_catalog.aclexplode(
                                 COALESCE(
                                     routine.proacl,
                                     '{}'::pg_catalog.aclitem[]
                                 )
                             ) AS privilege
                            WHERE privilege.grantee = member_role.oid
                       )
               )
               OR EXISTS (
                   SELECT 1
                     FROM pg_catalog.pg_namespace AS object
                    WHERE object.nspowner = member_role.oid
                       OR EXISTS (
                           SELECT 1
                             FROM pg_catalog.aclexplode(
                                 COALESCE(
                                     object.nspacl,
                                     '{}'::pg_catalog.aclitem[]
                                 )
                             ) AS privilege
                            WHERE privilege.grantee = member_role.oid
                       )
               )
               OR EXISTS (
                   SELECT 1
                     FROM pg_catalog.pg_type AS object
                    WHERE object.typowner = member_role.oid
                       OR EXISTS (
                           SELECT 1
                             FROM pg_catalog.aclexplode(
                                 COALESCE(
                                     object.typacl,
                                     '{}'::pg_catalog.aclitem[]
                                 )
                             ) AS privilege
                            WHERE privilege.grantee = member_role.oid
                       )
               )
               OR EXISTS (
                   SELECT 1
                     FROM pg_catalog.pg_database AS object
                    WHERE object.datdba = member_role.oid
                       OR EXISTS (
                           SELECT 1
                             FROM pg_catalog.aclexplode(
                                 COALESCE(
                                     object.datacl,
                                     '{}'::pg_catalog.aclitem[]
                                 )
                             ) AS privilege
                            WHERE privilege.grantee = member_role.oid
                       )
               )
               OR EXISTS (
                   SELECT 1
                     FROM pg_catalog.pg_default_acl AS object
                    WHERE object.defaclrole = member_role.oid
                       OR EXISTS (
                           SELECT 1
                             FROM pg_catalog.aclexplode(
                                 COALESCE(
                                     object.defaclacl,
                                     '{}'::pg_catalog.aclitem[]
                                 )
                             ) AS privilege
                            WHERE privilege.grantee = member_role.oid
                       )
               )
           )
    ) THEN
        RAISE EXCEPTION
            'Worker login roles must not own objects or have direct object privileges.';
    END IF;
END;
$provision$;

REVOKE ALL PRIVILEGES ON SCHEMA public FROM briefready_e2_worker;
GRANT USAGE ON SCHEMA public TO briefready_e2_worker;
REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public
    FROM briefready_e2_worker;
REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public
    FROM briefready_e2_worker;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public
    FROM briefready_e2_worker;

DO $connect$
BEGIN
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO briefready_e2_worker',
        current_database()
    );
END;
$connect$;

REVOKE ALL ON FUNCTION public.e2_worker_assert_identity()
    FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.e2_worker_claim_task(uuid, integer)
    FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.e2_worker_reserve_usage(
    uuid, integer, numeric, timestamptz
) FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.e2_worker_finish_task(
    uuid, uuid, bigint, text, text, text, text, boolean
) FROM PUBLIC, anon, authenticated, service_role;

GRANT EXECUTE ON FUNCTION public.e2_worker_assert_identity()
    TO briefready_e2_worker;
GRANT EXECUTE ON FUNCTION public.e2_worker_claim_task(uuid, integer)
    TO briefready_e2_worker;
GRANT EXECUTE ON FUNCTION public.e2_worker_reserve_usage(
    uuid, integer, numeric, timestamptz
) TO briefready_e2_worker;
GRANT EXECUTE ON FUNCTION public.e2_worker_finish_task(
    uuid, uuid, bigint, text, text, text, text, boolean
) TO briefready_e2_worker;

COMMIT;
