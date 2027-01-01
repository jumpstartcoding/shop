import { Link } from "react-router-dom";
import { conditionLabel, money } from "../lib/format";
import type { PartCard } from "../lib/types";

export function Price({ part, large }: { part: Pick<PartCard, "price_cents" | "compare_at_cents">; large?: boolean }) {
  return (
    <p className="num flex items-baseline gap-2">
      <span className={`font-bold ${large ? "text-5xl" : "text-2xl"}`}>{money(part.price_cents)}</span>
      {part.compare_at_cents && (
        <span className={`text-steel-2 line-through ${large ? "text-2xl" : "text-lg"}`}>
          <span className="sr-only">was </span>
          {money(part.compare_at_cents)}
        </span>
      )}
    </p>
  );
}

export function stockWords(available: number): { text: string; className: string } {
  if (available <= 0) return { text: "Sold out", className: "text-signal" };
  if (available <= 3) return { text: `Only ${available} left`, className: "text-hold" };
  return { text: "In stock", className: "text-go" };
}

export function PartTile({ part }: { part: PartCard }) {
  const stock = stockWords(part.available);
  return (
    <li className="group relative flex overflow-hidden min-[520px]:flex-col rounded-lg border border-line bg-sheet transition-colors hover:border-steel">
      <div className="w-32 shrink-0 overflow-hidden bg-concrete min-[520px]:aspect-4/3 min-[520px]:w-auto">
        {part.thumb_url ? (
          <img src={part.thumb_url} alt="" loading="lazy" className="h-full min-h-32 w-full object-cover transition-transform duration-300 group-hover:scale-[1.03]" />
        ) : (
          <span className="grid size-full place-items-center text-center text-steel-2">No photo yet</span>
        )}
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-1 p-3 min-[520px]:p-4">
        <p className="text-[15px] text-steel-2">{[part.brand, part.part_number].filter(Boolean).join(" · ") || part.sku}</p>
        <h3 className="text-lg leading-snug font-semibold">
          <Link to={`/parts/${part.slug}`} className="after:absolute after:inset-0">
            {part.name}
          </Link>
        </h3>
        <p className="text-[15px]">{conditionLabel(part.condition, part.grade)}</p>
        <div className="mt-auto flex flex-wrap items-end justify-between gap-x-2 pt-2">
          <Price part={part} />
          <span className={`text-[15px] font-semibold ${stock.className}`}>{stock.text}</span>
        </div>
      </div>
    </li>
  );
}

export function PartGrid({ parts }: { parts: PartCard[] }) {
  return (
    <ul className="grid gap-3 min-[520px]:grid-cols-2 lg:grid-cols-4">
      {parts.map((p) => (
        <PartTile key={p.id} part={p} />
      ))}
    </ul>
  );
}
