import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Button, ErrorNote, Loading, Pager, useTitle } from "../components/ui";
import { api } from "../lib/api";
import { CONDITION, plural, toCents } from "../lib/format";
import type { Facet, SearchResult } from "../lib/types";
import { useVehicle, vehicleLabel } from "../lib/vehicle";
import { PartTile } from "./PartCard";

const SORTS = [
  ["best", "Best match"],
  ["price_low", "Price, low to high"],
  ["price_high", "Price, high to low"],
  ["newest", "Newest"],
];

export function Shop() {
  const [params, setParams] = useSearchParams();
  const vehicle = useVehicle();
  const get = (k: string) => params.get(k) ?? undefined;
  const everyVehicle = params.get("all") === "1";
  const fit = vehicle && !everyVehicle ? vehicle : null;

  /** Filters live in the address, so Back works and a search can be shared. */
  const set = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    if (!("page" in changes)) next.delete("page");
    for (const [k, v] of Object.entries(changes)) v ? next.set(k, v) : next.delete(k);
    setParams(next);
    window.scrollTo(0, 0);
  };

  const query = {
    q: get("q"), category: get("category"), brand: get("brand"), condition: get("condition"),
    in_stock: get("in_stock") && true, min_cents: get("min"), max_cents: get("max"), sort: get("sort") ?? "best", page: get("page") ?? 1,
    year: fit?.year, make: fit?.make, model: fit?.model, engine: fit?.engine,
  };
  const { data, error, isFetching } = useQuery({
    queryKey: ["search", query],
    queryFn: () => api.get<SearchResult>("/public/catalog/parts", query),
    placeholderData: keepPreviousData,
  });

  const category = data?.facets.categories.find((c) => c.value === query.category)?.label;
  const title = query.q ? `Results for "${query.q}"` : (category ?? (query.condition ? `${CONDITION[query.condition]} parts` : "All parts"));
  useTitle(title);
  const applied = ["category", "brand", "condition", "in_stock", "min", "max"].filter((k) => params.has(k));

  return (
    <div className="wrap py-8">
      <h1 className="font-display text-4xl font-bold break-words">{title}</h1>
      {vehicle && (
        <p className="mt-2">
          {fit ? (
            <>
              Showing parts that fit your <strong>{vehicleLabel(fit)}</strong>.{" "}
              <button type="button" className="text-link min-h-11" onClick={() => set({ all: "1" })}>
                Show parts for every vehicle
              </button>
            </>
          ) : (
            <button type="button" className="text-link min-h-11" onClick={() => set({ all: null })}>
              Show only parts that fit my {vehicleLabel(vehicle)}
            </button>
          )}
        </p>
      )}
      <ErrorNote error={error} />
      {!data ? (
        !error && <Loading />
      ) : (
        <div className="mt-5 grid items-start gap-6 lg:grid-cols-[15rem_1fr]">
          <Filters data={data} params={params} set={set} applied={applied} />
          <div className={isFetching ? "opacity-60 transition-opacity" : ""}>
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <p role="status">{plural(data.total, "part")}</p>
              <label className="flex items-center gap-2">
                <span className="text-steel-2">Sort</span>
                <select className="field w-auto" value={query.sort} onChange={(e) => set({ sort: e.target.value === "best" ? null : e.target.value })}>
                  {SORTS.map(([v, l]) => (
                    <option key={v} value={v}>
                      {l}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {data.items.length === 0 ? (
              <Nothing q={query.q} fit={Boolean(fit)} onEvery={() => set({ all: "1" })} onClear={applied.length ? () => set(Object.fromEntries(applied.map((k) => [k, null]))) : undefined} />
            ) : (
              <ul className="grid gap-4 min-[520px]:grid-cols-2 xl:grid-cols-3">
                {data.items.map((p) => (
                  <PartTile key={p.id} part={p} />
                ))}
              </ul>
            )}
            <Pager page={data.page} pages={data.pages} onPage={(p) => set({ page: p > 1 ? String(p) : null })} />
          </div>
        </div>
      )}
    </div>
  );
}

function Nothing({ q, fit, onEvery, onClear }: { q?: string; fit: boolean; onEvery: () => void; onClear?: () => void }) {
  return (
    <div className="rounded-lg border border-line bg-sheet p-8">
      <p className="font-display text-2xl font-semibold">No parts match.</p>
      <p className="mt-1 max-w-[55ch] text-steel-2">
        {q ? "Check the spelling, or try just the number without letters in front." : "Try fewer filters."} Can't find it? We may be able to get it for you.
      </p>
      <div className="mt-4 flex flex-wrap gap-2">
        {onClear && <Button onClick={onClear}>Clear filters</Button>}
        {fit && <Button onClick={onEvery}>Search every vehicle</Button>}
        <Link to={`/contact${q ? `?about=${encodeURIComponent(q)}` : ""}`} className="inline-flex min-h-12 items-center rounded-md border border-safety-deep bg-safety px-4 font-semibold">
          Ask us to find it
        </Link>
      </div>
    </div>
  );
}

function Filters({ data, params, set, applied }: {
  data: SearchResult;
  params: URLSearchParams;
  set: (c: Record<string, string | null>) => void;
  applied: string[];
}) {
  const [open, setOpen] = useState(false);
  const group = (name: string, label: string, facets: Facet[], text = (f: Facet) => f.label) =>
    facets.length > 0 && (
      <Group label={label}>
        {facets.slice(0, 14).map((f) => {
          const on = params.get(name) === f.value;
          return (
            <button
              key={f.value}
              type="button"
              aria-pressed={on}
              onClick={() => set({ [name]: on ? null : f.value })}
              className={`flex min-h-10 w-full items-center justify-between gap-2 rounded px-2 text-left ${on ? "bg-steel font-semibold text-white" : "hover:bg-black/5"}`}
            >
              {text(f)}
              <span className={`num text-[17px] ${on ? "" : "text-steel-2"}`}>{f.count}</span>
            </button>
          );
        })}
      </Group>
    );
  return (
    <aside aria-label="Filters">
      <Button className="w-full lg:hidden" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "Hide filters" : `Filters${applied.length ? ` (${applied.length})` : ""}`}
      </Button>
      <div className={`${open ? "block" : "hidden"} space-y-5 pt-4 lg:block lg:pt-0`}>
        {applied.length > 0 && (
          <button type="button" className="text-link min-h-10" onClick={() => set(Object.fromEntries(applied.map((k) => [k, null])))}>
            Clear filters
          </button>
        )}
        {group("category", "Part type", data.facets.categories)}
        {group("condition", "Condition", data.facets.conditions, (f) => CONDITION[f.value])}
        {group("brand", "Brand", data.facets.brands)}
        <PriceFilter key={`${params.get("min")}-${params.get("max")}`} params={params} set={set} />
        <label className="flex min-h-10 items-center gap-3 px-2">
          <input type="checkbox" className="size-5 accent-steel" checked={params.has("in_stock")} onChange={(e) => set({ in_stock: e.target.checked ? "1" : null })} />
          In stock only
        </label>
      </div>
    </aside>
  );
}

function Group({ label, children }: { label: string; children: ReactNode }) {
  return (
    <fieldset>
      <legend className="mb-1 px-2 font-display text-lg font-semibold">{label}</legend>
      {children}
    </fieldset>
  );
}

function PriceFilter({ params, set }: { params: URLSearchParams; set: (c: Record<string, string | null>) => void }) {
  const show = (k: string) => (params.get(k) ? String(Number(params.get(k)) / 100) : "");
  const [min, setMin] = useState(show("min"));
  const [max, setMax] = useState(show("max"));
  const cents = (v: string) => toCents(v)?.toString() ?? null;
  return (
    <Group label="Price">
      <form
        className="flex items-center gap-2 px-2"
        onSubmit={(e) => {
          e.preventDefault();
          set({ min: cents(min), max: cents(max) });
        }}
      >
        <input className="field min-w-0 px-2" inputMode="decimal" aria-label="Lowest price in dollars" placeholder="$ min" value={min} onChange={(e) => setMin(e.target.value)} />
        <input className="field min-w-0 px-2" inputMode="decimal" aria-label="Highest price in dollars" placeholder="$ max" value={max} onChange={(e) => setMax(e.target.value)} />
        <Button type="submit" className="px-3">
          Go
        </Button>
      </form>
    </Group>
  );
}
