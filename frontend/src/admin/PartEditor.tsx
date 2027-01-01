import { useMutation, useQuery } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Button, Check, ErrorNote, Field, Loading, Modal, Sheet, StatusBadge, useTitle } from "../components/ui";
import { ApiError, api } from "../lib/api";
import { useCan } from "../lib/auth";
import { dateTime, money, sentence } from "../lib/format";
import { shrinkPhoto } from "../lib/photos";
import type { Category, Fitment, StaffPart, Vendor } from "../lib/types";
import { MoneyInput } from "./bits";

type Form = {
  sku: string; name: string; brand: string; part_number: string; cross_numbers: string; category_id: string;
  description: string; condition: string; grade: string; condition_note: string; status: string;
  price_cents: number | null; compare_at_cents: number | null; core_charge_cents: number | null;
  weight_lb: string; length_in: string; width_in: string; height_in: string; pickup_only: boolean; universal: boolean;
  warranty_months: string; vendor_id: string; fitments: Fitment[]; bin: string; reorder_at: string;
};

const text = (v: string | number | null | undefined) => (v === null || v === undefined ? "" : String(v));

function toForm(p?: StaffPart): Form {
  return {
    sku: text(p?.sku), name: text(p?.name), brand: text(p?.brand), part_number: text(p?.part_number),
    cross_numbers: p?.cross_numbers.join(", ") ?? "", category_id: text(p?.category_id), description: text(p?.description),
    condition: p?.condition ?? "new", grade: text(p?.grade), condition_note: text(p?.condition_note), status: p?.status ?? "active",
    price_cents: p?.price_cents ?? null, compare_at_cents: p?.compare_at_cents ?? null, core_charge_cents: p?.core_charge_cents || null,
    weight_lb: p?.weight_oz ? String(Math.round((p.weight_oz / 16) * 100) / 100) : "", length_in: text(p?.length_in), width_in: text(p?.width_in),
    height_in: text(p?.height_in), pickup_only: p?.pickup_only ?? false, universal: p?.universal ?? false,
    warranty_months: text(p?.warranty_months || null), vendor_id: text(p?.vendor_id), fitments: p?.fitments ?? [], bin: text(p?.bin), reorder_at: text(p?.reorder_at),
  };
}

const num = (v: string) => (v.trim() === "" ? null : Number(v));

function toBody(f: Form) {
  const { weight_lb, ...rest } = f;
  return {
    ...rest,
    cross_numbers: f.cross_numbers.split(/[,;\n]/).map((s) => s.trim()).filter(Boolean),
    category_id: num(f.category_id), vendor_id: num(f.vendor_id), grade: f.grade || null,
    price_cents: f.price_cents ?? 0, core_charge_cents: f.core_charge_cents ?? 0,
    weight_oz: Math.ceil((num(weight_lb) ?? 0) * 16), length_in: num(f.length_in), width_in: num(f.width_in), height_in: num(f.height_in),
    warranty_months: num(f.warranty_months) ?? 0, reorder_at: num(f.reorder_at),
    fitments: f.universal ? [] : f.fitments,
  };
}

export function PartEditor() {
  const { id } = useParams();
  const { data, error } = useQuery({ queryKey: ["staff-part", id], queryFn: () => api.get<StaffPart>(`/parts/${id}`), enabled: Boolean(id) });
  useTitle(id ? data?.name : "Add a part");
  if (error) return <ErrorNote error={error} />;
  if (id && !data) return <Loading />;
  return <Editor key={id ?? "new"} part={data} />;
}

function Editor({ part }: { part?: StaffPart }) {
  const can = useCan();
  const navigate = useNavigate();
  const [f, setF] = useState(() => toForm(part));
  const [saved, setSaved] = useState(false);
  const edit = (changes: Partial<Form>) => {
    setF({ ...f, ...changes });
    setSaved(false);
  };
  const categories = useQuery({ queryKey: ["categories"], queryFn: () => api.get<Category[]>("/categories") });
  const vendors = useQuery({ queryKey: ["vendors"], queryFn: () => api.get<Vendor[]>("/vendors"), enabled: can("stock.edit") });
  const save = useMutation({
    mutationFn: () => (part ? api.put<StaffPart>(`/parts/${part.id}`, toBody(f)) : api.post<StaffPart>("/parts", toBody(f))),
    onSuccess: (p) => {
      setF(toForm(p));
      setSaved(true);
      if (!part) navigate(`/admin/parts/${p.id}`, { replace: true });
    },
  });
  const problem = save.error instanceof ApiError && save.error.details[0];

  const field = (k: keyof Form, label: string, extra: Record<string, unknown> = {}, hint?: string) => (
    <Field label={label} hint={hint}>
      {(p) => <input {...p} className="field" value={f[k] as string} onChange={(e) => edit({ [k]: e.target.value })} {...extra} />}
    </Field>
  );
  const whole = { type: "number", min: 0, step: 1 };

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <Link to="/admin/parts" className="text-link text-[16px]">
            Parts
          </Link>
          <h1 className="flex flex-wrap items-center gap-3 font-display text-4xl font-bold">
            {part?.name ?? "Add a part"} {part && <StatusBadge status={part.status} />}
          </h1>
        </div>
        {part?.status === "active" && (
          <Link to={`/parts/${part.slug}`} className="text-link min-h-11 content-center">
            See it in the store
          </Link>
        )}
      </header>

      {part && <Stock part={part} />}
      {part && <Photos part={part} editable={can("catalog.edit")} />}

      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <fieldset disabled={!can("catalog.edit")} className="space-y-5">
          <Sheet title="What it is">
            <Grid>
              <div className="sm:col-span-2">{field("name", "Name", { required: true, minLength: 2, maxLength: 200, placeholder: "Front brake pads" })}</div>
              {field("brand", "Brand", { maxLength: 80 })}
              {field("part_number", "Part number", { maxLength: 60 }, "The number on the box or the part.")}
              <div className="sm:col-span-2">{field("cross_numbers", "Other numbers", {}, "OEM and interchange numbers, separated by commas. Customers can search for any of them.")}</div>
              <Field label="Part type">
                {(p) => (
                  <select {...p} className="field" value={f.category_id} onChange={(e) => edit({ category_id: e.target.value })}>
                    <option value="">None</option>
                    {categories.data?.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                )}
              </Field>
              {field("sku", "SKU", { maxLength: 60, placeholder: "Made for you if blank" })}
              <Field label="Condition">
                {(p) => (
                  <select {...p} className="field" value={f.condition} onChange={(e) => edit({ condition: e.target.value, grade: e.target.value === "new" ? "" : f.grade })}>
                    <option value="new">New</option>
                    <option value="used">Used</option>
                    <option value="refurbished">Refurbished</option>
                  </select>
                )}
              </Field>
              {f.condition !== "new" && (
                <>
                  <Field label="Grade">
                    {(p) => (
                      <select {...p} className="field" value={f.grade} onChange={(e) => edit({ grade: e.target.value })}>
                        <option value="">Not graded</option>
                        <option value="A">A, like new</option>
                        <option value="B">B, light wear</option>
                        <option value="C">C, works, with visible wear</option>
                      </select>
                    )}
                  </Field>
                  <div className="sm:col-span-2">{field("condition_note", "Condition details", { maxLength: 300, placeholder: "Small scratch on the lower edge. Tested." })}</div>
                </>
              )}
              <div className="sm:col-span-2">
                <Field label="Description">
                  {(p) => <textarea {...p} className="field" rows={4} maxLength={20000} value={f.description} onChange={(e) => edit({ description: e.target.value })} />}
                </Field>
              </div>
            </Grid>
          </Sheet>

          <Sheet title="Price">
            <Grid>
              <Field label="Price">{(p) => <MoneyInput {...p} cents={f.price_cents} onCents={(c) => edit({ price_cents: c })} />}</Field>
              <Field label="Was (optional)" hint="Shown crossed out.">
                {(p) => <MoneyInput {...p} cents={f.compare_at_cents} onCents={(c) => edit({ compare_at_cents: c })} />}
              </Field>
              <Field label="Core deposit (optional)" hint="Charged with the part, refunded when the old one comes back.">
                {(p) => <MoneyInput {...p} cents={f.core_charge_cents} onCents={(c) => edit({ core_charge_cents: c })} />}
              </Field>
              {field("warranty_months", "Warranty, in months", { ...whole, max: 120 })}
              {part?.average_cost_cents ? <Margin price={f.price_cents} cost={part.average_cost_cents} /> : null}
            </Grid>
          </Sheet>

          <Sheet title="Vehicles it fits">
            <div className="p-4">
              <Check label="Works with any vehicle" hint="Fluids, tools, and other universal parts." checked={f.universal} onChange={(universal) => edit({ universal })} />
              {!f.universal && <Fits fits={f.fitments} onChange={(fitments) => edit({ fitments })} />}
            </div>
          </Sheet>

          <Sheet title="Shipping and shelf">
            <Grid>
              {field("weight_lb", "Packed weight, in pounds", { type: "number", min: 0, step: "any" }, "Sets the heavy-order charge and label prices.")}
              <div className="grid grid-cols-3 gap-2">
                {field("length_in", "Length (in)", { ...whole, min: 1 })}
                {field("width_in", "Width (in)", { ...whole, min: 1 })}
                {field("height_in", "Height (in)", { ...whole, min: 1 })}
              </div>
              {field("bin", "Shelf", { maxLength: 40, placeholder: "A-12" }, "Printed on packing slips.")}
              {field("reorder_at", "Reorder when down to", whole, "Puts it on the reorder list.")}
              {vendors.data && (
                <Field label="Supplier">
                  {(p) => (
                    <select {...p} className="field" value={f.vendor_id} onChange={(e) => edit({ vendor_id: e.target.value })}>
                      <option value="">None</option>
                      {vendors.data.filter((v) => !v.archived || String(v.id) === f.vendor_id).map((v) => (
                        <option key={v.id} value={v.id}>
                          {v.name}
                        </option>
                      ))}
                    </select>
                  )}
                </Field>
              )}
              <Check label="Store pickup only" hint="Too big or heavy to ship." checked={f.pickup_only} onChange={(pickup_only) => edit({ pickup_only })} />
            </Grid>
          </Sheet>

          {can("catalog.edit") && (
            <div className="sticky bottom-0 z-10 -mx-4 flex flex-wrap items-center gap-3 border-t border-line bg-concrete px-4 py-3 sm:mx-0">
              <label className="flex items-center gap-2">
                <span className="sr-only">Status</span>
                <select className="field w-auto" value={f.status} onChange={(e) => edit({ status: e.target.value })}>
                  <option value="active">On sale</option>
                  <option value="draft">Draft, hidden</option>
                  <option value="archived">Archived</option>
                </select>
              </label>
              <Button type="submit" variant="primary" busy={save.isPending}>
                {part ? "Save" : "Save and add photos"}
              </Button>
              <span role="status" className="text-go">
                {saved && "Saved"}
              </span>
              <div className="basis-full empty:hidden">
                <ErrorNote error={problem ? `${problem.message.replace("Value error, ", "")}${problem.field ? ` (${sentence(problem.field)})` : ""}` : save.error} />
              </div>
            </div>
          )}
        </fieldset>
      </form>
      {part && can("catalog.edit") && <Movements part={part} />}
    </div>
  );
}

const Grid = ({ children }: { children: ReactNode }) => <div className="grid gap-4 p-4 sm:grid-cols-2">{children}</div>;

function Margin({ price, cost }: { price: number | null; cost: number }) {
  if (!price) return null;
  return (
    <p className="self-center">
      Average cost {money(cost)}. You make <strong className="num text-xl">{money(price - cost)}</strong> ({Math.round(((price - cost) / price) * 100)}%) on each.
    </p>
  );
}

function Fits({ fits, onChange }: { fits: Fitment[]; onChange: (f: Fitment[]) => void }) {
  const blank = { from: "", to: "", make: "", model: "", engine: "", notes: "" };
  const [n, setN] = useState(blank);
  const ready = /^\d{4}$/.test(n.from) && n.make.trim() && n.model.trim();
  const add = () => {
    if (!ready) return;
    onChange([
      ...fits,
      { year_from: Number(n.from), year_to: Number(n.to || n.from), make: n.make.trim(), model: n.model.trim(), engine: n.engine.trim() || null, notes: n.notes.trim() || null },
    ]);
    setN({ ...blank, make: n.make });
  };
  const input = (k: keyof typeof blank, label: string, placeholder: string) => (
    <label className="text-[15px] text-steel-2">
      {label}
      <input
        className="field mt-1"
        placeholder={placeholder}
        value={n[k]}
        onChange={(e) => setN({ ...n, [k]: e.target.value })}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault(); // add this vehicle instead of saving the whole part
            add();
          }
        }}
      />
    </label>
  );
  return (
    <div className="mt-2 space-y-3">
      {fits.length > 0 && (
        <ul className="divide-y divide-line rounded-md border border-line">
          {fits.map((f, i) => (
            <li key={i} className="flex items-center justify-between gap-3 py-1 pr-1 pl-4">
              <span>
                <span className="num text-xl">{f.year_from === f.year_to ? f.year_from : `${f.year_from}–${f.year_to}`}</span> {f.make} {f.model} {f.engine}
                {f.notes && <span className="text-steel-2"> ({f.notes})</span>}
              </span>
              <Button variant="quiet" aria-label={`Remove ${f.year_from} ${f.make} ${f.model}`} onClick={() => onChange(fits.filter((_, x) => x !== i))}>
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}
      <div className="grid grid-cols-2 items-end gap-2 sm:grid-cols-[5.5rem_5.5rem_1fr_1fr_6rem_1fr_auto]">
        {input("from", "From", "2015")}
        {input("to", "To", "2018")}
        {input("make", "Make", "Honda")}
        {input("model", "Model", "Civic")}
        {input("engine", "Engine", "All")}
        {input("notes", "Notes", "Except Si")}
        <Button type="button" disabled={!ready} onClick={add}>
          Add
        </Button>
      </div>
    </div>
  );
}

function Stock({ part }: { part: StaffPart }) {
  const can = useCan();
  const [dialog, setDialog] = useState<"receive" | "count" | null>(null);
  const figures: [string, number][] = [["On hand", part.on_hand], ["Held for orders", part.reserved], ["For sale", part.available]];
  return (
    <Sheet>
      <div className="flex flex-wrap items-center gap-x-10 gap-y-3 p-4">
        {figures.map(([label, n]) => (
          <p key={label}>
            <span className="num block text-4xl leading-none font-bold">{n}</span>
            <span className="text-[15px] text-steel-2">{label}</span>
          </p>
        ))}
        {can("stock.edit") && (
          <div className="ml-auto flex flex-wrap gap-2">
            <Button onClick={() => setDialog("receive")}>Receive more</Button>
            <Button onClick={() => setDialog("count")}>Correct the count</Button>
          </div>
        )}
      </div>
      {dialog && <StockDialog part={part} kind={dialog} onClose={() => setDialog(null)} />}
    </Sheet>
  );
}

function StockDialog({ part, kind, onClose }: { part: StaffPart; kind: "receive" | "count"; onClose: () => void }) {
  const receive = kind === "receive";
  const [n, setN] = useState("");
  const [cost, setCost] = useState<number | null>(part.average_cost_cents || null);
  const [note, setNote] = useState("");
  const save = useMutation({
    mutationFn: () =>
      receive
        ? api.post("/stock/receive", { vendor_id: part.vendor_id, note, lines: [{ part_id: part.id, quantity: Number(n), unit_cost_cents: cost ?? 0 }] })
        : api.post(`/stock/${part.id}/count`, { counted: Number(n), note }),
    onSuccess: onClose,
  });
  return (
    <Modal title={receive ? "Receive stock" : "Correct the count"} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <Field label={receive ? "How many arrived?" : "How many are really on the shelf?"} hint={receive ? undefined : `The system says ${part.on_hand}.`}>
          {(p) => <input {...p} className="field" type="number" min={receive ? 1 : 0} required value={n} onChange={(e) => setN(e.target.value)} />}
        </Field>
        {receive && <Field label="Cost of each">{(p) => <MoneyInput {...p} required cents={cost} onCents={setCost} />}</Field>}
        <Field label={receive ? "Note (optional)" : "What happened?"}>
          {(p) => <input {...p} className="field" maxLength={300} required={!receive} placeholder={receive ? "Invoice 4471" : "Miscounted, broken, or missing"} value={note} onChange={(e) => setNote(e.target.value)} />}
        </Field>
        <ErrorNote error={save.error} />
        <Button type="submit" variant="primary" busy={save.isPending}>
          {receive ? "Add to stock" : "Save count"}
        </Button>
      </form>
    </Modal>
  );
}

function Photos({ part, editable }: { part: StaffPart; editable: boolean }) {
  const id = useId();
  const [progress, setProgress] = useState("");
  const add = useMutation({
    mutationFn: async (files: File[]) => {
      for (const [i, file] of files.entries()) {
        setProgress(`Uploading ${i + 1} of ${files.length}`);
        await api.upload(`/parts/${part.id}/photos`, await shrinkPhoto(file));
      }
    },
    onSettled: () => setProgress(""),
  });
  const arrange = useMutation({ mutationFn: (photo_ids: number[]) => api.put(`/parts/${part.id}/photos`, { photo_ids }) });
  const ids = part.photos.map((p) => p.id);
  return (
    <Sheet title="Photos">
      <ul className="flex flex-wrap gap-3 p-4">
        {part.photos.map((p, i) => (
          <li key={p.id} className="w-32">
            <a href={p.url} target="_blank" rel="noopener">
              <img src={p.thumb_url} alt={`Photo ${i + 1}`} className="aspect-4/3 w-full rounded border border-line object-cover" />
            </a>
            {editable && (
              <div className="flex justify-between text-[15px]">
                {i > 0 ? (
                  <button type="button" className="min-h-10 underline" onClick={() => arrange.mutate([p.id, ...ids.filter((x) => x !== p.id)])}>
                    Make main
                  </button>
                ) : (
                  <span className="content-center font-semibold">Main</span>
                )}
                <button type="button" className="min-h-10 text-signal underline" onClick={() => arrange.mutate(ids.filter((x) => x !== p.id))}>
                  Remove
                </button>
              </div>
            )}
          </li>
        ))}
        {editable && (
          <li>
            <label htmlFor={id} className="grid h-24 w-32 cursor-pointer place-items-center rounded border-2 border-dashed border-steel-3 text-center font-semibold hover:border-steel">
              {progress || "Add photos"}
            </label>
            <input
              id={id}
              type="file"
              accept="image/*"
              multiple
              className="sr-only"
              disabled={add.isPending}
              onChange={(e) => {
                const files = Array.from(e.target.files ?? []);
                e.target.value = "";
                if (files.length) add.mutate(files);
              }}
            />
          </li>
        )}
      </ul>
      <ErrorNote error={add.error ?? arrange.error} />
    </Sheet>
  );
}

type Movement = { id: number; kind: string; quantity: number; on_hand_after: number; note: string | null; order_id: number | null; created_at: string; user: string | null; vendor: string | null; unit_cost_cents: number | null };
const KINDS: Record<string, string> = { receive: "Received", sale: "Sold", return: "Returned", adjust: "Count corrected", writeoff: "Written off" };

function Movements({ part }: { part: StaffPart }) {
  const { data } = useQuery({ queryKey: ["movements", part.id], queryFn: () => api.get<Movement[]>(`/stock/${part.id}/movements`) });
  if (!data?.length) return null;
  return (
    <Sheet title="Stock history">
      <div className="max-h-96 overflow-auto">
        <table className="data">
          <thead>
            <tr>
              <th scope="col">When</th>
              <th scope="col">What</th>
              <th scope="col" className="text-right">Change</th>
              <th scope="col" className="text-right">Left</th>
            </tr>
          </thead>
          <tbody>
            {data.map((m) => (
              <tr key={m.id}>
                <td className="whitespace-nowrap">
                  {dateTime(m.created_at)}
                  <span className="block text-[15px] text-steel-2">{m.user}</span>
                </td>
                <td>
                  {m.order_id ? (
                    <Link to={`/admin/orders/${m.order_id}`} className="text-link">
                      {KINDS[m.kind]}
                    </Link>
                  ) : (
                    KINDS[m.kind]
                  )}
                  <span className="block text-[15px] text-steel-2">{[m.vendor, m.kind === "receive" && m.unit_cost_cents !== null && `${money(m.unit_cost_cents)} each`, m.note].filter(Boolean).join(", ")}</span>
                </td>
                <td className="num text-right text-xl">{m.quantity > 0 ? `+${m.quantity}` : m.quantity}</td>
                <td className="num text-right text-xl">{m.on_hand_after}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Sheet>
  );
}
