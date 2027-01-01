import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { Link, Outlet, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { countItems, useCart } from "../lib/cart";
import { hour, money, phoneHref } from "../lib/format";
import type { PublicStore } from "../lib/types";
import { VehicleButton } from "./VehiclePicker";

export function useStore() {
  return useQuery({ queryKey: ["store"], queryFn: () => api.get<PublicStore>("/public/store"), staleTime: 5 * 60_000 }).data;
}

export function StoreLayout() {
  const store = useStore();
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0); // returns a promise in newer browsers, so it must not be the effect's result
  }, [pathname]);

  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-safety focus:p-3">
        Skip to the page
      </a>
      <Notice store={store} />
      <header className="bg-steel text-white">
        <div className="wrap flex flex-wrap items-center gap-x-5 gap-y-3 py-3">
          <Link to="/" className="mr-auto flex min-h-11 items-center gap-3 font-display text-2xl leading-none font-bold md:mr-0">
            {store?.logo_url ? <img src={store.logo_url} alt={store.name} className="h-10" /> : (store?.name ?? "\u00a0")}
          </Link>
          <SearchBox className="order-last w-full md:order-none md:w-auto md:flex-1" />
          <nav aria-label="Store" className="flex items-center gap-1">
            <Link to="/find-orders" className="hidden min-h-11 items-center rounded px-3 hover:bg-white/10 sm:flex">
              Track an order
            </Link>
            <CartLink />
          </nav>
        </div>
        <div className="border-t border-white/10">
          <div className="wrap flex min-h-12 flex-wrap items-center justify-between gap-x-6">
            <nav aria-label="Shop" className="flex gap-5 text-[16px]">
              <Link to="/shop" className="py-3 hover:text-safety">
                All parts
              </Link>
              <Link to="/shop?condition=used" className="py-3 hover:text-safety">
                Used parts
              </Link>
              <Link to="/contact" className="py-3 hover:text-safety">
                Ask us
              </Link>
            </nav>
            <VehicleButton />
          </div>
        </div>
      </header>
      <main id="main" className="flex-1">
        <Outlet />
      </main>
      {store && <Footer store={store} />}
    </div>
  );
}

function Notice({ store }: { store?: PublicStore }) {
  if (!store) return null;
  const text = store.test_mode
    ? "Test store: payments are not real."
    : store.ship_free_over_cents !== null
      ? `Free shipping on orders over ${money(store.ship_free_over_cents).replace(".00", "")}`
      : null;
  return text ? <p className="bg-safety px-4 py-1.5 text-center text-[15px] font-semibold">{text}</p> : null;
}

function SearchBox({ className }: { className: string }) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [params] = useSearchParams();
  const current = pathname === "/shop" ? (params.get("q") ?? "") : "";
  const [q, setQ] = useState(current);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => setQ(current), [current]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    input.current?.blur();
    navigate(q.trim() ? `/shop?q=${encodeURIComponent(q.trim())}` : "/shop");
  };
  return (
    <form role="search" onSubmit={submit} className={`flex ${className}`}>
      <input
        ref={input}
        type="search"
        aria-label="Search parts"
        placeholder="Part name or number"
        className="min-h-12 w-full min-w-0 rounded-l-md border-0 bg-white px-4 text-steel placeholder:text-steel-3"
        value={q}
        onChange={(e) => setQ(e.target.value)}
      />
      <button type="submit" className="min-h-12 rounded-r-md bg-safety px-5 font-semibold text-steel hover:bg-[#ffd21f]">
        Search
      </button>
    </form>
  );
}

function CartLink() {
  const n = countItems(useCart());
  return (
    <Link to="/cart" className="flex min-h-11 items-center gap-2 rounded px-3 font-semibold hover:bg-white/10">
      <svg viewBox="0 0 24 24" className="size-6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        <path d="M3 4h2l2.4 11h10.2L20 8H6.2" />
        <circle cx="9" cy="19.5" r="1.2" />
        <circle cx="16" cy="19.5" r="1.2" />
      </svg>
      Cart
      <span className={`num min-w-6 rounded px-1.5 text-center text-lg leading-6 ${n ? "bg-safety text-steel" : "bg-white/15"}`} aria-label={`${n} items`}>
        {n}
      </span>
    </Link>
  );
}

const DAYS = [
  ["mon", "Mon"], ["tue", "Tue"], ["wed", "Wed"], ["thu", "Thu"], ["fri", "Fri"], ["sat", "Sat"], ["sun", "Sun"],
] as const;

/** Joins days with the same hours: "Mon–Fri 8 AM to 6 PM". */
export function hoursLines(hours: PublicStore["hours"]): [string, string][] {
  const out: { from: string; to: string; text: string }[] = [];
  for (const [key, label] of DAYS) {
    const h = hours[key];
    const text = h ? `${hour(h.open)} to ${hour(h.close)}` : "Closed";
    const last = out.at(-1);
    if (last?.text === text) last.to = label;
    else out.push({ from: label, to: label, text });
  }
  return out.some((l) => l.text !== "Closed") ? out.map((l) => [l.from === l.to ? l.from : `${l.from}–${l.to}`, l.text]) : [];
}

export function addressLines(s: PublicStore): string[] {
  const city = [s.city, s.state].filter(Boolean).join(", ");
  return [s.address_line1, s.address_line2, [city, s.postal_code].filter(Boolean).join(" ")].filter((x): x is string => Boolean(x));
}

function Footer({ store }: { store: PublicStore }) {
  const link = "block py-1.5 text-white/80 hover:text-white";
  return (
    <footer className="mt-16 bg-steel text-white">
      <div className="wrap grid gap-8 py-10 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <p className="font-display text-xl font-bold">{store.name}</p>
          {addressLines(store).map((l) => (
            <p key={l} className="text-white/80">
              {l}
            </p>
          ))}
          {store.phone && (
            <a href={phoneHref(store.phone)} className={link}>
              {store.phone}
            </a>
          )}
        </div>
        <div>
          {hoursLines(store.hours).length > 0 && <p className="font-semibold">Hours</p>}
          {hoursLines(store.hours).map(([day, text]) => (
            <p key={day} className="flex gap-3 text-white/80">
              <span className="w-20">{day}</span>
              {text}
            </p>
          ))}
        </div>
        <nav aria-label="Help">
          <p className="font-semibold">Help</p>
          <Link to="/find-orders" className={link}>
            Track an order
          </Link>
          <Link to="/policies#returns" className={link}>
            Returns
          </Link>
          <Link to="/policies#shipping" className={link}>
            Shipping
          </Link>
          <Link to="/contact" className={link}>
            Contact us
          </Link>
        </nav>
        <nav aria-label="Company">
          <p className="font-semibold">Company</p>
          <Link to="/about" className={link}>
            About us
          </Link>
          <Link to="/policies#privacy" className={link}>
            Privacy
          </Link>
          {store.terms_text && (
            <Link to="/policies#terms" className={link}>
              Terms
            </Link>
          )}
          <Link to="/admin" className={link}>
            Staff sign in
          </Link>
        </nav>
      </div>
    </footer>
  );
}
