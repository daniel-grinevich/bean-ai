-- What bean-bot did in Forgejo on someone's behalf.
--
-- Both tables share one lifecycle: the row is inserted as 'opening' and committed *before* the
-- Forgejo call, so a crash mid-call still leaves a trace. Then 'open' (PR number and URL set) or
-- 'failed' (error set). Later 'merged' or 'closed', from a refresh against Forgejo.
-- Audit rows keep their user (on delete restrict).

create table app_requests (
  id                uuid primary key default gen_random_uuid(),
  user_id           uuid not null references users(id) on delete restrict,
  conversation_id   uuid references conversations(id) on delete set null,
  -- The reconciler's name_re (rainbow-road app-platform/platform/reconciler/reconcile.sh).
  -- Reserved names are checked there, not here.
  name              text not null check (name ~ '^[a-z]([a-z0-9-]{0,28}[a-z0-9])?$'),
  template          text not null check (template in ('template-static', 'template-dynamic', 'template-tanstack')),
  description       text not null,
  status            text not null check (status in ('opening', 'failed', 'open', 'merged', 'closed')),
  -- The PR adding apps/<name>.json to Forgejo apps/catalog.
  catalog_pr_number integer check (catalog_pr_number > 0),
  catalog_pr_url    text,
  error             text,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now(),
  check ((status in ('open', 'merged', 'closed')) = (catalog_pr_number is not null and catalog_pr_url is not null)),
  check ((status = 'failed') = (error is not null))
);
-- One live request per name; a failed or closed one doesn't block asking again.
create unique index app_requests_live_name on app_requests (name)
  where status <> 'failed' and status <> 'closed';
create index app_requests_user on app_requests (user_id, created_at desc);

-- PRs bean-bot opened on code repos (apps/<name> and others). Catalog PRs live on app_requests.
create table agent_pull_requests (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid not null references users(id) on delete restrict,
  conversation_id uuid references conversations(id) on delete set null,
  app_request_id  uuid references app_requests(id) on delete set null,
  repo_owner      text not null check (repo_owner <> ''),
  repo_name       text not null check (repo_name <> ''),
  head_branch     text not null check (head_branch <> ''),
  base_branch     text not null default 'main' check (base_branch <> ''),
  pr_number       integer check (pr_number > 0),
  pr_url          text,
  status          text not null check (status in ('opening', 'failed', 'open', 'merged', 'closed')),
  error           text,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  unique (repo_owner, repo_name, pr_number),
  check ((status in ('open', 'merged', 'closed')) = (pr_number is not null and pr_url is not null)),
  check ((status = 'failed') = (error is not null))
);
create index agent_pull_requests_user on agent_pull_requests (user_id, created_at desc);
