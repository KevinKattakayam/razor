# Local release readiness checklist

- [x] New isolated demo directory, restart without reset, separate owner-only roles, loopback binding.
- [x] Provider and hosted-narrative credentials cleared by launcher; external financial writes disabled.
- [x] Existing invoice and catalog purchase, principal approvals, investigation and evidence workflows retained.
- [x] Legacy console uses system fonts; no Google Fonts runtime requests.
- [x] Liveness separated from read-only local database readiness; optional checks identified as unprobed.
- [x] Bounded local HTTP and optional ONNX measurements recorded in `phase11/`.
- [x] Full regression: 572 passed, 0 failed/skipped, 2 existing warnings; final Chrome smoke: 0 browser errors and 0 remote font failures.
- [ ] Fresh venv resolution on Python 3.11 and Docker image execution: not validated in Phase 11.
- [ ] Original 68-entry historical manifest: unavailable; do not infer a baseline.
- [ ] Audit SQLite historical byte mismatch: unresolved; intact unkeyed chain does not prove authenticity.
- [ ] Production identity, provider interoperability, multi-instance persistence and independent security review: outside this local candidate.
