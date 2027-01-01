import { useMutation, useQuery } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Button, Check, Empty, ErrorNote, Field, Loading, Modal, PageHeader, Sheet, useTitle } from "../components/ui";
import { api } from "../lib/api";
import { money, plural } from "../lib/format";
import type { StaffPartRow, Vendor } from "../lib/types";
import { MoneyInput } from "./bits";

const useVendors = () => useQuery({ queryKey: ["vendors"], queryFn: () => api.get<Vendor[]>("/vendors") });

type Line = { part: StaffPartRow; quantity: string; cents: number | null };

/** A delivery: scan or type each part, then save them all at once. */
export function Receive() {
  const vendors = useVendors();
  const [vendor, setVendor] = useState("");
  const [note, setNote] = useState("");
  const [lines, setLines] = useState<Line[]>([]);
  const [done, setDone] = useState("");
  const [q, setQ] = useState("");
  const [choices, setChoices] = useState<StaffPartRow[]>([]);
  const box = useRef<HTMLInputElement>(null);
  useTitle("Receive stock");

  const add = (part: StaffPartRow) => {
    setChoices([]);
    setQ("");
    setDone("");
    const at = lines.findIndex((l) => l.part.id === part.id);
    // Scanning the same part again counts one more.
    if (at >= 0) setLines(lines.map((l, i) => (i === at ? { ...l, quantity: String(Number(l.quantity) + 1) } : l)));
    else setLines([...lines, { part, quantity: "1", cents: part.average_cost_cents || null }]);
    box.current?.focus();
  };
  const find = useMutation({
    mutationFn: () => api.get<{ items: StaffPartRow[] }>("/parts", { q }),
    onSuccess: ({ items }) => {
      const exact = items.filter((p) => p.sku.toLowerCase() === q.trim().toLowerCase());
      if (exact.length === 1) add(exact[0]);
      else if (items.length === 1) add(items[0]);
      else setChoices(items);
    },
  });
  const save = useMutation({
    mutationFn: () =>
      api.post("/stock/receive", {
        vendor_id: vendor ? Number(vendor) : null, note,
        lines: lines.map((l) => ({ part_id: l.part.id, quantity: Number(l.quantity), unit_cost_cents: l.cents ?? 0 })),
      }),
    onSuccess: () => {
      setDone(`${plural(lines.reduce((n, l) => n + Number(l.quantity), 0), "unit")} added to stock.`);
      setLines([]);
      setNote("");
    },
  });
  const set = (i: number, change: Partial<Line>) => setLines(lines.map((l, n) => (n === i ? { ...l, ...change } : l)));
  const total = lines.reduce((n, l) => n + Number(l.quantity) * (l.cents ?? 0), 0);

  return (
    <>
      <PageHeader title="Receive stock" sub="Scan or search each part in the delivery, then save." />
      <div className="space-y-5">
        <Sheet>
          <form
            className="flex gap-2 p-4"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              if (q.trim()) find.mutate();
            }}
          >
            <input ref={box} autoFocus className="field" aria-label="SKU, part number, or name" placeholder="SKU, part number, or name" value={q} onChange={(e) => setQ(e.target.value)} />
            <Button type="submit" busy={find.isPending}>
              Add
            </Button>
          </form>
          {find.data?.items.length === 0 && !find.isPending && q && (
            <p className="px-4 pb-4">
              No part matches.{" "}
              <Link to="/admin/parts/new" className="text-link">
                Add it to the catalog
              </Link>{" "}
              first.
            </p>
          )}
          {choices.length > 0 && (
            <ul className="border-t border-line">
              {choices.slice(0, 10).map((p) => (
                <li key={p.id}>
                  <button type="button" className="flex min-h-12 w-full items-center justify-between gap-3 px-4 text-left hover:bg-concrete" onClick={() => add(p)}>
                    <span>{p.name}</span>
                    <span className="text-steel-2">{p.sku}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Sheet>
        {done && (
          <p role="status" className="rounded-md bg-go-wash px-4 py-3 font-semibold text-go">
            {done}
          </p>
        )}
        {lines.length > 0 && (
          <form
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              save.mutate();
            }}
          >
            <Sheet title="This delivery">
              <ul className="divide-y divide-line">
                {lines.map((l, i) => (
                  <li key={l.part.id} className="grid grid-cols-[6rem_1fr_auto] items-end gap-3 p-4 sm:grid-cols-[1fr_6rem_9rem_auto]">
                    <div className="col-span-3 self-center sm:col-span-1">
                      <p className="font-semibold">{l.part.name}</p>
                      <p className="text-[15px] text-steel-2">
                        {l.part.sku}, {l.part.on_hand} on hand{l.part.bin && `, shelf ${l.part.bin}`}
                      </p>
                    </div>
                    <Field label="Quantity">{(p) => <input {...p} className="field" type="number" min={1} required value={l.quantity} onChange={(e) => set(i, { quantity: e.target.value })} />}</Field>
                    <Field label="Cost each">{(p) => <MoneyInput {...p} required cents={l.cents} onCents={(cents) => set(i, { cents })} />}</Field>
                    <Button variant="quiet" aria-label={`Remove ${l.part.name}`} onClick={() => setLines(lines.filter((_, n) => n !== i))}>
                      Remove
                    </Button>
                  </li>
                ))}
              </ul>
              <div className="grid gap-4 border-t border-line p-4 sm:grid-cols-2">
                <Field label="Supplier">
                  {(p) => (
                    <select {...p} className="field" value={vendor} onChange={(e) => setVendor(e.target.value)}>
                      <option value="">Not recorded</option>
                      {vendors.data?.filter((v) => !v.archived).map((v) => (
                        <option key={v.id} value={v.id}>
                          {v.name}
                        </option>
                      ))}
                    </select>
                  )}
                </Field>
                <Field label="Invoice number or note">{(p) => <input {...p} className="field" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line p-4">
                <p>
                  Delivery cost <span className="num text-2xl font-bold">{money(total)}</span>
                </p>
                <Button type="submit" variant="primary" busy={save.isPending}>
                  Add to stock
                </Button>
              </div>
            </Sheet>
          </form>
        )}
        <ErrorNote error={find.error ?? save.error} />
      </div>
    </>
  );
}

type Low = { id: number; sku: string; name: string; brand: string | null; available: number; reorder_at: number; vendor: string | null; sold_90_days: number };

export function Reorder() {
  const { data, error } = useQuery({ queryKey: ["reorder"], queryFn: () => api.get<Low[]>("/reports/reorder") });
  useTitle("Reorder list");
  if (error) return <ErrorNote error={error} />;
  if (!data) return <Loading />;
  const groups = new Map<string, Low[]>();
  for (const p of data) groups.set(p.vendor ?? "No supplier", [...(groups.get(p.vendor ?? "No supplier") ?? []), p]);
  return (
    <>
      <PageHeader title="Reorder list" sub="Parts at or below their reorder point" actions={data.length > 0 && <Button onClick={() => window.print()}>Print</Button>} />
      {data.length === 0 && (
        <Sheet>
          <Empty>Nothing is running low. Set a reorder point on a part to have it show up here.</Empty>
        </Sheet>
      )}
      <div className="space-y-5">
        {[...groups].map(([vendor, parts]) => (
          <Sheet key={vendor} title={vendor}>
            <div className="overflow-x-auto">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Part</th>
                    <th scope="col" className="text-right">Left</th>
                    <th scope="col" className="text-right">Reorder at</th>
                    <th scope="col" className="text-right">Sold in 90 days</th>
                  </tr>
                </thead>
                <tbody>
                  {parts.map((p) => (
                    <tr key={p.id}>
                      <td>
                        <Link to={`/admin/parts/${p.id}`} className="font-semibold">
                          {p.name}
                        </Link>
                        <span className="block text-[15px] text-steel-2">{[p.sku, p.brand].filter(Boolean).join(" · ")}</span>
                      </td>
                      <td className={`num text-right text-xl ${p.available === 0 ? "font-bold text-signal" : ""}`}>{p.available}</td>
                      <td className="num text-right text-xl">{p.reorder_at}</td>
                      <td className="num text-right text-xl">{p.sold_90_days}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Sheet>
        ))}
      </div>
    </>
  );
}

const Download = ({ href, children }: { href: string; children: ReactNode }) => (
  <a href={href} download className="inline-flex min-h-12 items-center rounded-md border border-line bg-sheet px-4 font-medium hover:border-steel">
    {children}
  </a>
);

type Result = { created: number; updated: number; errors: { row: number; message: string }[]; ignored_columns: string[]; saved: boolean };

export function ImportPage() {
  const [file, setFile] = useState<{ name: string; csv: string } | null>(null);
  const run = useMutation({ mutationFn: (v: { csv: string; dry_run: boolean }) => api.post<Result>("/parts/import", v) });
  const r = run.data;
  useTitle("Import and export");
  return (
    <>
      <PageHeader title="Import and export" />
      <div className="space-y-5">
        <Sheet title="Import a spreadsheet">
          <div className="space-y-4 p-4">
            <p className="max-w-[65ch]">
              Save your spreadsheet as CSV with the columns in our template. Rows with a SKU we already have update that part; the rest are added. We check the whole file first, and nothing changes until you confirm.
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <Download href="/api/parts/import-template.csv">Download template</Download>
              <label className="inline-flex min-h-12 cursor-pointer items-center rounded-md border border-safety-deep bg-safety px-4 font-semibold focus-within:outline-3 focus-within:outline-steel">
                Choose a CSV file
                <input
                  type="file"
                  accept=".csv,text/csv"
                  className="sr-only"
                  onChange={async (e) => {
                    const f = e.target.files?.[0];
                    e.target.value = "";
                    if (!f) return;
                    const next = { name: f.name, csv: await f.text() };
                    setFile(next);
                    run.mutate({ csv: next.csv, dry_run: true });
                  }}
                />
              </label>
              {file && <span className="text-steel-2">{file.name}</span>}
            </div>
            <ErrorNote error={run.error} />
            {run.isPending && <Loading label={run.variables.dry_run ? "Checking the file" : "Importing"} />}
            {r && !run.isPending && (
              <div role="status" className="space-y-3">
                {r.saved ? (
                  <p className="rounded-md bg-go-wash px-4 py-3 font-semibold text-go">
                    Done. {plural(r.created, "part")} added and {r.updated} updated.
                  </p>
                ) : r.errors.length ? (
                  <div className="rounded-md border border-signal/40 bg-signal-wash px-4 py-3">
                    <p className="font-semibold text-signal">Fix these rows, then choose the file again. Nothing was imported.</p>
                    <ul className="mt-2 max-h-64 overflow-y-auto">
                      {r.errors.map((e, i) => (
                        <li key={i}>
                          Row {e.row}: {e.message}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : (
                  <div className="flex flex-wrap items-center gap-3">
                    <p>
                      The file looks good: {plural(r.created, "new part")} and {plural(r.updated, "update")}.
                    </p>
                    <Button variant="primary" onClick={() => file && run.mutate({ csv: file.csv, dry_run: false })}>
                      Import now
                    </Button>
                  </div>
                )}
                {r.ignored_columns.length > 0 && <p className="text-hold">We skipped columns we don't know: {r.ignored_columns.join(", ")}.</p>}
              </div>
            )}
          </div>
        </Sheet>
        <Sheet title="Export">
          <div className="flex flex-wrap items-center justify-between gap-3 p-4">
            <p>Every part with its price, stock, and vehicles, in the same format.</p>
            <Download href="/api/parts/export.csv">Download all parts</Download>
          </div>
        </Sheet>
      </div>
    </>
  );
}

export function Vendors() {
  const { data, error } = useVendors();
  const [editing, setEditing] = useState<Vendor | "new" | null>(null);
  useTitle("Suppliers");
  return (
    <>
      <PageHeader title="Suppliers" actions={<Button variant="primary" onClick={() => setEditing("new")}>Add a supplier</Button>} />
      <ErrorNote error={error} />
      {!data ? (
        !error && <Loading />
      ) : (
        <Sheet>
          {data.length === 0 && <Empty>No suppliers yet.</Empty>}
          <ul className="divide-y divide-line">
            {data.map((v) => (
              <li key={v.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                <div>
                  <p className="font-semibold">
                    {v.name} {v.archived && <span className="font-normal text-steel-2">(archived)</span>}
                  </p>
                  <p className="text-[15px] text-steel-2">{[v.phone, v.email, v.account_number && `Account ${v.account_number}`].filter(Boolean).join(" · ")}</p>
                </div>
                <Button onClick={() => setEditing(v)}>Edit</Button>
              </li>
            ))}
          </ul>
        </Sheet>
      )}
      {editing && <VendorDialog vendor={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}

function VendorDialog({ vendor, onClose }: { vendor: Vendor | null; onClose: () => void }) {
  const [f, setF] = useState({
    name: vendor?.name ?? "", phone: vendor?.phone ?? "", email: vendor?.email ?? "", website: vendor?.website ?? "",
    account_number: vendor?.account_number ?? "", notes: vendor?.notes ?? "", archived: vendor?.archived ?? false,
  });
  const save = useMutation({ mutationFn: () => (vendor ? api.put(`/vendors/${vendor.id}`, f) : api.post("/vendors", f)), onSuccess: onClose });
  const fields: ["name" | "phone" | "email" | "website" | "account_number" | "notes", string][] = [
    ["name", "Name"], ["phone", "Phone"], ["email", "Email"], ["website", "Website"], ["account_number", "Our account number"], ["notes", "Notes"],
  ];
  return (
    <Modal title={vendor ? "Edit supplier" : "Add a supplier"} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        {fields.map(([k, label]) => (
          <Field key={k} label={label}>
            {(p) => <input {...p} className="field" type={k === "email" ? "email" : "text"} required={k === "name"} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />}
          </Field>
        ))}
        {vendor && <Check label="Archived" hint="Hides it from lists. Past deliveries keep its name." checked={f.archived} onChange={(archived) => setF({ ...f, archived })} />}
        <ErrorNote error={save.error} />
        <Button type="submit" variant="primary" busy={save.isPending}>
          Save
        </Button>
      </form>
    </Modal>
  );
}
