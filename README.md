# ScreditPay_Proactive

Mobile-first React/TypeScript/MUI + Vite + Axios application, FastAPI API and PostgreSQL. No real funds move. Merchant names are demonstration labels and do not represent partnerships.

## Start on Windows, macOS or Linux
Install Docker Desktop (with Compose). Open a terminal in this folder.

```sh
# Windows PowerShell: Copy-Item .env.example .env
# macOS/Linux:
cp .env.example .env
# Edit .env: replace JWT_SECRET, POSTGRES_PASSWORD and ADMIN_PASSWORD.
docker compose up --build
```
Open http://localhost:5173 and register a customer. API docs: http://localhost:8000/docs. Admin: email/password from your .env. To stop: `docker compose down`. To remove all demo data: `docker compose down -v` (destructive).

## Try the demo
Register, select an eligible merchant, confirm a sandbox purchase, inspect credit and transaction history, simulate a partial refund or repayment, export PDF/CSV/XLSX, import external expenses, set a budget and register a merchant. Approve the merchant using the admin account. All amounts are stored as integer paise. The credit limit is 5,000,000 paise (INR 50,000). The API locks the user row before mutating financial balances and posts two balanced journal lines per transaction. Imports are separate from the ledger. Billing is a current-month summary, not a formal closed statement. PDF exports are demo statements, not merchant tax invoices.

## Google sign-in (optional)
Create your own Google OAuth web client and configure the authorized redirect URI `http://localhost:8000/api/v1/auth/google/callback`. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env and restart Compose. The button appears when configured. OAuth accounts are isolated from password accounts, identified by provider subject. Refresh cookies restore sessions automatically. Google OAuth has not been live-tested. HTTPS, secure cookies, a configured CORS origin and a frontend URL on the same site are needed for deployment. Default values are local-development only.

## Local development
Run PostgreSQL yourself and set DATABASE_URL to a `postgresql+psycopg://...` URL. In backend: `python -m venv .venv`, activate, `pip install -r requirements.txt`, `uvicorn app.main:app --reload`. In frontend: `npm install`, `npm run dev`. Set `VITE_API_URL` for an alternate API address. SQLite fallback supports account/report tests but deliberately rejects financial mutations because it lacks PostgreSQL row-level locking. On mobile, use an HTTPS same-site deployment with the correct API URL; localhost refers to the phone itself. The web app includes a basic manifest and service worker, not native binaries or offline payments.

## Tests
`cd backend && python -m pytest -q` runs SQLite authentication, import, export, session and authorization smoke tests. Two tests passed in the build environment. PostgreSQL payment concurrency, OAuth provider calls, browser build and Docker end-to-end execution have not been verified. The environment lacked Docker/PostgreSQL and cached npm dependencies. Install dependencies and run `npm run build` locally.

## Scope / limitations
This is a complete source package for the implemented sandbox MVP, NOT the entire production specification. No real payments, UPI/QR rail, KYC/KYB, lender underwriting, native app packages, OTP/Apple login, full merchant portal/SDK, order integrations, invoice upload, formal billing-cycle closure, family sharing, AI assistant, fraud system, mandates, notification delivery, audit-grade immutable ledger, migrations, or production infrastructure are included. Refunds and credit approvals are explicitly demo actions. For production, implement provider-driven authorization, settlement, reconciliation, compliance, secure session lifecycle/revocation, rate limiting, security reviews, migrations, data retention and independently tested concurrency. Tax is not waived. Never use this sandbox to hold real financial data or process real funds.
