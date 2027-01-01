# Architecture

## The shape of it

```
 Browser ──► CloudFront ─┬─ /, /shop, /admin ...      ► S3 (website files)
                         ├─ /media/*                  ► S3 (part photos)
                         ├─ /parts/*, sitemap         ► API, kept about a minute at the edge
                         ├─ /api/public/catalog/*     ► API, kept about a minute at the edge
                         └─ /api/*                    ► API (Lambda, FastAPI) ─► Neon Postgres
                                                          │
                            hourly, nightly schedule      ▼ after commit
                                       └────► worker (Lambda) ◄── SQS ──► dead-letter queue, alarm
                                                 └─► SES email
```

Everything scales to zero. Nothing is billed by the hour while the store is quiet.

## Why these choices

| Choice | Why |
|---|---|
| One API function, not one per feature | One deploy, warm more often, and a single transaction can cover an order, its stock, and its payment. |
| Postgres, not DynamoDB | Stock, money, and orders need transactions. Search by vehicle, number, and words needs joins and text search. Neon's Postgres also sleeps when idle. |
| Postgres search, not OpenSearch | The smallest OpenSearch costs more than everything else here put together. Postgres handles tens of thousands of parts. |
| CloudFront keeps catalog pages for about a minute | A busy page reaches the database once a minute, not once a visitor. The cart and checkout always ask for live stock. |
| Product pages are filled in by the API | Search engines and link previews see the real title, price, and description. They're made on request, so there is no rebuild when a price changes. |
| SQS and a worker for email | A slow or failing email service can't slow a checkout. SQS retries, and sets aside what keeps failing. |

## Modules

The backend is a *modular monolith*: one program, with borders inside it. Each folder in `backend/app/modules` owns its tables.

| Module | Owns |
|---|---|
| `identity` | Staff logins, sessions, roles |
| `staff` | Inviting and managing staff |
| `store` | Settings, hours, shipping prices, messages |
| `notifications` | Email wording, the outbox, delivery |
| `inventory` | On hand, holds, stock history, suppliers |
| `catalog` | Parts, fitment, photos, search, CSV |
| `payments` | Stripe checkout, refunds, webhooks |
| `shipping` | Rates, labels, tracking |
| `orders` | Cart prices, checkout, packing, returns |
| `reporting` | Dashboard numbers, reports, expenses |
| `web` | Product pages, sitemap |

Inside a module:

- `domain.py` holds rules with no database and no network: what shipping costs, whether a part fits, which step follows which.
- `models.py` holds the tables.
- The service files carry out the work.
- `api.py` holds the web addresses. It checks input and permission, then hands over.
- `public.py` is the only file other modules may import.

`tests/test_architecture.py` fails the build if a module reaches past another's `public.py` or depends on one it shouldn't.

### How SOLID shows up

- **Single responsibility.** Pricing a cart, placing an order, packing it, and returning it are separate classes.
- **Open for extension.** A new carrier or payment provider is a new class behind `Carrier` or `Gateway`. Orders don't change.
- **Substitution.** Tests and local development use stand-ins for Stripe, the carrier, storage, and email through the same interfaces.
- **Small interfaces.** `PaymentListener` and `TrackingListener` have only the few methods a listener needs.
- **Dependency inversion.** Payments and shipping don't know that orders exist. They tell a listener, and `container.py` connects `orders` to them.

## The promises that matter

**A part is never sold twice.** Checkout locks the stock rows in id order, then records a hold. What's for sale is on hand minus live holds. A hold ends by itself when its time is up, even if every scheduled job is broken.

**An order is paid only when Stripe says so.** The payment page's "thank you" proves nothing. Only a signed webhook marks an order paid, and each event is recorded in the same transaction, so a repeat changes nothing. A payment that arrives after the hold ended is still accepted if the stock is there. If not, the order is flagged for staff.

**Order numbers have no gaps.** A number is given when the order is paid, not when someone opens checkout.

**Refunds can't double.** Each carries a key made from the payment, what was refunded before, and the amount. A repeat gets Stripe's first answer.

**Email isn't lost.** The message is a database row in the same transaction as the event. The queue is told after the commit. If that fails, the hourly job finds the row.

**Cost is fixed when a part leaves.** Stock uses a moving average. The cost is copied to the order when it ships, so later deliveries don't rewrite old profit.

## An order's life

```
awaiting_payment ─► processing ─► packed ─► shipped ─► delivered
        │               │            └────► ready (pickup) ─► delivered
        ▼               ▼
     expired        cancelled (refunded, stock back)
```

## Frontend

React with TypeScript. The dashboard is a separate download that shoppers never fetch. The cart and the chosen vehicle live in the browser. Prices never come from the browser: the server works out the total again and refuses the order if it differs from what the customer saw.

## Scheduled work

| When | What |
|---|---|
| Hourly | Close unpaid checkouts, send reminders people asked for, retry unsent email |
| Nightly | Email what's running low, clear old sessions and technical records |
| Nightly, from GitHub | Back up the database |

## Later

Two-factor sign-in, several boxes per order, kits, and marketplace listings (eBay) would each fit as a new module or a class behind an existing interface.
