# Bean AI

Bean is the ops assistant for the Navi coffee-machine platform. It's a FastAPI + [Pydantic AI](https://ai.pydantic.dev)
backend talking to **Claude (Sonnet 5 by default) via the Anthropic API**, with DeepSeek and GLM via OpenRouter as
alternatives, plus a Vue 3 chat UI. Later it will connect to the Navi MCP server
(live operations) and to crumb (the ETL/analytics warehouse). For now it has no live data and says so.

```
backend/   FastAPI app + Pydantic AI agent (uv, Python 3.13)
frontend/  Vue 3 + Vite + TypeScript chat UI (npm)
```

> The hand-written learning version of the backend is preserved in the initial commit (`60935c7`) for reference:
> `git show 60935c7:backend/src/bean_ai_backend/main.py`.

## Run it

```sh
cp backend/.env.example backend/.env   # once: then set ANTHROPIC_API_KEY and/or OPEN_ROUTER_KEY
docker compose up
```

Open http://localhost:5173. This runs Postgres, the backend (:8000) and the frontend (:5173); edits to either reload.
**Ctrl-C stops all of it.** The database is kept in a Docker volume; `docker compose down -v` erases it (and the
installed packages). The backend migrates its database with Alembic at start and won't start without it (see
[Database migrations](#database-migrations)).

**Background jobs** are off unless you ask for them: `COMPOSE_PROFILES=jobs docker compose up` also starts Temporal
(its page is http://localhost:8233) and the worker. See [Background jobs](#background-jobs).

**Login.** In staging and production oauth2-proxy logs you in and sends `X-Forwarded-User` (Zitadel `sub`) and
`X-Forwarded-Email`; the backend answers 401 to every route but `/api/health` without them. Locally the Vite dev
proxy sends them from `VITE_DEV_USER_SUB` / `VITE_DEV_USER_EMAIL` (set in `compose.yaml`). With curl, pass them yourself:
`curl -H 'X-Forwarded-User: local-dev' -H 'X-Forwarded-Email: dev@localhost' localhost:8000/api/me`.
With `OIDC_ISSUER` and `OIDC_AUDIENCE` set, the backend also requires Zitadel's signed ID token in
`Authorization: Bearer` and refuses headers that don't match it. Admins (`ADMIN_ZITADEL_IDS`, or made one by another
admin) manage who can use what at `/admin`.

Use other ports with env vars, e.g. backend on 8010 and UI on 5197:

```sh
uv run uvicorn bean_ai_backend.main:app --reload --app-dir src --port 8010
VITE_API_TARGET=http://localhost:8010 VITE_PORT=5197 npm run dev
```

**No API key?** `npm run mock` starts a fake backend on :8010 that streams canned replies (with a table and code;
include the word "error" in a message to see the error state). Point the UI at it with `VITE_API_TARGET`.

## Containers

| Image                                      | Built from            | Serves                                                         |
| ------------------------------------------ | --------------------- | -------------------------------------------------------------- |
| `ghcr.io/daniel-grinevich/bean-ai-backend`  | `backend/Dockerfile`  | uvicorn on **:8000** as non-root uid 10001; health at `/api/health` |
| `ghcr.io/daniel-grinevich/bean-ai-frontend` | `frontend/Dockerfile` | nginx on **:80**: the static build, SPA fallback, `/api` proxied to `BACKEND_URL` |

```sh
docker build -t ghcr.io/daniel-grinevich/bean-ai-backend:dev backend
docker build -t ghcr.io/daniel-grinevich/bean-ai-frontend:dev frontend

docker network create bean
docker run -d --network bean --network-alias bean-backend \
  -e DATABASE_URL=postgresql://bean:bean@host.docker.internal:5432/bean \
  -e ANTHROPIC_API_KEY=... -e OPEN_ROUTER_KEY=... \
  ghcr.io/daniel-grinevich/bean-ai-backend:dev
docker run -d --network bean -p 8080:80 ghcr.io/daniel-grinevich/bean-ai-frontend:dev   # http://localhost:8080
```

- Backend env: `ANTHROPIC_API_KEY` / `OPEN_ROUTER_KEY` (each enables that provider's models), `MODELS_FILE` and
  `AGENT_MODEL` (optional). No `.env` is baked into the image; `models.yaml` is, at `/app/models.yaml`.
- Frontend env: `BACKEND_URL` (default `http://bean-backend:8000`, **no trailing slash**), rendered into the nginx
  config at start. nginx resolves that host when it starts, so the backend Service/DNS name must exist.
  Proxy buffering is off for `/api` so streamed replies arrive live. `/healthz` is a cheap liveness check.
- Users and conversations are in Postgres (`DATABASE_URL`). Migrations (Alembic, `/app/alembic`) run at start under
  an advisory lock, so several replicas can start at once.

## Configuration

| Variable            | Where    | Default                     | Notes                                                       |
| ------------------- | -------- | --------------------------- | ----------------------------------------------------------- |
| `DATABASE_URL`      | backend  | (none, required)            | bean's Postgres. The server won't start without it.         |
| `ANTHROPIC_API_KEY` | backend  | (none)                      | Enables the Claude models (`provider: anthropic`).          |
| `OPEN_ROUTER_KEY`   | backend  | (none)                      | Enables the OpenRouter models (`provider: openrouter`).     |
| `MODELS_FILE`       | backend  | `models.yaml` (working dir) | The model list. In the image: `/app/models.yaml`.           |
| `AGENT_MODEL`       | backend  | (unset)                     | Overrides `default` in the models file; must be in the list. |
| `DEFAULT_AGENT`     | backend  | (unset)                     | Overrides `default` in the agents file; must be in the list. |
| `CORS_ORIGINS`      | backend  | `["http://localhost:5173"]` | Only needed when not using a proxy.                         |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | backend | (unset)            | Trace collector (Phoenix), OTLP/HTTP. Unset: no traces, one startup warning. |
| `PHOENIX_URL`       | backend  | (unset)                     | Phoenix's base URL, for the prompt sync.                    |
| `PHOENIX_API_KEY`   | backend  | (unset)                     | Sent as `Authorization: Bearer`; needed when Phoenix has auth on. |
| `ENVIRONMENT`       | backend  | `local`                     | `local`, `staging` or `production`; tags every trace and names the prompt tag. |
| `ADMIN_ZITADEL_IDS` | backend  | `[]`                        | JSON list of Zitadel ids that are always admins.            |
| `OIDC_ISSUER` / `OIDC_AUDIENCE` | backend | (unset)          | Check the login token: Zitadel's URL and oauth2-proxy's client id. Set both or neither. |
| `TIMEZONE`          | backend  | `UTC`                       | Where the users are: what "until Friday" means, and when nightly jobs run. |
| `TEMPORAL_ADDRESS`  | backend  | (unset)                     | Temporal's `host:port`. Unset: no background jobs, one startup warning. |
| `TEMPORAL_NAMESPACE` / `TEMPORAL_TASK_QUEUE` | backend | `bean` | The namespace has to exist.                              |
| `VITE_API_TARGET`   | frontend | `http://localhost:8000`     | Dev proxy target for `/api`.                                |
| `VITE_PORT`         | frontend | `5173`                      | Dev server port.                                            |
| `VITE_DEV_USER_SUB` / `VITE_DEV_USER_EMAIL` | frontend | (unset) | Dev proxy only: the login headers it sends. Unset: 401s. |

The server starts (and `/api/health` works) with no keys; a chat with a model whose key is missing gets an `error`
event naming the variable to set.

### Models (`backend/models.yaml`)

The models Bean offers live in [`backend/models.yaml`](backend/models.yaml), validated at startup (an unknown
provider, a duplicate id, or a default that isn't an enabled model stops the server with a clear error). It holds
no secrets: the key for each provider comes from its env var above. To change the list in a cluster, mount a
ConfigMap over `/app/models.yaml` (or point `MODELS_FILE` at it); no rebuild needed.

| id                                  | Label           | Provider   |
| ----------------------------------- | --------------- | ---------- |
| `claude-sonnet-5` (**default**)     | Claude Sonnet 5 | anthropic  |
| `claude-opus-5-5`                   | Claude Opus 5.5 | anthropic  |
| `deepseek/deepseek-v4.1-flash-1017` | DeepSeek        | openrouter |
| `z-ai/glm-5.3`                      | GLM 5.3         | openrouter |

Each entry has `id`, `label`, `provider` (`anthropic` | `openrouter`), `model` (the provider's model name),
`context_tokens` (what the prompt and the reply may take together; long chats are summarized to fit, and a model
without it gets 24,576),
`enabled` (default `true`) and `settings` (Pydantic AI model settings, e.g. `{max_tokens: 8192}`). The UI's model
picker (under the composer) lists them, greying out ones whose key isn't set.

### Plugins (`backend/plugins/`)

A plugin connects bean to one service. It's a folder with two files: `plugin.yaml` and `SKILL.md` (how to use the
service well, which the model reads first). Every agent reaches all of them through three tools: `load_skill`,
`find_actions` and `call`.

| `plugin.yaml`  | Notes                                                                                     |
| -------------- | ----------------------------------------------------------------------------------------- |
| `name`         | Same as the folder, and as the connection people are granted.                             |
| `description`  | One short line. It's in the prompt of everyone who has the plugin.                        |
| `type`         | `openapi`: the service has an OpenAPI 3 or Swagger 2 list.                                |
| `url`          | A setting and an optional path, like `${FORGEJO_URL}/git`. Never the address itself.       |
| `auth`         | `none`, `shared` (bean's own login, for people with `control` only) or `per_user` (can't be used yet). |
| `token`, `token_type` | With `shared`: the setting that holds the token, and `Bearer` (default) or `token`. |
| `api_list`     | Where the list is. Default `/openapi.json`.                                               |
| `read_actions` | The only actions that run. Check each one yourself: the service's word doesn't count.     |

A broken plugin stops the server with a message that names it. A missing setting only makes that plugin unavailable,
with a warning at startup. Someone who doesn't have a plugin gets the same answers as if it didn't exist.

### Tracing

The backend traces every agent run, model call and tool call, plus HTTP requests (not `/api/health`), and
sends them over OTLP/HTTP to a self-hosted [Arize Phoenix](https://arize.com/docs/phoenix). Prompts,
instructions, model outputs and tool arguments/results are included, so the traces stay on our network.
Pydantic AI's own spans are converted to OpenInference by `openinference-instrumentation-pydantic-ai`, which is
what Phoenix reads (see Phoenix's
[Pydantic AI tracing guide](https://arize.com/docs/phoenix/integrations/python/pydantic/pydantic-tracing)).

| Variable                      | Example                 | Notes                                                       |
| ----------------------------- | ----------------------- | ----------------------------------------------------------- |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://localhost:6006` | Phoenix's base URL; `/v1/traces` is appended. Unset: tracing off. |
| `PHOENIX_API_KEY`             | (secret)                | Only when Phoenix has auth on. Without it, exports fail with 401. |
| `ENVIRONMENT`                 | `local`                 | Picks the Phoenix project `bean-<ENVIRONMENT>`; also tags every trace. |

Traces land in the Phoenix project `bean-<ENVIRONMENT>` (`bean-local`, `bean-staging`, `bean-production`), set by
the `openinference.project.name` resource attribute; Phoenix creates it on the first trace. Tracing fails open: unset, the server runs and warns once at startup.
If Phoenix is down, chats still work; the export retries in a background thread and logs
`Failed to export spans batch ...`.

Run Phoenix locally (UI at http://localhost:6006; auth and Phoenix's usage telemetry off for local use):

```sh
docker run --rm -p 6006:6006 -e PHOENIX_ENABLE_AUTH=false -e PHOENIX_TELEMETRY_ENABLED=false \
  arizephoenix/phoenix:version-21.0.0
# then, in backend/.env:
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:6006
```

Phoenix 21 turns authentication on by default; a deployed Phoenix needs an API key in `PHOENIX_API_KEY`.

### Prompts in Phoenix

Git is the source of truth for each agent's instructions (`agents/instructions/<id>.md`), and the app only ever
reads those files. `prompt_sync` copies them to Phoenix, so they can be viewed, compared and tried in its
playground: each agent becomes the Phoenix prompt `<id>`, and the version tagged `<ENVIRONMENT>` is the one that
environment runs. A sync adds a version and moves the tag only when the file's text or the default model changed.

```sh
cd backend
PHOENIX_URL=http://localhost:6006 uv run python -m bean_ai_backend.agents.prompt_sync
```

| Variable          | Example                 | Notes                                                    |
| ----------------- | ----------------------- | -------------------------------------------------------- |
| `PHOENIX_URL`     | `http://localhost:6006` | Phoenix's base URL. Unset: the sync exits 1.             |
| `PHOENIX_API_KEY` | (secret)                | Same key as for tracing; needed when Phoenix has auth on. |
| `ENVIRONMENT`     | `local`                 | The tag the synced versions get.                         |

The sync fails closed: if any agent can't be synced it logs which and why, and exits 1. A version improved in the
playground goes back into the `.md` file by hand, through review like any other change.

## Background jobs

`python -m bean_ai_backend.worker` runs them, from the same image as the server. It needs `TEMPORAL_ADDRESS`,
`DATABASE_URL` and `VLLM_URL`, makes its own schedules in Temporal when it starts, and needs no port.

**`tidy-memories`**, every night at 03:30 (`TIMEZONE`): for each person with new facts, the local model suggests which
facts say the same or are out of date, and code checks the answer before anything changes. The replaced facts are kept
as history, and the Memory page can undo a merge. It only uses the local model that is running; otherwise it
skips, and the run shows as failed in Temporal with the reason. Temporal gets ids and counts, never text.

To run it now: `docker compose exec temporal temporal schedule trigger --schedule-id tidy-memories --namespace bean`.

## Database migrations

The schema is defined twice and the tests keep the two equal: the ORM models (`backend/src/bean_ai_backend/models/`)
and the Alembic revisions (`backend/alembic/versions/`). At start the server runs `core/migrate.py`: one transaction,
under an advisory lock, up to `head`. Any failure rolls the whole thing back and stops the server.

To add a migration, with `docker compose up` running:

1. Add or change the model, e.g. `models/gpu_lock.py`, and import it in `models/__init__.py`. Alembic only sees
   models imported there.
2. Generate the revision, giving it the next number:
   `docker compose exec backend uv run --frozen alembic revision --autogenerate --rev-id 0002 -m "gpu locks"` writes
   `alembic/versions/0002_gpu_locks.py`.
3. Read it before running it. Autogenerate writes new tables in full, but it doesn't notice a CHECK constraint or a
   partial index's `WHERE` being added or changed on an existing table; write those by hand. Name every constraint
   and index explicitly (`name="gpu_locks_..."`), as the models do.
4. Restart the backend to apply it (`docker compose restart backend`), then
   `docker compose exec backend uv run --frozen alembic check` must print "No new upgrade operations detected."
5. `uv run pytest`, from `backend/`. `tests/test_migrations.py` builds the schema from the revisions and from the models and compares
   every column, constraint (CHECKs included) and index.

Never edit a revision that has run somewhere; add another. Downgrades aren't used, and the baseline's raises.

To migrate without starting the server: `uv run python -m bean_ai_backend.core.migrate`.

## API

| Method   | Path                        | Notes                                                                     |
| -------- | --------------------------- | ------------------------------------------------------------------------- |
| `GET`    | `/api/health`               | `{"status": "ok", "model": "<default model id>"}`                         |
| `GET`    | `/api/models`               | `{default, models: [{id, label, provider, available}]}`; `available` = key set. |
| `GET`    | `/api/agents`               | `{default, agents: [{id, description}]}` from `agents.yaml`.            |
| `POST`   | `/api/chat`                 | Body `{"message", "conversation_id"?, "model"?, "agent"?}`. Streams SSE (see below). Unknown `model` or `agent` → 422. |
| `GET`    | `/api/conversations`        | `[{id, title, updated_at, message_count}]`, newest first.                 |
| `GET`    | `/api/conversations/{id}`   | `{id, title, updated_at, messages: [{role, content, model}]}`, or 404.    |
| `DELETE` | `/api/conversations/{id}`   | 204, or 404.                                                              |

`POST /api/chat` streams server-sent events: `start` `{"conversation_id", "model"}`, then `delta` `{"text"}` for each
chunk, then `done` `{}`. Failures arrive as `error` `{"message"}`. Leave out `conversation_id` to start a new
conversation. History is kept in Postgres. Only completed turns are saved, so a reply
stopped mid-stream isn't remembered.

## Where things live

**Backend** (`backend/src/bean_ai_backend/`), one folder per layer. Services are grouped by feature: what bean
*does* goes in `services/<feature>/`, what bean *talks to* goes in `lib/<system>/`.

```
worker.py           the other process: runs the background jobs (Temporal)
main.py             creates the app, CORS, includes the routers, sets up tracing; nothing else
core/               what every layer shares
  config.py         settings from env vars / backend/.env, and the loaded model and agent registries
  auth.py           the logged-in user from oauth2-proxy's headers: current_user / CurrentUserDep (401 without)
  connections.py    clients for outside systems (lib/), opened once at start; add new ones here
  constants.py      pool sizes, the migration lock, the naming convention
  database.py       Base (the ORM's), the engine (opened in main's lifespan), SessionsDep
  migrate.py        at start: `alembic upgrade head`, in one transaction under a lock
  observability.py  setup_tracing(): OTLP traces of agent runs (OpenInference, for Phoenix) and HTTP requests
routers/            HTTP only: read the request, call a service, return a schema
  health.py         GET /api/health (the only route that needs no login)
  users.py          GET /api/me: who bean thinks is logged in
  agents.py         GET /api/agents, GET /api/models
  conversations.py  GET/DELETE /api/conversations...
  chat.py           POST /api/chat; formats the service's events as SSE
schemas/            request and response shapes, one file per router
models/             database tables (SQLAlchemy), one file per table; __init__.py imports them all (Alembic reads it)
services/           bean's own logic and rules
  users.py          upsert from the login headers, the Forgejo username
  chat/             chatting with an agent
    turns.py        runs a turn: picks the agent, streams deltas, records the completed turn
    conversations.py  conversations in Postgres, per user (Pydantic AI history + display messages)
  memory/           what bean remembers about people
    memories.py     read, save, forget, undo
    history.py      the earlier wordings of a fact
    learning.py     finds facts in a message, after the reply
    tidying.py      merges facts at night; tidy_workflow.py and tidy_activities.py run it
  apps/             everything behind Senior Dev Daniel's app tools
    catalog.py      the app platform's catalog contract: name rules, templates, entry JSON
    requests.py     who asked for which app (the catalog PR), recorded by tools
    pull_requests.py  PRs bean-bot opened on someone's behalf, recorded by tools
  plugins/          what one person can do with the plugins: who may use which, search, answer size
lib/                connections to outside systems; knows nothing about bean's rules
  temporal/         connects to Temporal, keeps schedules, keeps people's text out of its errors
  vllm/             the client that controls the vLLM server
  forgejo/          Forgejo API client and the live permission checks
  plugins/          loads backend/plugins/; a Source per kind of service (OpenApiSource)
  code_repos/       repositories agents read, behind one RepoSource protocol
    base.py         RepoSource, RepoError, repo_path() (the path rules every source applies)
    local.py        LocalRepoSource: a checkout on this machine
    forgejo.py      ForgejoRepoSource: a repo pinned to a commit, read through Forgejo
agents/             models, agents and their capabilities
  llms.py           loads and validates models.yaml; maps each provider to its key env var
  agents.yaml       the agent list (one Pydantic AI AgentSpec per agent)
  registry.py       loads and validates agents.yaml
  instructions/     system instructions, one <agent id>.md per agent
  factory.py        build_model() (provider -> AnthropicModel or OpenRouterModel), one cached agent per (agent, model)
  deps.py           AgentDeps: what each run brings (user, sessions, repository), passed as `deps=` per chat turn
  errors.py         AgentUnavailable: an agent can't run (missing key, no repository); shown to the user
  prompt_sync.py    copies agents/instructions/*.md to Phoenix prompts, tagged by ENVIRONMENT (run on deploy)
  tools/            our capabilities; CAPABILITY_TYPES in __init__.py lists the ones agents.yaml can name
    engineering.py  RepoFiles: the read_repo_file tool over the run's repository (deps.repo)
    apps.py         AppPlatform: Senior Dev Daniel's app tools
    plugins.py      load_skill, find_actions and call, for every agent
```

`lib/` never imports from the other folders, and only `main.py` imports `routers/`.

Routers return schemas, never a service's internal dataclasses. Agents are defined in `backend/src/bean_ai_backend/agents/agents.yaml`
(a description plus a list of capabilities); each agent's instructions live in
`agents/instructions/<id>.md`. To add tools, write them in a `FunctionToolset`, wrap it in an
`AbstractCapability` subclass (see `RepoFiles`), add the class to `CAPABILITY_TYPES`, and name it under an agent's
`capabilities`. The OpenAPI schema is pinned by
`tests/snapshots/openapi.json` (`tests/test_openapi.py`); regenerate it when the API changes on purpose.
Outside the package, `backend/alembic/` holds the migrations and `backend/alembic.ini` points at it.

**Frontend** (`frontend/src/`)

| Concern                        | Library                                                                      | Where                                          |
| ------------------------------ | ---------------------------------------------------------------------------- | ---------------------------------------------- |
| Styling                        | Tailwind CSS v4 (`@tailwindcss/vite`)                                        | `style.css`                                    |
| Components                     | [shadcn-vue](https://shadcn-vue.com) (reka-ui); add more with `npx shadcn-vue@latest add <name>` | `components/ui/` (generated), `components.json` |
| Routing                        | vue-router: `/` and `/c/:conversationId`                                     | `router.ts`                                    |
| Server state                   | `@tanstack/vue-query` (conversations, health, send/delete mutations; the stream writes into the cache) | `queries.ts`, `api.ts`                         |
| Client/UI state                | Pinia (current conversation, stream, sidebar, theme, drafts)                 | `stores/`                                      |
| Composer + settings forms      | `@tanstack/vue-form` + zod (`zod/mini`)                                      | `components/chat/ChatComposer.vue`, `components/SettingsDialog.vue` |
| Message list                   | `@tanstack/vue-virtual`                                                      | `components/chat/MessageList.vue`              |
| Tables in replies              | `@tanstack/vue-table` (markdown tables and ```json row arrays → sortable table) | `components/DataTable.vue`, `lib/markdown.ts`  |
| Keyboard shortcuts             | `@tanstack/vue-hotkeys`                                                      | `App.vue`, `ChatComposer.vue`                  |
| Stream render throttle, draft debounce | `@tanstack/vue-pacer`                                                | `MarkdownContent.vue`, `ChatComposer.vue`      |
| Markdown + code highlighting   | markdown-it + Shiki (lazy-loaded)                                            | `lib/markdown.ts`                              |
| Toasts                         | vue-sonner (shadcn `sonner`)                                                 | `App.vue`                                      |

Shortcuts: <kbd>Enter</kbd> send, <kbd>Shift</kbd>+<kbd>Enter</kbd> newline, <kbd>Esc</kbd> stop streaming,
<kbd>⌘/Ctrl</kbd>+<kbd>K</kbd> new chat, <kbd>/</kbd> focus the composer, <kbd>⌘/Ctrl</kbd>+<kbd>B</kbd> toggle the
sidebar. Settings can switch sending to <kbd>⌘/Ctrl</kbd>+<kbd>Enter</kbd>.

### Frontend scripts

| Script                  | What it does                          |
| ----------------------- | ------------------------------------- |
| `npm run dev`           | Vite dev server                       |
| `npm run build`         | Type-check (vue-tsc) + production build |
| `npm run type-check`    | vue-tsc only                          |
| `npm run lint` / `lint:fix` | ESLint (flat config, Vue + TS)    |
| `npm run format` / `format:check` | Prettier                    |
| `npm run mock`          | Fake SSE backend on :8010             |
| `npm run preview`       | Serve the production build            |

## Deploying

Deploys are tag-driven (`.github/workflows/`). Tag a commit that is already on `production`; any other commit is
refused. Each deploy builds `ghcr.io/daniel-grinevich/bean-ai-backend` and `bean-ai-frontend` (linux/arm64), pushes
them to GHCR, then commits `deploy bean <env>: <sha|version>` to
[rainbow-road](https://github.com/daniel-grinevich/rainbow-road).

| Tag                | Example            | Image tags pushed                                | rainbow-road change                                                                | ArgoCD      |
| ------------------ | ------------------ | ------------------------------------------------ | ---------------------------------------------------------------------------------- | ----------- |
| `staging` (moving) | `staging`          | `staging-latest`, `staging-<sha7>`               | `staging/bean/kustomization.yaml`: `navi.dev/deployed-sha: "<sha7>"`               | auto-sync   |
| `vX.Y.Z`           | `v0.2.0`           | `X.Y.Z`, the tag name, `prod-latest`             | `production/bean/kustomization.yaml`: both `newTag`s set to `X.Y.Z`                | manual Sync |

**Staging** has no versions: it deploys whatever commit the single `staging` tag points at (move it with a force-push).
It always runs `staging-latest`; its `newTag` never changes. To roll the pods onto the fresh image, CI rewrites
the pod-template annotation `navi.dev/deployed-sha` in the staging overlay (any one-line
`navi.dev/deployed-sha: <value>` entry, e.g. in a Deployment patch or `commonAnnotations`). The changed spec makes
ArgoCD roll the Deployments, and `imagePullPolicy: Always` pulls the new `staging-latest`. `staging-<sha7>` is
pushed only for traceability. If the overlay has no such annotation, the deploy fails rather than
silently not rolling. **Production** is pinned to the version tag.

```sh
git switch production && git pull
git tag -f staging && git push -f origin staging               # staging (moves the tag)
git tag v0.2.0 && git push origin v0.2.0                       # production (then Sync in ArgoCD)
```

CI (lint, format check, type-check/build, backend install + import + tests when `backend/tests/` exists, and a
no-push Docker build of both images) runs on every PR and push to `production`. The manifest commit needs the
`RAINBOW_ROAD_PAT` repo secret (contents: write on rainbow-road).
