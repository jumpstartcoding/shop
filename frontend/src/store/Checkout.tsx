import { useMutation } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { StateSelect } from "../components/StateSelect";
import { Button, Check, ErrorNote, Field, Loading, useTitle } from "../components/ui";
import { ApiError, api, fieldError } from "../lib/api";
import { useCart } from "../lib/cart";
import { money } from "../lib/format";
import type { Method } from "../lib/types";
import { useVehicle, vehicleLabel } from "../lib/vehicle";
import { EmptyCart, Totals, hasProblem, useQuote } from "./Cart";
import { addressLines, useStore } from "./StoreLayout";

const BLANK = { name: "", email: "", phone: "", line1: "", line2: "", city: "", state: "", postal_code: "", note: "" };

export function CheckoutPage() {
  const cart = useCart();
  const store = useStore();
  const chosen = useVehicle();
  const [form, setForm] = useState(BLANK);
  const [vehicle, setVehicleText] = useState(chosen ? vehicleLabel(chosen) : "");
  const [method, setMethod] = useState<Method>("ship");
  const [remind, setRemind] = useState(false);
  const { data: quote, error: quoteError, refetch, isPlaceholderData } = useQuote(cart, method, method === "ship" ? form.state || null : null);
  useTitle("Checkout");

  // One key per distinct order, so a double click or a retry can't order twice.
  const attempt = useRef({ body: "", key: "" });
  const submit = useMutation({
    mutationFn: () => {
      const { name, email, phone, note, ...address } = form;
      const body = {
        items: cart, method, name, email, phone, note, vehicle, wants_reminder: remind,
        address: method === "ship" ? address : null,
        expected_total_cents: quote!.total_cents,
      };
      const text = JSON.stringify(body);
      if (attempt.current.body !== text) attempt.current = { body: text, key: crypto.randomUUID() };
      return api.post<{ pay_url: string }>("/public/checkout", { ...body, idempotency_key: attempt.current.key });
    },
    onSuccess: ({ pay_url }) => window.location.assign(pay_url),
    onError: (e) => {
      attempt.current = { body: "", key: "" };
      if (e instanceof ApiError && e.status === 409) refetch();
    },
  });

  if (cart.length === 0) return <EmptyCart />;
  const input = (k: keyof typeof BLANK, extra: Record<string, unknown> = {}) => ({
    className: "field",
    value: form[k],
    onChange: (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value }),
    ...extra,
  });
  const err = (f: string) => fieldError(submit.error, f);
  const blocked = quote && hasProblem(quote);

  return (
    <form
      className="wrap py-8"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        submit.mutate();
      }}
    >
      <h1 className="mb-5 font-display text-4xl font-bold">Checkout</h1>
      <div className="grid items-start gap-6 lg:grid-cols-[1fr_24rem]">
        <div className="space-y-5">
          <Panel title="Contact">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Full name" error={err("name")}>
                {(p) => <input {...p} {...input("name")} autoComplete="name" required minLength={2} />}
              </Field>
              <Field label="Phone" hint="Carriers call this if there's a delivery problem." error={err("phone")}>
                {(p) => <input {...p} {...input("phone")} type="tel" autoComplete="tel" required minLength={7} />}
              </Field>
              <div className="sm:col-span-2">
                <Field label="Email" hint="Your receipt and tracking go here." error={err("email")}>
                  {(p) => <input {...p} {...input("email")} type="email" autoComplete="email" required />}
                </Field>
              </div>
            </div>
          </Panel>

          <Panel title="Delivery">
            {store?.pickup_enabled && (
              <div className="mb-4 grid gap-3 sm:grid-cols-2" role="radiogroup" aria-label="How to get your order">
                {([["ship", "Ship to me", "With tracking"], ["pickup", "Store pickup", `Free, in ${store.city ?? "our store"}`]] as const).map(([m, label, hint]) => (
                  <label key={m} className={`flex cursor-pointer items-center gap-3 rounded-md border-2 px-4 py-3 ${method === m ? "border-steel bg-concrete/60" : "border-line"}`}>
                    <input type="radio" name="method" className="size-5 accent-steel" checked={method === m} onChange={() => setMethod(m)} />
                    <span>
                      <span className="block font-semibold">{label}</span>
                      <span className="text-[15px] text-steel-2">{hint}</span>
                    </span>
                  </label>
                ))}
              </div>
            )}
            {method === "ship" ? (
              <div className="grid gap-4 sm:grid-cols-6">
                <div className="sm:col-span-4">
                  <Field label="Street address" error={err("address.line1")}>
                    {(p) => <input {...p} {...input("line1")} autoComplete="address-line1" required minLength={3} />}
                  </Field>
                </div>
                <div className="sm:col-span-2">
                  <Field label="Apt or unit">{(p) => <input {...p} {...input("line2")} autoComplete="address-line2" />}</Field>
                </div>
                <div className="sm:col-span-2">
                  <Field label="City" error={err("address.city")}>
                    {(p) => <input {...p} {...input("city")} autoComplete="address-level2" required />}
                  </Field>
                </div>
                <div className="sm:col-span-2">
                  <Field label="State" error={err("address.state")}>
                    {(p) => <StateSelect {...p} autoComplete="address-level1" required value={form.state} onChange={(state) => setForm({ ...form, state })} />}
                  </Field>
                </div>
                <div className="sm:col-span-2">
                  <Field label="ZIP code" error={err("address.postal_code") && "Use a 5-digit ZIP code."}>
                    {(p) => <input {...p} {...input("postal_code")} autoComplete="postal-code" inputMode="numeric" required pattern="\d{5}(-\d{4})?" title="5-digit ZIP code" />}
                  </Field>
                </div>
              </div>
            ) : (
              store && (
                <div>
                  {addressLines(store).map((l) => (
                    <p key={l}>{l}</p>
                  ))}
                  <p className="mt-1 text-steel-2">We'll email you when it's ready.</p>
                </div>
              )
            )}
          </Panel>

          <Panel title="Anything else?">
            <div className="grid gap-4">
              <Field label="Your vehicle" hint="We'll double-check the fit before your order leaves.">
                {(p) => <input {...p} className="field" maxLength={160} placeholder="2018 Honda Civic 2.0L" value={vehicle} onChange={(e) => setVehicleText(e.target.value)} />}
              </Field>
              <Field label="Note for us">{(p) => <textarea {...p} {...input("note")} rows={2} maxLength={1000} />}</Field>
              <Check label="Email me once if I don't finish this order" checked={remind} onChange={setRemind} />
            </div>
          </Panel>
        </div>

        <section className="rounded-lg border border-line bg-sheet p-5 lg:sticky lg:top-4" aria-label="Your order">
          <ErrorNote error={quoteError} />
          {!quote ? (
            !quoteError && <Loading />
          ) : (
            <>
              <ul className="mb-4 space-y-2 border-b border-line pb-4">
                {quote.lines.map((l) => (
                  <li key={l.part_id} className="flex justify-between gap-3">
                    <span>
                      {l.quantity} × {l.name ?? "Unavailable part"}
                    </span>
                    <span className="num text-lg">{money((l.price_cents ?? 0) * l.quantity)}</span>
                  </li>
                ))}
              </ul>
              <div className={isPlaceholderData ? "opacity-50" : ""}>
                <Totals quote={quote} method={method} estimate={method === "ship" && !form.state} />
              </div>
              <div className="mt-4 space-y-3">
                {blocked && (
                  <p className="rounded-md bg-hold-wash px-3 py-2 text-hold">
                    {quote.lines.some((l) => l.problem === "pickup_only") ? "Something in your cart can only be picked up. Choose store pickup, or " : "Something in your cart changed. "}
                    <Link to="/cart" className="underline">
                      review your cart
                    </Link>
                    .
                  </p>
                )}
                <ErrorNote error={submit.error} />
                <Button type="submit" variant="primary" className="w-full text-lg" busy={submit.isPending || submit.isSuccess} disabled={blocked || isPlaceholderData}>
                  Continue to payment
                </Button>
                <p className="text-[15px] text-steel-2">
                  We hold your parts for 30 minutes while you pay. By ordering you agree to our{" "}
                  <Link to="/policies" className="text-link">
                    policies
                  </Link>
                  .
                </p>
              </div>
            </>
          )}
        </section>
      </div>
    </form>
  );
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-lg border border-line bg-sheet p-5">
      <h2 className="mb-4 font-display text-2xl font-semibold">{title}</h2>
      {children}
    </section>
  );
}
