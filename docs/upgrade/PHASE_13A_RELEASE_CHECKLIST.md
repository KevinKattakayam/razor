# Local release readiness checklist

- [ ] Review and commit the intended working-tree source; commit `13eacdf` alone is incomplete.
- [ ] Select a software license before granting open-source redistribution rights.
- [ ] Verify a full fresh environment install from the documented constraints or publish an offline wheelhouse; the existing venv is not a fresh-install proof.
- [ ] Run the exact final full suite and record its result in the Phase 13A evaluation.
- [ ] Confirm all 428 protected immutable artifacts and six pinned model hashes match.
- [ ] Confirm original audit/A6 state hashes and retain the historical audit mismatch caveat.
- [ ] Start a new isolated demo directory on loopback; verify role separation and local simulated effect.
- [ ] Verify zero external payment/dispute requests and honest simulation labels.
- [ ] Review `.env.example`, ignore rules and release inventory for private material.
- [ ] Check browser smoke and release screenshots without exposing credentials.
- [ ] Keep Docker build, real provider interoperability, production identity, independent security review and real-traffic research explicitly open until separately validated.

The evaluation report is the evidence source for checking these items. An unchecked item is an open release task, not a silent pass.
