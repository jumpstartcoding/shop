import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Button, ErrorNote, LinkButton, Loading, Thumb, useTitle } from "../components/ui";
import { api } from "../lib/api";
import { type CartLine, setQuantity, useCart } from "../lib/cart";
import { money } from "../lib/format";
import type { Method, Quote, QuoteLine } from "../lib/types";

export function useQuote(cart: CartLine[], method: Method, state: string | null) {
  return useQuery({
    queryKey: ["quote", cart, method, state],
    queryFn: () => api.post<Quote>("/public/cart/quote", { items: cart, method, state }),
    enabled: cart.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 0,
  });
}

export const hasProblem = (q: Quote) => q.lines.some((l) => l.problem);

export function EmptyCart() {
  return (
    <div className="wrap py-16">
      <h1 className="font-display text-4xl font-bold">Your cart is empty</h1>
      <p className="mt-2 mb-5 text-steel-2">Parts you add stay here on this device.</p>
      <LinkButton to="/shop" variant="primary">
        Shop parts
      </LinkButton>
    </div>
  );
}

export function CartPage() {
  const cart = useCart();
  const { data: quote, error } = useQuote(cart, "ship", null);
  useTitle("Your cart");
  if (cart.length === 0) return <EmptyCart />;
  return (
    <div className="wrap py-8">
      <h1 className="mb-5 font-display text-4xl font-bold">Your cart</h1>
      <ErrorNote error={error} />
      {!quote ? (
        !error && <Loading />
      ) : (
        <div className="grid items-start gap-6 lg:grid-cols-[1fr_22rem]">
          <ul className="divide-y divide-line rounded-lg border border-line bg-sheet">
            {cart.map((c) => {
              const line = quote.lines.find((l) => l.part_id === c.part_id);
              return line && <Line key={c.part_id} line={line} wanted={c.quantity} />;
            })}
          </ul>
          <section className="rounded-lg border border-line bg-sheet p-5 lg:sticky lg:top-4" aria-label="Order summary">
            <FreeShipping quote={quote} />
            <Totals quote={quote} estimate />
            {hasProblem(quote) && quote.lines.some((l) => l.problem && l.problem !== "pickup_only") ? (
              <p className="mt-4 rounded-md bg-hold-wash px-3 py-2 text-hold">Fix the marked items to continue.</p>
            ) : (
              <LinkButton to="/checkout" variant="primary" className="mt-4 w-full text-lg">
                Check out
              </LinkButton>
            )}
            <p className="mt-3 text-[15px] text-steel-2">You'll pay on a secure Stripe page. No account needed.</p>
          </section>
        </div>
      )}
    </div>
  );
}

const PROBLEMS: Record<string, (l: QuoteLine) => string> = {
  gone: () => "This part isn't for sale anymore.",
  sold_out: () => "Just sold out.",
  fewer: (l) => `Only ${l.available} left.`,
  pickup_only: () => "Store pickup only. Choose pickup at checkout.",
};

function Line({ line, wanted }: { line: QuoteLine; wanted: number }) {
  const { part_id, problem } = line;
  return (
    <li className="flex gap-4 p-4">
      <Thumb src={line.thumb_url ?? null} className="size-20" />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap justify-between gap-x-4">
          <p className="font-semibold">{line.slug ? <Link to={`/parts/${line.slug}`}>{line.name}</Link> : "Unavailable part"}</p>
          {line.price_cents !== undefined && <p className="num text-xl font-semibold">{money(line.price_cents * (line.quantity || wanted))}</p>}
        </div>
        {line.sku && <p className="text-[15px] text-steel-2">{line.sku}</p>}
        {!!line.core_charge_cents && <p className="text-[15px] text-steel-2">Plus {money(line.core_charge_cents)} refundable core deposit each</p>}
        {problem && <p className={`mt-1 font-semibold ${problem === "pickup_only" ? "text-hold" : "text-signal"}`}>{PROBLEMS[problem](line)}</p>}
        <div className="mt-2 flex flex-wrap items-center gap-2">
          {problem !== "gone" && problem !== "sold_out" && (
            <div className="inline-flex items-center rounded-md border border-line">
              <button type="button" className="size-11 text-xl" aria-label={`One fewer ${line.name}`} onClick={() => setQuantity(part_id, wanted - 1)}>
                −
              </button>
              <span className="num w-8 text-center text-xl" aria-live="polite">
                {wanted}
              </span>
              <button
                type="button"
                className="size-11 text-xl disabled:opacity-30"
                aria-label={`One more ${line.name}`}
                disabled={wanted >= (line.available ?? 99)}
                onClick={() => setQuantity(part_id, wanted + 1)}
              >
                +
              </button>
            </div>
          )}
          {problem === "fewer" && <Button onClick={() => setQuantity(part_id, line.available ?? 0)}>Change to {line.available}</Button>}
          <Button variant="quiet" onClick={() => setQuantity(part_id, 0)}>
            Remove
          </Button>
        </div>
      </div>
    </li>
  );
}

function FreeShipping({ quote }: { quote: Quote }) {
  const left = quote.free_shipping_in_cents;
  if (left === null) return null;
  const goal = quote.goods_cents + left;
  return (
    <div className="mb-4">
      <p className="text-[16px] font-medium">{left > 0 ? `${money(left)} more for free shipping` : "Free standard shipping"}</p>
      <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-concrete" aria-hidden>
        <div className="h-full bg-safety" style={{ width: `${Math.min(100, goal ? (quote.goods_cents / goal) * 100 : 100)}%` }} />
      </div>
    </div>
  );
}

export function Totals({ quote, method = "ship", estimate }: { quote: Quote; method?: Method; estimate?: boolean }) {
  const rows: [string, string][] = [["Parts", money(quote.goods_cents)]];
  if (quote.cores_cents) rows.push(["Refundable core deposits", money(quote.cores_cents)]);
  if (method === "ship") rows.push(["Shipping", quote.shipping_cents ? money(quote.shipping_cents) : "Free"]);
  rows.push(["Sales tax", quote.tax_cents !== null ? money(quote.tax_cents) : estimate ? "At checkout" : "On the payment page"]);
  return (
    <dl className="space-y-1.5">
      {rows.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-4">
          <dt>{k}</dt>
          <dd className="num text-lg">{v}</dd>
        </div>
      ))}
      <div className="flex items-baseline justify-between gap-4 border-t border-line pt-3">
        <dt className="font-semibold">{quote.tax_cents === null ? "Total before tax" : "Total"}</dt>
        <dd className="num text-3xl font-bold">{money(quote.total_cents)}</dd>
      </div>
    </dl>
  );
}
