# Razor local operations workspace

Start the app with the commands in [the Phase 10A report](PHASE_10A_REPORT.md#startup-and-manual-browser-verification). Open `/` for Razor and `/index.html` for the original A6 console. The outer console uses the existing development Basic login. On the Razor page, connect with one scoped identity from the private `agent.json`, `principal.json` or `investigator.json` created by the local provisioner. Enter `tenant/subject` as identity and the matching secret. Do not paste a principal secret into an agent process.

The Overview shows only the first 50 operations visible to your role and groups committed volume by currency. Transactions can be searched and filtered; selecting a row shows its persisted summary and, for an agent, saved assessment and evidence. The principal Approvals page shows pending items and their exact stored facts for inspection. The Investigations and Evidence pages require principal or investigator identity and open case detail, timeline and history. Reconciliation shows recorded reservation states, not bank settlement. The Developer page shows the server's actual capability response. Use **Switch identity** to clear the scoped credentials from memory and connect a different role.

This browser does not approve, prepare or execute payments. Those workflows remain in the separate role-bound SDK/local API; see `sdk/README.md`. External provider execution is disabled. A blank page after connection usually means the identity has no records in scope; provision a fresh isolated synthetic scenario and use its role files.

## Manual browser checklist

1. Confirm `/` redirects to `/razor.html`, console Basic auth protects it, and its JS/CSS load without errors.
2. Connect each scoped role separately; confirm agent cannot see principal approvals or cases and principal can see its own queue.
3. Inspect Overview values against the first scoped API page, including distinct currency totals.
4. Search/filter an operation, open its detail, and verify agent-only assessment/evidence responses.
5. Open an investigation case, timeline and history; check empty/error states.
6. Switch identity, confirm the previous scoped data disappears, and test a wrong secret.
7. Confirm `/index.html` still shows the original A6 scenario.
8. Inspect 1366×768 and 1920×1080 plus tablet width; check focus, horizontal table scrolling and browser console/network errors.
