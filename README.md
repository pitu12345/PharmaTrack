# PharmaTrack Nexus — Modern-stack edition v3.0.0

BM Pharma | Electronic proof of delivery. A separate implementation from the PHP v2 release; **no automatic PHP data migration is included**. This is a tested-backend release candidate, not a certified production system.

## Architecture

Browser (React 19.2, TypeScript 5.9, Vite 7, npm) → same-origin `/api` reverse proxy → Python 3.13 FastAPI / SQLAlchemy 2 / Pydantic 2 → PostgreSQL 17. SQLite is only used for isolated local demonstration and tests. Argon2 password hashing, hashed bearer sessions, role checks, evidence image sanitization and authenticated encryption, HMAC-linked per-shipment audit history. The React application is responsive; no native APK or offline sync is provided. The UI uses actual API data rather than invented metrics.

## Quick start on Windows (PowerShell)

Install Node.js 22 (22.12 or newer) and Python 3.13, then extract the ZIP and open a terminal in the folder containing this README and package.json.

Terminal 1:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
$env:PHARMATRACK_DEMO = '1'
Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Terminal 2, same project root:

```powershell
npm run install:web
npm run dev
```

Open http://127.0.0.1:5173 (or the exact URL Vite prints). Demo accounts:

| User | Password | Role |
|---|---|---|
| admin | DemoAdmin!2026 | Administrator |
| warehouse | DemoWarehouse!2026 | Warehouse |
| driver | DemoDriver!2026 | Driver |
| qa | DemoQuality!2026 | Quality assurance |

A fictional shipment is seeded. Demo OTP is shown on the driver screen and is never sent to a real phone. Demo DB persists in `demo.db` in the working directory; stop the backend and delete that file to reset. Never enter actual customer data in demo mode. Login sessions are held in frontend memory and reloading the page requires signing in again.

## Groq-first AI

Set environment variables before starting the API (or `.env` for Docker Compose). Do not put secrets in the React project. `GROQ_API_KEY` is required for Groq. `GROQ_MODEL` defaults to `openai/gpt-oss-20b`; verify availability in your Groq console. Optional `FALLBACK_URL`, `FALLBACK_KEY`, `FALLBACK_MODEL` configure one OpenAI-compatible secondary provider (for example OpenRouter, using a currently available free model ID and endpoint). AI receives only aggregate shipment counts; customer names, invoice details and images are not transmitted. If both providers fail, local rules provide recommendations. No AI response can update shipment status. Free-tier limits and terms vary; no uptime or unlimited access is promised. Live provider calls were not tested.

## Workflow

1. Admin creates users, warehouse creates customers and multi-line manifests. Record registered coordinates where authorized. Warehouse dispatches.
2. Driver signs in, opens assigned shipment, captures GPS or declares unavailable. Enter each carton code `INVOICE-C1`, `INVOICE-C2`, etc. The codes must already be printed on physical cartons; automatic label printing and camera barcode decoding are not included.
3. Upload package evidence; capture recipient signature or signed challan, or request OTP. For refusal or office verification, enter explanation and received quantities. No customer portal is necessary.
4. OTP with full receipt, full scans, good condition, nearby GPS with sufficient accuracy, package image and no exact duplicate across shipments can produce a verified status. All other completed receipts enter review. Coordinates and images are corroborating evidence, not independent proof. Office verification and signature/challan authenticity require human review. Refusal cannot be promoted to verified by the existing QA endpoint.
5. QA records a decision and reference; warehouse records unaccepted stock quarantine intake. Batch trace, audit inspection, CSV export and browser print are available. Printing is not a digitally signed PDF certificate. Direct SWIL API access is not included.

## PostgreSQL staging on a VPS using Docker

Install Docker Engine and Compose v2. Copy `.env.example` to `.env`. Use distinct randomly generated secrets, a unique URL-safe hexadecimal database password and strong admin password of 14+ characters. `APP_SECRET` is used to derive the evidence encryption key and audit HMAC key; preserve it securely, never change it without a designed migration. The initial admin password applies only at first bootstrap.

```
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose logs -f api
```

The web service binds only to loopback port 8080. Configure a trusted reverse proxy on the host with a real domain, HTTPS, HSTS, rate and body-size limits; do not publish the internal API or database. The frontend uses relative API paths, so no CORS configuration is needed. For a secure remote staging preview use an SSH tunnel or authenticated HTTPS proxy. Docker files are supplied but Docker images were not built here. The API initializes its tables on first start; a versioned migration strategy must be adopted before upgrading a real database. Back up PostgreSQL and the encryption secret separately and test restoration.

Hostinger PHP-only shared hosting is not suitable for this persistent Python + PostgreSQL stack. Use a VPS or managed Python application and PostgreSQL environment. React static assets alone can be hosted separately, but the API reverse proxy must be configured.

## Messaging and ERP

`SMS_ADAPTER_URL` must point to a company-controlled HTTPS messaging endpoint. It accepts POST JSON `{ "to": "registered mobile", "message": "..." }` and `Authorization: Bearer <SMS_ADAPTER_KEY>`; it must return 2xx only when the provider accepts the request. Implement actual provider integration, delivery receipts, customer consent and applicable Indian DLT templates before go-live. No actual provider is bundled. If unavailable, use signature/challan/office review. No WhatsApp messaging adapter is currently included.

The `/api/export` endpoint generates sanitized per-product delivery CSV. Agree SWIL field mapping, product/customer IDs, retry/idempotency behavior and reconciliation with the vendor. Live connector and import pipeline remain to be built. No credentials are embedded.

## Tests and release gates

From root: `python tests/test_api.py` (inside the installed Python environment). `npm run build` requires installed npm dependencies. The backend test uses temporary SQLite and fictional data. See TEST-RESULTS.txt for actual verified results.

Before production: resolve missing dependency lockfiles and run vulnerability scanning; validate PostgreSQL schema/transactions, concurrency and migrations; enforce user lifecycle, MFA/password recovery, IP/username throttling under concurrent requests, and privileged audit access policies; test React build, browser interactions, mobile GPS/camera/signatures, accessibility and device compatibility; perform load tests and disaster recovery; implement offline sync or agree an online-only operational SOP; configure live messaging/ERP and test failover; agree retention and lawful consent; complete security penetration testing, pharmaceutical QA and business acceptance. Audit chains are tamper-evident but not immutable against a privileged operator holding the key. No cold-chain sensor integration is included. No native app is delivered. The package is not approved to handle live pharmaceutical records yet.
