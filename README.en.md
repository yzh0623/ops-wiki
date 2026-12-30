# Ops Wiki

English | [中文](README.md)

A lightweight personal / team knowledge base built on **Flask 3 + SQLite (WAL) + sqlite-vec**, with a single-page front end and no build step. It provides tree-structured documents, Markdown rich-text editing (Vditor IR for editing, block-by-block rendering for reading), article-level encryption, sharing and password locks, local semantic search, AI assistant (full polish / full verification / selected-text polish), and **read-only API keys** for machine callers.

- **Zero external services**: database, vector index, images and sessions are all local — no Redis, PostgreSQL or vector database
- **One-command start**: the first `./run.sh start` generates `.env`, prepares Python and starts the service
- **Centralised config**: edit only the project-root `.env` (template `.env.example`, auto-created on first run)
- **Secure by default**: AES-256-GCM + RSA-2048 hybrid encryption; globally read-only API keys; login rate limits, CSRF, CSP, DOMPurify and SSRF protection
- **Bilingual**: UI, backend messages, share emails and built-in API docs switch between Chinese and English
- **AI assistant**: each account configures an OpenAI-compatible provider (URL / API key / model); editor offers full polish, full verification (web search + `[E#]` citations + evidence list) and selected-text polish

---

## Quick start

### Requirements

- Linux / macOS (Windows: use WSL2)
- Python 3.10–3.12 (3.12 recommended; `run.sh` prefers 3.12 / 3.11 / 3.10 automatically)
- Optional: conda (creates a `wiki` env when available; otherwise a project `.venv` is created)
- Optional: LibreOffice (only needed for legacy `.doc` import)
- Optional: local embedding model (~1.2GB; every non-semantic feature works without it)

### Start with one command

```bash
git clone <repo-url> ops-wiki
cd ops-wiki
./run.sh start
```

The first run automatically:

1. Creates `.env` from `.env.example` and writes a random `OPS_WIKI_SECRET_KEY` (mode 600, git-ignored)
2. Finds a usable conda `wiki` env or `.venv`; if missing, creates one and installs `requirements.txt` (macOS arm64 uses `requirements-mac-arm.txt`, CPU PyTorch)
3. Starts gunicorn with one worker + 8 gthreads on `OPS_WIKI_HOST:OPS_WIKI_PORT` from `.env` (default `127.0.0.1:5100`)
4. On startup the app creates tables, migrates old databases, bootstraps the admin account and backfills default read-only API keys

Open <http://127.0.0.1:5100>. The first login is:

| Account | Password |
|---|---|
| `admin` | `123456` |

The first login is **forced to change the password** (default 12+ characters, not equal to the initial password, current password or account name). Once you bind an email in User Management, the `admin` alias stops working and you log in with the email.

> Run scripts with the project interpreter: `./run.sh python scripts/<script>.py`; no manual conda / venv activation needed.

### Enable semantic search (recommended)

```bash
./run.sh model
```

The script reads `OPS_WIKI_EMBED_REPO` from `.env` (default `Qwen/Qwen3-Embedding-0.6B`, 1024-d) and downloads it to `<OPS_WIKI_DATA_DIR>/models/embedding` (or the directory in `OPS_WIKI_EMBED_MODEL`). Once present, the model is loaded lazily on the first query; `./run.sh restart` also triggers background preloading.

```bash
./run.sh model --mirror https://hf-mirror.com      # use a Hugging Face mirror
./run.sh model --repo BAAI/bge-large-zh-v1.5       # use another 1024-d model
```

- Without the model the app runs normally: semantic search returns `503` and background re-indexing quietly returns `status=skipped`, leaving editing and every other feature untouched.
- The script checks `hidden_size == 1024` in the model's `config.json` so it cannot clash with the fixed vector table.

### Day-to-day commands

| Command | Purpose |
|---|---|
| `./run.sh start` | Start (bootstraps `.env` and dependencies on first run) |
| `./run.sh stop` | Stop the service |
| `./run.sh restart` | Restart |
| `./run.sh status` | Show process, bind address, config file and logs |
| `./run.sh setup` | Initialise `.env` + Python env only, do not start |
| `./run.sh model [args]` | Download / check the embedding model |
| `./run.sh python <script> [args]` | Run a script with the project interpreter |

Logs and PID files default to `./.run/logs/` (override with `LOG_DIR` in `.env`).

---

## Configuration: edit only `.env`

Config flow: `run.sh` sources `.env` for default resolution; `core/config.py::_load_env_file()` reads the same file with `os.environ.setdefault` (no `python-dotenv` dependency; `OPS_WIKI_ENV_FILE` can point at a test file). No source paths need editing.

### Common settings

| Variable | Default | Description |
|---|---|---|
| `OPS_WIKI_SECRET_KEY` | auto-generated | Session signing secret; generated and written back by `init_security_env.py` when empty; **keep private / never commit** |
| `OPS_WIKI_HOST` | `127.0.0.1` | Bind address; use `0.0.0.0` for LAN / public access (with HTTPS + strong passwords) |
| `OPS_WIKI_PORT` | `5100` | Listen port |
| `OPS_WIKI_DATA_DIR` | `./data` | Runtime data root; relative paths resolve from the project root |
| `OPS_WIKI_EMBED_MODEL` | empty | Model directory; empty means `<DATA_DIR>/models/embedding` |
| `OPS_WIKI_EMBED_REPO` | `Qwen/Qwen3-Embedding-0.6B` | Repository fetched by `./run.sh model` (1024-d) |
| `OPS_WIKI_EMBED_DEVICE` | `cpu` | `cpu` / `gpu` (falls back to CPU when CUDA is unavailable) |
| `OPS_WIKI_EMBED_DTYPE` | `fp32` | `fp32` / `bf16` / `fp16` |
| `OPS_WIKI_EMBED_WARMUP` | `true` | Preload model in background at startup; `false` defers to first use |

### Optional / security settings

| Variable | Default | Description |
|---|---|---|
| `OPS_WIKI_COOKIE_SECURE` | `0` in example file, `1` in code | Set `1` behind HTTPS; use `0` for local HTTP or browsers will drop the cookie |
| `OPS_WIKI_ALLOW_REGISTRATION` | `0` | Public registration, off by default |
| `OPS_WIKI_SETUP_TOKEN` | empty | Setup token required only when public registration is on for the first user on an empty DB |
| `OPS_WIKI_TRUST_PROXY` | `1` | Trust `X-Forwarded-*` behind a reverse proxy (`ProxyFix`) |
| `OPS_WIKI_ALLOWED_ORIGINS` | empty | Extra allowed same-origin origins, comma-separated |
| `OPS_WIKI_HSTS` | `0` | Set `1` under HTTPS to send `Strict-Transport-Security` |
| `OPS_WIKI_MAX_UPLOAD_MB` | `64` | Request body limit (MB) |
| `OPS_WIKI_SESSION_HOURS` | `12` | Session lifetime (hours) |
| `OPS_WIKI_MIN_PASSWORD_LENGTH` | `12` | Minimum new password length |
| `OPS_WIKI_AI_REASONING_EFFORT` | `high` | AI reasoning effort (low / medium / high); empty omits the parameter |
| `OPS_WIKI_AI_CONTEXT_WINDOW` | `1000000` | Model context window (tokens); caps estimated input and max_tokens |
| `OPS_WIKI_AI_MAX_TOKENS` | `131072` | Max output tokens (max_tokens), admin-only via .env, not shown in the UI |
| `OPS_WIKI_MAIL_SERVER` / `_PORT` / `_USERNAME` / `_PASSWORD` / `_SENDER` | empty / 587 | SMTP for share notifications; falls back to logging when unset |
| `LOG_DIR` | `./.run/logs` | Log and PID directory |
| `PYTHON_BIN` / `CONDA_ENV` / `CONDA_BASE` | auto-detected | Override interpreter or conda env (`CONDA_ENV` defaults to `wiki`) |

---

## Usage

### Accounts and user management

- An empty DB creates the bootstrap admin `admin / 123456` (`email=''` sentinel, forced password change) on first start; the first page open shows the hint, which disappears after the admin's first login.
- **Backend write block** for initial-password accounts (bootstrap admin, admin-created users, reset users): every non-GET request except change-password / logout / login returns 403.
- Admin panel: user list (role / status / last login / still on initial password / has API key), create, edit nickname and email, grant / revoke admin, reset password, approve, deactivate.
- Email is the login name, case-insensitive and unique; once bound it cannot be unbound, only rebound by an admin; binding an email to the admin disables the `admin` alias.
- Role guards: cannot revoke your own admin; cannot revoke an admin with no bound email; cannot reset your own password; cannot deactivate yourself.
- Account creation always goes through `services/users.py::provision_user()`: password hash, RSA key pair, initial-password flag and default read-only API key in one call; existing users are backfilled on startup.

### Documents, editor and permissions

- Tree of `document` folders and `article` pages at any depth; long-press drag, multi-select batch move, context menu, rename, auto-scroll, accordion.
- **Owner editing surface (Vditor IR)**: vendored Vditor 3.10.8, lazy-loaded; type-to-render (headings, lists, tasks, quotes, code blocks, tables, `$...$` / `$$...$$`, ```` ```mermaid ````); Enter creates a new paragraph / list item; edit table cells in place; toolbar covers undo/redo, headings, bold/italic/strikethrough, lists, tasks, quotes, code, tables, links and image upload.
- **Read-only surface (block rendering)**: non-owners get block-by-block `marked → KaTeX → DOMPurify → Mermaid`; a broken block only shows a local error and its raw Markdown; keyword highlighting is read-only.
- **Saving**: `Ctrl/⌘+S` saves immediately; one minute after typing stops it autosaves; the title bar renames the document and updates the sidebar; saving commits the active block first.
- **Reading position**: per-user, per-article scroll offset (`reading_position` table); switching articles flushes the current article and restores the target one after render, starting at the top when no record exists; manual scrolling cancels a pending restore.
- **Password lock** (articles only): every open requires the password; only a hash is stored; an unlock applies to that response only; locked articles are excluded from the semantic index and unreadable via API.
- **Document protection** (`node.api_hidden`, top secret): context-menu toggle for owners; the node and its entire subtree are owner-only in the web UI, hidden / 403 / excluded from title and semantic search / excluded from index events / image reads blocked for API clients; sharing, batch grants and transfers are rejected, and existing grants are revoked when protection is enabled or the node is moved into a protected subtree.
- **Share / batch grant / transfer**: sharing needs the recipient's RSA public key (created with the account); batch grant supports recursion; transfer re-encrypts ciphertext with the new owner's public key; sharing sends an email when SMTP is configured (logs otherwise); protected subtrees are rejected with 403.
- **Images**: paste / drag / toolbar upload all go through `/api/images/upload`; magic-byte validation, 20MB per image, `secrets`-based random names; `/images/<file>` requires login and direct SVG visits get a sandbox CSP.

### AI assistant (optional)

- **AI settings**: Account menu → AI settings saves per account (tenant): `url` (OpenAI-compatible base URL, e.g. `https://api.openai.com/v1`), `apikey`, `model`. The API key is encrypted with the user's RSA public key and never returned in plaintext; URLs must be public http/https (private/local hosts rejected); `max_tokens` (`OPS_WIKI_AI_MAX_TOKENS`, default 131072), reasoning effort (`OPS_WIKI_AI_REASONING_EFFORT`, default `high`) and context window (`OPS_WIKI_AI_CONTEXT_WINDOW`, default 1M) are administrator-only `.env` settings with no UI control.
- **Full polish**: once configured, a polish icon appears in the Vditor toolbar on the right (the outer toolbar row is hidden in rich mode; lock and save indicator are docked there too). The editor splits into original (left) and polished result (right), streamed block by block, with dashed connectors between matching paragraphs and Cancel / Apply on each result block. Both panes scroll in sync proportionally. Apply replaces the original block and auto-saves; Cancel removes the block and its connector.
- **Full verification**: the LLM decomposes search queries → backend Bing web search → LLM revises in a stream based on results; inline `[E1]`, `[E2]`… citation codes are reordered by first appearance and an evidence list block is appended at the end (same Apply / Cancel interaction).
- **Selected-text AI polish**: select text in the editor and right-click → "AI polish"; the result streams into a shadowed cloud-style floating bubble placed about two text lines above the selection (falls back below only when there is no room), with a dashed connector and arrow pointing at the selection plus a dashed outline marking the target region. The bubble grows with content, avoids covering the selection, stays below the topbar / Vditor toolbar and follows the selection on scroll. Apply replaces the selection and auto-saves; Cancel / Esc / outside click closes it.
- AI endpoints are web-session only (API keys get 403); only owners of unlocked articles can use them; actions are rate-limited to 10/min; AI output is rendered only after DOMPurify sanitisation (fail closed); all AI actions support SSE streaming (`stream: true`).

### File import and remote images

- Supports `.md` / `.markdown` / `.txt` / common source files / `.docx` / `.doc` / `.xlsx` / `.xlsm`.
- Word: heading styles become Markdown headings, embedded and linked images are stored locally in their original positions, hyperlinks become Markdown links; `.doc` is converted with LibreOffice headless (returns a clear error when unavailable; `.docx` is unaffected).
- Excel: each sheet becomes a separate Markdown table.
- Remote images in Markdown / Word are localised on import: 20MB per image, 120s budget per document, 6 concurrent downloads, http/https only, private / loopback / link-local addresses rejected (SSRF guard); failures keep the original URL.
- Account menu → "Fix images": a background job scans the user's owned, unlocked articles, decrypts → downloads and rewrites → re-encrypts and re-indexes when changed; the page polls progress; idempotent.

### Semantic search

- Sidebar "Semantic" mode: natural-language queries return node title, snippet, distance and similarity score, filtered by permission and excluding locked articles; protected subtrees are owner-only and always excluded from API calls.
- Index: `sqlite-vec` in the same database; title-prefixed, blank-line paragraph chunks (target 450 tokens, 15% overlap, max 512); 1024-d normalised vectors.
- Incremental: content fingerprint (title + plaintext SHA-256); saving / creating / renaming / importing queues a deduplicated background rebuild, and the page polls `GET /api/nodes/index-events` for toasts; deleting a node removes its index.
- Bulk / rebuild scripts:

```bash
./run.sh python scripts/build_vectors.py              # incremental
./run.sh python scripts/build_vectors.py --rebuild    # wipe and rebuild all
./run.sh python scripts/build_vectors.py --node-id 10 --force
./run.sh python scripts/build_vectors.py --prune      # drop stale chunks of deleted nodes
```

### Read-only API keys for machine access

- Every account (admins included) gets a `default` key at creation; only the sha256 hash and prefix are stored, and the plaintext is shown once at creation (`manage_api_key.py create`) or rotation in the web UI.
- Headers: `X-API-Key: owk_...` or `Authorization: Bearer owk_...`.
- **Globally read-only**: any `POST / PUT / DELETE / PATCH` with a key returns 403; the guard lives in `core/app.py::before_request`, not in individual routes.
- Permissions match the key owner (owned + granted nodes); **unreadable**: protected subtrees (owner-only in the web UI; API lists hide them, detail returns 403, title / semantic search and index events exclude them, image reads return 403) and locked articles (403 on detail, excluded from search).
- Web UI Account dialog shows the prefix and lets you regenerate and copy once (limit 5/hour); no endpoint returns someone else's key.
- Built-in **API Docs** (account menu → API Docs): 6 tabs (Getting started / Document tree / Node detail / Title search / Semantic search / Auxiliary), with parameters, fields, status codes and curl / Python / Java samples; single data source `web/static/api-docs.json`.

```bash
KEY="owk_xxx"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/auth/me"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/nodes?flat=true"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/nodes/search?q=deploy"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/nodes/semantic-search?q=deploy&limit=5"
```

### Internationalization

- English is the default; the login page and top bar have a 中 | EN pill persisted in `localStorage` + the `ops-wiki-lang` cookie.
- Frontend static copy uses `data-i18n*` / `I18n.t()`; the backend keys its English dictionary by the Chinese source string and translates `error` / `message` at the custom JSON Provider, with `t()` templates for share emails.
- Verification: `./run.sh python scripts/check_i18n.py` (JS leftover Chinese, HTML keys, en/zh parity, backend message coverage, template-string misuse).

### CLI scripts

```bash
./run.sh python scripts/manage_users.py list
./run.sh python scripts/manage_users.py create --email user@example.com --nickname Name [--admin]
./run.sh python scripts/manage_users.py passwd --email user@example.com   # use --email admin for an unbound admin

./run.sh python scripts/manage_api_key.py create --user user@example.com --name ai-coach [--days 365]
./run.sh python scripts/manage_api_key.py list [--user user@example.com]
./run.sh python scripts/manage_api_key.py revoke <key_id>

./run.sh python scripts/check_i18n.py
./run.sh python scripts/build_vectors.py --rebuild
./run.sh python scripts/download_model.py
./run.sh python scripts/init_security_env.py --force          # rotate SECRET_KEY
```

---

## Current code structure

### Directory overview

```text
ops-wiki/
├── run.sh                          # one-shot init / start / stop / status / model / python
├── wsgi.py                         # WSGI entry (gunicorn wsgi:app)
├── .env.example                    # the single user config template (copied to .env on first run)
├── requirements.txt                # Linux / Windows deps (CPU PyTorch, --extra-index-url)
├── requirements-mac-arm.txt        # macOS Apple Silicon deps
├── README.md / README.en.md
├── AGENTS.md                       # developer / AI entry: reading order, workflow, red lines
├── LICENSE
├── docs/                           # project constitution / architecture / ADRs
├── specs/                          # feature specs (NNN-slug: spec / plan / tasks)
├── templates/                      # spec / plan / tasks / ADR templates
├── pytest.ini                      # pytest config (testpaths=tests / pythonpath=src)
├── tests/                          # pytest automated tests (isolated temp data dir)
├── scripts/
│   ├── init_security_env.py        # create / complete .env (SECRET_KEY); stdlib only
│   ├── download_model.py           # download embedding model to config dir, verify 1024-d
│   ├── build_vectors.py            # full / incremental / single-node vector rebuild
│   ├── manage_users.py             # list / create / reset-password CLI
│   ├── manage_api_key.py           # create / list / revoke API keys CLI
│   ├── check_i18n.py               # Chinese/English consistency check
│   ├── check_docs.py               # docs / links / ADRs / templates / observations / placeholder keys
│   └── verify.sh                   # unified gate (docs + i18n + pytest + syntax + hygiene + local fonts)
├── src/ops_wiki/
│   ├── __init__.py
│   ├── core/
│   │   ├── app.py                  # create_app: CSP, routes, auth/guards, extensions, schema + bootstrap
│   │   ├── config.py               # .env loading, path resolution, all Config defaults
│   │   └── extensions.py           # SQLAlchemy(db), Flask-Login(login_manager) instances
│   ├── models/
│   │   ├── __init__.py             # exports User / Node / NodePermission / ApiKey / AiProviderConfig
│   │   └── models.py               # SQLAlchemy business models (incl. AI provider config)
│   ├── routes/
│   │   ├── auth.py                 # /api/auth: login, register, password, profile, own API key
│   │   ├── admin.py                # /api/admin: user management
│   │   ├── ai.py                   # /api/ai: AI config, polish, verify, selection polish
│   │   └── views.py                # /api: nodes, search, import, share, transfer, images, image job
│   └── services/
│       ├── ai_provider.py          # per-user encrypted AI config, OpenAI SDK calls, citation ordering
│       ├── web_search.py           # Bing web search (timeout / size / public-host / parser)
│       ├── api_key.py              # key generation / extraction / verification, default key + rotation
│       ├── crypto.py               # RSA-2048 keys + AES-256-GCM / RSA-OAEP hybrid encryption
│       ├── users.py                # provision_user, DEFAULT_PASSWORD, email validation
│       ├── security.py             # sliding-window limiter, client IP, same-origin, password policy
│       ├── decorators.py           # @admin_required
│       ├── email_utils.py          # SMTP notifications (log fallback)
│       ├── i18n.py                 # Chinese msgid → English map, patterns, JSON Provider
│       ├── embedding.py            # local Transformer embedding: lazy singleton, BGE/Qwen pooling + instructions
│       ├── chunker.py              # title-prefixed, overlapping paragraph chunking
│       ├── vector_store.py         # sqlite-vec schema, serialisation, KNN search (web / API SQL)
│       ├── indexer.py              # single-article index: decrypt → chunk → encode → store
│       ├── index_queue.py          # async rebuild after save: worker thread, dedupe queue, polled events
│       ├── remote_images.py        # remote image download / SSRF guard / Markdown rewrite
│       └── image_jobs.py           # library-wide remote-image job and status
└── web/
    ├── templates/index.html        # SPA shell: login, tree, editor, dialogs, script tags
    └── static/
        ├── api-docs.json           # single source for built-in read-only API docs (bilingual, 6 groups)
        ├── css/style.css           # Ink & Paper tokens and all styles
        ├── js/
        │   ├── i18n.js             # zh/en dictionaries, apply(), language switch + subscriptions
        │   ├── auth.js             # login/register, bootstrap hint, forced change, profile, API key, account menu
        │   ├── editor.js           # block model, Vditor IR editing, read-only rendering, lock, save/autosave, AI hooks
        │   ├── ai.js               # AI settings, split polish / verify, dashed connectors, selection bubble
        │   ├── tree.js             # tree render, accordion, context menu, drag/batch move, search, import helpers
        │   ├── semantic.js         # semantic mode switch, DOM-safe rendering, index-event toast polling
        │   ├── images.js           # "Fix images" background job trigger and progress resume
        │   ├── api_docs.js         # API docs tab renderer and sample builder (no hard-coded copy)
        │   ├── app.js              # App controller (Ctrl+S, dialogs) + AdminPanel user management
        │   └── marked.min.js       # local Markdown parser (vendor)
        └── vendor/                 # local dependencies, offline, no CDN
            ├── vditor/dist/        # Vditor 3.10.8 (unused lazy modules trimmed; 3 CSP hash files)
            ├── mermaid.min.js      # Mermaid diagrams
            ├── katex.min.js / katex.min.css
            ├── purify.min.js       # DOMPurify
            └── fonts/              # KaTeX fonts + Source Han Serif / Noto Serif SC (Regular/Bold woff2 + OFL)
```

### Startup flow (`run.sh` → `core/app.py`)

1. `run.sh` loads `.env` → runs `scripts/init_security_env.py` to complete / generate the secret → resolves the interpreter (`PYTHON_BIN` > conda `wiki` > `.venv`) and installs dependencies when missing.
2. Starts `gunicorn -w 1 -k gthread --threads 8 wsgi:app` (one worker shares the resident embedding model and in-memory events); `wait_for_app` polls `/api/health`.
3. `wsgi.py` configures logging and calls `create_app()`:
   - loads `Config`, optionally wraps `ProxyFix` (`OPS_WIKI_TRUST_PROXY`)
   - registers `/api/health`, `/robots.txt`, 413 handler, `I18nJSONProvider`, login-protected `/images/<filename>` (sandbox CSP for SVG)
   - initialises `db` / `login_manager`, attaches `user_loader` and the API-key `request_loader`
   - registers blueprints: `auth_bp(/api/auth)`, `views_bp(/api)`, `admin_bp(/api/admin)`
   - in app context: `db.create_all()` → `_migrate_schema()` → `_bootstrap_admin()` → `_init_vector_schema()` (all idempotent)
   - when `EMBED_WARMUP=true`, preloads the model in a background thread; logs and skips if unavailable
4. A SQLite connect event runs `PRAGMA foreign_keys=ON` and loads the `sqlite-vec` extension on every connection.

### Request security pipeline (`before_request` / `after_request`)

Global guards run in this order:

1. `_enforce_api_key_read_only`: resolve identity; if `g.auth_via_api_key` and the method is not GET/HEAD/OPTIONS → 403.
2. `_enforce_initial_password_change`: a `must_change_password` session may only call `auth.change_password` / `auth.logout` / `auth.login`; other writes return 403.
3. `_enforce_same_origin`: unsafe methods check `Origin` / `Referer` against the host (+ `OPS_WIKI_ALLOWED_ORIGINS`); non-browser clients without either header pass and are handled by login / key auth.
4. `_add_security_headers`: CSP (`script-src 'self'` + 3 Vditor hashes), `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `X-Robots-Tag`; optional HSTS; `no-store` on `/`, `/api/*`, `/images/*`.

### Database schema

Business tables (`models/models.py`):

| Table | Key fields | Notes |
|---|---|---|
| `user` | `id`, `email`(unique), `password_hash`, `nickname`, `is_active`, `is_admin`, `must_change_password`, `last_login_at`, `rsa_public_key`, `rsa_private_key`, `created_at` | The bootstrap admin is the only account allowed `email=''` |
| `node` | `id`, `parent_id`(self FK), `title`, `content`, `type`(`document`/`article`), `owner_id`, `encrypted_key`, `is_locked`, `lock_password_hash`, `api_hidden`, `sort_order`, `created_at`, `updated_at` | Unique `(parent_id,title)`; article content is hybrid-encrypted |
| `node_permission` | `id`, `node_id`, `grantor_id`, `grantee_id`, `is_active`, `created_at` | Grant / revoke record; unique `(node_id,grantee_id)` |
| `reading_position` | `id`, `user_id`, `node_id`, `scroll_top`, `updated_at` | Per-user, per-article scroll offset, unique `(user_id,node_id)` |
| `api_key` | `id`, `user_id`, `name`, `key_hash`(sha256), `key_prefix`, `is_active`, `created_at`, `last_used_at`, `expires_at` | Hash + prefix only; `last_used_at` refreshed at most every 60s |

Vector tables (`services/vector_store.py`, same database):

| Table | Description |
|---|---|
| `node_chunk` | Chunk metadata (`node_id`, `chunk_index`, `title`, `text`, `token_count`) |
| `vec_node_chunk` | `vec0` virtual table of 1024-d float vectors, `rowid = node_chunk.id` |
| `vec_index_state` | Per-node content fingerprint `source_hash`, chunk count, model tag |
| `vec_meta` | Index metadata: model, dimension, build time |

Legacy databases are backfilled column by column in `app.py::_migrate_schema()` (`node.is_locked` / `lock_password_hash` / `api_hidden`, `user.must_change_password` / `last_login_at`).

### Backend routes

Auth `/api/auth` (`routes/auth.py`):

| Method | Path | Description |
|---|---|---|
| GET | `/config` | Login-page config (registration flag; bootstrap hint only while the bootstrapped admin never logged in) |
| POST | `/register` | Public registration (403 by default; empty DB requires setup token) |
| POST | `/login` | Email or `admin` alias + password |
| POST | `/logout` | Clear session and cookie |
| GET | `/me` | Current user |
| POST | `/change-password` | Verify current password, policy and rate limit; clears `must_change_password` |
| PUT | `/profile` | Update own nickname |
| GET | `/api-key` | Own default key metadata (no plaintext) |
| POST | `/api-key/regenerate` | Rotate default key; plaintext returned once (5/hour) |

Documents `/api` (`routes/views.py`):

| Method | Path | Description |
|---|---|---|
| POST | `/nodes` | Create a node (only under own parent) |
| GET | `/nodes` | Tree or `?flat=true` list (fills in granted ancestor chain; API filters protected subtrees) |
| GET / PUT / DELETE | `/nodes/<id>` | Detail (includes `read_position`; locked articles omit plaintext) / update (encryption, lock, protection) / delete (refuses foreign descendants; direct children move up) |
| PUT | `/nodes/<id>/read-position` | Save the session user's reading scroll offset (API keys are blocked by the read-only guard) |
| POST | `/nodes/<id>/unlock` | Verify lock password, return plaintext for this response only (limit 10/10min) |
| PUT | `/nodes/<id>/move` | Move one node (cycle check, own parent only) |
| POST | `/nodes/batch-move` | Batch move selected nodes (dedupe ancestors, duplicate-title precheck, cycle check) |
| PUT | `/nodes/<id>/rename` | Rename and queue re-index |
| GET | `/nodes/search` | Title search (API excludes protected subtrees and locked articles) |
| GET | `/nodes/semantic-search` | Semantic search (limit 30/min; permission-filtered) |
| GET | `/nodes/index-events` | Poll vector rebuild events (`?after=<seq>`) |
| POST | `/nodes/<id>/share` | Share with an active user + email notification (403 for protected subtrees) |
| DELETE | `/nodes/<id>/share/<grantee_id>` | Revoke share |
| POST | `/nodes/batch-authorize` | Bulk grant / revoke (supports `recursive`; grants on protected subtrees return 403) |
| POST | `/nodes/<id>/transfer` | Transfer ownership (re-encrypts ciphertext; supports `recursive`; containing protected nodes returns 403) |
| POST | `/nodes/import/batch` | JSON batch import |
| POST | `/nodes/import/file` | Generic file import (routed by extension) |
| POST | `/nodes/<parent_id>/import` | Markdown / text import |
| POST | `/nodes/<parent_id>/import-word` | Word import (.docx direct, .doc via LibreOffice) |
| POST | `/nodes/<parent_id>/import-excel` | Excel import (multi-sheet → tables) |
| POST | `/images/upload` | Image upload (magic-byte check, random filename) |
| POST | `/images/localize-external` | Start library-wide remote-image localisation job |
| GET | `/images/localize-external/status` | Query job progress |
| GET | `/users` | Active users available for sharing (excluding self) |

Admin `/api/admin` (`routes/admin.py`, all `@admin_required`):

| Method | Path | Description |
|---|---|---|
| GET | `/users` | User list (no password / key material; only `has_api_key`) |
| POST | `/users` | Create user (email required + unique, initial password, forced change, key provisioned) |
| PUT | `/users/<id>` | Edit nickname / email / admin role (email cannot be cleared; role guards) |
| POST | `/users/<id>/reset-password` | Reset to initial password (cannot reset self) |
| POST | `/users/<id>/approve` | Approve / activate |
| POST | `/users/<id>/deactivate` | Deactivate (cannot deactivate self; session + key die immediately) |

AI `/api/ai` (`routes/ai.py`, web session only; API keys always get 403):

| Method | Path | Description |
|---|---|---|
| GET | `/config` | Own AI config metadata (never returns the API key plaintext) |
| PUT | `/config` | Save `url / apikey (blank keeps saved) / model` (max_tokens comes from .env) |
| POST | `/polish` | Full polish (block-based original / revised mapping) |
| POST | `/verify` | Full verification (web search + `[E#]` citations + evidence list) |
| POST | `/polish-selection` | Selected-text polish |

Other (`core/app.py`, `routes/views.py`): `GET /api/health`, `GET /robots.txt`, `GET /` (SPA), `GET /images/<filename>` (login required), `/static/...` (Flask static dir).

### Frontend modules (`web/static/js/`)

- `i18n.js`: Chinese/English dictionaries (327 keys each), `apply()`, language switch + subscriptions; scans `data-i18n*` attributes on init.
- `auth.js`: `Auth` — login / register (reused dialog, including `admin-create` mode), bootstrap hint, forced password change, profile, API key display and rotation, account dropdown, re-render on language switch.
- `editor.js`: `WikiEditor` — block model (split on blank lines), Markdown pipeline (marked + KaTeX extension + DOMPurify + Mermaid), owner Vditor IR lazy mount, read-only block rendering, table cell editing, paste, title, lock, image upload hook, highlighting, 60s autosave, status indicator and AI editing hooks.
- `ai.js`: `AI` — AI settings dialog, full polish / verify split view (original / result blocks, SVG dashed connectors, per-block Apply / Cancel), selected-text right-click cloud bubble following the selection on scroll.
- `tree.js`: `Tree` — tree rendering and accordion, context menu, drag + multi-select batch move, edge auto-scroll, search, document-protection toggle, batch import helpers.
- `semantic.js`: `SemanticSearch` — sidebar mode switch, DOM-safe rendering, semantic queries, index-event toast polling.
- `images.js`: `ImageFix` — trigger the "Fix images" background job, poll progress and resume after reload.
- `api_docs.js`: `ApiDocs` — load `/static/api-docs.json` and render tabs, parameter tables, samples and copy buttons.
- `app.js`: `App` controller (Ctrl+S, dialog events) and `AdminPanel` user management UI.
- `marked.min.js`: local Markdown parser.

---

## Engineering highlights

### 1. Encryption and permission model

- `services/crypto.py`: random AES-256-GCM key encrypts content, RSA-2048 OAEP-SHA256 wraps the AES key; articles are encrypted automatically, documents stay plaintext; share / transfer rewraps the key.
- Locked articles: password stored as a werkzeug hash; every open requires unlocking (no cross-request unlock); the indexer skips locked articles and API detail returns 403 / search excludes them.
- Document protection: `services/protection.py` walks the full ancestor chain; protected subtrees are owner-only in the web UI, isolated from API lists / detail / title and semantic search / index events / images, revoke grants when enabled or moved into, and reject sharing / batch grants / transfers.
- Data permissions: create / move / batch import / transfer / delete verify ownership; deleting a node with foreign descendants is refused; granted nodes include their ancestor chain in the tree.

### 2. Security baseline

- Read-only API keys: global `before_request` guard + `services/api_key.py` storing only sha256 hashes; no key details leak on failure or match.
- Account lifecycle: single `provision_user()` path; backend initial-password write block; dual login rate limits + dummy scrypt; immediate invalidation on deactivation.
- Request hardening: same-origin Origin / Referer check; CSP + security headers; upload size / magic-byte checks; 64MB body limit; sandbox CSP on direct SVG visits.
- Content safety: read path DOMPurify (fails closed when missing); Mermaid `antiscript` + DOMPurify on SVG; SSRF guard for remote images (public DNS addresses only, per-hop redirect checks, size / time budgets).
- Secret handling: `SECRET_KEY` comes only from `.env` / environment; `.env` is mode 600 and git-ignored; no fallback secret in source.

### 3. Dual editor pipeline

- Editing surface (owners): vendored Vditor 3.10.8 IR (`web/static/vendor/vditor`, no CDN), lazy-loaded; `getValue()` is the single source, synced back to the hidden `#markdown-editor` after a 600ms debounce; pending content is cached until the `after` callback.
- Read-only surface (non-owners): per-block `marked → KaTeX → DOMPurify → Mermaid`; a broken block degrades to `.block-error` only, never re-rendering the whole page.
- CSP only whitelists sha256 hashes for `icons/ant.js`, `i18n/zh_CN.js`, `i18n/en_US.js`; no `unsafe-inline` / `eval`; recompute after upgrading Vditor (see below).
- Image upload returns exactly `{msg, code:0, data:{errFiles, succMap}}`; pasted Markdown is rendered into blocks, `Ctrl/⌘+Shift+V` keeps the source.

### 4. Local semantic search and async indexing

- `services/embedding.py`: process-wide lazy singleton; switches by `config.json.model_type` between BERT family (BGE: right padding + `[CLS]` pooling + Chinese instruction) and Qwen family (left padding + last-token pooling + English instruction); CPU / CUDA and fp32 / bf16 / fp16.
- `services/chunker.py`: every chunk starts with the article title, paragraphs accumulate greedily with 15% overlap, oversized paragraphs are hard-split.
- `services/vector_store.py`: two static SQL statements (web excludes locked only; API additionally excludes `api_hidden`), candidate pool `max(limit*40, 200)`, nearest chunk per node.
- `services/index_queue.py`: background daemon thread + dedupe queue + in-process deque events (maxlen 500); `index-events` polling drives toasts; gunicorn pins one worker to share state.
- Graceful degradation when the model or dependencies are missing: `embedding_available()` makes indexing return `skipped` and search return 503 without noisy tracebacks.

### 5. Account lifecycle and built-in API docs

- `provision_user()` is the single account-creation path (password hash, RSA keys, initial-password flag, default key); bootstrap admin empty-email sentinel and `admin` alias.
- Default keys never store plaintext; `GET /api/auth/api-key` returns metadata only; admin lists only expose `has_api_key`; rotation is rate-limited and kills the old key immediately.
- API docs are driven by `api-docs.json` with `api_docs.js` only rendering; docs stay in sync with endpoints; sample keys are always placeholders.

### 6. Imports, remote images and frontend experience

- Word parsing (`python-docx`) preserves paragraph / image / link order; `.doc` probes `soffice` / `libreoffice` / the macOS default path; Excel (`openpyxl`) converts every sheet to a table.
- Remote images: code fences and inline code are masked out; reference-style image definitions are rewritten only when used; concurrent downloads with timeout budget; background job (`image_jobs.py`) is per-user and commits node by node.
- Front end has no framework / build step; Ink & Paper tokens centralised in `style.css`; top bar keeps only the language pill + account dropdown; all interactive copy goes through i18n; `app.js` / `tree.js` etc. are IIFE namespaces.
- Portable runtime: config, data, logs and secrets all external; `run.sh` bootstraps env and dependencies; SQLite WAL supports concurrent reads and the single-process model fits personal / small-team deployment.

---

## Operations and upgrades

### Backup

Back up `.env`, the data under `OPS_WIKI_DATA_DIR` (`db/wiki.sqlite`, WAL companions, `imgs/`) and the model directory in `OPS_WIKI_EMBED_MODEL` (if downloaded). The database contains RSA private keys and ciphertext; restrict access. Copying while stopped is safest, or use SQLite's online backup.

### Reset the admin password

```bash
./run.sh python scripts/manage_users.py passwd --email admin   # while no email is bound
```

The next login still requires a forced password change.

### Update CSP hashes after upgrading Vditor

```bash
cd web/static/vendor/vditor/dist/js
for f in icons/ant.js i18n/zh_CN.js i18n/en_US.js; do
  printf '%s sha256-%s\n' "$f" "$(openssl dgst -sha256 -binary "$f" | openssl base64 -A)"
done
```

Replace the values in `src/ops_wiki/core/app.py::_APP_CSP` `script-src` (only these three files; never `unsafe-inline` / `eval`).

### Public-access recommendations

The app listens on `127.0.0.1` by default, which suits local use. To expose it:

1. Prefer an HTTPS reverse proxy (Nginx / Caddy) or a VPN / private network (Tailscale / WireGuard).
2. Set `OPS_WIKI_COOKIE_SECURE=1` in `.env` and keep `OPS_WIKI_ALLOW_REGISTRATION=0`.
3. Use a long, unique password; set `OPS_WIKI_HSTS=1` and `OPS_WIKI_ALLOWED_ORIGINS` as needed.
4. Keep `OPS_WIKI_TRUST_PROXY=1` behind a reverse proxy and ensure only the trusted proxy can reach the app port.

## Documentation and collaboration

The project follows a spec-driven constraint system where every rule has a single home:

| Document | Contents |
|---|---|
| `AGENTS.md` | Entry point for developers / AI: reading order, workflow, commands, red-line quick reference |
| `docs/constitution.md` | Project constitution: immutable boundaries, security / permission / account / editor / design / API docs baselines, regression matrix and red lines |
| `docs/architecture.md` | Current architecture: modules, data model, auth and permissions, editor pipeline, semantic search, imports, operations |
| `docs/adr/` | Architecture decision records (read-only API keys, encryption and protection, dual editor pipeline, ...) |
| `specs/` | Feature specs: `spec.md` / `plan.md` / `tasks.md` (templates in `templates/`) |
| `templates/` | spec / plan / tasks / ADR templates |
| `docs/observations.csv` | Sanitized issue observation log and rule-promotion evidence (merged by `fingerprint`; `promoted` / `closed` records are kept) |
| `.codebuddy/rules/` | Module-specific rules (local conventions only; the constitution remains the source of truth) |

Verification gate:

```bash
./scripts/verify.sh                    # docs + i18n + pytest + syntax + repo hygiene + local font check
./run.sh python -m pytest              # automated tests (isolated temp data dir)
./run.sh python scripts/check_docs.py  # docs structure / links / ADRs / templates / placeholder keys
```

## License

MIT License — see [LICENSE](LICENSE).
