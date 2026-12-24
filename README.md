# Atlas

Atlas is a privacy-focused personal productivity agent for managing communication and schedules
through natural conversation.

---

## Current integrations

- **Telegram:** messaging with the agent, conversational follow-ups, approval actions, and proactive
  notifications
- **Gmail:** Google account connection, email drafting, inbox management, and important-email
  notifications
- **Google Calendar:** calendar lookup and creating, updating, or deleting events

> Integration implementation is in progress.

## Technical foundation

- FastAPI service with generated OpenAPI documentation
- Separate API, worker, and scheduler process entry points
- SQLAlchemy and Alembic database foundation
- Locked Python dependency management with uv
- Local Docker Compose stack with Postgres, Caddy, and optional llama.cpp
- Production Compose configuration for an EC2 host and Supabase Postgres
- Commands for formatting, linting, strict type checking, and focused test suites
- GitHub Actions CI for quality checks, migrations, tests, and secret scanning
- Isolated container build and smoke validation
- ECR image publishing and EC2 deployment automation
- Telegram-verified notification settings with expiring login requests and shared portal sessions
- Admin-approved Telegram access requests with idempotent Approve/Deny actions
- Incremental Google OAuth for Gmail and Calendar with encrypted refresh-token storage

---

## Prerequisites

Required for local development:

- Git
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Docker Desktop for macOS](https://docs.docker.com/desktop/setup/install/mac-install/) or
  [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/)
- `curl`, which is used by the container smoke check

uv manages Python 3.13 and the virtual environment, so a separate `pip` installation is unnecessary.

Deployment additionally requires:

- [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)
- AWS credentials with STS and ECR access
- SSH and SCP access to the EC2 host
- Docker with Compose on EC2

### Install uv on macOS

Using Homebrew:

```bash
brew install uv
```

Or use uv's official installer:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

---

## Local setup

Clone the repository and synchronize the locked environment:

```bash
git clone <repository-url> Atlas
cd Atlas
uv python install 3.13
uv sync --locked
```

Activate the environment if you want to call `atlas` directly:

```bash
source .venv/bin/activate
atlas --help
```

Without activation, prefix commands with `uv run`:

```bash
uv run atlas run lint
```

VS Code is configured to discover `.venv` and use uv instead of invoking `pip`.

---

## Local configuration

Docker Compose has development defaults, so `.env` is optional for the current scaffold. Create one
when overriding these values:

```bash
cp .env.example .env
```

```dotenv
ATLAS_POSTGRES_PASSWORD=atlas
ATLAS_HTTP_PORT=8080
ATLAS_MODEL_FILE=model.gguf
ATLAS_MODEL_CONTEXT_SIZE=4096
ATLAS_LLAMA_CPP_IMAGE=ghcr.io/ggml-org/llama.cpp:server-b10524
```

`.env` files and model weights are ignored by Git. Never commit secrets, OAuth credentials, tokens,
or private user data.

Set `ATLAS_MODEL_ROUTING_ENABLED=true` only when the configured llama.cpp server has a compatible
chat model loaded. Atlas uses its schema-constrained `/v1/chat/completions` endpoint for tool
selection and otherwise falls back to deterministic routing.

### Telegram

Set the bot token issued by BotFather and a private webhook secret:

```dotenv
ATLAS_TELEGRAM_BOT_TOKEN=<bot-token>
ATLAS_TELEGRAM_WEBHOOK_SECRET=<random-letters-numbers-underscores-or-hyphens>
ATLAS_TELEGRAM_ADMIN_USER_ID=<your-numeric-telegram-user-id>
ATLAS_PUBLIC_BASE_URL=https://atlas.example.com
ATLAS_TELEGRAM_LOGIN_CLIENT_ID=<botfather-login-client-id>
ATLAS_TELEGRAM_LOGIN_CLIENT_SECRET=<botfather-login-client-secret>
```

Register the public HTTPS endpoint `/webhooks/telegram` with Telegram's `setWebhook` method and use
the same value for `secret_token`. Atlas checks Telegram's
`X-Telegram-Bot-Api-Secret-Token` header before parsing an update. Only private text messages and
inline-button callbacks are currently processed.

Unknown Telegram users receive a stable eight-character access code instead of an Atlas account.
Atlas sends the configured admin an Approve/Deny message, and only callbacks from
`ATLAS_TELEGRAM_ADMIN_USER_ID` can decide the request. The admin must start a private conversation
with the bot before Atlas can send these notices.

To retrieve your numeric ID directly from your own bot while no webhook is active, run:

```bash
atlas run telegram-id
```

For portal authentication, configure the Login Widget in BotFather with `https://atlas.example.com`
as the trusted origin and `https://atlas.example.com/auth/telegram/callback` as the redirect URI,
then configure the displayed client ID and secret. An existing user can send `/notifications` to
receive an expiring link. The link still requires Telegram's signed OIDC login to match the Telegram
identity for which Atlas created it. The resulting session is shared by current and future portal
pages.

For an opt-in real Telegram round-trip test, install `cloudflared` and run:

```bash
brew install cloudflared
atlas run test-telegram-live
```

The command refuses to replace an existing bot webhook. It creates an isolated local stack and Quick
Tunnel, prints the temporary trusted origin and redirect URI to add in BotFather, and pauses while
its Login Widget credentials are added to `.env`. It then guides you through messaging, a callback
button, Telegram-authenticated notification settings, preference saving, and logout. Cleanup deletes
the temporary webhook and test environment; remove the temporary BotFather URLs when prompted. This
interactive test is intentionally excluded from normal tests, builds, and CI.

### Google connections

In Google Cloud, configure the OAuth consent screen, enable the Gmail and Google Calendar APIs, and
create a Web application OAuth client. Add this exact authorized redirect URI:

```text
https://atlas.example.com/connections/google/callback
```

When the consent screen is in testing mode, add each allowed Atlas user as a Google test user. Then
configure the client and a dedicated credential-encryption key:

```bash
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

```dotenv
ATLAS_GOOGLE_CLIENT_ID=<google-web-client-id>
ATLAS_GOOGLE_CLIENT_SECRET=<google-web-client-secret>
ATLAS_CREDENTIAL_ENCRYPTION_KEY=<generated-fernet-key>
```

Keep the encryption key stable and secret: losing it makes stored Google refresh tokens unusable.
After signing into the Atlas portal from `/notifications`, open **Manage Google connections** to
authorize Gmail and Calendar separately. Atlas requests each capability incrementally, stores only
the encrypted refresh token, and removes it when the Google account is disconnected.

### Local model

Place a GGUF model in `models/` and make `ATLAS_MODEL_FILE` match its filename:

```text
models/
└── model.gguf
```

Enable schema-constrained model tool selection after the model is available:

```dotenv
ATLAS_MODEL_ROUTING_ENABLED=true
```

When disabled or temporarily unavailable, Atlas retains a narrow deterministic fallback for basic
calendar reads. Model output is validated before any user-scoped tool executes.

### Start the local stack

To build the application, start API, scheduler, local Postgres, and Caddy without llama.cpp, apply
migrations, and wait for readiness:

```bash
atlas run start
```

The command prints the local URL when Atlas is ready. Stop the stack while preserving local database
data with:

```bash
atlas run stop
```

The API and FastAPI schema use these default URLs:

```text
http://localhost:8080
http://localhost:8080/openapi.json
```

After configuring a local model, start the complete stack directly:

```bash
docker compose up --build
```

To stop the stack and also delete the local Postgres and Caddy volumes:

```bash
docker compose down --volumes
```

Run migrations manually with:

```bash
docker compose run --rm api alembic upgrade head
```

---

## Project commands

After activating `.venv`, the following shortcuts are available:

| Command | Purpose |
| --- | --- |
| `atlas run lint` | Lint and type-check all Python and Markdown files without changing them. |
| `atlas run format` | Apply Python and Markdown lint fixes and formatting. |
| `atlas run start` | Build, migrate, and start the local Atlas stack without inference. |
| `atlas run stop` | Stop the local Atlas stack while preserving database data. |
| `atlas run telegram-id` | Read your numeric Telegram user ID from a private message to your bot. |
| `atlas run typecheck` | Run only the Python type checker. |
| `atlas run test` | Run unit, integration, and E2E suites in that order. |
| `atlas run test-unit` | Run only focused unit tests. |
| `atlas run test-integration` | Run service and PostgreSQL-backed integration tests. |
| `atlas run test-telegram-live` | Run the opt-in real Telegram and Quick Tunnel smoke test. |
| `atlas run test-e2e` | Run only complete user-flow tests. |
| `atlas run build` | Format, lint, type-check, test, build the app image, run an isolated container smoke test, and tear it down. |
| `atlas run deploy` | Run the build gate, push the app image to ECR, migrate, and deploy it to EC2. |

Arguments can be passed directly to the individual test scripts when finer pytest control is needed:

```bash
./scripts/test-unit.sh -k token
./scripts/test-integration.sh -x
```

Integration tests start a disposable PostgreSQL container, apply migrations, check for
ORM/migration drift, and remove it after the suite. Set `ATLAS_TEST_DATABASE_URL` to use an existing
dedicated test database instead. Empty test suites are reported explicitly during initial
development.

---

## Build validation

Run the complete local gate with:

```bash
atlas run build
```

The build command:

1. Applies formatting.
2. Checks linting and formatting.
3. Type-checks the package.
4. Runs all three test suites.
5. Builds the shared API/worker/scheduler image.
6. Creates an isolated temporary Compose project.
7. Starts Postgres, runs migrations, and checks worker/scheduler imports.
8. Starts API, scheduler, and Caddy.
9. Requests `/openapi.json` through Caddy.
10. Removes its temporary containers, network, and volumes even on failure.

The smoke stack uses port `18080` by default. Override it with `ATLAS_BUILD_HTTP_PORT` if necessary.
It does not start llama.cpp because model selection is still pending.

---

## Deployment

Production deployment uses `docker-compose.prod.yml`. Unlike local Compose, it pulls the application
image from ECR, connects to Supabase, and exposes Caddy on ports 80 and 443.

### EC2 preparation

Before the first deployment, the EC2 host must have:

- Docker Engine and the Compose plugin
- Inbound HTTP/HTTPS access on ports 80 and 443
- DNS for `ATLAS_SITE_ADDRESS` pointing to the host
- A production `.env` in the remote Atlas directory
- The selected GGUF file in the configured model directory

Minimum production `.env` values:

```dotenv
ATLAS_DATABASE_URL=postgresql+psycopg://<user>:<password>@<supabase-host>:5432/<database>
ATLAS_SITE_ADDRESS=atlas.example.com
ATLAS_MODEL_FILE=model.gguf
ATLAS_MODEL_CONTEXT_SIZE=4096
```

The database password must be URL-encoded when it contains reserved URL characters. Keep the EC2
`.env` readable only by the deployment user.

### Deployment variables

Set these locally before deployment:

```bash
export AWS_REGION=us-west-2
export ATLAS_EC2_HOST=<hostname-or-ip>
export ATLAS_EC2_USER=ec2-user
export ATLAS_ECR_REPOSITORY=atlas
export ATLAS_REMOTE_DIR=atlas
export ATLAS_DEPLOY_PLATFORM=linux/amd64
```

Only `ATLAS_EC2_HOST` is mandatory; the other values above are defaults. Use `linux/arm64` when
deploying to a Graviton host.

Deploy with:

```bash
atlas run deploy
```

Deployment performs the following:

1. Runs the complete local build gate.
2. Refuses a dirty Git worktree by default.
3. Creates the ECR repository if it does not exist.
4. Builds and pushes commit-tagged and `latest` application images.
5. Copies the production Compose and Caddy files to EC2.
6. Confirms the remote production `.env` exists.
7. Authenticates Docker on EC2 with ECR.
8. Pulls the exact commit-tagged image.
9. Runs Alembic migrations.
10. Recreates the EC2 services without building source on the server.

`ATLAS_ALLOW_DIRTY=1` bypasses the clean-worktree guard, but should only be used for deliberate test
deployments.
