# Lumen Billing — Sign-in, SSO and the customer portal

## Single sign-on
- Workspaces on Growth and Scale can enable SAML or OIDC single sign-on.
- The hosted customer portal can live on the merchant's own domain (custom portal domain).
- Lumen sets its session cookie on `auth.lumenbilling.com` unless a first-party auth domain is
  configured under Settings > Portal > Domains.

## Browser support
- Lumen supports the two latest versions of Chrome, Firefox, Edge and Safari.
- Browsers that block third-party cookies need the session cookie to be first-party.

## Account security
- Two-factor authentication can be enforced for all workspace members.
- Sessions expire after 12 hours of inactivity.
