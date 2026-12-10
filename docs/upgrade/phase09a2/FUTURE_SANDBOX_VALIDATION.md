# Future controlled RazorpayX sandbox validation — disabled in Phase 9A.2

This checklist authorizes no transaction and contains no credentials. The current
adapter only accepts synthetic offline configuration and cannot be enabled for an
external environment by an environment variable. A separately reviewed change and
explicit user authorization are required before any external test writes.

1. Confirm applicable RazorpayX product activation/KYC, IP allowlisting, source
   account/customer identifier, funded test dummy balance and permitted payout
   modes. Confirm specialized account features and account-specific reversal and
   failure semantics. Existing Payments credentials do not prove access.
2. Recheck official payout creation/idempotency, status/fetch, webhook and product
   provisioning documentation, including fees/taxes and idempotency retention.
   Resolve the general webhook guide's terminal-event advice against the specific
   processed→reversed lifecycle before enabling reconciliation.
3. Provision test-only keys through a secret store without printing them. Verify
   test account/fund-account isolation explicitly; host URL alone is insufficient.
   Use only synthetic beneficiary data approved for testing. Do not automatically
   create a fund account from agent/invoice claims or infer ownership from creation.
4. Independently review canonical request binding, exact destination revisions,
   approval/reservation/permit and fee exposure, durable idempotency, attempt state,
   HTTP error policy, expiry/retry rules, replay/fallback prevention and crash points.
5. Begin with separately authorized read-only account/status authentication checks.
   Record external verification honestly and never log secrets or raw account IDs.
6. Prepare one minimal, explicitly human-approved test operation with an exact
   documented fee/total-exposure bound and product-specific permissions. Approval
   must be the final step against reviewable request/evidence; current code has no
   external transport eligible for this operation.
7. Configure a separate test webhook endpoint/secret, account binding, durable inbox,
   payload limits, rotation, event IDs and replay controls. Verify duplicates,
   out-of-order and contradictory outcomes before automated financial application.
8. Verify the same key/body on retry, including timeout after possible acceptance;
   never generate a new key or switch provider while unresolved. Confirm provider
   lookup/reconciliation capabilities without inventing lookup by idempotency key.
9. Require acceptance evidence: one intended test effect, matching account/destination/
   amount/currency/charges, consistent budget/invoice state, auditable raw observation
   digests and no duplicate effect after restart. Independently check provider truth.
10. Stop/disable dispatch on mismatch, ambiguity or loss of correlation. Preserve
    possible-dispatch exposure and historical settlement. Rollback means disabling
    future dispatch/configuration, not deleting financial history or treating timeouts
    or reversals as refunds. Human review and verified reconciliation govern recovery.

No external sandbox transaction or authentication test occurred in this phase.
