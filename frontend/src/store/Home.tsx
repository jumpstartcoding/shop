import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { Loading, useTitle } from "../components/ui";
import { api } from "../lib/api";
import { money, plural } from "../lib/format";
import type { HomeData, PublicStore } from "../lib/types";
import { setVehicle, useVehicle, vehicleLabel } from "../lib/vehicle";
import { PartGrid } from "./PartCard";
import { useStore } from "./StoreLayout";
import { VehicleForm } from "./VehiclePicker";

export function Home() {
  const store = useStore();
  const vehicle = useVehicle();
  const navigate = useNavigate();
  const { data } = useQuery({ queryKey: ["home"], queryFn: () => api.get<HomeData>("/public/catalog/home") });
  useTitle(store && `${store.name}: new and used auto parts`);

  return (
    <>
      <section className="bg-steel text-white">
        <div className="wrap grid items-center gap-8 pt-10 pb-14 lg:grid-cols-[1.1fr_1fr] lg:gap-14 lg:py-16">
          <div>
            <h1 className="max-w-[14ch] font-display text-5xl leading-[0.98] font-bold sm:text-7xl">{store?.tagline ?? "The right part for your car."}</h1>
            <p className="mt-5 max-w-[46ch] text-lg text-white/80">
              Tell us what you drive and we'll only show parts that fit it. Or search by the number on your old part.
            </p>
          </div>
          <div className="rounded-xl border-2 border-safety bg-white/5 p-5 sm:p-6">
            {vehicle && (
              <p className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-white/15 pb-4">
                <span className="num text-2xl font-semibold text-safety">{vehicleLabel(vehicle)}</span>
                <Link to="/shop" className="font-semibold underline underline-offset-4">
                  Shop parts that fit
                </Link>
              </p>
            )}
            <h2 className="mb-3 font-display text-2xl font-semibold">{vehicle ? "Shopping for a different one?" : "What do you drive?"}</h2>
            <VehicleForm
              dark
              onDone={(v) => {
                setVehicle(v);
                navigate("/shop");
              }}
            />
          </div>
        </div>
      </section>
      {store && <Promises store={store} />}
      {!data ? (
        <Loading />
      ) : (
        <div className="wrap space-y-12 pt-10">
          {data.categories.length > 0 && (
            <section>
              <h2 className="mb-4 font-display text-3xl font-bold">Shop by part</h2>
              <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
                {data.categories.map((c) => (
                  <li key={c.slug}>
                    <Link to={`/shop?category=${c.slug}`} className="flex h-full min-h-20 items-center gap-3 rounded-lg border border-line bg-sheet p-3 hover:border-steel">
                      {c.thumb_url && <img src={c.thumb_url} alt="" loading="lazy" className="hidden size-14 shrink-0 rounded object-cover min-[420px]:block" />}
                      <span className="min-w-0">
                        <span className="block leading-tight font-semibold">{c.name}</span>
                        <span className="text-[15px] text-steel-2">{plural(c.count, "part")}</span>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {data.newest.length > 0 && (
            <section>
              <div className="mb-4 flex items-end justify-between gap-4">
                <h2 className="font-display text-3xl font-bold">Just added</h2>
                <Link to="/shop?sort=newest" className="text-link min-h-11 content-center">
                  See all
                </Link>
              </div>
              <PartGrid parts={data.newest} />
            </section>
          )}
        </div>
      )}
    </>
  );
}

function Promises({ store }: { store: PublicStore }) {
  const items: [string, string][] = [
    ["Checked against your vehicle", "Every part lists the exact years, models, and engines it fits."],
    [
      store.return_window_days ? `${store.return_window_days}-day returns` : "Inspected before it ships",
      store.return_window_days ? "Doesn't fit? Start a return from your order page." : "Used parts are graded, so you know what to expect.",
    ],
    [
      store.ship_free_over_cents !== null ? `Free shipping over ${money(store.ship_free_over_cents).replace(".00", "")}` : `${money(store.ship_flat_cents)} flat shipping`,
      store.pickup_enabled && store.city ? `Or pick it up in ${store.city} for free.` : "To all 50 states, with tracking.",
    ],
  ];
  return (
    <section className="border-b border-line bg-sheet" aria-label="Why buy here">
      <ul className="wrap grid gap-x-10 gap-y-4 py-6 sm:grid-cols-3">
        {items.map(([title, text]) => (
          <li key={title} className="border-l-4 border-safety pl-4">
            <p className="font-semibold">{title}</p>
            <p className="text-[16px] text-steel-2">{text}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
