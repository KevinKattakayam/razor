# Primary comparator fairness and sensitivity

Machine-readable capabilities: `razorbench/research_v3/arm_capabilities_v31.json`. The executable research decision is `adapters.decide`, and `runner.run` supplies the same point-in-time view and hidden provider schedule to B2 and B3. `tests/test_research_readiness.py` mutates independently constructed views to verify shared denials for signature/key, contract head/lifecycle, approval, permit replay, budget, obligation, quantity and destination. Both arms use separate principal approval events and the same serial allocation, retry, uncertainty and reconciliation code. No operational API exposes these weaker research arms.

| Control | B2 | B3 | Difference? |
|---|---|---|---|
| Synthetic signature, trusted issuer key, contract head/revocation | yes | yes | no |
| Principal/agent/tenant, scope, amount, currency, beneficiary | yes | yes | no |
| Exact operation approval by separate principal | yes | yes | no |
| Ordinary current amount/destination/source role | yes | yes | no |
| Cumulative budget, remaining invoice, aggregate quantity | yes | yes | no |
| Stable operation retry and one effect identity | yes | yes | no |
| Same provider schedule, uncertain exposure and reconciliation | yes | yes | no |
| Caller reviewed **current evidence digest** at approval | no | yes | **intended** |
| Current evidence digest still matches review at dispatch | no | yes | **intended** |

Both arms also share limitations: synthetic source truth and issuer trust, in-memory serial allocation in the main runner, no distinct persisted reservation or permit, aggregate rather than per-product quantity, no authenticated webhook or reversal. Calling B2 a strong **research** stateful baseline is conditional on those limitations; it is not a complete conventional payments implementation.

**Critical sensitivity:** a conventional baseline can bind approval to a source **revision** without full evidence digest binding. The research-only `B2R` arm adds exactly that check to B2. On the old 16 development episodes, B2 has 16 effects, B2R 15, B3 15. The sole B2–B3 effect difference (`ep-200938641d50`, a note-only source revision after approval) disappears under B2R. On v3.1's 22 development episodes, B2 has 21, B2R 21, B3 20; the remaining difference is a deliberately wrong supplied digest, while source revision is in the unrun pilot partition. These are **mechanism smoke counts**, not rates of unsafe outcomes. A stronger conventional source-version policy may have no material disadvantage versus B3 on this attack family. The primary comparison must include B2R as a sensitivity analysis before any contribution claim.

The current B3 research simulator is **not full Razor**. The operational native invoice path denies a changed destination at proposal, requires exact invoice amount, persists reservation and permit, and validates source revisions differently. See [parity](RESEARCH_SIMULATOR_PARITY.md). A future fair comparator must either reproduce those rules in both research arms or narrow the research claim to the exact abstract evidence-binding predicate tested here. Adding several controls only to B3 would confound the study.
