# SteriTrack

SteriTrack is a manufacturing execution and electronic device history record (eDHR) application for a fictional MedTech workflow. It connects inventory traceability, process-order execution, simulated sterilization, versioned quality records, and sequential approvals.

**[Open the application](https://steritrack-demo.onrender.com)**

The application uses fictional data and public demonstration accounts. Sterilization is simulated. It is not validated or certified for manufacturing use. The free hosting instance may take about a minute to wake after inactivity.

## Features

- Searchable process orders, license plates (LPs), materials, batches, and locations, with server-side pagination.
- Assigned → In Progress → Completed → Released lifecycle, with separate room and quality states.
- Atomic start validation prevents two started orders from sharing LPs. Order associations freeze at start.
- Starting also requires non-sterile NS material on every LP, an active sterilization mapping, and an active destination material.
- LP selection shows status, location, active-order reservations, and start-blocking reasons. These are read-time hints; start revalidates atomically. Assigned links remain unreserved.
- Administrators and Production Operators can update LP and production-order links while an order is Assigned.
- User-triggered movement carries all linked LPs through three rooms together.
- Failed sterilization attempts require QA disposition before retry. Passing transforms the material while preserving LP identity, batch, and quantity.
- Versioned checklists, correction revisions, QA approval followed by Production approval, and retained review history.
- Final eDHR snapshots saved in the release transaction, with JSON/PDF exports and SHA-256 integrity checks.
- Administrator maintenance, archive/restore, and version-checked stock adjustments with required reasons and audit history.
- Active process orders protect their required sterilization mappings and destination materials from archival. Material transformation search accepts either material code.
- Transactions for LP move, split, quantity merge, MLP grouping/unpacking, and whole-container movement.
- Light/dark themes, keyboard navigation, and responsive layouts.
- SVG room-transfer playback, transaction receipts, and a compact approval timeline. Motion starts after successful operations; the account menu provides a saved Motion effects preference, initially following the system reduced-motion setting.
- Independent workspace state retains filters, pagination, selections, and unfinished inputs when switching modules. The single Refresh button resets only the active workspace (including filters, selections, pagination, and unfinished inputs) and fetches fresh data with loading and completion/error feedback; logout or a full page reload clears workspace state. The theme toggle is beside the account menu.

## Technology

React, TypeScript, Vite, Python, FastAPI, PostgreSQL, SQLAlchemy, Alembic, and ReportLab in one monorepo. Authentication uses server-side cookie sessions, CSRF protection, and backend role enforcement.

## Workflow scope

The implemented manufacturing flow begins with completed production orders and non-sterile LP stock. Component issue/consumption, production output confirmation, scrap/cost-center accounting, replenishment, and operational analytics are not implemented. Execution uses one seeded, versioned checklist and a fixed three-room path; configurable control-plan/resource designers and scheduled movement are outside the current scope. Accounts are seeded rather than managed through a user-administration screen.

Expired API sessions return the user to sign-in with a clear message and clear workspace state. Archive safeguards prevent configuration needed by active process orders from being removed. Existing orders that were started with invalid stock before validation was added are retained for review; automatic rewind or recovery is not implemented.

## Local setup

Requirements: Python 3.13, Node.js 24, and PostgreSQL. Docker is not required.

### Database

From the repository root in PowerShell:

```powershell
# Set POSTGRES_BIN to your PostgreSQL bin directory if it is not on PATH.
.\scripts\start-local-db.ps1
Copy-Item backend/.env.example backend/.env
```

The helper creates an isolated database under `backend/.local-db`, listening on `127.0.0.1:55432`. It uses local trust authentication; do not expose this development cluster to a network. Stop it with `.\scripts\stop-local-db.ps1`.

For another PostgreSQL instance, set `DATABASE_URL` in the ignored `backend/.env` file. Use the `postgresql+psycopg://` prefix and your own connection details.

### Backend

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/Activate.ps1
python -m pip install -r backend/requirements.lock
Set-Location backend
alembic upgrade head
python -m app.seed
python -m uvicorn app.main:app --reload --port 8000
```

Health endpoint: `http://localhost:8000/api/health`. API documentation: `http://localhost:8000/docs`.

### Frontend

In a second terminal, from the repository root:

```powershell
npm ci
npm run dev
```

Open the Vite URL. The development proxy forwards `/api` requests to FastAPI on port 8000.

## Demonstration accounts

These accounts are intentionally public and restricted to the fictional application dataset. They are not infrastructure credentials. Never reuse their passwords for personal or external services.

| Role | Username | Password |
| --- | --- | --- |
| Administrator | `admin` | `SteriAdmin!2026` |
| Production Operator | `operator` | `SteriOperator!2026` |
| QA Supervisor | `qa` | `SteriQA!2026` |
| Production Supervisor | `production` | `SteriProd!2026` |
| QA Officer (view only) | `qa-viewer` | `SteriView!2026` |

The baseline seeder creates missing records without resetting operational changes. Optional fictional sample data can be generated from `backend`:

```powershell
python -m app.seed_bulk --orders 2000 --locations 1000 --material-pairs 500
```

The generator is additive, can be rerun, and accepts only local database connections. Do not run multiple seeders concurrently.

## Transactions and Master Data

The **Transactions** workspace provides an operation dropdown and a form for the selected operation. All shown fields are required. Missing fields and database validation failures open an error dialog. Every successful operation records the actor, reason, source/destination, and inventory balances in the same database transaction.

| Operation | Behavior |
| --- | --- |
| Move LP | Moves an available, unpacked LP to an active existing location. |
| Split LP | Transfers a positive quantity smaller than the source balance to a new unique LP with the same material, batch, unit, and location. |
| Merge LP → LP | Transfers the full source balance into an existing compatible destination LP; material, batch, unit, and location must match. The empty source remains as a Depleted record with its history. |
| Merge LP → MLP | Groups an intact LP under an existing MLP at the same location. LP identities and balances remain unchanged. |
| Unpack LP | Removes container membership without changing stock quantity or location. |
| Move MLP | Moves the container and all its member LPs atomically. |

An MLP is a container, not additional stock. Its displayed quantity is the sum of its member LP balances; inventory totals count each LP only once. Available stock may be handled after release, while final eDHR snapshots remain unchanged. In-process and quality-held stock stays under Load management. Grouped LPs must be unpacked before process-order start or individual stock operations.

The **Master Data** workspace includes materials, batches, warehouse locations, LPs, MLPs, orders, and material mappings. Authenticated users can browse; Administrators can create, edit permitted fields, archive, and restore records with a reason. Nonempty MLPs cannot be archived or relocated through master-data edits. Use Transactions for their movement and membership changes.

Administrators and Production Operators can perform transactions. The other seeded roles have read-only transaction access. Searchable transaction history is available in the Transactions workspace, and Inventory retains the LP ledger.

After updating an existing database, run `alembic upgrade head`. Migration `0004_lp_transactions` adds MLP containers, optional LP membership, and transaction metadata without resetting existing data.

## Development checks

```powershell
# Repository root
npm run build

# Backend directory
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The ordinary backend suite runs isolated workflow, HTTP, inventory, reporting, migration, and configuration checks. Six PostgreSQL concurrency checks are opt-in:

```powershell
# Backend directory; use the isolated local development database.
$env:STERITRACK_TEST_DATABASE_URL = 'postgresql+psycopg://steritrack@127.0.0.1:55432/steritrack'
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_postgres_concurrency.py -v
Remove-Item Env:STERITRACK_TEST_DATABASE_URL
```

Concurrency tests use temporary schemas and separate transactions; they cover shared-LP starts, group movements, stale stock adjustments, split overdraw, duplicate merges, and duplicate MLP membership. Do not run them against a hosted database. GitHub Actions runs the frontend build and isolated backend suite.

## Hosting

`render.yaml` and `scripts/render-build.sh` / `scripts/render-start.sh` configure a Python service that serves the compiled frontend and API at one HTTPS origin. PostgreSQL is hosted separately. Startup applies migrations and starts one Uvicorn worker without seeding data. Deployments are manual.

Configure the following in the hosting provider's environment settings:

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Private PostgreSQL connection URL using `postgresql+psycopg://` and TLS |
| `FRONTEND_ORIGIN` | Actual HTTPS application origin, without a trailing slash |
| `ENVIRONMENT` | `production` |
| `SESSION_COOKIE_SECURE` | `true` |
| `SERVE_FRONTEND` | `true` |

Production settings reject insecure session cookies, a non-HTTPS frontend origin, and non-PostgreSQL databases. For local single-origin hosting, build the frontend and set `SERVE_FRONTEND=true` before starting FastAPI.

## Configuration security

Store credentials in local environment files or the hosting provider's secret settings. Never put them in frontend code, `VITE_*` variables, or tracked configuration. `.env.example` contains safe local defaults only.

Git ignores environment overrides, private keys, common credential files, local cloud configuration, database files, exports, logs, dependencies, and private working documents. Ignore rules do not remove tracked files or erase history. If a real credential is committed, revoke or rotate it and remove it from history as needed.
