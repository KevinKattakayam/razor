# Local release deployment guide

The validated deployment path is a **single-process, loopback-only local simulator**. Use Python 3.11+, create a venv, and install `requirements.txt` with the tested direct-version snapshot `constraints-local-validated.txt`. The actual Phase 11 run used Python 3.12 in an existing venv; a fresh venv install and Python 3.11 resolution were **not** executed. The snapshot does not freeze every transitive package. The full local venv used in Phase 11 was about 1.4 GB; the optional pinned ONNX artifact directory was about 92 MB. No Docker image was built or validated, and Docker is not required. A minimal container would still need a reviewed image, non-root file permissions, persistent isolated volumes and measured image size; those are not claimed here.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -c constraints-local-validated.txt
.venv/bin/python scripts/run_demo.py
```

The launcher prints a loopback URL and the location of four separate owner-only credential files without printing their secrets. Read `console.json` locally for the development Basic prompt, then enter one role file at a time in the app. Stop with Ctrl+C. To restart the same synthetic records, use `--directory PRINTED_PATH --reuse`; an existing unmarked directory is refused. Back up that entire isolated directory while the process is stopped if you need to retain it. Restore to a **new** isolated directory with the matching marker and file permissions before launching. Never copy a live SQLite file as a consistent backup without using SQLite's backup API or stopping writes.

The launcher does not install models, call provider APIs, seed a pre-existing operator database or combine agent and principal identities. Native supplier invoice and catalog purchase require separate principal approvals. The original A6 console remains `/index.html`. Current diagnostics: `/health` (liveness), `/v1/readiness` (authenticated local DB probe) and `/v1/metrics` (process-local counters). Readiness does not verify audit authenticity or optional model inference.

SQLite has single-writer and local-filesystem assumptions. This release is not a multi-instance deployment, distributed transaction system or production banking integration. Production deployment would require independently reviewed identity/CSRF design, database-enforced tenant isolation, managed durable audit and metrics, backup/restore drills, real provider reconciliation and external security review. External payment and dispute writes are disabled in this local candidate.
