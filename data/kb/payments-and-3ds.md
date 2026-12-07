# Lumen Billing — Payments, cards and 3-D Secure

Lumen Billing is a subscription billing platform used by small SaaS companies. Merchants connect a
card processor, define plans, and Lumen charges their customers every cycle.

## Card payments
- Cards are charged at the start of each billing cycle. Failed charges are retried on days 1, 3 and 7.
- A charge that fails with `insufficient_funds` is never retried more than three times.
- Merchants can see the processor response code on every failed charge under Payments > Attempts.

## Strong Customer Authentication (SCA) and 3-D Secure
- Cards issued in the European Economic Area are subject to PSD2 SCA. Lumen triggers a 3-D Secure
  challenge when the issuer asks for it.
- The challenge window is 10 minutes. After that the attempt is marked `authentication_timeout`.
- Lumen offers an **SCA retry policy** under Settings > Payments > Authentication. Version 1 retries
  the challenge once. Version 2 also performs a frictionless retry with exemption flags.
- Some issuers respond slowly to challenge requests; Lumen support tracks these as incidents.

## Disputes
- Disputes are shown under Payments > Disputes with the evidence deadline.
- Lumen never submits evidence automatically.
