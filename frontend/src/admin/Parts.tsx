import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Empty, ErrorNote, LinkButton, Loading, PageHeader, Pager, Sheet, StatusBadge, Thumb, useTitle } from "../components/ui";
import { api } from "../lib/api";
import { useCan } from "../lib/auth";
import { money, plural } from "../lib/format";
import type { StaffPartRow } from "../lib/types";
import { SearchField, Tabs } from "./bits";

// tab -> what it asks the API for
const TABS: Record<string, [string, Record<string, string>]> = {
  all: ["All", {}],
  active: ["On sale", { status: "active" }],
  draft: ["Drafts", { status: "draft" }],
  low: ["Running low", { stock: "low" }],
  out: ["Out of stock", { stock: "out", status: "active" }],
  archived: ["Archived", { status: "archived" }],
};

export function Parts() {
  const can = useCan();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const tab = params.get("tab") ?? "all";
  const page = Number(params.get("page") ?? 1);
  const { data, error } = useQuery({
    queryKey: ["parts", q, tab, page],
    queryFn: () => api.get<{ items: StaffPartRow[]; total: number; pages: number }>("/parts", { q, page, ...TABS[tab]?.[1] }),
    placeholderData: keepPreviousData,
  });
  useTitle("Parts");
  const go = (next: { q?: string; tab?: string; page?: string }) =>
    setParams(Object.fromEntries(Object.entries({ q, tab, ...next }).filter(([k, v]) => v && !(k === "tab" && v === "all"))) as Record<string, string>);
  const costs = can("costs.view");
  return (
    <>
      <PageHeader
        title="Parts"
        sub={data && plural(data.total, "part")}
        actions={
          <>
            <SearchField value={q} placeholder="Name, SKU, or part number" onSearch={(v) => go({ q: v })} />
            {can("catalog.edit") && (
              <LinkButton to="/admin/parts/new" variant="primary">
                Add a part
              </LinkButton>
            )}
          </>
        }
      />
      <Tabs tabs={Object.entries(TABS).map(([id, [label]]) => [id, label])} current={tab} onChange={(t) => go({ tab: t })} />
      <ErrorNote error={error} />
      {!data ? (
        !error && <Loading />
      ) : (
        <Sheet>
          {data.items.length === 0 ? (
            <Empty>{q || tab !== "all" ? "No parts match." : "No parts yet. Add one, or import a spreadsheet."}</Empty>
          ) : (
            <div className="overflow-x-auto">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Part</th>
                    <th scope="col">Status</th>
                    <th scope="col">Shelf</th>
                    <th scope="col" className="text-right">On hand</th>
                    <th scope="col" className="text-right">For sale</th>
                    {costs && <th scope="col" className="text-right">Cost</th>}
                    <th scope="col" className="text-right">Price</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((p) => {
                    const low = p.status === "active" && (p.available === 0 || (p.reorder_at !== null && p.available <= p.reorder_at));
                    return (
                      <tr key={p.id} className="cursor-pointer hover:bg-concrete/60" onClick={() => navigate(`/admin/parts/${p.id}`)}>
                        <td className="min-w-64">
                          <span className="flex items-center gap-3">
                            <Thumb src={p.thumb_url} className="size-12" />
                            <span>
                              <Link to={`/admin/parts/${p.id}`} className="font-semibold" onClick={(e) => e.stopPropagation()}>
                                {p.name}
                              </Link>
                              <span className="block text-[15px] text-steel-2">{[p.sku, p.brand, p.part_number].filter(Boolean).join(" · ")}</span>
                            </span>
                          </span>
                        </td>
                        <td>
                          <StatusBadge status={p.status} />
                        </td>
                        <td>{p.bin}</td>
                        <td className="num text-right text-xl">{p.on_hand}</td>
                        <td className={`num text-right text-xl ${low ? "font-bold text-signal" : ""}`}>{p.available}</td>
                        {costs && <td className="num text-right text-xl">{p.average_cost_cents ? money(p.average_cost_cents) : ""}</td>}
                        <td className="num text-right text-xl">{money(p.price_cents)}</td>
                      </tr>
                    );
                  })}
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
