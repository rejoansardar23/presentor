# Standalone Presenton development

This setup builds the retained Presenton source locally for
`rejoansardar23/presentor`. Upstream attribution and license files are retained.
The local Compose file does not pull a prebuilt Presenton application image;
base images, registry packages, and the upstream export/model artifacts are
still downloaded by the original Dockerfile. Those downloads are not vendored
into this repository.

## Versions and platform requirements

| Component | Upstream requirement or pin |
| --- | --- |
| Node.js | Docker builders and runtime use major **22**; no exact patch is pinned. Standalone repository-tool CI also uses Node 22 (changed from upstream's Node 20). Use Node 22 for native development. |
| npm | Frontend/Docker development uses **11.16.0**; all JavaScript projects retain their npm `package-lock.json` files. |
| Python | `.python-version` is **3.11**, and `pyproject.toml` requires **>=3.11,<3.12**. Docker uses `python:3.11-slim-trixie`, without an exact Python patch pin. |
| uv | Required for the retained `uv.lock`; upstream does not pin an exact uv release. |
| FastAPI | **0.136.0** in `servers/fastapi/uv.lock`; manifest lower bound **0.116.1**. |
| Next.js / React | **16.4.6** / **19.2.6** in the frontend manifest. |
| Container Chromium | **149.0.7827.196-1~deb13u1**, Debian security snapshot **20260625T180000Z**, in both Dockerfiles. |
| Electron export browser | Chrome-for-Testing build **149.0.7827.196** on Linux/Windows; macOS Chromium snapshots **1625085** (arm64) / **1625072** (x64). |
| Export runtime | **v1.0.51**, downloaded by the retained sync scripts. |
| LibreOffice | No LibreOffice package or version is required by the current Dockerfiles or native server startup. A legacy Windows installer comment mentions it; this is not a dependency pin. |
| Docker / Compose | Linux containers with BuildKit (Dockerfile syntax 1.7, cache mounts and multi-stage builds); Compose **2.24.0 or newer** for optional `env_file.required`. No exact Docker Engine version is pinned upstream. |

On Windows, use a supported Docker Desktop installation with the **WSL 2 Linux
container backend**, virtualization enabled, and a Linux WSL distribution for
the shell commands below. Keep the checkout in the WSL filesystem for build
performance. The repository does not pin a WSL kernel, Windows build, or Docker
Desktop release. Follow the installed Docker Desktop release's current Windows
and WSL requirements. Allocate adequate memory for Python dependencies, model
warming and the Next.js build; the initial build downloads several large
artifacts. Native Electron development additionally needs a desktop session and
platform build tools. Browser binaries and model downloads remain local outputs.

## Build and start locally

From the repository root, optionally create an untracked `.env` containing only
the provider settings you use. Credentials are not required to reach account
setup; the first account is the primary administrator and can configure providers
in Settings. Do not commit `.env` or application data.

```sh
docker compose -f docker-compose.local.yml config --quiet
docker compose -f docker-compose.local.yml up --build
```

Open `http://localhost:5001`. The named `presentor-data` volume retains the
database, account configuration, uploads, images and exports at `/app_data`.
`docker compose -f docker-compose.local.yml down` retains the volume; adding
`--volumes` deletes it. To use another host port, set both
`PRESENTON_HTTP_HOST_PORT` and `PRESENTON_PUBLIC_URL` in `.env`. Port 1455 is
bound only on localhost for the optional Codex OAuth callback. If a local service
already owns it and you do not use Codex, remove that port mapping in a local
Compose override.

```sh
docker compose -f docker-compose.local.yml ps
curl --fail http://localhost:5001/api/v1/auth/status
docker compose -f docker-compose.local.yml logs --tail=100 presentor
```

The healthcheck verifies the auth-status endpoint; a listening port alone does
not establish readiness. The local service builds `Dockerfile`; it does not
modify or replace upstream `docker-compose.yml` or `Dockerfile.dev`.

## Environment variables

No `.env.example` is provided by this upstream snapshot. The authoritative
provider list is `scripts/user-config-env.cjs`; additional settings are described
in [the retained deployment configuration tables](../README.md),
`docker-compose.yml`, and `servers/fastapi/utils/get_env.py`.
The local Compose service forwards every variable present in `.env`, including
advanced providers, authentication, storage and runtime overrides.

| Variable | Requirement / behavior |
| --- | --- |
| `LLM` | Select one supported text provider (`openai`, `google`, `anthropic`, `ollama`, `custom`, etc.). Required for generation, not initial account setup. |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | API key for `LLM=openai`; model defaults to `gpt-4.1` when not overridden. |
| `GOOGLE_API_KEY`, `GOOGLE_MODEL` | Google Gemini credentials and selected model when `LLM=google`. |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | Anthropic credentials and selected model when `LLM=anthropic`. |
| `OLLAMA_URL`, `OLLAMA_MODEL` | Required reachable daemon and available model when `LLM=ollama`; a host daemon is normally `http://host.docker.internal:11434` from Docker. |
| `START_OLLAMA` | Defaults to `false` here. `true` permits upstream startup to install Ollama and start its daemon; model downloads still require disk/network access. |
| `CUSTOM_LLM_URL`, `CUSTOM_LLM_API_KEY`, `CUSTOM_MODEL` | OpenAI-compatible endpoint, authentication when required by that endpoint, and model for `LLM=custom`. |
| `IMAGE_PROVIDER` | Selects the image backend; OpenAI image providers use `OPENAI_API_KEY` and Gemini image providers use `GOOGLE_API_KEY`. |
| `PEXELS_API_KEY` | Required when `IMAGE_PROVIDER=pexels`. |
| `PIXABAY_API_KEY` | Required when `IMAGE_PROVIDER=pixabay`. |
| `DISABLE_IMAGE_GENERATION` | Set `true` to disable generated images. |
| `CAN_CHANGE_KEYS` | Legacy variable, **ignored** by this snapshot. Account roles now control provider-key access. |
| `DATABASE_URL` | Optional async SQLAlchemy URL. Unset uses SQLite inside app data; an external database needs its own reachable service and credentials. |
| `APP_DATA_DIRECTORY` | Required by `start.js`; fixed to persistent `/app_data` by the local Compose service. Native commands below set an absolute checkout-local path. |
| `TEMP_DIRECTORY` | Temporary working directory; `/tmp/presenton` in the container. |
| `USER_CONFIG_PATH` | Created by `start.js` at `$APP_DATA_DIRECTORY/userConfig.json`; set explicitly for direct native backend startup. |
| `MIGRATE_DATABASE_ON_STARTUP` | Defaults to `true`; disable only when managing migrations separately. |
| `DISABLE_ANONYMOUS_TRACKING` | Set `true` to disable application anonymous telemetry; defaults to `true` in the local Compose service. |
| `NEXT_TELEMETRY_DISABLED` | `1` disables Next.js telemetry; set by the local Compose service and the Docker Next.js build stage. |
| `SENTRY_DSN` | Optional backend error-reporting destination; leave unset to keep FastAPI Sentry initialization disabled. `DISABLE_ANONYMOUS_TRACKING` does not control this separate error reporter. |
| `SENTRY_ENABLED` | Set `false` to disable Electron Sentry. Optional granular Electron flags include `SENTRY_ENABLE_TRACING`, `SENTRY_ENABLE_LOGS`, `SENTRY_ENABLE_REPLAY`, and `SENTRY_ENABLE_FEEDBACK`. |
| `PRESENTON_COMMUNITY_ENABLED` | Set `false` to hide the cloud Community gallery and stop its requests (needed for an air-gapped installation). |
| `PRESENTON_HTTP_HOST_PORT`, `PRESENTON_PUBLIC_URL` | Host port (default `5001`) and browser-reachable origin (default `http://localhost:5001`). |
| `FAST_API_INTERNAL_URL` | Server-to-server FastAPI base URL; entrypoint supplies `http://127.0.0.1:8000`. |
| `PUPPETEER_EXECUTABLE_PATH` | Docker supplies `/usr/bin/chromium`; native exports need an installed compatible browser path. |
| `LITEPARSE_TESSDATA_PATH` | Optional local Tesseract language-data directory for native OCR. Point it to a writable directory containing `eng.traineddata` to avoid a remote language-data download. |
| `MEM0_ENABLED` | Optional presentation memory, default enabled upstream; `false` avoids memory-provider/model requirements for native UI/API development. |

Other text-provider groups are `DEEPSEEK_*`, `VERTEX_*`, `AZURE_OPENAI_*`,
`BEDROCK_*`, `OPENROUTER_*`, `FIREWORKS_*`, `TOGETHER_*`, `CEREBRAS_*`,
`LITELLM_*`, `LMSTUDIO_*`, and `CODEX_*`. Optional web-search, ComfyUI,
Open WebUI, OpenAI-compatible image and Mem0 settings are preserved in the
upstream configuration tables and code. Configure only the services used;
an absent paid API key is not a prerequisite for installing dependencies or
running deterministic tests.

## Native server development

Use Node 22 with npm 11.16.0 and Python 3.11. These commands use frozen lockfiles
and keep dependencies as local outputs. Start in the repository root:

```sh
npm ci
npm --prefix servers/nextjs ci
uv sync --project servers/fastapi --locked --dev --python 3.11
```

In one shell, from the repository root:

```sh
export APP_DATA_DIRECTORY="$PWD/app_data"
export TEMP_DIRECTORY="$PWD/tmp"
export USER_CONFIG_PATH="$APP_DATA_DIRECTORY/userConfig.json"
export DISABLE_ANONYMOUS_TRACKING=true
export MEM0_ENABLED=false
mkdir -p "$APP_DATA_DIRECTORY" "$TEMP_DIRECTORY"
cd servers/fastapi
uv run --locked python server.py --port 8000 --reload true
```

In another shell, from the repository root:

```sh
export APP_DATA_DIRECTORY="$PWD/app_data"
export TEMP_DIRECTORY="$PWD/tmp"
export FAST_API_INTERNAL_URL=http://127.0.0.1:8000
export NEXT_PUBLIC_URL=http://localhost:3000
export NEXT_TELEMETRY_DISABLED=1
npm --prefix servers/nextjs run dev -- --hostname 127.0.0.1 --port 3000
```

The Next.js proxy forwards API and app-data requests to FastAPI. Use
`http://localhost:3000` for the UI and
`curl --fail http://127.0.0.1:8000/api/v1/auth/status` for the backend check.
Configure provider keys through Settings or export them in the backend shell;
a plain `.env` is read automatically by Compose, not by this direct Python
command. The server pair is suitable for UI/API development. Full document
parsing/export additionally requires the upstream native artifacts:

```sh
node scripts/sync-document-dependencies.cjs
npm run sync:presentation-export
npm run check:presentation-export
```

Provide Chromium, Tesseract (OCR), ImageMagick, fonts and zstd as required by the
features used; the Dockerfile provides the complete system package list and is
the reproducible path for full exports. The default spaCy model is installed
from the pinned `en_core_web_sm-3.8.0` wheel by Docker. Re-enable Mem0 only after
its provider, spaCy and FastEmbed dependencies are prepared. Never commit newly
downloaded browsers, model caches, package directories or build outputs.

For offline native OCR, copy your installed English Tesseract data into a
writable local cache and export its directory in the backend shell. On Debian
or Ubuntu with `tesseract-ocr-eng` installed, for example:

```sh
mkdir -p "$APP_DATA_DIRECTORY/tessdata"
cp /usr/share/tesseract-ocr/5/tessdata/eng.traineddata "$APP_DATA_DIRECTORY/tessdata/"
export LITEPARSE_TESSDATA_PATH="$APP_DATA_DIRECTORY/tessdata"
```

Use the equivalent installed language-data path on other platforms. This is
local runtime data; keep it out of Git.

For the upstream desktop workflow, use `electron/`'s `npm run setup:env` then
`npm run dev`; these upstream setup scripts use non-frozen installs, so review
any lockfile changes before committing. They also download native runtime
artifacts. The Docker workflow above avoids platform-specific desktop setup.

## Validation commands

The retained `./test-local.sh` runs repository tests, FastAPI pytest, frontend
Node tests, ESLint, production build and Cypress component tests. The same jobs
remain in `.github/workflows/test-all.yml`. On Linux, Cypress needs its supported
system libraries, a browser, and Xvfb when no display is present. Run specific
checks in their own directories when diagnosing failures:

```sh
umask 0022
npm test
(cd servers/fastapi && uv run --locked python -m pytest)
npm --prefix servers/nextjs test
npm --prefix servers/nextjs run lint
NODE_OPTIONS=--max-old-space-size=4096 npm --prefix servers/nextjs run build
```

This document describes commands and prerequisites; the setup report records
which commands were actually executed. A successful configuration parse or
Dockerfile check does not establish a successful image build or end-to-end
presentation generation.
