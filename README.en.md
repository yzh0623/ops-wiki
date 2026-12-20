# Ops Wiki

English | [中文](README.md)

A lightweight personal / team knowledge base built on Flask + SQLite: tree-structured documents, Markdown rich-text editing, article-level encryption, sharing and password locks, local semantic search, and **read-only API keys** for machine callers.

- **Zero external services**: database, vector index, images and sessions are all local — no Redis, PostgreSQL or vector database
- **One-command start**: the first `./run.sh start` generates config, prepares the Python environment and starts the service
- **One config file**: the project-root `.env` (auto-created from `.env.example` on first run)
- **Dual editor/renderer pipeline**: owners edit with a locally vendored Vditor IR editor; read-only views render block by block with per-block failure isolation
- **Secure by default**: AES-256-GCM + RSA-2048 hybrid encryption for articles; globally read-only API keys; login rate limits, CSRF, CSP, DOMPurify and SSRF protection
- **Bilingual**: UI, backend messages, share emails and API docs switch between Chinese and English

---

## Quick start

### Requirements

- Linux / macOS (Windows: use WSL2)
- Python 3.10–3.12 (3.12 recommended; conda or `python3 -m venv` both work)
- Optional: conda (creates a `wiki` env when available; otherwise a project `.venv` is created)
- Optional: LibreOffice (only needed for legacy `.doc` import)
- Optional: semantic-search model (~1.2GB; everything else works without it)

### Start with one command

```bash
git clone <repo-url> ops-wiki
cd ops-wiki
./run.sh start
```

The first run automatically:

1. Creates `.env` from `.env.example` and writes a random `OPS_WIKI_SECRET_KEY` (mode 600, git-ignored)
2. Finds a usable conda `wiki` env or project `.venv`; if missing, creates one and installs dependencies (CPU PyTorch; the first install may take a few minutes)
3. Starts gunicorn (one worker, 8 threads) on `OPS_WIKI_HOST:OPS_WIKI_PORT` from `.env` (default `127.0.0.1:5100`)
4. Creates tables, bootstraps the admin account and provisions read-only API keys

Open <http://127.0.0.1:5100>. The first login is:

| Account | Password |
|---|---|
| `admin` | `123456` |

The first login is **forced to change the password** (12+ characters, not equal to the initial password, current password or account name). Once you bind an email to the admin in User Management, the `admin` alias stops working and you log in with the email.

> Management scripts use the project interpreter, e.g. `./run.sh python scripts/manage_users.py list`; no manual conda / venv activation needed.

### Enable semantic search (recommended)

```bash
./run.sh model
```

The script downloads the model named by `OPS_WIKI_EMBED_REPO` (default `Qwen/Qwen3-Embedding-0.6B`, 1024-d) into `<DATA_DIR>/models/embedding`. Semantic search then works automatically (loaded lazily on the first query; `./run.sh restart` is also fine).

If Hugging Face is slow or blocked, use a mirror:

```bash
./run.sh model --mirror https://hf-mirror.com
# or:
HF_ENDPOINT=https://hf-mirror.com ./run.sh model
# or use another 1024-d model:
./run.sh model --repo BAAI/bge-large-zh-v1.5
```

Without the model the app still starts and edits normally: semantic search returns 503 and background re-indexing skips quietly.

### Day-to-day commands

| Command | Purpose |
|---|---|
| `./run.sh start` | Start (bootstraps `.env` and runtime on first run) |
| `./run.sh stop` | Stop the service |
| `./run.sh restart` | Restart |
| `./run.sh status` | Show process, port, config, data directory and logs |
| `./run.sh setup` | Initialise only (`.env` + dependencies), do not start |
| `./run.sh model [args]` | Download / check the embedding model |
| `./run.sh python <script> [args]` | Run a script with the project interpreter |

Logs and PID files default to `./.run/logs/` (override with `LOG_DIR` in `.env`).

---

## Configuration: edit only `.env`

Every tunable lives in the project-root `.env`; no personal paths remain in code. `./run.sh start` or `./run.sh setup` creates it from `.env.example` and generates the secret automatically. You can also copy it manually:

```bash
cp .env.example .env
```

### Common settings (usually the only ones you need)

| Variable | Default | Description |
|---|---|---|
| `OPS_WIKI_SECRET_KEY` | auto-generated | Session signing secret; **keep it private**; generated and written back when empty |
| `OPS_WIKI_HOST` | `127.0.0.1` | Bind address; use `0.0.0.0` for LAN / public access (with HTTPS and strong passwords) |
| `OPS_WIKI_PORT` | `5100` | Service port |
| `OPS_WIKI_DATA_DIR` | `./data` | Data root for `db/wiki.sqlite`, `imgs/`, `models/embedding/`; relative paths resolve from the project root |
| `OPS_WIKI_EMBED_MODEL` | empty | Model directory; empty means `<DATA_DIR>/models/embedding` |
| `OPS_WIKI_EMBED_REPO` | `Qwen/Qwen3-Embedding-0.6B` | Repository fetched by `./run.sh model`; must be 1024-d |
| `OPS_WIKI_EMBED_DEVICE` | `cpu` | `cpu` or `gpu` (falls back to CPU when CUDA is unavailable) |

### Optional settings

| Variable | Default | Description |
|---|---|---|
| `OPS_WIKI_COOKIE_SECURE` | `0` (example file) | Set `1` behind HTTPS; keep `0` for local HTTP or browsers will not send the session cookie |
| `OPS_WIKI_TOTP_SECRET` | empty | Empty disables 2FA; set a base32 secret to enable (see TOTP below) |
| `OPS_WIKI_ALLOW_REGISTRATION` | `0` | Public registration; off by default — add users via the admin panel or CLI |
| `OPS_WIKI_TRUST_PROXY` | `1` | Trust `X-Forwarded-*` behind a reverse proxy; set `0` for direct access |
| `OPS_WIKI_HSTS` | `0` | Set `1` under HTTPS to enable `Strict-Transport-Security` |
| `OPS_WIKI_MAIL_SERVER` / `_PORT` / `_USERNAME` / `_PASSWORD` / `_SENDER` | empty | Share notification emails; falls back to logging when unset |
| `LOG_DIR` | `./.run/logs` | Log / PID directory |
| `PYTHON_BIN` / `CONDA_ENV` / `CONDA_BASE` | auto-detected | Override interpreter or conda environment (`CONDA_ENV` defaults to `wiki`) |

### Data directory

Default `<project>/data/` (git-ignored):

```text
data/
├── db/wiki.sqlite        # business tables + vector tables (WAL)
├── imgs/                 # uploaded / imported / localised images
└── models/embedding/     # semantic model (downloaded by ./run.sh model)
```

Back up both `data/` and `.env`. The database stores RSA private keys and encrypted content, so protect it as sensitive data.

### Enable TOTP 2FA (optional)

```bash
./run.sh python scripts/init_security_env.py --enable-totp --account your@email
```

The command writes `OPS_WIKI_TOTP_SECRET` and `.run/logs/totp-setup.txt` (with an `otpauth://` URI). Import it into your authenticator first, then restart. **Never enable TOTP remotely when you cannot retrieve the secret.** To disable it, clear `OPS_WIKI_TOTP_SECRET` in `.env` and restart.

---

## Usage

### Accounts and user management

- **Bootstrap**: an empty database creates `admin / 123456` (no bound email) on first start; the first page load shows a hint that disappears after the admin's first login.
- **Forced password change**: initial-password accounts (bootstrapped admin, admin-created users, reset users) must change it after login; the backend returns 403 for other non-GET requests, so scripts cannot bypass the dialog.
- **Admin panel**: list users (role / status / last login / still on initial password / has API key), create users, edit nickname and email, grant / revoke admin, reset passwords, approve and deactivate.
- **Email rules**: the email is the login name, case-insensitive and unique; once bound it cannot be unbound, only rebound by an admin; binding an email to the admin disables the `admin` alias.
- **Role rules**: you cannot revoke your own admin role, revoke an admin without a bound email (it would lock the account out), reset your own password or deactivate yourself.
- **Default API key per user**: every account (including admins) gets one read-only key at creation; existing users are backfilled on startup.

### Documents and editor

- Unlimited tree of `document` folders and `article` pages; drag to move, multi-select batch move, context-menu rename, batch grant / transfer, unique sibling titles.
- **Owner editing surface**: vendored Vditor IR (instant rendering) — typing `# `, `- `, `- [ ]`, `> `, ```` ```mermaid ````, `$$...$$` renders in place; Enter starts a new paragraph / list item; edit table cells directly; the toolbar offers undo/redo, headings, bold/italic/strikethrough, lists, tasks, quotes, code, tables, links and image upload.
- **Read-only view**: non-owners get block-by-block rendering (`marked → KaTeX → DOMPurify → Mermaid`); a broken block only affects itself. Keyword highlighting is read-only.
- **Saving**: `Ctrl/⌘+S` saves immediately; typing stops for one minute triggers autosave; the title bar renames the document and updates the sidebar.
- **Password lock** (articles only): once locked, everyone (including the owner) must enter the password on every open; only a hash is stored; locked articles are excluded from the semantic index; an unlock lasts for that view only.
- **Document protection**: context-menu toggle (owner only). When on, the node and its entire subtree are invisible / unreadable to the API and excluded from search; the web UI is unaffected.
- **Sharing and transfer**: share with active users (they need an RSA public key); batch grant supports recursion; transfer re-encrypts encrypted articles with the new owner's public key; sharing sends an email (logs when SMTP is unset).
- **Images**: paste / drag / toolbar upload all go through `/api/images/upload` — magic-byte validation, 20MB per image, random filenames.

### File import and remote images

- Import `.md` / `.txt` and common source files, `.docx` / `.doc` (Word) and `.xlsx` / `.xlsm` (Excel).
- Word: heading styles become Markdown headings, images keep their original positions, embedded and linked images are stored locally, hyperlinks become Markdown links; legacy `.doc` needs LibreOffice headless to convert to `.docx`.
- Excel: each sheet becomes a Markdown table.
- Remote images in Markdown / Word are downloaded and rewritten on import; 20MB per image, 120s budget per document, 6 concurrent downloads, private / loopback addresses rejected (SSRF guard); failures keep the original URL.
- The account menu → "Fix images" runs a background batch localisation for all your unlocked articles (idempotent, repeatable).

### Semantic search

- Switch the sidebar to "Semantic" and search in natural language; results show title, snippet and cosine similarity.
- Indexed with `sqlite-vec` + a local 1024-d embedding model in the same database; articles are chunked with their title prefix and overlap.
- Saving / creating / renaming / importing queues an async rebuild (deduplicated per article; a toast reports completion); deletion cleans up the index.
- Results respect node permissions and exclude locked articles; API-key calls additionally exclude protected subtrees.
- New articles are indexed automatically; rebuild or switch models with:

```bash
./run.sh python scripts/build_vectors.py              # incremental (content fingerprint)
./run.sh python scripts/build_vectors.py --rebuild    # wipe and rebuild everything
./run.sh python scripts/build_vectors.py --node-id 10 --force
./run.sh python scripts/build_vectors.py --prune      # drop stale chunks of deleted nodes
```

### Read-only API keys for machine access

Every account gets a `default` key at creation. The plaintext is shown once on rotation; only the sha256 hash and prefix are stored.

- Send `X-API-Key: owk_...` or `Authorization: Bearer owk_...`
- **Globally read-only**: `POST / PUT / DELETE / PATCH` with a key always returns `403`; writes happen only in the web UI
- A key acts as its owner's read-only identity (owned nodes + granted nodes)
- Unreadable: protected subtrees (hidden from lists, 403 on detail, excluded from title / semantic search) and locked articles (403 on detail, excluded from search)
- In the web UI, Account → API key shows the prefix and allows regenerate + copy once (5/hour); no endpoint ever returns someone else's key

```bash
KEY="owk_xxx"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/auth/me"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/nodes?flat=true"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/nodes/search?q=deploy"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/nodes/semantic-search?q=deploy&limit=5"
```

The built-in **API Docs** (account menu → API Docs) shows parameters, fields, status codes and curl / Python / Java samples in tabs. Its single source of truth is `web/static/api-docs.json` (bilingual).

Main endpoint groups (the built-in docs are authoritative):

| Group | Prefix | Description |
|---|---|---|
| Auth | `/api/auth` | Login / logout / password change / profile / own API key; public registration is off by default |
| Documents | `/api` | Node CRUD, tree / flat list, move / batch move, rename, share, grant, transfer, import, images, search, index events |
| Admin | `/api/admin` | User list / create / edit / reset password / approve / deactivate (admin only) |
| Pages & static | `/`, `/images/<file>`, `/static/...` | SPA entry, authenticated images, static assets |

### Internationalization

- English is the default; both the login page and top bar offer a 中 | EN switch persisted in the browser (localStorage + cookie) and applied to frontend and backend.
- The backend keys its English dictionary by the Chinese source string and translates at the JSON boundary; add new Chinese messages to `EN` / `PATTERNS` in `services/i18n.py`.
- Check consistency before committing:

```bash
./run.sh python scripts/check_i18n.py
```

### User / API key CLI

```bash
./run.sh python scripts/manage_users.py list
./run.sh python scripts/manage_users.py create --email user@example.com --nickname Name [--admin]
./run.sh python scripts/manage_users.py passwd --email user@example.com
# while the bootstrapped admin has no email: --email admin

./run.sh python scripts/manage_api_key.py create --user user@example.com --name ai-coach [--days 365]
./run.sh python scripts/manage_api_key.py list [--user user@example.com]
./run.sh python scripts/manage_api_key.py revoke <key_id>
```

> The plaintext key is printed once at creation; if lost, revoke it or regenerate from the UI.

---

## Engineering highlights

### 1. Content encryption and permission model

- Article bodies are encrypted with a random AES-256-GCM key, which is then wrapped with the owner's RSA-2048 public key (RSA-OAEP-SHA256); a stolen database file stays unreadable.
- Sharing / transfer rewraps the key with the new owner's public key; every user has an independent RSA key pair, private keys stay server-side.
- Locked articles require the password on every open (no cross-request unlock) and are excluded from the semantic index and API; document protection excludes whole subtrees by walking the **full ancestor chain** for API requests.
- Permission filtering covers lists, detail, title search, semantic search, move / import / delete; nodes can never be attached under another user's tree.

### 2. Security baseline (on by default and enforced in code)

- API keys store only a sha256 hash + prefix; a `before_request` guard enforces read-only globally rather than relying on individual routes.
- Initial-password accounts are blocked from writes at the backend: only change-password / logout / re-login pass, so forced changes do not rely on the frontend dialog.
- Login: IP 20 / 5 min + account 10 / 15 min rate limits; unknown accounts still run a dummy scrypt to reduce timing enumeration; optional TOTP.
- Every non-GET request checks same-origin `Origin` / `Referer`; uploads are verified by magic bytes and capped at 20MB; request body limit 64MB.
- Security headers: CSP `script-src 'self'` plus sha256 hashes for 3 Vditor vendor files; `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`, `X-Robots-Tag`; direct `/images/*.svg` visits get a sandbox CSP.
- XSS defense: the read path runs `marked → KaTeX → DOMPurify` and fails closed when DOMPurify is missing; Mermaid uses `securityLevel: 'antiscript'` and the SVG is sanitised by DOMPurify again.
- Remote-image fetching guards against SSRF (http/https only, private / loopback / link-local addresses rejected, per-hop redirect checks) with time and size budgets.
- `SECRET_KEY` never lives in source or Git; `.env` has mode 600.

### 3. Dual editor pipeline (Vditor IR + block read-only rendering)

- The editing surface uses a locally vendored **Vditor 3.10.8 (MIT)** in IR mode under `web/static/vendor/vditor/` — **no CDN**; lazy-loaded so the login page and read-only views never load it.
- The read-only surface keeps the in-house block pipeline: each block is parsed / sanitised / rendered on its own, and a broken block shows only a local error plus raw Markdown instead of breaking the page.
- Markdown remains the only storage format (hidden `#markdown-editor` source cache); `getValue()` syncs back through a 600ms debounce, keeping the save / autosave / lock / share pipelines unchanged.
- Image upload plugs into Vditor's `upload.handler` and returns `{msg, code:0, data:{errFiles, succMap}}`, still using the app's auth and magic-byte validation.
- Recompute and replace the CSP hashes after upgrading Vditor (see below).

### 4. Local semantic search and async indexing

- The `sqlite-vec` virtual table lives in the same database; vectors are 1024-d and L2-normalised, with an enlarged KNN candidate pool deduplicated per node.
- Supports BGE (bert family: right padding + `[CLS]` pooling + Chinese retrieval instruction) and Qwen3 (left padding + last-token pooling + English retrieval instruction), chosen at runtime from `config.json`'s `model_type`.
- Chunks start with `# title`, accumulate blank-line paragraphs greedily with 15% overlap, and use a content fingerprint (title + plaintext SHA-256) for incremental updates.
- Rebuilds after save run through a background thread + deduplicating queue + in-process events; the page polls `index-events` for toasts and requests never block; gunicorn runs a single worker to share the model and event memory.
- Graceful degradation without a model / dependencies: search returns 503 and indexing skips quietly, leaving editing and everything else untouched.

### 5. Account lifecycle and read-only API design

- Account creation always goes through `services/users.py::provision_user()`: password hash, RSA key pair, initial-password flag and default API key in one place.
- Default key plaintext is never echoed; rotation is rate-limited and the old key dies immediately; admin user lists only expose a `has_api_key` boolean.
- API docs are driven by the single `web/static/api-docs.json` source, rendered in tabs and refreshed on language change; docs only list read-only endpoints.
- Old databases get missing columns and keys on startup (`_migrate_schema`, `_bootstrap_admin`, `_init_vector_schema` are all idempotent).

### 6. Imports, remote images and frontend experience

- Word import preserves paragraph / image / link order; `.doc` locates LibreOffice automatically (including the default macOS path); Excel sheets become tables; imported content is encrypted and queued for indexing.
- Remote-image localisation downloads concurrently with deduplication, leaves code blocks and inline code untouched, rewrites reference-style image definitions only when used, and keeps failed URLs; the bulk job runs in the background with progress polling.
- The frontend uses no framework and no build step; Ink & Paper design tokens are centralised; the top bar keeps only the language pill and account dropdown; all copy goes through i18n and `check_i18n.py` verifies frontend/backend coverage.
- The backend is layered as `core / models / routes / services`; config, data, logs and secrets are all external and git-ignored.

---

## Project layout

```text
ops-wiki/
├── run.sh                     # one-shot setup + start / stop / status / model download
├── .env.example               # the single config template (copy to .env and edit)
├── requirements.txt           # Linux / Windows dependencies (CPU PyTorch)
├── requirements-mac-arm.txt   # macOS Apple Silicon dependencies
├── wsgi.py                    # WSGI entry point
├── scripts/
│   ├── init_security_env.py   # generate / complete .env and optional TOTP
│   ├── download_model.py      # download the embedding model
│   ├── build_vectors.py       # bulk / rebuild vector index
│   ├── manage_users.py        # user management CLI
│   ├── manage_api_key.py      # API key management CLI
│   └── check_i18n.py          # Chinese/English consistency check
├── src/ops_wiki/
│   ├── core/                  # app factory, config, extensions
│   ├── models/                # User / Node / NodePermission / ApiKey
│   ├── routes/                # auth / views / admin blueprints
│   └── services/              # crypto, accounts, security, retrieval, index, images, i18n
└── web/
    ├── templates/index.html   # single-page app entry
    └── static/
        ├── css/style.css      # Ink & Paper styles and design tokens
        ├── js/                # vanilla JS modules (no build)
        └── vendor/            # vendored Vditor / Mermaid / KaTeX / DOMPurify
```

---

## Operations and upgrades

### Backup

Back up `data/` (`db/wiki.sqlite` plus WAL files, `imgs/`) and `.env`. The database stores RSA private keys and encrypted content, so restrict access. Copying while the service is stopped is safest (or use SQLite's online backup).

### Reset the admin password

```bash
./run.sh python scripts/manage_users.py passwd --email admin
```

The next login still requires a forced password change.

### Update CSP hashes after upgrading Vditor

Vditor injects its icon pack and language bundles inline, so the CSP allows only the sha256 hashes of these three pinned files. After upgrading, recompute and replace `_APP_CSP` in `src/ops_wiki/core/app.py` (never switch to `unsafe-inline` / `eval`):

```bash
cd web/static/vendor/vditor/dist/js
for f in icons/ant.js i18n/zh_CN.js i18n/en_US.js; do
  printf '%s sha256-%s\n' "$f" "$(openssl dgst -sha256 -binary "$f" | openssl base64 -A)"
done
```

### Public-access recommendations

The app listens on `127.0.0.1` by default, which suits local use. To expose it:

1. Prefer an **HTTPS reverse proxy** (Nginx / Caddy) or a **VPN / private network** (Tailscale / WireGuard) for access control and transport encryption.
2. Set `OPS_WIKI_COOKIE_SECURE=1` in `.env` and keep public registration off (`OPS_WIKI_ALLOW_REGISTRATION=0`).
3. Use a long, unique password; enable TOTP if possible; set `OPS_WIKI_HSTS=1` and `OPS_WIKI_ALLOWED_ORIGINS` as needed.
4. Keep `OPS_WIKI_TRUST_PROXY=1` behind a reverse proxy and make sure only the trusted proxy can reach the app port.

## License

MIT License — see [LICENSE](LICENSE).
