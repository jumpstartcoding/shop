import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Badge, Empty, ErrorNote, Loading, PageHeader, Pager, Sheet, StatusBadge, useTitle } from "../components/ui";
import { api } from "../lib/api";
import { dateTime, money, plural } from "../lib/format";
import type { Counts, OrderRow } from "../lib/types";
import { SearchField, Tabs } from "./bits";

const TABS: [string, string, keyof Counts | null][] = [
  ["open", "Open", null],
  ["attention", "Needs attention", "attention"],
  ["to_pack", "To pack", "to_pack"],
  ["to_ship", "To ship", "to_ship"],
  ["ready", "For pickup", "ready"],
  ["shipped", "Shipped", null],
  ["all", "All", null],
];

export function Orders() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const q = params.get("q") ?? "";
  const tab = params.get("tab") ?? (q || params.get("customer_id") ? "all" : "open");
  const page = Number(params.get("page") ?? 1);
  const customer_id = params.get("customer_id");
  const { data, error } = useQuery({
    queryKey: ["orders", tab, q, customer_id, page],
    queryFn: () => api.get<{ items: OrderRow[]; total: number; pages: number; counts: Counts }>("/orders", { tab, q, customer_id, page }),
    placeholderData: keepPreviousData,
    refetchInterval: 60_000,
  });
  useTitle("Orders");
  const go = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    if (!("page" in changes)) next.delete("page");
    for (const [k, v] of Object.entries(changes)) v ? next.set(k, v) : next.delete(k);
    setParams(next);
  };
  return (
    <>
      <PageHeader
        title="Orders"
        sub={data && plural(data.total, "order")}
        actions={<SearchField value={q} placeholder="Number, name, email, or SKU" onSearch={(v) => go({ q: v || null, tab: v ? "all" : null })} />}
      />
      <Tabs
        tabs={TABS.filter(([id, , n]) => id !== "attention" || tab === id || (n && data?.counts[n])).map(([id, label, n]) => [id, label, n ? data?.counts[n] : undefined])}
        current={tab}
        onChange={(t) => go({ tab: t })}
      />
      <ErrorNote error={error} />
      {!data ? (
        !error && <Loading />
      ) : (
        <Sheet>
          {data.items.length === 0 ? (
            <Empty>{q ? "No orders match that search." : "No orders here."}</Empty>
          ) : (
            <div className="overflow-x-auto">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Order</th>
                    <th scope="col">Customer</th>
                    <th scope="col">Parts</th>
                    <th scope="col">Status</th>
                    <th scope="col" className="text-right">Total</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((o) => (
                    <tr key={o.id} className="cursor-pointer hover:bg-concrete/60" onClick={() => navigate(`/admin/orders/${o.id}`)}>
                      <td className="whitespace-nowrap">
                        <Link to={`/admin/orders/${o.id}`} className="num text-xl font-semibold" onClick={(e) => e.stopPropagation()}>
                          {o.number}
                        </Link>
                        <span className="block text-[15px] text-steel-2">{dateTime(o.placed_at)}</span>
                      </td>
                      <td>
                        {o.name}
                        <span className="block text-[15px] text-steel-2">{o.method === "pickup" ? "Store pickup" : `Ship to ${o.ship_state}`}</span>
                      </td>
                      <td className="min-w-48">
                        {o.summary}
                        <span className="block text-[15px] text-steel-2">{plural(o.units, "unit")}</span>
                      </td>
                      <td>
                        <span className="flex flex-wrap gap-1">
                          <StatusBadge status={o.status} />
                          {o.attention && <Badge tone="stop">Needs attention</Badge>}
                        </span>
                      </td>
                      <td className="num text-right text-xl whitespace-nowrap">
                        {money(o.total_cents)}
                        {o.refunded_cents > 0 && <span className="block text-base text-steel-2">{money(o.refunded_cents)} refunded</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Sheet>
      )}
      {data && <Pager page={page} pages={data.pages} onPage={(p) => go({ page: String(p) })} />}
    </>
  );
}
