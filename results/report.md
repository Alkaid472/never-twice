# Never Twice - run report

| | Baseline (no shared memory) | Meko shared memory | Change |
|---|---|---|---|
| Prompt tokens, all tickets | 842,265 | 220,058 | 74% fewer |
| Tool steps, all tickets | 197 | 128 | 35% fewer |
| LLM calls, all tickets | 197 | 117 | 41% fewer |
| Escalations to a human | 3 | 1 | 67% fewer |
| Tickets verified resolved | 37 | 37 | same |

Repeat tickets only (an issue the desk had already seen):

| | Baseline | Meko | Change |
|---|---|---|---|
| Prompt tokens per ticket | 22,511 | 1,056 | 95% fewer |
| Tool steps per ticket | 5.3 | 2.07 | 61% fewer |

Repeat tickets solved by reusing a shared fix: 27 of 27; memory suggestions ruled out by a read-only condition check before anything was changed: 21; applied fixes that failed verification: 0.

## Ticket log (Meko run)

| Ticket | Agent | Issue | Path | Steps | Prompt tokens | Fix |
|---|---|---|---|---|---|---|
| T-001 | resolver-alpha | EU card payments fail with authentication_timeout | investigate | 6 | 20,703 | FIX-SCA-V2 |
| T-002 | resolver-bravo | Webhook signature verification fails after secret rotation | investigate (1 memory ruled out) | 6 | 15,565 | FIX-WH-SECRET |
| T-003 | resolver-alpha | CSV export silently truncates at 10,000 rows | investigate | 4 | 9,633 | FIX-EXPORT-ASYNC |
| T-004 | resolver-bravo | EU card payments fail with authentication_timeout | reuse | 2 | 829 | FIX-SCA-V2 |
| T-005 | resolver-alpha | Customer portal sign-in loops in Safari | investigate (2 memory ruled out) | 8 | 23,626 | FIX-FIRSTPARTY-DOMAIN |
| T-006 | resolver-bravo | Invoice PDF shows the wrong currency | investigate (1 memory ruled out) | 5 | 10,730 | FIX-CUSTOMER-CURRENCY |
| T-007 | resolver-alpha | Webhook signature verification fails after secret rotation | reuse | 2 | 1,288 | FIX-WH-SECRET |
| T-008 | resolver-bravo | API returns 429 below the plan's limit after upgrading | investigate (3 memory ruled out) | 7 | 11,109 | FIX-ROLL-KEY |
| T-009 | resolver-alpha | CSV export silently truncates at 10,000 rows | reuse | 2 | 633 | FIX-EXPORT-ASYNC |
| T-010 | resolver-bravo | EU card payments fail with authentication_timeout | reuse | 2 | 1,075 | FIX-SCA-V2 |
| T-011 | resolver-alpha | iOS push notifications stopped in the merchant app | investigate (3 memory ruled out) | 8 | 17,351 | FIX-APNS-P8 |
| T-012 | resolver-bravo | Scheduled report arrives an hour late since the DST change | escalate (3 memory ruled out) | 11 | 40,285 | FIX-TZ-IANA |
| T-013 | resolver-alpha | Webhook signature fails because the body is re-serialised | investigate (3 memory ruled out) | 9 | 26,201 | FIX-WH-RAWBODY |
| T-014 | resolver-bravo | Customer portal sign-in loops in Safari | reuse | 2 | 1,315 | FIX-FIRSTPARTY-DOMAIN |
| T-015 | resolver-alpha | Invoice PDF shows the wrong currency | reuse | 2 | 1,078 | FIX-CUSTOMER-CURRENCY |
| T-016 | resolver-bravo | SEPA refund stuck in pending | investigate (3 memory ruled out) | 8 | 16,341 | FIX-SEPA-IBAN |
| T-017 | resolver-alpha | API returns 429 below the plan's limit after upgrading | reuse | 2 | 864 | FIX-ROLL-KEY |
| T-018 | resolver-bravo | Webhook signature verification fails after secret rotation | reuse | 2 | 1,514 | FIX-WH-SECRET |
| T-019 | resolver-alpha | Scheduled report arrives an hour late since the DST change | reuse | 2 | 672 | FIX-TZ-IANA |
| T-020 | resolver-bravo | CSV export silently truncates at 10,000 rows | reuse | 2 | 985 | FIX-EXPORT-ASYNC |
| T-021 | resolver-alpha | Webhook signature fails because the body is re-serialised | reuse (1 memory ruled out) | 3 | 1,404 | FIX-WH-RAWBODY |
| T-022 | resolver-bravo | EU card payments fail with authentication_timeout | reuse | 2 | 1,323 | FIX-SCA-V2 |
| T-023 | resolver-alpha | iOS push notifications stopped in the merchant app | reuse | 2 | 1,073 | FIX-APNS-P8 |
| T-024 | resolver-bravo | Customer portal sign-in loops in Safari | reuse | 2 | 1,067 | FIX-FIRSTPARTY-DOMAIN |
| T-025 | resolver-alpha | Invoice PDF shows the wrong currency | reuse | 2 | 922 | FIX-CUSTOMER-CURRENCY |
| T-026 | resolver-bravo | SEPA refund stuck in pending | reuse | 2 | 896 | FIX-SEPA-IBAN |
| T-027 | resolver-alpha | API returns 429 below the plan's limit after upgrading | reuse | 2 | 1,074 | FIX-ROLL-KEY |
| T-028 | resolver-bravo | Webhook signature fails because the body is re-serialised | reuse (1 memory ruled out) | 3 | 1,330 | FIX-WH-RAWBODY |
| T-029 | resolver-alpha | Webhook signature verification fails after secret rotation | reuse | 2 | 1,368 | FIX-WH-SECRET |
| T-030 | resolver-bravo | Scheduled report arrives an hour late since the DST change | reuse | 2 | 944 | FIX-TZ-IANA |
| T-031 | resolver-alpha | CSV export silently truncates at 10,000 rows | reuse | 2 | 773 | FIX-EXPORT-ASYNC |
| T-032 | resolver-bravo | Customer portal sign-in loops in Safari | reuse | 2 | 1,225 | FIX-FIRSTPARTY-DOMAIN |
| T-033 | resolver-alpha | EU card payments fail with authentication_timeout | reuse | 2 | 1,103 | FIX-SCA-V2 |
| T-034 | resolver-bravo | iOS push notifications stopped in the merchant app | reuse | 2 | 641 | FIX-APNS-P8 |
| T-035 | resolver-alpha | Invoice PDF shows the wrong currency | reuse | 2 | 926 | FIX-CUSTOMER-CURRENCY |
| T-036 | resolver-bravo | API returns 429 below the plan's limit after upgrading | reuse | 2 | 1,266 | FIX-ROLL-KEY |
| T-037 | resolver-alpha | SEPA refund stuck in pending | reuse | 2 | 926 | FIX-SEPA-IBAN |
