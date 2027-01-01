#!/usr/bin/env bash
# Connects the store to Stripe. Run in AWS CloudShell:
#
#   bash shop/infra/scripts/connect-stripe.sh
#
# Asks for the Stripe secret key without showing it, registers the store's webhook in that
# Stripe account, saves both secrets in Parameter Store, and restarts the store. Run it again
# to change keys, for example from test to live.
set -euo pipefail
umask 077
export AWS_PAGER=""
STACK=${STACK:-shop}
PREFIX=${PREFIX:-/shop/prod}

out() {
  aws cloudformation describe-stacks --stack-name "$STACK" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text
}
# The key goes to curl on standard input, so it never shows in the process list.
stripe() {
  local method=$1 path=$2
  shift 2
  printf 'user = "%s:"\n' "$KEY" |
    curl -sS -K - -X "$method" "https://api.stripe.com/v1/$path" "$@"
}
save() {
  local file
  file=$(mktemp)
  VALUE=$2 jq -n --arg name "$PREFIX/$1" \
    '{Name:$name,Value:env.VALUE,Type:"SecureString",Overwrite:true}' > "$file"
  aws ssm put-parameter --cli-input-json "file://$file" > /dev/null
  rm -f "$file"
}

read -rsp "Paste your Stripe secret key, then press Enter (nothing will show): " KEY
echo
KEY=$(printf '%s' "$KEY" | tr -d '[:space:]')
case "$KEY" in
  sk_test_* | rk_test_*) echo "Test key: no real money will move." ;;
  sk_live_* | rk_live_*)
    read -rp "This is a LIVE key: real cards will be charged. Type LIVE to go on: " SURE
    [ "$SURE" = LIVE ] || { echo "Stopped. Nothing changed."; exit 1; }
    ;;
  *) echo "That isn't a secret key. It should start with sk_test_. Nothing changed."; exit 1 ;;
esac

URL="$(out SiteUrl)/api/webhooks/stripe"
existing=$(stripe GET "webhook_endpoints?limit=100")
if jq -e .error <<< "$existing" > /dev/null; then
  echo "Stripe said: $(jq -r .error.message <<< "$existing" | sed -E 's/[sr]k_[A-Za-z0-9_*]+/(key)/g')"
  exit 1
fi

created=$(stripe POST webhook_endpoints \
  -d "url=$URL" -d "description=Auto parts store" \
  -d "enabled_events[]=checkout.session.completed" \
  -d "enabled_events[]=checkout.session.expired" \
  -d "enabled_events[]=charge.refunded" \
  -d "enabled_events[]=charge.dispute.created" \
  -d "enabled_events[]=refund.failed")
SECRET=$(jq -r '.secret // empty' <<< "$created")
if [ -z "$SECRET" ]; then
  echo "Stripe didn't create the webhook: $(jq -r '.error.message // "unknown reason"' <<< "$created")"
  exit 1
fi

save STRIPE_SECRET_KEY "$KEY"
save STRIPE_WEBHOOK_SECRET "$SECRET"

# Only this store's own earlier webhooks, from a previous run: their secrets no longer work.
jq -r --arg url "$URL" '.data[] | select(.url == $url) | .id' <<< "$existing" |
  while read -r id; do stripe DELETE "webhook_endpoints/$id" > /dev/null; done

API=$(out ApiFunctionName)
for fn in "$API" "$(out WorkerFunctionName)"; do
  aws lambda update-function-configuration --function-name "$fn" \
    --description "restarted $(date -u +%FT%TZ)" > /dev/null
  aws lambda wait function-updated-v2 --function-name "$fn"
done

result=$(mktemp)
aws lambda invoke --function-name "$API" --cli-binary-format raw-in-base64-out \
  --payload '{"task":"doctor"}' "$result" > /dev/null
jq -r '.checks[] | select(.id == "stripe") | "\(.title): \(.status). \(.detail)"' "$result"
rm -f "$result"
