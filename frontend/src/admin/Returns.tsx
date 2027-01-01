import { useMutation, useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Button, Check, Empty, ErrorNote, Field, Loading, Modal, PageHeader, Sheet, StatusBadge, useTitle } from "../components/ui";
import { api } from "../lib/api";
import { useCan } from "../lib/auth";
import { date, money } from "../lib/format";
import type { StaffReturn } from "../lib/types";
import { MoneyInput, Tabs } from "./bits";

type Row = StaffReturn & { order_id: number; order_number: string; customer: string };

export function ReturnsPage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("status") ?? "open";
  const { data, error } = useQuery({ queryKey: ["returns", tab], queryFn: () => api.get<Row[]>("/returns", tab === "open" ? {} : { status: tab }) });
  useTitle("Returns");
  return (
    <>
      <PageHeader title="Returns" />
      <Tabs tabs={[["open", "Open"], ["received", "Received"], ["rejected", "Declined"]]} current={tab} onChange={(t) => setParams(t === "open" ? {} : { status: t })} />
      <ErrorNote error={error} />
      {!data ? (
        !error && <Loading />
      ) : (
        <Sheet>
          {data.length === 0 && <Empty>No returns here.</Empty>}
          <ul className="divide-y divide-line">
            {data.map((r) => (
              <ReturnCard key={r.id} ret={r} order={r} />
            ))}
          </ul>
        </Sheet>
      )}
    </>
  );
}

export function ReturnCard({ ret, order }: { ret: StaffReturn; order?: { order_id: number; order_number: string; customer: string } }) {
  const can = useCan();
  const [dialog, setDialog] = useState<"approve" | "decline" | "receive" | null>(null);
  const open = ret.status === "requested" || ret.status === "approved";
  return (
    <li className="space-y-2 p-4">
      <p className="flex flex-wrap items-center gap-2">
        <span className="num text-xl font-semibold">{ret.number}</span>
        <StatusBadge status={ret.status} />
        <span className="text-[15px] text-steel-2">{date(ret.created_at)}</span>
        {order && (
          <Link to={`/admin/orders/${order.order_id}`} className="text-link ml-auto">
            {order.order_number}, {order.customer}
          </Link>
        )}
      </p>
      <p className="font-medium">{ret.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")}</p>
      <p className="whitespace-pre-wrap text-steel-2">"{ret.reason}"</p>
      {ret.refund_cents > 0 && <p>{money(ret.refund_cents)} refunded</p>}
      {open && can("orders.refund") && (
        <div className="flex flex-wrap gap-2">
          {ret.status === "requested" && (
            <Button variant="primary" onClick={() => setDialog("approve")}>
              Approve
            </Button>
          )}
          <Button variant={ret.status === "approved" ? "primary" : "secondary"} onClick={() => setDialog("receive")}>
            Items arrived
          </Button>
          <Button variant="danger" onClick={() => setDialog("decline")}>
            Decline
          </Button>
        </div>
      )}
      {(dialog === "approve" || dialog === "decline") && <AnswerDialog ret={ret} kind={dialog} onClose={() => setDialog(null)} />}
      {dialog === "receive" && <ReceiveDialog ret={ret} onClose={() => setDialog(null)} />}
    </li>
  );
}

function AnswerDialog({ ret, kind, onClose }: { ret: StaffReturn; kind: "approve" | "decline"; onClose: () => void }) {
  const [message, setMessage] = useState("");
  const send = useMutation({ mutationFn: () => api.post(`/returns/${ret.id}/${kind}`, { message }), onSuccess: onClose });
  const approve = kind === "approve";
  return (
    <Modal title={approve ? "Approve return" : "Decline return"} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          send.mutate();
        }}
      >
        <Field
          label={approve ? "Instructions for the customer" : "Why? The customer gets this by email"}
          hint={approve ? "Leave blank to send your store's address." : undefined}
        >
          {(p) => <textarea {...p} className="field" rows={4} maxLength={3000} required={!approve} value={message} onChange={(e) => setMessage(e.target.value)} />}
        </Field>
        <ErrorNote error={send.error} />
        <Button type="submit" variant={approve ? "primary" : "danger"} busy={send.isPending}>
          {approve ? "Approve and email them" : "Decline and email them"}
        </Button>
      </form>
    </Modal>
  );
}

function ReceiveDialog({ ret, onClose }: { ret: StaffReturn; onClose: () => void }) {
  const [good, setGood] = useState<Set<number>>(new Set(ret.items.map((i) => i.id)));
  const [cents, setCents] = useState<number | null>(ret.suggested_refund_cents);
  const send = useMutation({
    mutationFn: () => api.post(`/returns/${ret.id}/receive`, { resellable_item_ids: [...good], refund_cents: cents ?? 0 }),
    onSuccess: onClose,
  });
  return (
    <Modal title={`Check in ${ret.number}`} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          send.mutate();
        }}
      >
        <fieldset>
          <legend className="font-medium">Good enough to sell again?</legend>
          {ret.items.map((i) => (
            <Check
              key={i.id}
              label={`${i.quantity} × ${i.name}`}
              checked={good.has(i.id)}
              onChange={(on) => {
                const next = new Set(good);
                if (on) next.add(i.id);
                else next.delete(i.id);
                setGood(next);
              }}
            />
          ))}
          <p className="text-[15px] text-steel-2">Ticked items go back on sale. The rest are written off.</p>
        </fieldset>
        <Field label="Refund" hint={`${money(ret.suggested_refund_cents)} covers these items and their tax. Lower it if something is missing or damaged.`}>
          {(p) => <MoneyInput {...p} required cents={cents} onCents={setCents} />}
        </Field>
        <ErrorNote error={send.error} />
        <Button type="submit" variant="primary" busy={send.isPending} disabled={cents === null}>
          {cents ? `Check in and refund ${money(cents)}` : "Check in without a refund"}
        </Button>
      </form>
    </Modal>
  );
}
