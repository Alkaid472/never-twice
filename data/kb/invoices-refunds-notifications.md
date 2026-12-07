# Lumen Billing — Invoices, refunds and notifications

## Invoices
- Invoices are generated in the customer's currency when `customer.currency` is set, otherwise in the
  workspace default currency.
- Invoice PDFs are rendered once at finalisation. Re-render from Invoices > More > Regenerate PDF.

## Refunds
- Card refunds usually settle in 5–10 business days.
- SEPA Direct Debit refunds are sent by bank transfer and need the customer's IBAN on file.
- A refund shows `pending` until the processor confirms it.

## Scheduled reports
- Daily and weekly reports are sent at the hour chosen in Reports > Schedules, in the workspace time
  zone.

## Mobile app notifications
- The Lumen Merchant mobile app sends push notifications for failed payments and disputes.
- iOS push requires valid Apple Push Notification service credentials, uploaded under
  Settings > Mobile.
