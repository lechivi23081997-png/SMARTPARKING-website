# AGENTS.md

Guidance for AI coding sessions in this repository. The product UI, README, and `docs/` are written in **Vietnamese**; code identifiers and most code comments/docstrings are English. Do not translate existing Vietnamese UI copy or docs unless explicitly asked.

## Repository layout

One repo, four loosely-coupled parts (no root `package.json`, task runner, or CI):

- `backend/` — FastAPI + SQLAlchemy 2 + Alembic + SQLite (WAL) + Paho MQTT. All business logic and auth.
- `frontend/` — React 19 + TypeScript + Vite. No router, state, data-fetching, or CSS-framework libraries.
- `edge-pi/` — Raspberry Pi edge simulator/runtime. Imported by backend tests; not a standalone server.
- `infra/` — Mosquitto config, Nginx site, systemd unit, and the SQLite backup/restore script.

Development happens on Windows/PowerShell; production target is Raspberry Pi 5 (Linux).

## Commands

All **backend** commands run with `backend/` as the working directory. The venv already exists at `backend/.venv` (Python 3.12); call its interpreter directly instead of activating (avoids PowerShell execution-policy issues). `backend/.env` is read relative to the current directory, so the cwd matters.

```powershell
# from backend/
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env              # only if backend/.env is missing
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1

.\.venv\Scripts\python.exe -m pytest                                  # full suite, fast and self-contained
.\.venv\Scripts\python.exe -m pytest tests/test_phase1_upgrade.py     # one file
.\.venv\Scripts\python.exe -m pytest tests/test_phase1_upgrade.py -k seed_is_idempotent

.\.venv\Scripts\python.exe scripts\seed_demo.py [--password <pw>]     # idempotent 16-slot demo data
.\.venv\Scripts\python.exe scripts\create_admin.py --seed-fixed       # idempotent admin/operator seed
```

All API routes are under `/api/v1`; health is `/api/v1/health`, and Swagger docs are at `http://127.0.0.1:8000/docs` (docs are disabled when `ENVIRONMENT=production`).

**Frontend** commands run from `frontend/`:

```powershell
npm install
npm run dev          # http://127.0.0.1:5173 ; Vite proxies /api -> http://127.0.0.1:8000
npm run build        # tsc -b && vite build — the typecheck + bundle gate
npm run typecheck    # tsc -b --noEmit
```

There is **no frontend test runner, ESLint, or formatter config**, and no `.github/` CI or pre-commit config. Do not run `npm test` or `npm run lint` (they do not exist); verify frontend changes with `npm run build`. The build may print a non-fatal "chunk larger than 500 kB" warning.

**Infra:** `docker compose up -d` from the repo root starts **only Mosquitto** (`:1883`, WebSocket `:9001`); it does not start the app. A broker is optional for local dev and tests — MQTT is sent by a background outbox worker.

## Testing rules (backend)

- There is **no `conftest.py` and no pytest-fixture setup**. Tests are `unittest.TestCase` classes. Each `setUp` creates a temp SQLite file, sets `SQLITE_DB_PATH` and `JWT_SECRET_KEY` (sometimes `PAYMENT_WEBHOOK_SECRET`), calls `get_settings.cache_clear()`, runs Alembic `upgrade head` programmatically, builds its own engine/session factory, and overrides `app.dependency_overrides[get_db]`. `tearDown` restores env vars, clears the settings cache and dependency overrides, disposes the engine, and deletes the temp directory. Copy this exact pattern; leaking env/global state causes cross-file failures.
- Tests need **no Mosquitto, network, or API keys** (the Gemini chatbot has an offline fallback). `tests/test_stage_04_06_simulator_e2e_backup.py` prepends `edge-pi/` and `infra/scripts/` to `sys.path` and imports `simulator`, `runtime.*`, and `backup_sqlite` as top-level modules — always run pytest from `backend/` so `app` and `pytest.ini` (`pythonpath = .`, `testpaths = tests`) resolve.
- **Schema-change trap:** `tests/test_database_schema.py` hard-codes the exact schema: the baseline `EXPECTED_TABLES` set (23 tables), the head set (`EXPECTED_TABLES | {"revoked_tokens", "mqtt_outbox"}` = 25), exactly **13 triggers**, PRAGMA values, and a full migration cycle including `downgrade` to `0001_initial_schema` and to `base`. If a new Alembic migration adds/removes a table or trigger, update those constants/assertions in the same change and make the migration reversible. SQLite migrations run with `render_as_batch=True`.

## Backend conventions

- **Layering (verified in code):** `app/api/v1/*.py` routes + `deps.py` (auth/RBAC) → `app/services/` (all business logic, transactions, audit/notification) → `app/repositories/` (query wrappers; they never call `commit()`) → `app/models/`. Pydantic shapes live in `app/schemas/`. Routes contain no direct ORM/session writes; keep it that way.
- **Write transactions:** wrap every write in `with begin_immediate(db):` (issues SQLite `BEGIN IMMEDIATE`); never enter it while a transaction is already open. `get_current_token_context` deliberately ends the auth read transaction (`db.expunge` + `rollback`) so handlers/services can open the write transaction.
- **Errors:** raise a `DomainError` subclass from `app/core/exceptions.py` (`BadRequestError`, `UnauthorizedError`, `ForbiddenError`, `NotFoundError`, `ConflictError`, `UnprocessableError`); it serializes to `{detail, code}`. Translate `IntegrityError` through `map_integrity_error` — many invariants are enforced by SQLite triggers that return stable error codes.
- **One process, one writer:** keep uvicorn at `--workers 1`. The FastAPI lifespan starts three in-process workers (booking expiry, MQTT outbox, file deletion); extra workers duplicate them and worsen SQLite lock contention. SQLite runs in WAL with per-connection PRAGMAs defined in `app/core/database.py`; the DB defaults to `backend/storage/smart_parking.db` (gitignored).
- **MQTT is a transactional outbox:** request paths only insert `mqtt_outbox` rows; `app/workers/mqtt_outbox_worker.py` publishes outside the DB transaction and handles ACK timeouts/retries. Do not call the broker directly from request handlers.
- **Config/secrets:** all settings are declared in `app/core/config.py` (pydantic-settings; environment variables override `backend/.env`). In `ENVIRONMENT=production`, startup refuses a short/placeholder `JWT_SECRET_KEY` or the default staff passwords while `AUTO_SEED_FIXED_ACCOUNTS` is on.
- **Timestamps:** use `app/core/types.py` (`UTCDateTime`, `utc_now()` → UTC `...Z` strings); do not use SQLite `CURRENT_TIMESTAMP`.
- **Accounts/roles:** fixed Admin + Operator are seeded idempotently at startup and via `create_admin.py --seed-fixed`; `admin`/`operator` cannot be created through the public `/register` endpoint (self-registration is `user` only). Dev defaults: admin `0900000001` / `Admin@123456`, operator `0900000002` / `Operator@123456` (also in `README.md` and `backend/.env.example`). Each User may have only one active vehicle (partial unique index + service + UI).

## Frontend conventions

- **Custom router (not react-router):** routes are a closed `RoutePath` union plus `VALID_ROUTES` in `src/context/RouterContext.tsx` (hash-or-history hybrid), hand-matched in `src/App.tsx`; the role nav arrays are also defined in `App.tsx`. To add a page: extend the union and `VALID_ROUTES`, add an `App.tsx` render branch, and add its nav item. Unknown paths normalize to `/`.
- **API client:** every endpoint is a function in `src/api/client.ts` (hand-written; there is no codegen) with shared types in `src/types/api.ts`; add new calls there. The auth session is persisted in `sessionStorage` under `smart_parking_auth_v1` (`context/AuthContext.tsx`), and any 401 (except login/register) dispatches the `smart-parking:unauthorized` window event.
- **API base URL:** with no `frontend/.env`, `VITE_API_BASE_URL` is empty and calls use relative `/api/...` through the Vite proxy. Setting it (as `frontend/.env.example` does) makes calls go directly to that origin; CORS already allows `http://127.0.0.1:5173`.
- **Styling:** no Tailwind or CSS-in-JS. Design tokens are in `src/styles/tokens.css` and all component styles live in one large `src/styles/global.css`; theming is `.theme-root[data-theme="light|dark"]` applied by the layouts. Reuse existing tokens/classes instead of adding a framework or per-component CSS files.
- **Live updates** use the visibility-aware `src/hooks/useAutoPolling.ts`; there are no WebSockets.

## Edge and deployment

- `edge-pi/simulator.py` plus `edge-pi/runtime/` simulate camera/AI, barrier, loop sensor, and MQTT. `simulator.py` has no `__main__`; it is exercised through the backend E2E tests. Edge code must never authorize barrier access — it reports events to the backend and executes backend commands.
- Raspberry Pi deployment shape (changes must preserve it): Nginx serves `frontend/dist`, proxies `/api/` to `127.0.0.1:8000`, and uses `try_files ... /index.html` for the SPA; `infra/systemd/smart-parking-backend.service` runs uvicorn single-worker with `EnvironmentFile=/opt/smart-parking/backend/.env`. Deploy sequence: build the frontend, run `alembic upgrade head`, restart the service. `infra/scripts/backup_sqlite.py` is the WAL-safe backup/restore CLI (also imported by tests).

## Documentation map

- `README.md` — Windows setup, default accounts, demo seeding, VietQR/SePay + Cloudflare tunnel.
- `docs/ARCHITECTURE.md` — components and trust boundaries.
- `docs/database/BUSINESS_CONSTRAINTS.md` — role matrix and booking/pricing/payment/refund/retention rules; `docs/database/SQLITE_STRATEGY.md` — WAL, transactions, indexes, triggers; plus `ERD.md`, `DATA_DICTIONARY.md`, `DATABASE_DESIGN.md`.
- `docs/backend/SERVICE_LAYER_DESIGN.md` — backend layering.
- Docs can lag the executable source; `app/`, Alembic migrations, and tests are authoritative (for example, the live SQLite PRAGMAs are those in `app/core/database.py`).
- `GEMINI.md` is a completed one-off Phase-1 task prompt, not standing project instructions.
