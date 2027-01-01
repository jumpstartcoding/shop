# Shop

An online auto parts store that runs itself cheaply: customers search by vehicle or part number, pay by card, and track their order. Staff pack, ship, count stock, and read reports in a dashboard. It is serverless from end to end and costs about a dollar a month before sales.

> **Placeholder details.** The demo data uses a made-up store, "Ironside Auto Parts". Put your own name, address, tax, and shipping prices in **Store settings** before you open.

## What it does

**For customers**
- Find parts by year, make, model, and engine, by VIN, or by any part number (OEM and interchange numbers included).
- Every part says whether it fits the chosen vehicle, and says so honestly when it isn't sure.
- New, used (graded A to C), and refurbished parts, with photos, warranty, and refundable core deposits.
- Cart and checkout without an account. Shipping and tax are shown before paying. Payment is on Stripe's page: cards, Apple Pay, and Google Pay.
- Parts are held while the customer pays, so the last one can't be sold twice.
- An order page to track, cancel before packing, print a receipt, or start a return. "Track an order" emails the links again.

**For staff**
- **Today:** what needs doing, sales, and what the stock is worth.
- **Orders:** pick, pack, compare carrier rates, buy and print a label, or hand over a pickup. Refunds and cancellations put the money and stock back together.
- **Returns:** approve, receive into stock or write off, and refund.
- **Parts and stock:** photos, fitment, shelf, counts, deliveries, suppliers, a reorder list, and CSV import and export. Every change in stock is recorded.
- **Reports:** profit, best sellers, sales tax by state, expenses, and a CSV of every order.
- **Roles:** owner, manager, inventory, and shipping. Shipping staff never see costs or make refunds.

**Email** goes out when an order is placed, shipped, ready for pickup, cancelled, or refunded, and for returns and staff invitations. You can edit the wording.

## Documents

| | |
|---|---|
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Put it online, step by step |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How it's built, and why |
| [docs/PAYMENTS.md](docs/PAYMENTS.md) | Stripe, refunds, and sales tax |
| [docs/BACKUPS.md](docs/BACKUPS.md) | What is backed up, and how to restore |
| [docs/SECURITY.md](docs/SECURITY.md) | Protections and the owner's checklist |

## Run it on your computer

You need Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 20+, and Postgres 14+.

```bash
cd backend
cp .env.example .env               # adjust DATABASE_URL if needed
createdb shop && createdb shop_test
uv sync
uv run python -m app.tasks migrate
uv run python -m app.tasks seed-demo       # a demo store with parts and orders
uv run uvicorn app.main:app --reload
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev                        # http://localhost:5173, staff at /admin
```

Demo sign-in: `demo@example.com` / `demo-password-123`. Only `seed-demo` creates it, and that refuses to run in production. Without Stripe keys, checkout uses a pretend payment page. Emails are written to `backend/.files/outbox` as `.eml` files.

If you ran an older version of this project, drop and recreate the `shop` database first. The repair-shop tables are gone and the migrations start fresh.

PDFs need Pango. On a Mac, `brew install pango`, and on Apple Silicon also `export DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib`. On Debian or Ubuntu, `apt install libpango-1.0-0 libpangoft2-1.0-0`.

### Tests

```bash
cd backend && uv run pytest && uv run ruff check app tests migrations
cd frontend && npm run build && npm test
```

Backend tests use a real Postgres (`TEST_DATABASE_URL`, which is wiped), so locking, constraints, and search behave as they do in production.

## Layout

```
backend/app/
  core/         small shared tools: email, files, queue, rate limits, money
  modules/      one folder per part of the business (see ARCHITECTURE.md)
  container.py  connects the modules to each other
  tasks.py      migrate, create-admin, setup-shop, doctor, hourly, nightly, seed-demo
frontend/src/
  store/        what customers see
  admin/        the staff dashboard, loaded only when someone opens it
  components/   shared building blocks
infra/          AWS templates, backup and restore scripts
.github/        test, deploy, and nightly backup workflows
```

## What it costs

For a small store: a few hundred orders and some tens of thousands of page views a month. Check current prices before you launch.

| | Per month |
|---|---|
| Lambda, CloudFront, SQS, schedules, alarms | $0, within the always-free amounts |
| Neon Postgres, free plan | $0 |
| S3 for photos, website, and backups | $0.10 to $0.50 |
| Container images | $0.10 to $0.25 |
| Email through Amazon SES | $0.10 per 1,000 |
| DNS in Route 53 (optional) | $0.50 |
| **Total** | **about $1** |
| Domain | $12 to $15 a year |
| Stripe | 2.9% + 30¢ per order |
| Shippo | the label, plus Shippo's fee on some plans |

The first bill to grow is usually the database, once the store outgrows Neon's free plan.

## Limits worth knowing

- Ships to the 50 states and DC only, one box per order.
- No customer accounts. Each order has a private link instead.
- No two-factor sign-in for staff yet.
- Reports are for running the store. They aren't accounting or tax advice.
- Tax is as you set it up: one rate for one state, or Stripe Tax for all of them.
