# Online payments (Stripe)

Customers pay on Stripe's hosted page with a card, Apple Pay, or Google Pay. Card numbers never reach this app. It stores only Stripe's ids, so refunds can be matched and you can look a payment up.

Without Stripe keys the site still works as a catalog, but nobody can check out.

## How a payment flows

1. The customer checks out. In one step the app prices the cart again, holds the parts, and opens a Stripe page that lasts about 30 minutes.
2. The customer pays on Stripe.
3. Stripe sends a **signed webhook**. Only this marks the order paid, gives it a number, and sends the confirmation.
4. If nobody pays, the order expires and the parts go back on sale.

Safeguards:
- Webhook signatures are checked, with a 5-minute limit. Each event is recorded once, in the same transaction as what it changed, so repeats do nothing. If anything fails, it all rolls back and Stripe tries again.
- A double tap on the pay button gives the same order, not two.
- If a payment arrives after the hold ended, the order goes ahead when the parts are still there. When they aren't, it's flagged on the **Today** screen and emailed to you, so you can refund or restock.

## Refunds

- **Cancel order** refunds everything and puts the parts back.
- **Refund part of it** sends back any amount, for example for a late delivery.
- **Returns** work out the refund from what came back, including core deposits and tax.
- A refund made in the Stripe dashboard shows up on the order by itself.

Stripe keeps its processing fee on refunds, and banks take 5 to 10 business days. Disputes are flagged and emailed to you. Answer them in Stripe.

## Sales tax

Set this in **Store settings → Sales tax**:
- **One rate, in one state.** Right when you only have to collect at home. Orders to other states aren't taxed.
- **Every state, worked out by Stripe Tax.** Turn on Stripe Tax and add your registrations in Stripe first. Stripe charges for it.

Selling into other states can mean registering there once you pass their sales limits. **Reports → Sales tax by state** shows where you stand. Ask an accountant; this isn't tax advice.

## Setup

### 1. Create a Stripe account
Sign up at stripe.com and complete business verification. Stay in **test mode** until everything works.

### Quick way: steps 2 and 3 in one go
In AWS CloudShell, with the repo cloned:
```bash
bash shop/infra/scripts/connect-stripe.sh
```
It asks for your secret key, registers the webhook, saves both secrets, restarts the store, and checks the result. Run it again with a live key when you open. Or do it by hand:

### 2. Add the keys
In the Stripe dashboard, open **Developers → API keys** and copy the secret key (`sk_test_...` in test mode). A restricted key also works if it has write access to Checkout Sessions and Refunds, and can read webhook endpoints.

Set in the backend environment (SSM Parameter Store in production, `backend/.env` locally):
```
STRIPE_SECRET_KEY=sk_test_...
STRIPE_WEBHOOK_SECRET=whsec_...      # from step 3
```

### 3. Register the webhook
In **Developers → Webhooks**, add an endpoint:
- URL: `https://YOUR-DOMAIN/api/webhooks/stripe`
- Events:
  - `checkout.session.completed`
  - `checkout.session.expired`
  - `charge.refunded`
  - `charge.dispute.created`
  - `refund.failed`

Copy the endpoint's **signing secret** into `STRIPE_WEBHOOK_SECRET`.

### 4. Test, then go live
Restart the API and run the go-live checks (DEPLOYMENT.md). Order something with card `4242 4242 4242 4242`, any future expiry, and any CVC. Check the confirmation email and try a refund. Then switch Stripe to live mode, create live keys and a live webhook, and replace both values.

To pause sales at any time, turn off **Take orders online** in Store settings.

## Local development

Install the Stripe CLI, then forward webhooks to your laptop:
```bash
stripe login
stripe listen --forward-to localhost:8000/api/webhooks/stripe
```
The CLI prints a `whsec_...` secret; put it in `backend/.env` as `STRIPE_WEBHOOK_SECRET` and restart the API.

## Costs

Stripe's standard US pricing is **2.9% + 30¢ per successful card payment**, deducted before payout. Cards issued outside the US add 1.5%. Disputes cost $15 each. There is no monthly fee.

Some states restrict or regulate card surcharges, so the app does not add a fee to the customer's total. If you want to pass fees on, check your state's rules first.
