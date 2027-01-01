# Security

## Owner checklist

Before customers use the site:
- [ ] Every login has a long, unique password. The app asks for 12 characters; a password manager helps.
- [ ] The go-live checks on the latest Deploy run show no ❌ (Actions → Deploy → newest run → Summary).
- [ ] The demo login doesn't exist in production. The go-live checks fail if it does.
- [ ] `ORIGIN_SECRET` is a random 64-character value, stored only in GitHub secrets.
- [ ] The AWS root account and the GitHub account use two-factor sign-in. Anyone who can push to `main` can deploy.
- [ ] Alert and budget emails are confirmed.
- [ ] A backup has run, and you have practiced a restore once.
- [ ] Your policies are in Store settings and suit your state.

Ongoing:
- [ ] Give each person their own login with the smallest role that works. Turn it off the day they leave; that signs them out everywhere.
- [ ] Replace the Stripe, Shippo, and database secrets if someone who had them leaves (DEPLOYMENT.md, Rotating secrets).

## How risks are handled

| Risk | Handling |
|---|---|
| **Prices or totals changed in the browser** | The server prices the cart from the database and refuses an order whose total differs from what the customer saw. |
| **Fake "paid" messages** | Only webhooks with Stripe's signature count, within 5 minutes, once per event. The Shippo address carries a secret of its own. |
| **Staff seeing or doing too much** | Each route names the permission it needs. Shipping staff get no costs and can't refund. Only the owner manages staff. |
| **Seeing someone else's order** | Orders are opened with a 256-bit random link, never a number. "Track an order" answers the same whether or not the email is known, and sends links only to that email. |
| **SQL injection** | Every query uses bound parameters. |
| **XSS** | React escapes what it shows, and the API escapes part text in product pages and their structured data. A strict Content-Security-Policy allows only the site's own scripts. |
| **CSRF** | Session cookies are `SameSite=Strict`, and each change needs a matching token. |
| **Bad uploads** | Photos are size-limited, decoded, and written again as new JPEGs, which drops hidden data and location. File names are made by the server. |
| **CSV formulas** | Exports neutralize cells that a spreadsheet would run. |
| **Password guessing** | An account locks for a while after repeated failures. Passwords are kept as Argon2id hashes. Invitation links work once and expire. |
| **Flooding the forms** | Contact, checkout, and order lookup are limited per visitor. The visitor's address comes from CloudFront, not from a header anyone can set. |
| **Going around CloudFront** | The API refuses requests without the secret header CloudFront adds. |
| **Private files** | The bucket is private and CloudFront may read only `media/`. |
| **Leaked keys** | Secrets are in Parameter Store and GitHub secrets. Deploys use short-lived tokens limited to `main`, and refuse a website build that contains something shaped like a key. |

Tests check that every staff route refuses a visitor who isn't signed in, and that the list of public routes is exactly the expected one.

## What is stored

- **Customers:** name, email, phone, delivery address, vehicle, orders, and staff notes.
- **Payments:** amounts and Stripe ids. Never card numbers.
- **Staff:** name, email, role, password hash, and a log of what they changed.

## Known limits

- No two-factor sign-in for staff yet.
- No web application firewall. It would cost more than the rest of the stack; add AWS WAF if abuse appears.
- People with AWS admin access can see the origin secret. It doesn't unlock any data.
- The repository is public. It holds no secrets.
- The concurrency cap is off by default. Set `RESERVED_CONCURRENCY` once your AWS account allows it, to limit cost under a flood.

## Reporting a problem

Email the store owner rather than opening a public issue.
