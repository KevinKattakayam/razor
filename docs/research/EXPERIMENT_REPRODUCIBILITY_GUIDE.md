# Phase 14C development reproduction

From the repository root, with the existing validated virtual environment:

```bash
.venv/bin/python -m pytest -q tests/test_research_v3.py
.venv/bin/python -m razorbench.research_v3.cli audit
.venv/bin/python -m razorbench.research_v3.cli smoke
```

`build` is intentionally one-shot: `.venv/bin/python -m razorbench.research_v3.cli build` creates the version directory only when absent and refuses to overwrite it. The committed candidate files, if later approved for commit, should be verified with `razorbench.research_v3.build.verify_materials()`. Do not delete or regenerate a reviewed dataset merely to change a result. The manifest hashes cover episodes, hidden schedules, author metadata, candidate partitions, reviewer packets and blank template. The reproducible generator uses a fixed **synthetic, nonsecret** Ed25519 seed; it is not an issuer credential.

The `smoke` command executes only 16 development episodes through B1, B2 and B3, each with an isolated in-memory state and the same scripted schedule. It reports local research simulator invocations and unique effects, **not payment-provider requests or comparative efficacy**. The 8 pilot episodes are not run by that command. B4–B6 return `unsupported`. The reference oracle is evaluated at dispatch without feeding its fault codes to adapters. The metric function requires separately supplied adjudicated gold records; it never reads author metadata.

Keep `provider_schedules.jsonl`, `author_metadata.jsonl` and future adjudication files out of policy inputs. Document Python, dependency versions, CPU, code commit, dataset hashes and scenario schedule for any later experiment. Historical 574 operational tests remain the last full-suite baseline; Phase 14C changes no operational source, so focused research tests are the relevant new validation. External provider execution stays disabled.
