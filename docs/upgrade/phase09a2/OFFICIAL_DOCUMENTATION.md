# Official documentation review — accessed 2026-12-10

Documentation was retrieved through the web research tool. No application API,
provider authentication, account configuration or financial request was performed.
Normalized URLs below were accessible unless explicitly marked. This is document
verification, not external integration verification.

| Source | Verified scope / use |
|---|---|
| [API introduction](https://razorpay.com/docs/api) | Product APIs use Basic authentication; test/live keys share an API host. A hostname alone cannot identify the environment. |
| [RazorpayX introduction](https://razorpay.com/docs/api/x) | Product activation/KYC, contact and fund-account provisioning; test mode has separate dummy records/balance. Documentation mentions existing merchant keys may be reused; that does not prove this user's entitlement or configuration. |
| [Bank-account payout creation](https://razorpay.com/docs/api/x/payouts/create/bank-account) | Outgoing `/v1/payouts`; source account and fund-account references, integer INR amount, mode, purpose and bounded reference. Fees/tax are additional, not part of the request principal amount. |
| [Payout idempotency overview](https://razorpay.com/docs/api/x/payout-idempotency) | Payout-specific deduplication, contact/fund account and allowlisting prerequisites; never replace an unresolved payout's key. |
| [Idempotent request contract](https://razorpay.com/docs/api/x/payout-idempotency/make-request) | `X-Payout-Idempotency`, 4–36 allowed characters, identical request/key on retry; v4 UUID recommended. The documented scope is create payout/composite, not all APIs. |
| [Payout lifecycle](https://razorpay.com/docs/x/payouts/states-life-cycle) | Pending/queued/scheduled/processing/processed/failed/reversed/rejected/cancelled. Processed can reverse; failed can reverse after credit, and reversed→failed is account-specific. Approval workflow changes available states. |
| [Webhook validation](https://razorpay.com/docs/webhooks/validate-test) | HMAC-SHA256 over original raw bytes, signature header, event-ID header, duplicate/out-of-order delivery and old-secret verification during rotation. |
| [Payout events](https://razorpay.com/docs/webhooks/payouts) | Payout envelope has account ID; initiated corresponds to processing. Product/account applicability varies. New RazorpayX Lite availability is restricted. |
| [Contacts](https://razorpay.com/docs/api/x/contacts) / [fund accounts](https://razorpay.com/docs/api/x/fund-accounts) | Distinct product records. No automatic provisioning or ownership inference was implemented. |
| [Payments](https://razorpay.com/docs/api/payments) / [orders](https://razorpay.com/docs/api/orders) | Customer-payment records/capture and order management are distinct from outgoing supplier payouts. |
| [Payment events](https://razorpay.com/docs/webhooks/payments) | Collection events such as authorized/captured/failed have a separate entity/lifecycle; not applied by the payout inbox. |
| [Refunds](https://razorpay.com/docs/api/refunds) | Customer refunds reference captured payments; full/partial refunds are distinct from payout reversals. |
| [Disputes](https://razorpay.com/docs/api/disputes) | Separate Payments dispute product; no universal payout-incident submission endpoint is inferred. |
| [TPAP onboarding](https://razorpay.com/docs/api/payments/tpap-pro/customer-onboarding) / [mandate flow](https://razorpay.com/docs/api/payments/tpap-pro/mandate-flow/) | Device/customer onboarding and mandate-specific integration; specialized access remains necessary. |
| [Mandate creation](https://razorpay.com/docs/api/payments/tpap-pro/mandate-flow/create-mandates/) | Bank-routed example with device fingerprint/timestamp/customer headers, not a standard payout call. |
| [Mandate approval](https://razorpay.com/docs/api/payments/tpap-pro/mandate-flow/approve-mandates/) / [fetch](https://razorpay.com/docs/api/payments/tpap-pro/mandate-flow/fetch-mandates/) | Official references located; full wrapper/header/account compatibility remains unverified. |

## Resolved URLs and unresolved inconsistencies

Trailing-slash entry URLs generally redirect to normalized paths. Guessed paths
`/docs/api/payments/refund/`, `/docs/payments/payment-gateway/upi/mandates/` and
`/docs/api/payments/tpap-pro/` were not accessible through the tool. The official
refund index and linked TPAP mandate-flow pages above were used instead.

The general webhook guide calls processed/reversed final and advises ignoring later
events. The more specific payout lifecycle documents processed→reversed and
failed→reversed, plus account-specific reversed→failed. The implementation records
reversals for investigation, never credits the budget or reopens an invoice from
that signal. Contradictory terminal observations remain under review. Account-specific
semantics require confirmation before external activation.

The bank-account creation page limits modes to NEFT/RTGS/IMPS while the idempotent
request page also lists card. The offline adapter intentionally supports only IMPS
and NEFT, and does not infer card, UPI or specialized account availability. Payout
fees/tax may arrive only in later states: missing or nonzero charges are unresolved
under this phase's zero-fee fixture policy, and external execution is ineligible.

Existing legacy mandate/dispute wrappers retain generic idempotency/retry code;
that is not evidence of product-specific payout idempotency or complete TPAP device
support. Their real transports are now blocked centrally. No existing .env or
credentials were inspected to infer access.
