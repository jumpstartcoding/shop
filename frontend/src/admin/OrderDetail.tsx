import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Badge, Button, ErrorNote, Field, Loading, Modal, Sheet, StatusBadge, Thumb, useTitle } from "../components/ui";
import { api } from "../lib/api";
import { useCan } from "../lib/auth";
import { dateTime, money, phoneHref } from "../lib/format";
import type { StaffOrder } from "../lib/types";
import { OrderTotals, ReturnForm } from "../store/OrderPage";
import { ConfirmButton } from "./AdminLayout";
import { MoneyInput } from "./bits";
import { ReturnCard } from "./Returns";

export function OrderDetail() {
  const { id = "" } = useParams();
  const can = useCan();
  const path = `/orders/${id}`;
  const { data: order, error } = useQuery({ queryKey: ["staff-order", id], queryFn: () => api.get<StaffOrder>(path) });
  const [dialog, setDialog] = useState<"refund" | "return" | "cancel" | "address" | null>(null);
  const clear = useOrderAction(id, () => api.post<StaffOrder>(`${path}/attention/clear`));
  useTitle(order && `Order ${order.number}`);
  if (error) return <ErrorNote error={error} />;
  if (!order) return <Loading />;
  const fulfil = can("orders.fulfill");
  const refundable = order.paid_cents - order.refunded_cents;
  const inHouse = ["processing", "packed", "ready"].includes(order.status);

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <Link to="/admin/orders" className="text-link text-[16px]">
            Orders
          </Link>
          <h1 className="flex flex-wrap items-center gap-3 font-display text-4xl font-bold">
            {order.number} <StatusBadge status={order.status} />
          </h1>
          <p className="text-steel-2">
            {dateTime(order.placed_at)}, {order.method === "pickup" ? "store pickup" : "shipping"}
          </p>
        </div>
        <a href={`/api${path}/packing-slip.pdf`} target="_blank" rel="noopener" className="inline-flex min-h-12 items-center rounded-md border border-line bg-sheet px-4 font-medium hover:border-steel">
          Print packing slip
        </a>
      </header>

      {order.attention && (
        <section className="rounded-lg border-2 border-signal bg-signal-wash p-4" aria-label="Needs attention">
          <p className="font-semibold text-signal">Needs attention</p>
          <p className="my-2 whitespace-pre-wrap">{order.attention}</p>
          <ErrorNote error={clear.error} />
          {fulfil && (
            <Button busy={clear.isPending} onClick={() => clear.mutate(undefined)}>
              It's sorted out
            </Button>
          )}
        </section>
      )}

      <div className="grid items-start gap-5 xl:grid-cols-[1fr_21rem]">
        <div className="min-w-0 space-y-5">
          {fulfil && inHouse && <Fulfil order={order} id={id} />}
          {order.shipment && !inHouse && <ShipmentInfo order={order} id={id} fulfil={fulfil} />}
          <Sheet title="Parts">
            <ul className="divide-y divide-line">
              {order.items.map((i) => (
                <li key={i.id} className="flex items-center gap-4 p-4">
                  <span className="num min-w-10 text-center text-3xl font-bold">{i.quantity}×</span>
                  <Thumb src={i.thumb_url} />
                  <div className="min-w-0 flex-1">
                    <Link to={`/admin/parts/${i.part_id}`} className="font-semibold">
                      {i.name}
                    </Link>
                    <p className="text-[15px] text-steel-2">
                      {i.sku}
                      {inHouse && i.on_hand < i.quantity && <span className="font-semibold text-signal"> · only {i.on_hand} counted in stock</span>}
                    </p>
                  </div>
                  {i.bin && <Badge>Shelf {i.bin}</Badge>}
                  <p className="num hidden text-xl font-semibold sm:block">{money(i.quantity * i.unit_cents)}</p>
                </li>
              ))}
            </ul>
            <OrderTotals order={order} />
          </Sheet>
          {(order.returns.length > 0 || Object.keys(order.returnable).length > 0) && !inHouse && order.status !== "cancelled" && (
            <Sheet title="Returns" action={fulfil && Object.keys(order.returnable).length > 0 && <Button onClick={() => setDialog("return")}>Start a return</Button>}>
              {order.returns.length === 0 && <p className="px-4 py-4 text-steel-2">None.</p>}
              <ul className="divide-y divide-line">
                {order.returns.map((r) => (
                  <ReturnCard key={r.id} ret={r} />
                ))}
              </ul>
            </Sheet>
          )}
          <Timeline order={order} id={id} />
        </div>

        <div className="space-y-5">
          <Sheet title="Customer">
            <div className="space-y-3 px-4 py-3">
              <div>
                <p className="font-semibold">{order.name}</p>
                <a href={`mailto:${order.email}`} className="text-link block break-all">
                  {order.email}
                </a>
                {order.phone && (
                  <a href={phoneHref(order.phone)} className="text-link">
                    {order.phone}
                  </a>
                )}
              </div>
              {order.method === "ship" && (
                <address className="not-italic">
                  {[order.ship_line1, order.ship_line2].filter(Boolean).join(", ")}
                  <br />
                  {order.ship_city}, {order.ship_state} {order.ship_postal_code}
                  {fulfil && inHouse && (
                    <button type="button" className="text-link mt-1 block min-h-10 text-[16px]" onClick={() => setDialog("address")}>
                      Correct the address
                    </button>
                  )}
                </address>
              )}
              {order.vehicle && (
                <p>
                  <span className="block text-[15px] text-steel-2">Vehicle, to check the fit</span>
                  {order.vehicle}
                </p>
              )}
              {order.customer_note && (
                <p className="border-l-4 border-safety pl-3">
                  <span className="block text-[15px] text-steel-2">Customer's note</span>
                  {order.customer_note}
                </p>
              )}
              {can("customers.view") && order.customer_id && (
                <Link to={`/admin/orders?customer_id=${order.customer_id}`} className="text-link block text-[16px]">
                  All their orders
                </Link>
              )}
            </div>
          </Sheet>
          <Sheet title="Payment">
            <div className="space-y-3 px-4 py-3">
              <p>
                <span className="num text-2xl font-bold">{money(order.paid_cents)}</span> paid
              </p>
              {order.payment?.refunds.map((r, i) => (
                <p key={i} className="text-[16px]">
                  {money(r.amount_cents)} refunded {r.note && <span className="text-steel-2">({r.note})</span>}
                </p>
              ))}
              {can("orders.refund") && refundable > 0 && (
                <div className="flex flex-wrap gap-2">
                  <Button onClick={() => setDialog("refund")}>Refund part of it</Button>
                  {inHouse && (
                    <Button variant="danger" onClick={() => setDialog("cancel")}>
                      Cancel order
                    </Button>
                  )}
                </div>
              )}
            </div>
          </Sheet>
          <EmailLog id={id} />
        </div>
      </div>

      {dialog === "refund" && <RefundDialog order={order} id={id} onClose={() => setDialog(null)} />}
      {dialog === "cancel" && <CancelDialog order={order} id={id} onClose={() => setDialog(null)} />}
      {dialog === "address" && <AddressDialog order={order} id={id} onClose={() => setDialog(null)} />}
      {dialog === "return" && <ReturnForm order={order} path={path} onClose={() => setDialog(null)} />}
    </div>
  );
}

/** Every order action answers with the updated order, so the page never shows a stale state. */
function useOrderAction<V = void>(id: string, fn: (v: V) => Promise<StaffOrder>, done?: () => void) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (o) => {
      qc.setQueryData(["staff-order", id], o);
      done?.();
    },
  });
}

/** The next step is always the one yellow button. */
function Fulfil({ order, id }: { order: StaffOrder; id: string }) {
  const act = useOrderAction(id, ([verb, body]: [string, unknown?]) => api.post<StaffOrder>(`/orders/${id}/${verb}`, body));
  const voidLabel = useOrderAction(id, () => api.del<StaffOrder>(`/orders/${id}/label`));
  const error = <ErrorNote error={act.error ?? voidLabel.error} />;

  if (order.method === "pickup")
    return (
      <Sheet title={order.status === "ready" ? "Waiting for the customer" : "Next: pack for pickup"}>
        <div className="space-y-3 p-4">
          <p>{order.status === "ready" ? "Check their name or order number, then hand it over." : "Pick the parts below and set them aside. We'll email the customer."}</p>
          {error}
          <Button variant="primary" busy={act.isPending} onClick={() => act.mutate([order.status === "ready" ? "picked-up" : "ready"])}>
            {order.status === "ready" ? "Picked up" : "Ready for pickup"}
          </Button>
        </div>
      </Sheet>
    );

  const s = order.shipment;
  return (
    <Sheet title={order.status === "processing" ? "Next: pick and pack" : s ? "Next: hand it to the carrier" : "Next: get a label"}>
      <div className="space-y-4 p-4">
        {order.status === "processing" && (
          <div className="flex flex-wrap items-center gap-3">
            <p className="min-w-0 flex-1">Pick the parts below from their shelves, check them against the vehicle, and box them.</p>
            <Button variant={s ? "secondary" : "primary"} busy={act.isPending} onClick={() => act.mutate(["pack"])}>
              Mark packed
            </Button>
          </div>
        )}
        {error}
        {s ? (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p>
              {s.carrier} label, {money(s.cost_cents)}. <span className="num text-xl">{s.tracking_number}</span>
            </p>
            <div className="flex flex-wrap gap-2">
              <LabelButton id={id} />
              <Button variant="primary" busy={act.isPending} onClick={() => act.mutate(["ship", {}])}>
                Mark shipped
              </Button>
              <ConfirmButton confirm="Yes, void it" busy={voidLabel.isPending} onConfirm={() => voidLabel.mutate(undefined)}>
                Void label
              </ConfirmButton>
            </div>
          </div>
        ) : (
          order.status === "packed" && <GetLabel order={order} id={id} ship={(body) => act.mutate(["ship", body])} busy={act.isPending} />
        )}
      </div>
    </Sheet>
  );
}

function LabelButton({ id }: { id: string }) {
  const open = useMutation({
    mutationFn: () => {
      // Opened before the request, because browsers block windows opened later.
      const tab = window.open("", "_blank");
      return api.get<{ url: string }>(`/orders/${id}/label`).then(
        ({ url }) => (tab ? (tab.location.href = url) : window.location.assign(url)),
        (e) => {
          tab?.close();
          throw e;
        },
      );
    },
  });
  return (
    <>
      <Button busy={open.isPending} onClick={() => open.mutate()}>
        Print label
      </Button>
      <ErrorNote error={open.error} />
    </>
  );
}

type Rate = { id: string; carrier: string; service: string; cents: number; days: number | null };

function GetLabel({ order, id, ship, busy }: { order: StaffOrder; id: string; ship: (b: { carrier: string; tracking_number: string }) => void; busy: boolean }) {
  const [byHand, setByHand] = useState(!order.labels_available);
  const oz = order.weight_oz + 8; // box and padding
  const [lb, setLb] = useState(order.weight_oz ? String(Math.ceil(oz / 1.6) / 10) : "");
  const [box, setBox] = useState<string[]>((order.box ?? ["", "", ""]).map(String));
  const [carrier, setCarrier] = useState("USPS");
  const [number, setNumber] = useState("");
  const rates = useMutation({
    mutationFn: () =>
      api.post<Rate[]>(`/orders/${id}/rates`, {
        weight_oz: Math.ceil(Number(lb) * 16), length_in: Math.ceil(Number(box[0])), width_in: Math.ceil(Number(box[1])), height_in: Math.ceil(Number(box[2])),
      }),
  });
  const buy = useOrderAction(id, (rate_id: string) => api.post<StaffOrder>(`/orders/${id}/label`, { rate_id }));

  if (byHand)
    return (
      <form
        className="space-y-3"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          ship({ carrier, tracking_number: number.trim() });
        }}
      >
        <div className="grid gap-3 sm:grid-cols-[10rem_1fr_auto] sm:items-end">
          <Field label="Carrier">
            {(p) => (
              <select {...p} className="field" value={carrier} onChange={(e) => setCarrier(e.target.value)}>
                {["USPS", "UPS", "FedEx", "DHL", "Other"].map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Tracking number">{(p) => <input {...p} className="field" required maxLength={100} value={number} onChange={(e) => setNumber(e.target.value)} />}</Field>
          <Button type="submit" variant="primary" busy={busy}>
            Mark shipped
          </Button>
        </div>
        {order.labels_available && (
          <button type="button" className="text-link min-h-10" onClick={() => setByHand(false)}>
            Buy a label here instead
          </button>
        )}
      </form>
    );

  return (
    <div className="space-y-3">
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          rates.mutate();
        }}
      >
        <div className="w-28">
          <Field label="Weight (lb)">{(p) => <input {...p} className="field" type="number" min="0.1" max="150" step="0.1" required value={lb} onChange={(e) => setLb(e.target.value)} />}</Field>
        </div>
        {["Length", "Width", "Height"].map((side, i) => (
          <div key={side} className="w-24">
            <Field label={`${side} (in)`}>
              {(p) => <input {...p} className="field" type="number" min="1" max="108" step="any" required value={box[i]} onChange={(e) => setBox(box.map((v, n) => (n === i ? e.target.value : v)))} />}
            </Field>
          </div>
        ))}
        <Button type="submit" variant={rates.data ? "secondary" : "primary"} busy={rates.isPending}>
          Compare rates
        </Button>
      </form>
      <ErrorNote error={rates.error ?? buy.error} />
      {rates.data && (
        <ul className="divide-y divide-line rounded-md border border-line">
          {rates.data.slice(0, 8).map((r, i) => (
            <li key={r.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2">
              <span className="num w-20 text-2xl font-bold">{money(r.cents)}</span>
              <span className="min-w-0 flex-1">
                {r.carrier} {r.service}
                {r.days && <span className="block text-[15px] text-steel-2">About {r.days} {r.days === 1 ? "day" : "days"}</span>}
              </span>
              <Button variant={i === 0 ? "primary" : "secondary"} busy={buy.isPending} onClick={() => buy.mutate(r.id)}>
                Buy label
              </Button>
            </li>
          ))}
        </ul>
      )}
      <button type="button" className="text-link min-h-10" onClick={() => setByHand(true)}>
        I already have a tracking number
      </button>
    </div>
  );
}

function ShipmentInfo({ order, id, fulfil }: { order: StaffOrder; id: string; fulfil: boolean }) {
  const s = order.shipment!;
  const delivered = useOrderAction(id, () => api.post<StaffOrder>(`/orders/${id}/delivered`));
  return (
    <Sheet title="Shipment">
      <div className="flex flex-wrap items-center justify-between gap-3 p-4">
        <p>
          {s.carrier} {s.service}{" "}
          {s.tracking_url ? (
            <a href={s.tracking_url} target="_blank" rel="noopener" className="text-link num text-xl">
              {s.tracking_number}
            </a>
          ) : (
            <span className="num text-xl">{s.tracking_number}</span>
          )}
          {s.cost_cents !== null && <span className="block text-[15px] text-steel-2">Label cost {money(s.cost_cents)}</span>}
        </p>
        {fulfil && order.status === "shipped" && (
          <Button busy={delivered.isPending} onClick={() => delivered.mutate(undefined)}>
            Mark delivered
          </Button>
        )}
      </div>
      <ErrorNote error={delivered.error} />
    </Sheet>
  );
}

function Timeline({ order, id }: { order: StaffOrder; id: string }) {
  const [text, setText] = useState("");
  const add = useOrderAction(id, () => api.post<StaffOrder>(`/orders/${id}/notes`, { message: text }), () => setText(""));
  return (
    <Sheet title="History">
      <form
        className="flex gap-2 border-b border-line p-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          add.mutate(undefined);
        }}
      >
        <input className="field" aria-label="Staff note" placeholder="Add a note only staff can see" required maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
        <Button type="submit" busy={add.isPending}>
          Add
        </Button>
      </form>
      <ErrorNote error={add.error} />
      <ol className="divide-y divide-line">
        {[...order.events].reverse().map((e, i) => (
          <li key={i} className="px-4 py-3">
            <p className="whitespace-pre-wrap">{e.message}</p>
            <p className="text-[15px] text-steel-2">
              {dateTime(e.at)}
              {e.user && `, ${e.user}`}
              {!e.public && ", staff only"}
            </p>
          </li>
        ))}
      </ol>
    </Sheet>
  );
}

type SentEmail = { id: number; label: string; to: string; status: string; created_at: string; sent_at: string | null; error: string | null };

function EmailLog({ id }: { id: string }) {
  const { data } = useQuery({ queryKey: ["emails", id], queryFn: () => api.get<SentEmail[]>("/emails", { entity_type: "order", entity_id: id }) });
  const retry = useMutation({ mutationFn: (email: number) => api.post(`/emails/${email}/retry`) });
  const [reading, setReading] = useState<number | null>(null);
  if (!data?.length) return null;
  return (
    <Sheet title="Emails">
      {reading !== null && <EmailReader id={reading} onClose={() => setReading(null)} />}
      <ul className="divide-y divide-line">
        {data.map((e) => (
          <li key={e.id} className="px-4 py-2.5">
            <button type="button" className="text-link min-h-10 text-left" onClick={() => setReading(e.id)}>
              {e.label}
            </button>
            {e.status === "sent" ? (
              <p className="text-[15px] text-steel-2">Sent {dateTime(e.sent_at)}</p>
            ) : (
              <p className="text-[15px] text-signal">
                {e.status === "failed" ? "Couldn't be sent." : "Not sent yet; we keep trying."}{" "}
                <button type="button" className="min-h-10 underline" onClick={() => retry.mutate(e.id)}>
                  Try now
                </button>
              </p>
            )}
          </li>
        ))}
      </ul>
    </Sheet>
  );
}

function EmailReader({ id, onClose }: { id: number; onClose: () => void }) {
  const { data, error } = useQuery({ queryKey: ["email", id], queryFn: () => api.get<{ to: string; subject: string; text: string }>(`/emails/${id}`) });
  return (
    <Modal title={data?.subject ?? "Email"} onClose={onClose}>
      <ErrorNote error={error} />
      {!data && !error && <Loading />}
      {data && (
        <>
          <p className="mb-4 text-[15px] text-steel-2">To {data.to}</p>
          <div className="break-words whitespace-pre-line">
            {data.text.split(/(https?:\/\/\S+)/).map((part, i) =>
              i % 2 ? (
                <a key={i} href={part} target="_blank" rel="noopener" className="text-link">
                  {part}
                </a>
              ) : (
                part
              ),
            )}
          </div>
        </>
      )}
    </Modal>
  );
}

/** Demo mode: what a 4 x 6 carrier label would hold, plainly marked as not postage. */
export function SampleLabel() {
  const { id = "" } = useParams();
  useTitle("Sample label");
  const { data: o, error } = useQuery({ queryKey: ["order", id], queryFn: () => api.get<StaffOrder>(`/orders/${id}`) });
  if (error) return <ErrorNote error={error} />;
  if (!o) return <Loading />;
  return (
    <main className="p-6 print:p-0">
      <div className="mx-auto max-w-[4in] border-2 border-steel bg-white p-4 text-steel">
        <p className="border-b-2 border-steel pb-2 text-center font-semibold">SAMPLE, NOT VALID POSTAGE</p>
        <p className="font-display my-3 text-3xl font-semibold">{o.shipment?.carrier}</p>
        <p className="text-[15px]">Ship to</p>
        <address className="text-xl leading-snug not-italic">
          {o.name}
          <br />
          {o.ship_line1}
          {o.ship_line2 && <>, {o.ship_line2}</>}
          <br />
          {o.ship_city}, {o.ship_state} {o.ship_postal_code}
        </address>
        <p className="num mt-4 border-t-2 border-steel pt-3 text-center text-lg">{o.shipment?.tracking_number}</p>
        <p className="text-center">Order {o.number}</p>
      </div>
      <div className="mt-5 text-center print:hidden">
        <Button onClick={() => window.print()}>Print</Button>
      </div>
    </main>
  );
}

function Dialog({ title, onClose, action, submit, children }: {
  title: string;
  onClose: () => void;
  action: { error: unknown; isPending: boolean; mutate: () => void };
  submit: string;
  children: ReactNode;
}) {
  return (
    <Modal title={title} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          action.mutate();
        }}
      >
        {children}
        <ErrorNote error={action.error} />
        <Button type="submit" variant="primary" busy={action.isPending}>
          {submit}
        </Button>
      </form>
    </Modal>
  );
}

function RefundDialog({ order, id, onClose }: { order: StaffOrder; id: string; onClose: () => void }) {
  const [cents, setCents] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const left = order.paid_cents - order.refunded_cents;
  const send = useOrderAction(id, () => api.post<StaffOrder>(`/orders/${id}/refund`, { amount_cents: cents, reason, refunded_so_far_cents: order.refunded_cents }), onClose);
  return (
    <Dialog title="Refund" onClose={onClose} action={send} submit={cents ? `Refund ${money(cents)}` : "Refund"}>
      <p>
        The money goes back to the customer's card. Use this for a core that came back or a problem you're making right. Up to {money(left)} can be refunded.
      </p>
      <Field label="Amount">{(p) => <MoneyInput {...p} required cents={cents} onCents={setCents} />}</Field>
      <Field label="Reason (staff only)">{(p) => <input {...p} className="field" required maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
    </Dialog>
  );
}

function CancelDialog({ order, id, onClose }: { order: StaffOrder; id: string; onClose: () => void }) {
  const [reason, setReason] = useState("");
  const send = useOrderAction(id, () => api.post<StaffOrder>(`/orders/${id}/cancel`, { reason }), onClose);
  return (
    <Dialog title="Cancel this order?" onClose={onClose} action={send} submit={`Cancel and refund ${money(order.paid_cents - order.refunded_cents)}`}>
      <p>The customer is refunded in full and emailed, and the parts go back on sale. This can't be undone.</p>
      <Field label="Reason (staff only)">{(p) => <input {...p} className="field" maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
    </Dialog>
  );
}

function AddressDialog({ order, id, onClose }: { order: StaffOrder; id: string; onClose: () => void }) {
  const [a, setA] = useState({ line1: order.ship_line1 ?? "", line2: order.ship_line2 ?? "", city: order.ship_city ?? "", postal_code: order.ship_postal_code ?? "" });
  const send = useOrderAction(id, () => api.put<StaffOrder>(`/orders/${id}/address`, { ...a, state: order.ship_state }), onClose);
  const fields: [keyof typeof a, string][] = [["line1", "Street address"], ["line2", "Apt or unit"], ["city", "City"], ["postal_code", "ZIP code"]];
  return (
    <Dialog title="Correct the address" onClose={onClose} action={send} submit="Save address">
      {fields.map(([k, label]) => (
        <Field key={k} label={label}>
          {(p) => <input {...p} className="field" required={k !== "line2"} value={a[k]} onChange={(e) => setA({ ...a, [k]: e.target.value })} />}
        </Field>
      ))}
      <p className="text-steel-2">The state stays {order.ship_state}, because tax and shipping were charged for it.</p>
    </Dialog>
  );
}
