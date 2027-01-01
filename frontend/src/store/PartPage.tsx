import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Button, ErrorNote, LinkButton, Loading, useTitle } from "../components/ui";
import { ApiError, api } from "../lib/api";
import { addToCart, readCart } from "../lib/cart";
import { conditionLabel, money } from "../lib/format";
import type { PartDetail } from "../lib/types";
import { checkFit, useVehicle, vehicleLabel } from "../lib/vehicle";
import { PartGrid, Price, stockWords } from "./PartCard";
import { useStore } from "./StoreLayout";
import { VehicleButton } from "./VehiclePicker";

export function PartPage() {
  const { slug = "" } = useParams();
  const { data: part, error } = useQuery({ queryKey: ["part", slug], queryFn: () => api.get<PartDetail>(`/public/catalog/parts/${slug}`) });
  const store = useStore();
  useTitle(part && store && `${part.name} | ${store.name}`);
  if (error instanceof ApiError && error.status === 404) {
    return (
      <div className="wrap py-16">
        <h1 className="font-display text-4xl font-bold">That part isn't for sale anymore</h1>
        <p className="mt-2 mb-5">We may have another one, or something that replaces it.</p>
        <LinkButton to="/shop" variant="primary">
          Search parts
        </LinkButton>
      </div>
    );
  }
  if (error) return <div className="wrap py-10"><ErrorNote error={error} /></div>;
  if (!part) return <Loading />;
  return (
    <div className="wrap py-6">
      <nav aria-label="You are here" className="mb-4 text-[16px] text-steel-2">
        <Link to="/shop" className="text-link">
          All parts
        </Link>
        {part.category && (
          <>
            {" / "}
            <Link to={`/shop?category=${part.category.slug}`} className="text-link">
              {part.category.name}
            </Link>
          </>
        )}
      </nav>
      <div className="grid gap-8 lg:grid-cols-[1.15fr_1fr] lg:gap-12">
        <Gallery key={`photos-${part.id}`} part={part} />
        <Buy key={`buy-${part.id}`} part={part} />
      </div>
      <Details part={part} />
      {part.related.length > 0 && (
        <section className="mt-12">
          <h2 className="mb-4 font-display text-3xl font-bold">More {part.category?.name.toLowerCase()}</h2>
          <PartGrid parts={part.related} />
        </section>
      )}
    </div>
  );
}

function Gallery({ part }: { part: PartDetail }) {
  const [n, setN] = useState(0);
  const photo = part.photos[n];
  return (
    <div className="min-w-0">
      <div className="aspect-4/3 overflow-hidden rounded-lg border border-line bg-sheet">
        {photo ? (
          <a href={photo.url} target="_blank" rel="noopener" aria-label="Open the full-size photo">
            <img src={photo.url} alt={part.name} className="size-full object-contain" />
          </a>
        ) : (
          <span className="grid size-full place-items-center text-steel-2">No photo yet. Ask us for one.</span>
        )}
      </div>
      {part.photos.length > 1 && (
        <ul className="mt-3 flex flex-wrap gap-2">
          {part.photos.map((p, i) => (
            <li key={p.url}>
              <button
                type="button"
                aria-label={`Photo ${i + 1}`}
                aria-current={i === n}
                onClick={() => setN(i)}
                className={`size-18 overflow-hidden rounded border-2 ${i === n ? "border-steel" : "border-line"}`}
              >
                <img src={p.thumb_url} alt="" className="size-full object-cover" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function FitBanner({ part }: { part: PartDetail }) {
  const vehicle = useVehicle();
  const fit = checkFit(part, vehicle);
  const name = vehicle && vehicleLabel(vehicle);
  if (fit === "universal") return <p className="rounded-md bg-go-wash px-4 py-3 font-semibold text-go">Works with any vehicle</p>;
  if (fit === "yes") return <p className="rounded-md bg-go-wash px-4 py-3 font-semibold text-go">Fits your {name}</p>;
  if (fit === "no")
    return (
      <p className="rounded-md bg-signal-wash px-4 py-3 text-signal">
        <strong>Not listed for your {name}.</strong> Check the vehicles below before you order.
      </p>
    );
  if (fit === "engine")
    return (
      <p className="rounded-md bg-hold-wash px-4 py-3 text-hold">
        <strong>Fits some {name} engines.</strong> Check yours in the list below.
      </p>
    );
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-4 rounded-md bg-steel px-4 py-2 text-white">
      <span className="font-semibold">Does it fit?</span>
      <VehicleButton />
    </div>
  );
}

function Buy({ part }: { part: PartDetail }) {
  const navigate = useNavigate();
  const [quantity, setQuantity] = useState(1);
  const [added, setAdded] = useState(false);
  const stock = stockWords(part.available);
  const most = Math.min(part.available, 10);
  return (
    <div className="space-y-5">
      <div>
        <p className="text-steel-2">{[part.brand, part.part_number && `No. ${part.part_number}`].filter(Boolean).join(" · ")}</p>
        <h1 className="mt-1 font-display text-4xl leading-tight font-bold break-words sm:text-5xl">{part.name}</h1>
        <p className="mt-2 font-medium">{conditionLabel(part.condition, part.grade)}</p>
        {part.condition_note && <p className="text-steel-2">{part.condition_note}</p>}
      </div>
      <FitBanner part={part} />
      <div>
        <Price part={part} large />
        {part.core_charge_cents > 0 && (
          <p className="mt-1 max-w-[48ch] text-[16px]">
            Plus a {money(part.core_charge_cents)} core deposit. Send us your old part and we refund it.
          </p>
        )}
      </div>
      <p className={`font-semibold ${stock.className}`}>{stock.text}</p>
      {part.available > 0 ? (
        <div className="flex flex-wrap gap-3">
          <label className="flex items-center gap-2">
            <span className="sr-only">Quantity</span>
            <select className="field w-20" value={quantity} onChange={(e) => setQuantity(Number(e.target.value))}>
              {Array.from({ length: most }, (_, i) => (
                <option key={i + 1}>{i + 1}</option>
              ))}
            </select>
          </label>
          <Button
            variant="primary"
            className="min-w-52 flex-1 text-lg sm:flex-none"
            onClick={() => {
              const have = readCart().find((l) => l.part_id === part.id)?.quantity ?? 0;
              addToCart(part.id, part.available < 10 ? Math.min(quantity, part.available - have) : quantity);
              setAdded(true);
            }}
          >
            Add to cart
          </Button>
        </div>
      ) : (
        <LinkButton to={`/contact?about=${encodeURIComponent(`${part.name} (${part.sku})`)}`}>Ask when it's back</LinkButton>
      )}
      <div role="status">
        {added && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-go/30 bg-go-wash px-4 py-3">
            <span className="font-semibold text-go">It's in your cart.</span>
            <Button onClick={() => navigate("/cart")}>Go to cart</Button>
          </div>
        )}
      </div>
      <ul className="list-disc space-y-1 pl-5 text-[16px] marker:text-steel-3">
        <li>{part.pickup_only ? "Store pickup only, because of its size" : "Ships with tracking to all 50 states"}</li>
        {part.warranty_months > 0 && <li>{part.warranty_months}-month warranty</li>}
        <li>
          <Link to="/policies#returns" className="text-link">
            Returns
          </Link>{" "}
          start from your order page, with no phone call
        </li>
      </ul>
    </div>
  );
}

function Details({ part }: { part: PartDetail }) {
  const rows: [string, string | null][] = [
    ["Part number", part.part_number],
    ["Replaces", part.cross_numbers.join(", ") || null],
    ["Our SKU", part.sku],
    ["Condition", conditionLabel(part.condition, part.grade)],
    ["Shipping weight", part.weight_oz ? `${Math.max(0.1, Math.round(part.weight_oz / 1.6) / 10)} lb` : null],
  ];
  return (
    <div className="mt-12 grid gap-8 lg:grid-cols-[1.15fr_1fr] lg:gap-12">
      <div className="min-w-0 space-y-8">
        {part.description && (
          <section>
            <h2 className="mb-2 font-display text-2xl font-bold">About this part</h2>
            <p className="max-w-[65ch] whitespace-pre-wrap">{part.description}</p>
          </section>
        )}
        {part.fitments.length > 0 && (
          <section>
            <h2 className="mb-2 font-display text-2xl font-bold">Fits these vehicles</h2>
            <div className="overflow-x-auto rounded-lg border border-line bg-sheet">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Years</th>
                    <th scope="col">Vehicle</th>
                    <th scope="col">Engine</th>
                  </tr>
                </thead>
                <tbody>
                  {part.fitments.map((f, i) => (
                    <tr key={i}>
                      <td className="num text-lg whitespace-nowrap">{f.year_from === f.year_to ? f.year_from : `${f.year_from}–${f.year_to}`}</td>
                      <td>
                        {f.make} {f.model}
                        {f.notes && <span className="block text-[15px] text-steel-2">{f.notes}</span>}
                      </td>
                      <td>{f.engine ?? "All"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </div>
      <section>
        <h2 className="mb-2 font-display text-2xl font-bold">Details</h2>
        <dl className="divide-y divide-line rounded-lg border border-line bg-sheet">
          {rows
            .filter(([, v]) => v)
            .map(([k, v]) => (
              <div key={k} className="grid grid-cols-[9rem_1fr] gap-3 px-4 py-3">
                <dt className="text-steel-2">{k}</dt>
                <dd className="min-w-0 break-words">{v}</dd>
              </div>
            ))}
        </dl>
      </section>
    </div>
  );
}
