# Showing the store before it opens

Demo mode fills the store with samples so the whole workflow can be shown. It only works while there are no live Stripe keys.

| In demo mode | What happens |
|---|---|
| Payments | Stripe's own page if test keys are set (card `4242 4242 4242 4242`), otherwise a practice page |
| Shipping labels | Practice rates and a sample label marked as not valid postage |
| Emails | Nothing is sent. Open any order in the dashboard and choose an email to read it |

Turn it on by setting `/shop/prod/DEMO_MODE` to `true` in Parameter Store and restarting both functions ([DEPLOYMENT.md](DEPLOYMENT.md), Restarting the API). Then, with `FN` set to `WorkerFunctionName` (it has more time than the API):
```bash
aws lambda invoke --function-name "$FN" --cli-binary-format raw-in-base64-out --payload '{"task":"load_demo"}' /dev/stdout
```
This adds 20 parts with pictures, 16 orders at every stage, a return, and a customer message. Blank store details get sample values; nothing you entered is changed.

## Clearing the samples

Before you open, and before adding live Stripe keys, run the same command with `{"task":"clear_demo"}`. It removes the sample parts and suppliers, **every order and customer** (all of them are practice ones), and any sample store details you didn't change. Your logins, settings, and own parts stay. Then delete `/shop/prod/DEMO_MODE` and restart.
