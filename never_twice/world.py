"""The synthetic support world: a fictional SaaS (Lumen Billing), its recurring issues, the tickets
customers send, and the diagnostic tools an agent can run.

Everything here is fictional. The *environment* knows the hidden root cause of every ticket; agents
only see the ticket text, the tool outputs and what Meko returns. A fix is "verified" only when the
environment confirms it resolves that ticket, so an agent that reuses the wrong memory is caught.
"""
import hashlib
import random

# --------------------------------------------------------------------------------------------
# Issues: root causes, their fix, and the evidence each investigation step reveals.
# --------------------------------------------------------------------------------------------
ISSUES = {
    "sca_timeout": dict(
        title="EU card payments fail with authentication_timeout",
        fix_code="FIX-SCA-V2",
        fix="Switch the SCA retry policy to version 2 (Settings > Payments > Authentication). Nordbank-issued "
            "cards answer 3-D Secure challenges after the 10-minute window; v2 adds a frictionless retry with exemption flags.",
        applies_when="EU cards fail with authentication_timeout and the failing cards share the Nordbank BIN range 4571-xx",
        steps=[
            ("kb_search", "Payments doc: challenge window is 10 minutes; SCA retry policy v1/v2 exists."),
            ("pull_payment_attempts", "62 failed attempts in 48h, all response `authentication_timeout`, all EU cards."),
            ("group_by_issuer", "58 of 62 failures are BIN range 4571-xx (Nordbank). Other EU issuers succeed."),
            ("check_workspace_settings", "SCA retry policy = v1."),
            ("reproduce_in_sandbox", "Nordbank test card answers the challenge after 11m40s -> timeout on v1, success on v2."),
        ],
    ),
    "webhook_secret_rotated": dict(
        title="Webhook signature verification fails after secret rotation",
        fix_code="FIX-WH-SECRET",
        fix="The endpoint's signing secret was rolled in the dashboard but the merchant server still uses the old one. "
            "Copy the new secret from Developers > Webhooks > Endpoint and redeploy.",
        applies_when="every webhook fails signature checks starting right after a 'Roll secret' event in the audit log",
        steps=[
            ("kb_search", "Webhooks doc: HMAC-SHA256 over '<timestamp>.<raw body>', secrets can be rolled."),
            ("pull_webhook_deliveries", "100% of deliveries since 09:14 UTC answered 400 'invalid signature'."),
            ("read_audit_log", "09:12 UTC: 'Roll secret' on endpoint we_7Q by a workspace admin."),
            ("compare_secret_fingerprint", "Merchant reports fingerprint ...a91f; current secret fingerprint ...c03e (mismatch)."),
        ],
    ),
    "webhook_raw_body": dict(
        title="Webhook signature fails because the body is re-serialised",
        fix_code="FIX-WH-RAWBODY",
        family="FIX-WH",
        fix="The merchant's framework parses and re-serialises the JSON before verifying, which changes whitespace and key "
            "order. Verify the signature against the raw request bytes (e.g. express.raw / request.get_data()).",
        applies_when="signature checks fail on some or all webhooks while the secret fingerprint matches the current secret",
        steps=[
            ("kb_search", "Webhooks doc: use the raw request body, not re-serialised JSON."),
            ("pull_webhook_deliveries", "Deliveries with nested objects fail; tiny payloads (ping) pass."),
            ("read_audit_log", "No secret rotation in the last 90 days."),
            ("compare_secret_fingerprint", "Merchant fingerprint ...c03e matches the current secret."),
            ("inspect_merchant_snippet", "Merchant code verifies `JSON.stringify(req.body)` after body-parser.json()."),
        ],
    ),
    "export_row_limit": dict(
        title="CSV export silently truncates at 10,000 rows",
        fix_code="FIX-EXPORT-ASYNC",
        fix="The synchronous /v1/exports endpoint caps at 10,000 rows. Use Reports > Export > 'Email me the full export' "
            "(or /v1/exports/async), which has no row limit.",
        applies_when="an export has exactly 10,000 data rows or stops part-way through a large date range",
        steps=[
            ("kb_search", "Exports doc: sync endpoint returns up to 10,000 rows; async has no limit."),
            ("inspect_export_job", "Export job exp_88 returned 10,000 rows; query matched 23,417."),
            ("check_api_logs", "Dashboard used the sync endpoint /v1/exports."),
        ],
    ),
    "safari_sso_loop": dict(
        title="Customer portal sign-in loops in Safari",
        fix_code="FIX-FIRSTPARTY-DOMAIN",
        fix="Safari blocks the third-party session cookie on auth.lumenbilling.com when the portal runs on a custom "
            "domain. Configure a first-party auth domain (Settings > Portal > Domains, e.g. auth.<merchant-domain>).",
        applies_when="sign-in loops only in Safari (or with third-party cookies blocked) on a custom portal domain",
        steps=[
            ("kb_search", "SSO doc: cookie lives on auth.lumenbilling.com unless a first-party auth domain is configured."),
            ("collect_browser_matrix", "Chrome/Firefox OK; Safari 17/18 and Brave loop back to /login."),
            ("check_portal_domain", "Portal served from billing.<merchant>.com (custom), no first-party auth domain."),
            ("har_review", "Set-Cookie from auth.lumenbilling.com is dropped as third-party in Safari."),
            ("reproduce_in_sandbox", "Loop reproduced; disappears after adding auth.<merchant>.com."),
        ],
    ),
    "invoice_currency": dict(
        title="Invoice PDF shows the wrong currency",
        fix_code="FIX-CUSTOMER-CURRENCY",
        fix="The customer has no customer.currency set, so the invoice falls back to the workspace default. Set the "
            "customer's currency, then Invoices > More > Regenerate PDF.",
        applies_when="a customer's invoice is in the workspace default currency instead of the customer's own",
        steps=[
            ("kb_search", "Invoices doc: customer currency when set, else workspace default; PDFs rendered once."),
            ("inspect_customer", "customer.currency = null; workspace default = USD; customer billed in EUR by contract."),
            ("inspect_invoice", "Invoice in_552 finalised in USD; PDF rendered at finalisation."),
        ],
    ),
    "rate_limit_old_key": dict(
        title="API returns 429 below the plan's limit after upgrading",
        fix_code="FIX-ROLL-KEY",
        fix="API keys cache the plan limits from when they were created. After an upgrade, roll the API key "
            "(Developers > API keys > Roll) so the new limit applies; the old key stays valid for 24h.",
        applies_when="429s arrive at the old plan's rate and X-Lumen-Limit shows the previous plan's limit",
        steps=[
            ("kb_search", "API doc: plan limits are cached on the key; keys can be rolled."),
            ("pull_api_logs", "429s start at ~25 rps; X-Lumen-Limit: 25 (Starter) though workspace is on Growth (100)."),
            ("inspect_api_key", "Key sk_live_...4f created 2026-03-02, before the upgrade on 2026-11-20."),
        ],
    ),
    "apns_expired": dict(
        title="iOS push notifications stopped in the merchant app",
        fix_code="FIX-APNS-P8",
        fix="The uploaded APNs certificate (.p12) expired. Upload a token-based APNs auth key (.p8) under "
            "Settings > Mobile; .p8 keys don't expire yearly.",
        applies_when="iOS pushes stop for everyone on the workspace while Android pushes still arrive",
        steps=[
            ("kb_search", "Mobile doc: iOS push needs valid APNs credentials in Settings > Mobile."),
            ("pull_push_logs", "iOS deliveries fail with 403 'ExpiredProviderToken'/'certificate expired' since Nov 30."),
            ("inspect_mobile_settings", "APNs .p12 certificate expiry 2026-11-30."),
            ("compare_android", "Android FCM deliveries 100% OK."),
        ],
    ),
    "sepa_refund_iban": dict(
        title="SEPA refund stuck in pending",
        fix_code="FIX-SEPA-IBAN",
        fix="SEPA Direct Debit refunds go out by bank transfer and need the customer's IBAN on file. Ask the customer "
            "for the IBAN via the secure portal form, add it to the customer, then retry the refund.",
        applies_when="a SEPA Direct Debit refund has been pending for more than 7 days",
        steps=[
            ("kb_search", "Refunds doc: SEPA refunds are bank transfers and need the IBAN on file."),
            ("inspect_refund", "Refund re_31 pending 9 days, payment method sepa_debit."),
            ("inspect_customer", "No refund IBAN on file for this customer."),
            ("check_processor_queue", "Processor holds refund: 'missing_beneficiary_account'."),
        ],
    ),
    "dst_report_hour": dict(
        title="Scheduled report arrives an hour late since the DST change",
        fix_code="FIX-TZ-IANA",
        fix="The workspace time zone was stored as a fixed offset (UTC+01:00) instead of an IANA zone, so it doesn't "
            "follow daylight saving time. Set Settings > Workspace > Time zone to the IANA zone (e.g. Europe/Berlin).",
        applies_when="scheduled reports shift by exactly one hour after a daylight-saving change",
        human_only=True,  # the playbook and docs don't cover it: agents escalate, the lead knows the answer
        steps=[
            ("kb_search", "Reports doc: sent at the chosen hour in the workspace time zone."),
            ("inspect_schedule", "Schedule: daily 08:00 workspace time."),
            ("pull_delivery_log", "Delivered 08:00 until Oct 25, 09:00 since Oct 26."),
            ("check_mail_provider", "Mail provider accepted at send time; no queueing delay."),
            ("check_incidents", "No open incident for report scheduling."),
            ("reproduce_in_sandbox", "Sandbox workspace (Europe/Berlin) sends on time."),
            ("compare_workspaces", "No obvious difference found."),
            ("check_worker_clock", "Worker clocks in sync (NTP)."),
        ],
    ),
}

# Customer wordings: several paraphrases per issue so repeats are never the same text.
WORDINGS = {
    "sca_timeout": [
        "Since yesterday a lot of our European customers can't pay. The card attempts show 'authentication_timeout'.",
        "Renewals from Danish and Swedish customers keep failing at the 3-D Secure step, payment times out.",
        "Our EU subscribers say the bank verification popup takes forever and then the payment fails.",
        "Checkout failing for some cards from the Nordics - error authentication_timeout on the attempt.",
        "Why are EU card payments timing out during SCA? US cards are fine.",
    ],
    "webhook_secret_rotated": [
        "All our webhooks started failing with invalid signature this morning. Nothing changed on our side!",
        "Webhook endpoint returns 400 for every event since about 9am, signature check fails.",
        "Our server rejects every Lumen webhook now: 'No signatures found matching the expected signature'.",
        "Since this morning not a single webhook verifies. Did you change something with signing?",
    ],
    "webhook_raw_body": [
        "Some webhooks fail signature verification, others pass. Small ping events work, invoice events fail.",
        "Webhook signatures fail intermittently for us - we haven't rotated anything in months.",
        "Invalid signature on invoice.paid webhooks but customer.created ones verify fine. Secret is correct.",
    ],
    "export_row_limit": [
        "Our CSV export of last year's invoices stops at exactly 10,000 rows. We have way more.",
        "The transactions export is missing everything after mid-March, the file just ends.",
        "Exported customers list only has 10000 lines, we have 23k customers.",
        "Year-end export looks truncated, can you check? Need all payments for the auditor.",
    ],
    "safari_sso_loop": [
        "Customers on iPhone can't log into our billing portal, it keeps sending them back to the login page.",
        "Portal login loops forever in Safari. Chrome works.",
        "Mac users stuck in a redirect loop on billing.ourdomain.com when they sign in.",
        "Our customers using Safari can't access their invoices - login just refreshes.",
    ],
    "invoice_currency": [
        "Our German customer received an invoice in dollars instead of euros.",
        "Invoice PDF shows USD but this customer pays in GBP.",
        "Wrong currency on the invoice for one of our French clients, it should be EUR.",
        "A customer complained their invoice is in the wrong currency, contract says CHF.",
    ],
    "rate_limit_old_key": [
        "We upgraded to Growth last week but still get 429 Too Many Requests at about 25 requests per second.",
        "Getting rate limited way below 100 rps after our plan upgrade.",
        "429 errors on our sync job even though we're on the bigger plan now.",
        "Why does the API still throttle us at the Starter limit? We pay for Growth.",
    ],
    "apns_expired": [
        "Our team stopped getting push notifications on iPhone from the merchant app.",
        "iOS app notifications for failed payments stopped a few days ago, Android still works.",
        "No more alerts on our iPhones since end of November.",
    ],
    "sepa_refund_iban": [
        "A refund to a customer who paid by SEPA has been pending for 9 days.",
        "SEPA refund still not received by the customer after two weeks, status pending.",
        "Refund for a direct debit payment stuck in 'pending'. Customer is angry.",
    ],
    "dst_report_hour": [
        "Our daily revenue report used to arrive at 8:00, now it comes at 9:00. Since late October.",
        "The scheduled weekly report is one hour late ever since the clocks changed.",
        "Morning report email shifted by an hour - can you fix the schedule?",
    ],
}

# Ticket order: first sightings are interleaved with repeats; the raw-body "trap" arrives after the
# rotated-secret fix is already in shared memory, so naive reuse would apply the wrong fix.
ORDER = [
    "sca_timeout", "webhook_secret_rotated", "export_row_limit", "sca_timeout", "safari_sso_loop",
    "invoice_currency", "webhook_secret_rotated", "rate_limit_old_key", "export_row_limit", "sca_timeout",
    "apns_expired", "dst_report_hour", "webhook_raw_body", "safari_sso_loop", "invoice_currency",
    "sepa_refund_iban", "rate_limit_old_key", "webhook_secret_rotated", "dst_report_hour", "export_row_limit",
    "webhook_raw_body", "sca_timeout", "apns_expired", "safari_sso_loop", "invoice_currency",
    "sepa_refund_iban", "rate_limit_old_key", "webhook_raw_body", "webhook_secret_rotated", "dst_report_hour",
    "export_row_limit", "safari_sso_loop", "sca_timeout", "apns_expired", "invoice_currency",
    "rate_limit_old_key", "sepa_refund_iban",
]

FIRST = ["Mara", "Jonas", "Aiko", "Lucas", "Priya", "Tomas", "Elin", "Noah", "Sofia", "Kenji", "Amara", "Leo"]
COMPANIES = ["Fjordfit", "Pixelwharf", "Copperleaf", "Northbeam", "Tidepool Labs", "Quillstack", "Brightmoss",
             "Orbitly", "Saltbox", "Harborlight", "Fernway", "Kitebase"]


def tickets(seed=7):
    """The 37 synthetic tickets, deterministic."""
    rng = random.Random(seed)
    used = {k: 0 for k in WORDINGS}
    out = []
    for i, issue in enumerate(ORDER, 1):
        text = WORDINGS[issue][used[issue] % len(WORDINGS[issue])]
        used[issue] += 1
        name, company = rng.choice(FIRST), rng.choice(COMPANIES)
        email = f"{name.lower()}@{company.lower().replace(' ', '')}.example"
        out.append(dict(id=f"T-{i:03d}", issue=issue, channel="chat" if i % 2 else "email",
                        customer=f"{name} ({company})", email=email, text=text))
    return out


# --------------------------------------------------------------------------------------------
# Diagnostic tools (simulated). Each returns evidence text; long log dumps make token cost real.
# --------------------------------------------------------------------------------------------
def _log_dump(ticket_id, step, lines=40):
    h = hashlib.sha256(f"{ticket_id}:{step}".encode()).hexdigest()
    rows = []
    for i in range(lines):
        rows.append(f"2026-12-0{(i % 7) + 1}T{(i * 37) % 24:02d}:{(i * 13) % 60:02d}:11Z req_{h[i % 50:i % 50 + 8]} "
                    f"{step} shard={i % 4} status={'ok' if i % 5 else 'warn'} latency_ms={(i * 53) % 900}")
    return "\n".join(rows)


class Environment:
    """Knows every ticket's hidden root cause; runs tools and checks fixes."""

    def __init__(self, ticket_list):
        self.truth = {t["id"]: t["issue"] for t in ticket_list}

    def run_step(self, ticket, step_index):
        """Run the next diagnostic step; returns (tool, evidence, raw_output, root_cause_or_None)."""
        issue = ISSUES[self.truth[ticket["id"]]]
        steps = issue["steps"]
        if step_index >= len(steps):
            return None
        tool, evidence = steps[step_index]
        raw = evidence + "\n" + _log_dump(ticket["id"], tool)
        last = step_index == len(steps) - 1
        found = (last and not issue.get("human_only"))
        return tool, evidence, raw, (self.truth[ticket["id"]] if found else None)

    def confirm(self, ticket, fix_code):
        """Cheap read-only check of a memory's 'applies when' condition on this ticket's account.
        Returns (condition_holds, evidence). Nothing is changed on the customer's account."""
        cand = next(v for v in ISSUES.values() if v["fix_code"] == fix_code)
        truth = ISSUES[self.truth[ticket["id"]]]
        if truth["fix_code"] == fix_code:
            return True, f"Condition holds: {cand['applies_when']}."
        return False, f"Condition not met on this account: {cand['applies_when']} - not observed."

    def verify(self, ticket, fix_code):
        """Apply a fix in the customer's sandbox and check whether the problem is gone."""
        ok = ISSUES[self.truth[ticket["id"]]]["fix_code"] == fix_code
        return ok
