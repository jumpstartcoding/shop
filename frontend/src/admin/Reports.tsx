import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { SalesChart } from "../components/SalesChart";
import { Button, Empty, ErrorNote, Field, Loading, PageHeader, Sheet, useTitle } from "../components/ui";
import { api } from "../lib/api";
import { date, localDateInput, money, plural } from "../lib/format";
import type { DayTotal } from "../lib/types";
import { ConfirmButton } from "./AdminLayout";
import { MoneyInput } from "./bits";

type Period = { start: string; end: string };

/** Common periods, ending today. */
export function periods(now: Date): Record<string, Period> {
  const y = now.getFullYear();
  const m = now.getMonth();
  const range = (a: Date, b: Date) => ({ start: localDateInput(a), end: localDateInput(b) });
  return {
    "Last 30 days": range(new Date(y, m, now.getDate() - 29), now),
    "This month": range(new Date(y, m, 1), now),
    "Last month": range(new Date(y, m - 1, 1), new Date(y, m, 0)),
    "This year": range(new Date(y, 0, 1), now),
    "Last year": range(new Date(y - 1, 0, 1), new Date(y - 1, 11, 31)),
  };
}

function PeriodPicker({ value, onChange }: { value: Period; onChange: (p: Period) => void }) {
  const known = periods(new Date());
  const current = Object.keys(known).find((k) => known[k].start === value.start && known[k].end === value.end) ?? "";
  return (
    <div className="flex flex-wrap items-center gap-2">
      <select aria-label="Period" className="field w-auto" value={current} onChange={(e) => e.target.value && onChange(known[e.target.value])}>
        <option value="">Custom</option>
        {Object.keys(known).map((k) => (
          <option key={k}>{k}</option>
        ))}
      </select>
      <input type="date" aria-label="From" className="field w-auto" value={value.start} max={value.end} onChange={(e) => e.target.value && onChange({ ...value, start: e.target.value })} />
      <span>to</span>
      <input type="date" aria-label="To" className="field w-auto" value={value.end} min={value.start} onChange={(e) => e.target.value && onChange({ ...value, end: e.target.value })} />
    </div>
  );
}

type Summary = {
  orders: number; goods_cents: number; cores_cents: number; shipping_cents: number; tax_cents: number; refunds_cents: number;
  cost_cents: number; labels_cents: number; expenses_cents: number; profit_cents: number; orders_without_cost: number;
};
type Report = {
  summary: Summary;
  by_day: DayTotal[];
  top_parts: { part_id: number; sku: string; name: string; units: number; revenue_cents: number; cost_cents: number | null }[];
  tax_by_state: { state: string; orders: number; sales_cents: number; tax_cents: number }[];
};

export function Reports() {
  const [period, setPeriod] = useState(() => periods(new Date())["Last 30 days"]);
  const { data, error } = useQuery({ queryKey: ["report", period], queryFn: () => api.get<Report>("/reports/summary", period), placeholderData: keepPreviousData });
  useTitle("Reports");
  return (
    <>
      <PageHeader title="Reports" actions={<PeriodPicker value={period} onChange={setPeriod} />} />
      <ErrorNote error={error} />
      {!data ? !error && <Loading /> : <Results data={data} period={period} />}
    </>
  );
}

function Results({ data: { summary: s, by_day, top_parts, tax_by_state }, period }: { data: Report; period: Period }) {
  const rows: [string, number, boolean?][] = [
    ["Parts sold", s.goods_cents],
    ["Core deposits taken", s.cores_cents],
    ["Shipping charged", s.shipping_cents],
    ["Refunds", -s.refunds_cents],
    ["Cost of parts shipped", -s.cost_cents],
    ["Shipping labels", -s.labels_cents],
    ["Other expenses", -s.expenses_cents],
  ];
  return (
    <div className="space-y-5">
      <div className="grid items-start gap-5 lg:grid-cols-[22rem_1fr]">
        <Sheet title="Profit">
          <dl className="space-y-2 p-4">
            {rows
              .filter(([, c]) => c !== 0)
              .map(([label, cents]) => (
                <div key={label} className="flex justify-between gap-4">
                  <dt>{label}</dt>
                  <dd className="num text-xl">{money(cents)}</dd>
                </div>
              ))}
            <div className="flex items-baseline justify-between gap-4 border-t border-line pt-3">
              <dt className="font-semibold">Before tax and card fees</dt>
              <dd className={`num text-3xl font-bold ${s.profit_cents < 0 ? "text-signal" : ""}`}>{money(s.profit_cents)}</dd>
            </div>
          </dl>
          <p className="border-t border-line px-4 py-3 text-[15px] text-steel-2">
            {plural(s.orders, "order")}. {money(s.tax_cents)} of sales tax was collected and isn't counted as income.
            {s.orders_without_cost > 0 && ` ${plural(s.orders_without_cost, "order hasn't", "orders haven't")} shipped yet, so the cost of those parts isn't in here.`}
          </p>
        </Sheet>
        <Sheet title="Sales">
          <SalesChart days={by_day} />
        </Sheet>
      </div>
      <Sheet title="Best sellers">
        {top_parts.length === 0 ? (
          <Empty>No sales in this period.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">Part</th>
                  <th scope="col" className="text-right">Sold</th>
                  <th scope="col" className="text-right">Sales</th>
                  <th scope="col" className="text-right">Made</th>
                </tr>
              </thead>
              <tbody>
                {top_parts.map((p) => (
                  <tr key={p.part_id}>
                    <td>
                      <Link to={`/admin/parts/${p.part_id}`} className="font-semibold">
                        {p.name}
                      </Link>
                      <span className="block text-[15px] text-steel-2">{p.sku}</span>
                    </td>
                    <td className="num text-right text-xl">{p.units}</td>
                    <td className="num text-right text-xl">{money(p.revenue_cents)}</td>
                    <td className="num text-right text-xl">{p.cost_cents === null ? "Not shipped" : money(p.revenue_cents - p.cost_cents)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Sheet>
      <Sheet
        title="Sales tax by state"
        action={
          <a href={`/api/reports/sales.csv?start=${period.start}&end=${period.end}`} download className="text-link">
            Download every order (CSV)
          </a>
        }
      >
        <div className="overflow-x-auto">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">State</th>
                <th scope="col" className="text-right">Orders</th>
                <th scope="col" className="text-right">Sales before tax</th>
                <th scope="col" className="text-right">Tax collected</th>
              </tr>
            </thead>
            <tbody>
              {tax_by_state.map((t) => (
                <tr key={t.state}>
                  <td>{t.state}</td>
                  <td className="num text-right text-xl">{t.orders}</td>
                  <td className="num text-right text-xl">{money(t.sales_cents)}</td>
                  <td className="num text-right text-xl">{money(t.tax_cents)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Sheet>
    </div>
  );
}

type Expense = { id: number; spent_on: string; category: string; description: string | null; amount_cents: number };
const CATEGORIES = ["Rent", "Packaging", "Advertising", "Software", "Card fees", "Vehicle", "Wages", "Other"];

export function Expenses() {
  const [period, setPeriod] = useState(() => periods(new Date())["This year"]);
  const { data, error } = useQuery({ queryKey: ["expenses", period], queryFn: () => api.get<Expense[]>("/expenses", period), placeholderData: keepPreviousData });
  const blank = { spent_on: localDateInput(new Date()), category: "Packaging", description: "", amount_cents: null as number | null };
  const [f, setF] = useState(blank);
  const add = useMutation({ mutationFn: () => api.post("/expenses", f), onSuccess: () => setF({ ...blank, spent_on: f.spent_on, category: f.category }) });
  const remove = useMutation({ mutationFn: (id: number) => api.del(`/expenses/${id}`) });
  useTitle("Expenses");
  return (
    <>
      <PageHeader title="Expenses" sub="Costs other than parts and labels, which are counted for you" actions={<PeriodPicker value={period} onChange={setPeriod} />} />
      <div className="space-y-5">
        <Sheet>
          <form
            className="grid items-end gap-3 p-4 sm:grid-cols-2 lg:grid-cols-[10rem_11rem_1fr_9rem_auto]"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              add.mutate();
            }}
          >
            <Field label="Date">{(p) => <input {...p} type="date" className="field" required value={f.spent_on} onChange={(e) => setF({ ...f, spent_on: e.target.value })} />}</Field>
            <Field label="Kind">
              {(p) => (
                <select {...p} className="field" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>
                  {CATEGORIES.map((c) => (
                    <option key={c}>{c}</option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="What for">{(p) => <input {...p} className="field" maxLength={300} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />}</Field>
            <Field label="Amount">{(p) => <MoneyInput {...p} required cents={f.amount_cents} onCents={(amount_cents) => setF({ ...f, amount_cents })} />}</Field>
            <Button type="submit" variant="primary" busy={add.isPending}>
              Add
            </Button>
          </form>
        </Sheet>
        <ErrorNote error={error ?? add.error ?? remove.error} />
        {data && (
          <Sheet title={`Total ${money(data.reduce((n, e) => n + e.amount_cents, 0))}`}>
            {data.length === 0 && <Empty>No expenses in this period.</Empty>}
            <ul className="divide-y divide-line">
              {data.map((e) => (
                <li key={e.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2">
                  <span className="w-28">{date(e.spent_on)}</span>
                  <span className="min-w-40 flex-1">
                    {e.category}
                    {e.description && <span className="text-steel-2">, {e.description}</span>}
                  </span>
                  <span className="num text-xl font-semibold">{money(e.amount_cents)}</span>
                  <ConfirmButton confirm="Yes, delete" busy={remove.isPending && remove.variables === e.id} onConfirm={() => remove.mutate(e.id)}>
                    Delete
                  </ConfirmButton>
                </li>
              ))}
            </ul>
          </Sheet>
        )}
      </div>
    </>
  );
}
