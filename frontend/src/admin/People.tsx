import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Button, Empty, ErrorNote, Field, Loading, Modal, PageHeader, Pager, Sheet, useTitle } from "../components/ui";
import { api } from "../lib/api";
import { date, dateTime, money, phoneHref, plural } from "../lib/format";
import { SearchField, Tabs } from "./bits";

type Customer = { id: number; name: string; email: string; phone: string | null; notes: string | null; orders: number; spent_cents: number; last_order_at: string | null };

export function Customers() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const page = Number(params.get("page") ?? 1);
  const [editing, setEditing] = useState<Customer | null>(null);
  const { data, error } = useQuery({
    queryKey: ["customers", q, page],
    queryFn: () => api.get<{ items: Customer[]; total: number; pages: number }>("/customers", { q, page }),
  });
  useTitle("Customers");
  return (
    <>
      <PageHeader title="Customers" sub={data && plural(data.total, "customer")} actions={<SearchField value={q} placeholder="Name, email, or phone" onSearch={(v) => setParams(v ? { q: v } : {})} />} />
      <ErrorNote error={error} />
      {!data ? (
        !error && <Loading />
      ) : (
        <Sheet>
          {data.items.length === 0 ? (
            <Empty>{q ? "No customers match." : "Customers appear here after their first order."}</Empty>
          ) : (
            <div className="overflow-x-auto">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Customer</th>
                    <th scope="col">Last order</th>
                    <th scope="col" className="text-right">Orders</th>
                    <th scope="col" className="text-right">Spent</th>
                    <th scope="col">
                      <span className="sr-only">Notes</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((c) => (
                    <tr key={c.id}>
                      <td>
                        <Link to={`/admin/orders?customer_id=${c.id}`} className="font-semibold">
                          {c.name}
                        </Link>
                        <span className="block text-[15px] text-steel-2">{[c.email, c.phone].filter(Boolean).join(" · ")}</span>
                        {c.notes && <span className="block text-[15px] whitespace-pre-wrap">{c.notes}</span>}
                      </td>
                      <td className="whitespace-nowrap">{date(c.last_order_at)}</td>
                      <td className="num text-right text-xl">{c.orders}</td>
                      <td className="num text-right text-xl">{money(c.spent_cents)}</td>
                      <td className="text-right">
                        <Button onClick={() => setEditing(c)}>{c.notes ? "Edit note" : "Add note"}</Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Sheet>
      )}
      {data && <Pager page={page} pages={data.pages} onPage={(p) => setParams({ ...(q && { q }), page: String(p) })} />}
      {editing && <NoteDialog customer={editing} onClose={() => setEditing(null)} />}
    </>
  );
}

function NoteDialog({ customer, onClose }: { customer: Customer; onClose: () => void }) {
  const [notes, setNotes] = useState(customer.notes ?? "");
  const save = useMutation({ mutationFn: () => api.patch(`/customers/${customer.id}`, { notes }), onSuccess: onClose });
  return (
    <Modal title={customer.name} onClose={onClose}>
      <div className="space-y-4">
        <Field label="Note" hint="Only staff see this.">
          {(p) => <textarea {...p} className="field" rows={4} maxLength={5000} value={notes} onChange={(e) => setNotes(e.target.value)} />}
        </Field>
        <ErrorNote error={save.error} />
        <Button variant="primary" busy={save.isPending} onClick={() => save.mutate()}>
          Save
        </Button>
      </div>
    </Modal>
  );
}

type Message = { id: number; name: string; email: string; phone: string | null; vehicle: string | null; message: string; created_at: string };

export function Messages() {
  const [handled, setHandled] = useState(false);
  const { data, error } = useQuery({ queryKey: ["inquiries", handled], queryFn: () => api.get<Message[]>("/inquiries", { handled }) });
  const done = useMutation({ mutationFn: (id: number) => api.post(`/inquiries/${id}/handled`) });
  useTitle("Messages");
  return (
    <>
      <PageHeader title="Messages" sub="From the Ask us page" />
      <Tabs tabs={[["open", "Open"], ["done", "Answered"]]} current={handled ? "done" : "open"} onChange={(t) => setHandled(t === "done")} />
      <ErrorNote error={error ?? done.error} />
      {!data ? (
        !error && <Loading />
      ) : (
        <Sheet>
          {data.length === 0 && <Empty>No messages here.</Empty>}
          <ul className="divide-y divide-line">
            {data.map((m) => (
              <li key={m.id} className="space-y-2 p-4">
                <p>
                  <strong>{m.name}</strong> <span className="text-steel-2">{dateTime(m.created_at)}</span>
                </p>
                {m.vehicle && <p className="num text-xl">{m.vehicle}</p>}
                <p className="max-w-[70ch] whitespace-pre-wrap">{m.message}</p>
                <div className="flex flex-wrap items-center gap-3">
                  <a href={`mailto:${m.email}?subject=${encodeURIComponent("Your question about parts")}`} className="inline-flex min-h-12 items-center rounded-md border border-line px-4 font-medium hover:border-steel">
                    Reply by email
                  </a>
                  {m.phone && (
                    <a href={phoneHref(m.phone)} className="text-link">
                      {m.phone}
                    </a>
                  )}
                  {!handled && (
                    <Button busy={done.isPending && done.variables === m.id} onClick={() => done.mutate(m.id)}>
                      Mark answered
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </Sheet>
      )}
    </>
  );
}
