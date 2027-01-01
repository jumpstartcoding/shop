import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { SalesChart } from "../components/SalesChart";
import { ErrorNote, Loading, PageHeader, Sheet, useTitle } from "../components/ui";
import { api } from "../lib/api";
import { useCan } from "../lib/auth";
import { dayLabel, money, plural } from "../lib/format";
import type { Counts, DayTotal } from "../lib/types";

type Sales = { orders: number; total_cents: number; average_cents: number };
type Data = {
  today: string;
  work: Counts & { messages: number; low_stock: number };
  sales_today?: Sales;
  sales_week?: Sales;
  sales_week_before?: Sales;
  by_day?: DayTotal[];
  stock?: { units: number; value_cents: number; parts: number };
};

export function Dashboard() {
  const can = useCan();
  const { data, error } = useQuery({ queryKey: ["dashboard"], queryFn: () => api.get<Data>("/dashboard"), refetchInterval: 60_000 });
  useTitle("Today");
  if (error) return <ErrorNote error={error} />;
  if (!data) return <Loading />;
  const w = data.work;
  const todo: [number, string, string, boolean][] = [
    [w.attention, w.attention === 1 ? "order needs attention" : "orders need attention", "/admin/orders?tab=attention", can("orders.view")],
    [w.to_pack, w.to_pack === 1 ? "order to pack" : "orders to pack", "/admin/orders?tab=to_pack", can("orders.view")],
    [w.to_ship, w.to_ship === 1 ? "packed order to ship" : "packed orders to ship", "/admin/orders?tab=to_ship", can("orders.view")],
    [w.ready, "waiting for pickup", "/admin/orders?tab=ready", can("orders.view")],
    [w.returns, w.returns === 1 ? "return to answer" : "returns to answer", "/admin/returns", can("orders.view")],
    [w.messages, w.messages === 1 ? "customer message" : "customer messages", "/admin/messages", can("customers.view")],
    [w.low_stock, w.low_stock === 1 ? "part running low" : "parts running low", "/admin/reorder", can("stock.edit")],
  ];
  const jobs = todo.filter(([n, , , ok]) => ok && n > 0);
  const change = data.sales_week && data.sales_week_before?.total_cents
    ? Math.round((data.sales_week.total_cents / data.sales_week_before.total_cents - 1) * 100) : null;

  return (
    <>
      <PageHeader title="Today" sub={dayLabel(data.today)} />
      <Sheet title="To do">
        {jobs.length === 0 ? (
          <p className="px-4 py-6 text-steel-2">All caught up.</p>
        ) : (
          <ul className="grid sm:grid-cols-2">
            {jobs.map(([n, label, to], i) => (
              <li key={to} className="border-b border-line sm:odd:border-r">
                <Link to={to} className="flex min-h-16 items-center gap-4 px-4 hover:bg-concrete/60">
                  <span className={`num min-w-11 rounded px-2 text-center text-3xl leading-10 font-bold ${i === 0 ? "bg-safety" : "bg-concrete"}`}>{n}</span>
                  <span className="font-medium">{label}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Sheet>
      {data.sales_today && data.sales_week && data.by_day && data.stock && (
        <div className="mt-5 grid items-start gap-5 lg:grid-cols-[17rem_1fr]">
          <Sheet>
            <Stat label="Sales today" value={money(data.sales_today.total_cents)} sub={plural(data.sales_today.orders, "order")} />
            <Stat
              label="Last 7 days"
              value={money(data.sales_week.total_cents)}
              sub={`${plural(data.sales_week.orders, "order")}${change === null || change > 300 ? "" : `, ${change >= 0 ? "up" : "down"} ${Math.abs(change)}% on the week before`}`}
            />
            <Stat label="Stock at cost" value={money(data.stock.value_cents)} sub={`${plural(data.stock.units, "unit")} of ${plural(data.stock.parts, "part")}`} />
          </Sheet>
          <Sheet title="Sales, last 30 days">
            <SalesChart days={data.by_day} />
          </Sheet>
        </div>
      )}
    </>
  );
}

export function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="border-b border-line px-4 py-3 last:border-0">
      <p className="text-[15px] text-steel-2">{label}</p>
      <p className="num text-3xl font-bold">{value}</p>
      {sub && <p className="text-[15px] text-steel-2">{sub}</p>}
    </div>
  );
}
