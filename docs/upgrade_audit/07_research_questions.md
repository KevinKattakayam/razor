# External research and validation questions

No external protocol, provider, regulatory, competitor or novelty claim is settled by this repository audit. Investigate with current primary specifications, account-specific provider documentation, measured pilot data and independent literature review before design commitments.

## Standards and provider contracts

1. Which current agentic payment protocols define agent identity, delegated authorization, merchant/payee binding, revocation and exact-order approval? Which fields can a merchant verify cryptographically, and what conformance tests are available? Do not call an adapter “compliant” before that verification.
2. For this Razorpay account, which TPAP mandate, dispute, document, order/checkout/hold/capture and webhook APIs are provisioned in test and live modes? What are their exact authentication, approval, amount-unit and idempotency semantics? `integrations/razorpay/client.py:91-104` is only an unverified wrapper.
3. Can a merchant intercept payment before authorization/capture, or only react after payment? What timeout/fail behavior is permitted by the specific provider product?
4. What event IDs, signature rotation rules, retries, out-of-order behavior and reconciliation endpoints apply to webhooks? How long must deduplication state be retained?
5. Which legal/regulatory/PCI/data-processing requirements apply to the selected product and geography? Get qualified counsel; do not infer liability from Layer 4 labels (`assembler.py:32-43`).

## Scientific validity

6. How do agentic payment fraud and prompt-injection incidents manifest in authorized real merchant logs? Which labels can be independently verified and how delayed are they?
7. What is the base rate of genuinely unauthorized agent purchases, including unusual-but-legitimate substitutions? What are the costs of false holds, review, customer step-up and missed fraud by merchant segment?
8. Does the 45-feature model outperform simple mandate rules and calibrated logistic/GBM baselines when only features available before payment are used? How does it generalize across time, merchants, agents and unseen attack families?
9. Can synthetic A1–A6 generators be varied to remove encoded shortcuts (`transaction_generator.py:333-447,833-860`)? Do model rankings survive different independent generators and prospective benign traffic?
10. How should probability calibration and threshold selection handle extreme class imbalance, sample-selection effects, censored/blocked transactions and investigation feedback loops?
11. What sample size and confidence bounds are needed to claim a useful false-hold rate per 10,000 legitimate payments? What review capacity is economically viable?
12. Does a structured intent contract plus deterministic constraints outperform free-text cosine matching on realistic multi-item carts and legitimate goal revisions? Which ambiguity cases require abstention?
13. Which local prompt-injection defenses survive multilingual paraphrase, obfuscation, malicious catalog metadata, multi-turn context and compromised otherwise trusted sites? Measure attack success and benign false alarms, not marker hits alone.
14. Are sequence, graph and relationship features worthwhile after trustworthy identities/events exist? What incremental gain do they deliver over counters at fixed latency and review budget?
15. Is there a research-novel contribution beyond existing authorization, transaction monitoring and prompt-injection defenses? Conduct a dated literature/patent/competitor review and identify a falsifiable claim before publication.

## Pilot engineering questions

16. What merchant integration point yields a canonical order before funds move and can carry signed intent/approval without leaking credentials to the agent?
17. What minimum durable architecture satisfies atomic per-mandate budget reservations, idempotent action replay, tenant isolation, evidence integrity and recovery at target volume?
18. Which user-facing step-up method can bind approval to merchant, payee, line items, amount/currency, mandate version, nonce and expiry with acceptable abandonment?
19. Which evidence elements can be independently verified by a dispute reviewer, and which are merely agent- or merchant-authored assertions?
20. What are the actual p50/p95/p99 checkout latency budgets, provider error rates, escalation SLAs, privacy limits and data retention requirements in the selected pilot?

Suggested evidence hierarchy: current official specifications and account contracts; reproducible local conformance tests; blinded prospective merchant data; independent peer-reviewed studies; then vendor/competitor claims. Record version/date and conflicts. No external literature or competitor investigation was conducted in this phase.
