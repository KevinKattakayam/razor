# Local configuration reference

For the ordinary offline demonstration, run `python scripts/run_demo.py`; no `.env` file is required. The launcher chooses a new temporary directory, binds `127.0.0.1`, generates separate owner-only console, agent, principal and investigator credential files, and sets the runtime paths below. It clears provider and hosted-narrative credentials for that process. `--directory PATH --reuse` restarts only a launcher-marked directory; there is no reset command.

| Setting | Local meaning | Default / boundary |
|---|---|---|
| `APP_ENV` | `development`, `test`, `production` (`prod` accepted) | `development`; invalid value fails startup. Local financial simulation fails startup in production. |
| `RAZOR_ENABLE_LOCAL_SIMULATION`, `RAZOR_LOCAL_FIREWALL_DB` | Opt-in local financial API and SQLite path | Disabled; `1` requires a path. API also requires loopback. |
| `RAZOR_RUNTIME_DIR` | A6 visual state and audit SQLite directory | Repository `results/` for legacy manual startup; launcher uses its isolated `runtime/`. |
| `RAZOR_MERCHANT_POLICY_PATH` | Legacy policy JSON | `results/merchant_policies.json`; launcher isolates it. |
| `CONSOLE_USERNAME`, `CONSOLE_PASSWORD` | Development HTTP Basic console login | `demo` defaults are rejected in production; launcher generates a unique password. Not production session authentication. |
| `ALLOWED_ORIGINS` | Same-origin CORS allowlist | Local `localhost:8000` and `127.0.0.1:8000`; launcher narrows to its loopback port. |
| `AUDIT_HMAC_SECRET`, `AUDIT_RETENTION_DAYS` | Optional keyed audit records and startup retention | Production requires HMAC secret; unkeyed development chain proves only internal consistency. Retention defaults to 90 days. |
| `RAZORPAY_*` | Separate test-account integration/probe settings | Not required by local simulator; external payment/dispute writes remain disabled. |
| `OPENAI_API_KEY`, `OPENAI_NARRATIVE_MODEL` | Optional hosted Layer 4 narrative | Cleared by offline launcher; deterministic routing does not require them. |
| `API_RATE_LIMIT_PER_MINUTE`, `ACTION_RATE_LIMIT_PER_MINUTE`, `LOG_LEVEL` | Process-local safeguards | 120, 20, and `INFO`; not distributed controls. |

`GET /health` is unauthenticated process liveness only. Authenticated `GET /v1/readiness` probes the configured local SQLite database read-only and explicitly reports that optional neural inference and audit-chain authenticity were **not** checked. `/v1/metrics` is an authenticated process-local snapshot. The pinned local ONNX model is an optional separate environment (`semantic_shadow/requirements-onnx.txt`) and is never downloaded at app startup. `.env.example` is sanitized; never put credentials in it or in screenshots.
