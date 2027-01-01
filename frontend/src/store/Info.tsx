import { useMutation, useQuery } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Button, ErrorNote, Field, LinkButton, Loading, useTitle } from "../components/ui";
import { api, fieldError } from "../lib/api";
import { money, phoneHref } from "../lib/format";
import { useVehicle, vehicleLabel } from "../lib/vehicle";
import { addressLines, hoursLines, useStore } from "./StoreLayout";

function Page({ title, children }: { title: string; children: ReactNode }) {
  useTitle(title);
  return (
    <div className="wrap max-w-3xl py-10">
      <h1 className="mb-5 font-display text-5xl font-bold">{title}</h1>
      {children}
    </div>
  );
}

export function About() {
  const store = useStore();
  if (!store) return <Loading />;
  return (
    <Page title={`About ${store.name}`}>
      <p className="max-w-[65ch] text-lg whitespace-pre-wrap">{store.about_text ?? "We sell new and used auto parts."}</p>
      <div className="mt-6">
        <LinkButton to="/contact">Contact us</LinkButton>
      </div>
    </Page>
  );
}

export function Policies() {
  const store = useStore();
  const { hash } = useLocation();
  const loaded = Boolean(store);
  useEffect(() => {
    if (hash && loaded) document.getElementById(hash.slice(1))?.scrollIntoView();
  }, [hash, loaded]);
  if (!store) return <Loading />;
  const shipping =
    store.shipping_policy ??
    `Standard shipping is ${money(store.ship_flat_cents)}${store.ship_free_over_cents !== null ? `, and free on orders over ${money(store.ship_free_over_cents)}` : ""}. Heavy parts and deliveries to Alaska and Hawaii cost more; your cart shows the price before you pay.`;
  const returns = store.returns_policy ?? `You can ask to return unused parts within ${store.return_window_days} days of delivery, from your order page.`;
  // True of what this site does; a store with its own policy text replaces it in Settings.
  const privacy =
    store.privacy_policy ??
    "We keep your name, contact details, address, and order history so we can send your order and handle returns. Stripe takes your payment, so we never see your card number. We share your address with the carrier that delivers your order, and we don't sell your information. To see or delete what we hold, contact us.";
  const sections: [string, string, string | null][] = [
    ["shipping", "Shipping", shipping],
    ["returns", "Returns", returns],
    ["privacy", "Privacy", privacy],
    ["terms", "Terms", store.terms_text],
  ];
  return (
    <Page title="Policies">
      {sections.map(
        ([id, title, text]) =>
          text && (
            <section key={id} id={id} className="mb-10 scroll-mt-6">
              <h2 className="mb-2 font-display text-3xl font-bold">{title}</h2>
              <p className="max-w-[65ch] whitespace-pre-wrap">{text}</p>
            </section>
          ),
      )}
    </Page>
  );
}

export function Contact() {
  const store = useStore();
  const [params] = useSearchParams();
  const chosen = useVehicle();
  const about = params.get("about");
  const [form, setForm] = useState({
    name: "", email: "", phone: "", vehicle: chosen ? vehicleLabel(chosen) : "", message: about ? `I'm looking for: ${about}\n` : "", website: "",
  });
  const send = useMutation({ mutationFn: () => api.post("/public/contact", form) });
  const input = (k: keyof typeof form) => ({
    className: "field", value: form[k], onChange: (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value }),
  });
  return (
    <Page title="Ask us">
      <div className="grid gap-10 md:grid-cols-[1.4fr_1fr]">
        {send.isSuccess ? (
          <p role="status" className="rounded-md bg-go-wash p-5 font-semibold text-go">
            Thanks, we've got your message. We'll reply to {form.email}.
          </p>
        ) : (
          <form
            className="space-y-4"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              send.mutate();
            }}
          >
            <Field label="Name" error={fieldError(send.error, "name")}>{(p) => <input {...p} {...input("name")} autoComplete="name" required />}</Field>
            <Field label="Email" error={fieldError(send.error, "email")}>{(p) => <input {...p} {...input("email")} type="email" autoComplete="email" required />}</Field>
            <Field label="Phone (optional)">{(p) => <input {...p} {...input("phone")} type="tel" autoComplete="tel" />}</Field>
            <Field label="Your vehicle (optional)">{(p) => <input {...p} {...input("vehicle")} placeholder="2018 Honda Civic 2.0L" />}</Field>
            <Field label="How can we help?" error={fieldError(send.error, "message")}>{(p) => <textarea {...p} {...input("message")} rows={5} maxLength={3000} required />}</Field>
            <input {...input("website")} className="hidden" tabIndex={-1} autoComplete="off" aria-hidden />
            <ErrorNote error={send.error} />
            <Button type="submit" variant="primary" busy={send.isPending}>
              Send message
            </Button>
          </form>
        )}
        {store && (
          <div className="space-y-5">
            {store.phone && (
              <div>
                <h2 className="font-semibold">Call</h2>
                <a href={phoneHref(store.phone)} className="text-link num text-2xl">
                  {store.phone}
                </a>
              </div>
            )}
            {addressLines(store).length > 0 && (
              <div>
                <h2 className="font-semibold">Visit</h2>
                {addressLines(store).map((l) => (
                  <p key={l}>{l}</p>
                ))}
              </div>
            )}
            {hoursLines(store.hours).length > 0 && (
              <div>
                <h2 className="font-semibold">Hours</h2>
                {hoursLines(store.hours).map(([d, t]) => (
                  <p key={d} className="flex gap-3">
                    <span className="w-20">{d}</span> {t}
                  </p>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </Page>
  );
}

export function FindOrders() {
  const [email, setEmail] = useState("");
  const find = useMutation({ mutationFn: () => api.post("/public/orders/find", { email }) });
  return (
    <Page title="Track an order">
      {find.isSuccess ? (
        <p role="status" className="rounded-md bg-go-wash p-5 text-go">
          <strong>Check your email.</strong> If {email} has orders with us, we've sent links to them.
        </p>
      ) : (
        <form
          className="max-w-md space-y-4"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            find.mutate();
          }}
        >
          <p>Enter the email you ordered with and we'll send you links to your orders. From there you can track, cancel, or return.</p>
          <Field label="Email" error={fieldError(find.error, "email")}>
            {(p) => <input {...p} className="field" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}
          </Field>
          <ErrorNote error={find.error} />
          <Button type="submit" variant="primary" busy={find.isPending}>
            Email me my orders
          </Button>
        </form>
      )}
    </Page>
  );
}

/** Development only: stands in for Stripe's payment page when no Stripe key is set. */
export function DemoPay() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { data, error } = useQuery({ queryKey: ["demo-pay", id], queryFn: () => api.get<{ amount_cents: number; return_url: string }>(`/public/demo-pay/${id}`) });
  const finish = useMutation({
    mutationFn: (paid: boolean) => api.post(`/public/demo-pay/${id}`, { paid }),
    onSuccess: (_, paid) => (paid ? window.location.assign(data!.return_url) : navigate("/cart")),
  });
  return (
    <Page title="Pretend payment">
      <ErrorNote error={error ?? finish.error} />
      {data && (
        <>
          <p className="mb-5">This page stands in for Stripe while the store is in development. Nobody is charged {money(data.amount_cents)}.</p>
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" busy={finish.isPending} onClick={() => finish.mutate(true)}>
              Pay {money(data.amount_cents)}
            </Button>
            <Button onClick={() => finish.mutate(false)}>Go back without paying</Button>
          </div>
        </>
      )}
    </Page>
  );
}
