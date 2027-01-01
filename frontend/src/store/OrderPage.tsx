import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Button, ErrorNote, Field, LinkButton, Loading, Modal, Sheet, StatusBadge, Thumb, useTitle } from "../components/ui";
import { ApiError, api } from "../lib/api";
import { clearCart } from "../lib/cart";
import { date, dateTime, money } from "../lib/format";
import type { CustomerOrder } from "../lib/types";

export function OrderPage() {
  const { token = "" } = useParams();
  const [params] = useSearchParams();
  const justPaid = params.get("paid") === "1";
  const path = `/public/orders/${token}`;
  const { data: order, error } = useQuery({
    queryKey: ["order", token],
    queryFn: () => api.get<CustomerOrder>(path),
    // Stripe tells us about the payment a moment after the customer returns here.
    refetchInterval: (q) => (justPaid && q.state.data?.status === "awaiting_payment" && q.state.dataUpdateCount < 40 ? 2000 : false),
  });
  const paid = Boolean(order?.number);
  useEffect(() => {
    if (justPaid && paid) clearCart();
  }, [justPaid, paid]);
  useTitle(order?.number ? `Order ${order.number}` : "Your order");

  if (error)
    return (
      <div className="wrap max-w-2xl py-12">
        {error instanceof ApiError && (error.status === 404 || error.status === 422) ? (
          <>
            <h1 className="font-display text-4xl font-bold">We can't find that order</h1>
            <p className="mt-2 mb-5">The link may be cut off. We can email you a new one.</p>
            <LinkButton to="/find-orders" variant="primary">
              Email me my orders
            </LinkButton>
          </>
        ) : (
          <ErrorNote error={error} />
        )}
      </div>
    );
  if (!order) return <Loading />;
  if (!paid) return <Unpaid order={order} waiting={justPaid} />;

  return (
    <div className="wrap max-w-5xl space-y-5 py-8">
      {justPaid && <p className="rounded-md bg-go-wash px-4 py-3 font-semibold text-go">Thank you. Your payment went through and a receipt is on its way to {order.email}.</p>}
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-4xl font-bold">Order {order.number}</h1>
          <p className="text-steel-2">Placed {date(order.placed_at)}</p>
        </div>
        <a href={`/api${path}/receipt.pdf`} target="_blank" rel="noopener" className="inline-flex min-h-12 items-center rounded-md border border-line bg-sheet px-4 font-medium hover:border-steel">
          Receipt (PDF)
        </a>
      </header>
      <Progress order={order} />
      <div className="grid items-start gap-5 lg:grid-cols-[1fr_20rem]">
        <div className="space-y-5">
          <Sheet title="Items">
            <ul className="divide-y divide-line">
              {order.items.map((i) => (
                <li key={i.id} className="flex items-center gap-4 p-4">
                  <Thumb src={i.thumb_url} />
                  <div className="min-w-0 flex-1">
                    <Link to={`/parts/${i.slug}`} className="font-semibold">
                      {i.name}
                    </Link>
                    <p className="text-[15px] text-steel-2">
                      {i.quantity} × {money(i.unit_cents)}
                      {i.core_cents > 0 && `, plus ${money(i.core_cents)} core deposit`}
                    </p>
                  </div>
                  <p className="num text-xl font-semibold">{money(i.quantity * i.unit_cents)}</p>
                </li>
              ))}
            </ul>
            <OrderTotals order={order} />
          </Sheet>
          <Returns order={order} path={path} />
        </div>
        <div className="space-y-5">
          <Sheet title={order.method === "ship" ? "Shipping to" : "Store pickup"}>
            <div className="px-4 py-3">
              {order.method === "ship" ? (
                <>
                  <p>{order.name}</p>
                  <p>{[order.ship_line1, order.ship_line2].filter(Boolean).join(", ")}</p>
                  <p>
                    {order.ship_city}, {order.ship_state} {order.ship_postal_code}
                  </p>
                </>
              ) : (
                <>
                  {order.pickup?.lines.map((l) => <p key={l}>{l}</p>)}
                  {order.pickup?.instructions && <p className="mt-2 text-steel-2">{order.pickup.instructions}</p>}
                </>
              )}
            </div>
          </Sheet>
          <Sheet title="History">
            <ol className="space-y-3 px-4 py-3">
              {[...order.events].reverse().map((e, i) => (
                <li key={i}>
                  <p>{e.message}</p>
                  <p className="text-[15px] text-steel-2">{dateTime(e.at)}</p>
                </li>
              ))}
            </ol>
          </Sheet>
          {order.can_cancel && <Cancel path={path} token={token} />}
        </div>
      </div>
    </div>
  );
}

function Unpaid({ order, waiting }: { order: CustomerOrder; waiting: boolean }) {
  const open = order.status === "awaiting_payment";
  return (
    <div className="wrap max-w-2xl py-14" role="status">
      {open && waiting ? (
        <>
          <h1 className="font-display text-4xl font-bold">Confirming your payment</h1>
          <p className="mt-2">This usually takes a few seconds. You can close this page; your receipt will arrive by email.</p>
        </>
      ) : open && order.pay_url ? (
        <>
          <h1 className="font-display text-4xl font-bold">Your order isn't paid yet</h1>
          <p className="mt-2 mb-5">We're holding your parts for a few more minutes. The total is {money(order.total_cents)}.</p>
          <a href={order.pay_url} className="inline-flex min-h-12 items-center rounded-md border border-safety-deep bg-safety px-5 text-lg font-semibold">
            Continue to payment
          </a>
        </>
      ) : (
        <>
          <h1 className="font-display text-4xl font-bold">This order wasn't paid</h1>
          <p className="mt-2 mb-5">You haven't been charged, and we've put the parts back on the shelf. Your cart still has them.</p>
          <LinkButton to="/cart" variant="primary">
            Back to my cart
          </LinkButton>
        </>
      )}
    </div>
  );
}

function Progress({ order }: { order: CustomerOrder }) {
  if (order.status === "cancelled")
    return (
      <p className="rounded-md bg-signal-wash px-4 py-3 text-signal">
        <strong>This order was cancelled.</strong> {order.refunded_cents > 0 && `We refunded ${money(order.refunded_cents)}.`}
      </p>
    );
  const steps = order.method === "ship" ? ["Paid", "Packed", "Shipped", "Delivered"] : ["Paid", "Packed", "Ready", "Picked up"];
  const at = { processing: 0, packed: 1, ready: 2, shipped: 2, delivered: 3 }[order.status] ?? 0;
  return (
    <section aria-label="Progress" className="rounded-lg border border-line bg-sheet p-5">
      <ol className="grid grid-cols-4 gap-2">
        {steps.map((s, i) => (
          <li key={s} aria-current={i === at ? "step" : undefined}>
            <span className={`block h-2 rounded-full ${i <= at ? "bg-safety" : "bg-concrete"}`} aria-hidden />
            <span className={`mt-2 block ${i === at ? "font-semibold" : i < at ? "" : "text-steel-3"}`}>{s}</span>
          </li>
        ))}
      </ol>
      {order.tracking && (
        <p className="mt-4 border-t border-line pt-4">
          {order.tracking.carrier} tracking number:{" "}
          {order.tracking.url ? (
            <a href={order.tracking.url} target="_blank" rel="noopener" className="text-link num text-xl">
              {order.tracking.number}
            </a>
          ) : (
            <span className="num text-xl">{order.tracking.number}</span>
          )}
        </p>
      )}
    </section>
  );
}

export function OrderTotals({ order }: { order: Pick<CustomerOrder, "goods_cents" | "cores_cents" | "shipping_cents" | "tax_cents" | "total_cents" | "refunded_cents" | "method"> }) {
  const rows: [string, number][] = [["Parts", order.goods_cents]];
  if (order.cores_cents) rows.push(["Core deposits", order.cores_cents]);
  if (order.method === "ship") rows.push(["Shipping", order.shipping_cents]);
  rows.push(["Sales tax", order.tax_cents ?? 0]);
  return (
    <dl className="ml-auto max-w-xs space-y-1 border-t border-line p-4 sm:border-0">
      {rows.map(([k, v]) => (
        <div key={k} className="flex justify-between">
          <dt>{k}</dt>
          <dd className="num text-lg">{money(v)}</dd>
        </div>
      ))}
      <div className="flex items-baseline justify-between border-t border-line pt-2 font-semibold">
        <dt>Total</dt>
        <dd className="num text-2xl">{money(order.total_cents)}</dd>
      </div>
      {order.refunded_cents > 0 && (
        <div className="flex justify-between text-go">
          <dt>Refunded</dt>
          <dd className="num text-lg">{money(order.refunded_cents)}</dd>
        </div>
      )}
    </dl>
  );
}

function Cancel({ path, token }: { path: string; token: string }) {
  const qc = useQueryClient();
  const [asking, setAsking] = useState(false);
  const cancel = useMutation({
    mutationFn: () => api.post<CustomerOrder>(`${path}/cancel`),
    onSuccess: (o) => {
      qc.setQueryData(["order", token], o);
      setAsking(false);
    },
  });
  return (
    <>
      <Button variant="danger" className="w-full" onClick={() => setAsking(true)}>
        Cancel this order
      </Button>
      {asking && (
        <Modal title="Cancel this order?" onClose={() => setAsking(false)}>
          <p>We'll refund everything you paid. This can't be undone.</p>
          <div className="my-4">
            <ErrorNote error={cancel.error} />
          </div>
          <div className="flex flex-wrap gap-2">
            <Button variant="danger" busy={cancel.isPending} onClick={() => cancel.mutate()}>
              Cancel order and refund
            </Button>
            <Button onClick={() => setAsking(false)}>Keep my order</Button>
          </div>
        </Modal>
      )}
    </>
  );
}

function Returns({ order, path }: { order: CustomerOrder; path: string }) {
  const [asking, setAsking] = useState(false);
  const can = Object.keys(order.returnable).length > 0;
  if (!can && order.returns.length === 0) return null;
  return (
    <Sheet title="Returns" action={can && <Button onClick={() => setAsking(true)}>Return an item</Button>}>
      {order.returns.length === 0 ? (
        <p className="px-4 py-4 text-steel-2">Something not right? Start a return here.</p>
      ) : (
        <ul className="divide-y divide-line">
          {order.returns.map((r) => (
            <li key={r.id} className="space-y-1 p-4">
              <p className="flex flex-wrap items-center gap-2 font-semibold">
                {r.number} <StatusBadge status={r.status} />
              </p>
              <p>{r.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")}</p>
              {r.answer && <p className="whitespace-pre-wrap text-steel-2">{r.answer}</p>}
            </li>
          ))}
        </ul>
      )}
      {asking && <ReturnForm order={order} path={path} onClose={() => setAsking(false)} />}
    </Sheet>
  );
}

/** Used on the customer's page and by staff, who post to a different address. */
export function ReturnForm({ order, path, onClose }: {
  order: { items: { id: number; name: string }[]; returnable: Record<string, number> };
  path: string;
  onClose: () => void;
}) {
  const [picked, setPicked] = useState<Record<number, number>>({});
  const [reason, setReason] = useState("");
  const send = useMutation({
    mutationFn: () =>
      api.post(`${path}/returns`, {
        reason,
        items: Object.entries(picked).filter(([, n]) => n > 0).map(([id, n]) => ({ item_id: Number(id), quantity: n })),
      }),
    onSuccess: onClose,
  });
  return (
    <Modal title="Return items" onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          send.mutate();
        }}
      >
        {order.items.filter((i) => order.returnable[i.id]).map((i) => (
          <label key={i.id} className="flex items-center justify-between gap-4">
            <span>{i.name}</span>
            <select className="field w-20 shrink-0" value={picked[i.id] ?? 0} onChange={(e) => setPicked({ ...picked, [i.id]: Number(e.target.value) })}>
              {Array.from({ length: order.returnable[i.id] + 1 }, (_, n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </label>
        ))}
        <Field label="What's wrong?">
          {(p) => <textarea {...p} className="field" rows={3} required minLength={3} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} />}
        </Field>
        <ErrorNote error={send.error} />
        <Button type="submit" variant="primary" busy={send.isPending} disabled={!Object.values(picked).some((n) => n > 0)}>
          Request return
        </Button>
      </form>
    </Modal>
  );
}
