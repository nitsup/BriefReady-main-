# E2_14 migration notes

## Current additive migration

`migrations/20261214010000_e2_canonical_state_and_proposals.sql` adds:

- Canonical state version records, normalized state entities, evidence,
  entity links, and immutable change history.
- User-authored proposals and decisions bound to a proposal digest and base
  state version.
- Idempotency records and an authenticated project-create RPC.
- Owner-scoped RLS `SELECT` policies and caller-JWT RPCs for state reads,
  compare-and-set patches, proposal creation, and decisions.
- A canonical JSON digest helper and SHA-256 helper backed by `pgcrypto`.

This migration has **not** been applied or executed against PostgreSQL. Its SQL
syntax, RPC behavior, extension privileges, and RLS behavior remain unverified.
No database-dependent test has been represented as passing.

## Interactions, tasks, usage, and resources migration

`migrations/20261214020000_e2_interactions_tasks_usage_resources.sql` adds:

- Separate E2 conversations and persistent user/assistant messages, with
  idempotent submission and task-linked user turns.
- Durable task rows, attempts, append-only events, and transactional outbox
  records; caller-JWT APIs create tasks and replay persisted events.
- Fenced worker claim/finish/recovery functions. This migration grants no
  worker role or function access.
- Usage/reservation/provider-attempt/concurrency schemas and an explicit
  zero-budget status. Paid execution remains denied.
- E2 document metadata and extracted-block tables, owner-scoped retrieval,
  upload completion records, and a private 10 MiB Supabase Storage bucket with
  project/path-bound object policies.
- User-assertion-only scoped memory and explicitly unverified research source
  records, with selective full-text retrieval.
- User-scoped RLS `SELECT` policies and narrowly granted caller-JWT RPCs.

The migration expects Supabase Storage (`storage.buckets`, `storage.objects`,
and `storage.foldername`) to exist. It creates the bucket only if absent, then
fails rather than changing an existing bucket whose privacy, MIME list, or
10 MiB limit differs. Resolve any such conflict through the approved
development-only workflow; do not make the bucket public or broaden policies.
The worker functions are revoked from `PUBLIC`, `anon`, and `authenticated`;
they are not granted to a guessed role. A separate manual provisioning
template is at `supabase/provisioning/e2_worker_role.sql`. It creates or
validates a NOLOGIN capability role, revokes direct table/sequence/function
privileges from that role, and grants only `USAGE` on `public`, database
`CONNECT`, and execution of the four worker functions. It does not create a
login or include a password, and it has not been applied.

To establish an actual worker login, an operator must use the confirmed E2
development project's supported role-management path to create a dedicated
`LOGIN INHERIT` role with no superuser, database/role-creation, replication,
or `BYPASSRLS` privileges; give it no other role memberships, direct object
privileges, or object ownership; set its password through approved secret
management; and grant it membership in `briefready_e2_worker`. The provisioning
template rejects NOINHERIT members and login roles with direct object ACLs or
ownership. Store the connection string only in the worker runtime's secret
configuration as `E2_WORKER_DATABASE_URL`. Do not use
`service_role`, `postgres`, `authenticator`, or an Auth/JWT-backed connection.
Supabase supports custom PostgreSQL roles, but network connectivity still
depends on the project's direct-connection IPv6/IPv4 availability or an
appropriate session-mode pooler. The role and connection have not been
provisioned or verified here.

Rate-limit events and usage-accounting rows are not deleted with project task
rows. A rate event's task reference becomes null while its user/IP window data
remains; usage-accounting rows retain task UUID and attempt number without a
task foreign key. This prevents project deletion from resetting rolling rate
limits or erasing recorded provider costs. Reservation lifecycle state is
separate from provider-attempt usage state. No provider usage or concurrency
reservation is written while the approved budgets remain zero.

Task submission verifies a backend HMAC against PostgreSQL setting
`app.e2_rate_limit_hmac_key`. The API environment variable
`E2_IP_HASH_SECRET` and trusted database setting must be configured to the
same value through approved secret-management paths. Neither value is stored
in this migration. Requests fail closed if the database setting is absent or
does not match.

This migration has **not** been applied or executed. SQL syntax, storage
bucket/policy behavior, HMAC verification, caller-JWT RLS, task transitions,
and two-user isolation are unverified.

## Proposal authorship boundary

The public proposal route fixes authorship to the authenticated user, and
`e2_create_project_proposal` accepts only `author_type = 'user'`. The proposal
table and Python contract retain `model` as a representable provenance value,
but no AI proposal writer is exposed or granted. AI-authored proposals remain
blocked until a trusted worker identity and a worker-only, task/fence-bound
proposal writer can be implemented and verified. Do not weaken the user RPC
to accept a client-selected `model` author.

## Required migration order

For a fresh E2 development database, apply the existing migrations in order,
followed by the additive E2 migration:

1. `migrations/20261208094216_create_projects_and_analysis_runs.sql`
2. `migrations/20261208205605_create_project_conversations.sql`
3. `migrations/20261209001228_add_intelligence_engine.sql`
4. `migrations/20261209145500_ai_controlled_project_updates.sql`
5. `migrations/20261214010000_e2_canonical_state_and_proposals.sql`
6. `migrations/20261214020000_e2_interactions_tasks_usage_resources.sql`

Use only a migration executor explicitly authorized for the confirmed E2
development project `lltlgfbbraxdeliuupxx`. Recheck the project ref through
that executor before applying anything. Do not use production, a service-role
key, the legacy `DATABASE_URL`, or application startup to apply migrations.

The missing external capability is a verified, development-only migration
execution identity and access path. Separate unresolved prerequisites include
the restricted worker login/function grants, matching API/database HMAC
configuration, and verification of the private document bucket policies.
Until these are configured and verified, do not claim E2 worker or document
processing is operational.

## Recovery

The migration is additive; no automatic down migration is provided. If the
migration runner reports failure, first verify whether its transaction rolled
back and whether the migration checksum/history was recorded before retrying.
Do not rerun blindly.

Before any state writes are enabled, take a development-project backup and
verify the complete migration sequence, ownership policies, RPC behavior,
proposal digest binding, and two-user isolation. If a defect is found after
state data exists, prefer a forward-fix migration that preserves the audit
trail. Drop newly created objects only when the migration is confirmed
unapplied or the E2 project owner explicitly authorizes data removal after
review.

The migrations do not provision a worker identity or grant worker access.
Task execution remains blocked until a least-privilege worker identity and its
permissions are established and verified separately. Paid-provider execution
also remains blocked by the approved zero monthly budgets.
