# Architecture
Browser/PWA -> Axios REST -> FastAPI -> SQLAlchemy -> PostgreSQL.
Authentication: Argon2 password hashes, short-lived JWT access token in memory, rotating hashed refresh session with HTTP-only cookie. Optional Google OIDC authorization code with PKCE, state, nonce and ID-token signature verification.
Purchase: validate request -> authenticate -> lock user row -> verify approved merchant -> check idempotency -> check available credit -> insert transaction and two journal lines -> commit. Repayment/refund: same lock and atomic posting; refund cannot exceed original purchase or current outstanding balance in this simplified sandbox. Excess refunds after repayments are unsupported.
Reports: query scoped user transaction rows -> serialize PDF, CSV or XLSX. Imported expenses are independent records.
Admin: role check -> approve demo merchant. No real merchant settlement.
