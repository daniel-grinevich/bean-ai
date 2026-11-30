-- Who is logged in (from oauth2-proxy's X-Forwarded-User / X-Forwarded-Email), and their chats.

create table users (
  id               uuid primary key default gen_random_uuid(),
  -- Zitadel's `sub`, the same for this person in every Zitadel app (bean, Forgejo, Phoenix).
  zitadel_sub      text not null unique check (zitadel_sub <> ''),
  -- Updated from the header on every request, so a change in Zitadel shows up here.
  email            text not null check (email <> ''),
  -- Null until a tool resolves it (Forgejo `apps` org member with this email).
  forgejo_username text check (forgejo_username ~ '^[A-Za-z0-9._-]+$'),
  created_at       timestamptz not null default now(),
  last_seen_at     timestamptz not null default now()
);
-- Forgejo usernames are unique case-insensitively, so two bean users can't map to one account.
create unique index users_forgejo_username_key on users (lower(forgejo_username));

create table conversations (
  id            uuid primary key default gen_random_uuid(),
  user_id       uuid not null references users(id) on delete cascade,
  title         text not null,
  -- Pydantic AI's message history (ModelMessagesTypeAdapter JSON): what the agent needs to continue.
  model_history jsonb not null default '[]',
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);
create index conversations_user_updated on conversations (user_id, updated_at desc);

-- What the UI shows: just the user/assistant text, in order.
create table messages (
  id              uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references conversations(id) on delete cascade,
  position        integer not null check (position >= 0),
  role            text not null check (role in ('user', 'assistant')),
  content         text not null,
  -- Which model id answered: set on assistant messages, never on user messages.
  model           text,
  created_at      timestamptz not null default now(),
  unique (conversation_id, position),
  check ((role = 'assistant') = (model is not null))
);
