# Razor local installation and demonstration

The supported path is Python 3.11+ on a development host. The application is a loopback-only local simulator and makes no external payment or dispute writes. From the intended release working tree:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -c constraints-local-validated.txt
.venv/bin/python scripts/run_demo.py
```

Open the printed `http://127.0.0.1:8000/` URL. The launcher creates a new isolated directory and prints paths to owner-only console, agent, principal and investigator credential files. Read each file locally; do not copy credentials into source, browser storage, public logs or screenshots. The console uses development Basic authentication. Connect the agent identity to propose an invoice or catalog purchase. Switch to the separate principal identity to inspect the exact operation and evidence snapshot and approve it with the displayed digest. Reconnect the agent to reserve and request local simulated execution. Connect the investigator to inspect cases, timelines and evidence packages. `/index.html` preserves the original A6 four-layer console.

Stop with Ctrl+C. To restart the same records, use `.venv/bin/python scripts/run_demo.py --directory PRINTED_DIRECTORY --reuse`; the launcher will not delete or silently reset the directory. A fresh demonstration uses another new directory. Keep all demonstration data synthetic. For an offline installation check use `pip --no-index`, but a complete fresh install requires a local wheelhouse for all dependencies; the HTTP pip cache is not a wheelhouse.

Run `.venv/bin/pytest -q` for the full regression. Run `.venv/bin/python scripts/benchmark_local.py --samples 3 --output /tmp/razor-benchmark.json` for a bounded local latency sample. The Python SDK is separately installable with `pip install ./sdk`; [SDK usage](../../sdk/README.md) and [scoped dashboard workflow](PHASE_10B_USER_GUIDE.md) provide details. The MCP gateway is documented in the SDK and existing Phase 9C materials. The optional pinned ONNX artifact must already be provisioned and hash checked; ordinary startup neither downloads nor substitutes a model.

Do not run the explicit Razorpay test-mode probe as part of this local demonstration. It requires account provisioning and is outside this release boundary. Docker was not built or run in Phase 13A; native Python remains the validated deployment path within the existing environment.
