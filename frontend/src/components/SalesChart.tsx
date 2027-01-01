import { useState } from "react";
import { dayLabel, money, plural } from "../lib/format";
import type { DayTotal } from "../lib/types";

/** Sales per day, or per week when the period is long. One series, so no legend: the heading names it. */
export function SalesChart({ days }: { days: DayTotal[] }) {
  const [at, setAt] = useState<number | null>(null);
  const weekly = days.length > 62;
  const bars = weekly ? byWeek(days) : days;
  const top = niceTop(Math.max(...bars.map((b) => b.total_cents), 0));
  const shown = at === null ? null : bars[at];
  const label = (b: DayTotal) => `${weekly ? "Week of " : ""}${dayLabel(b.date)}`;

  return (
    <figure className="px-4 py-4">
      <div className="relative pl-14">
        {[0, 0.5, 1].map((f) => (
          <div key={f} className="absolute right-0 left-14 border-t border-line" style={{ top: `${(1 - f) * 11}rem` }}>
            <span className="num absolute right-full -translate-y-1/2 pr-2 text-[15px] text-steel-2">{money(top * f).replace(/\.00$/, "")}</span>
          </div>
        ))}
        <div className="relative flex h-44 items-end gap-0.5" onMouseLeave={() => setAt(null)}>
          {bars.map((b, i) => (
            <button
              key={b.date}
              type="button"
              aria-label={`${label(b)}: ${money(b.total_cents)}, ${plural(b.orders, "order")}`}
              className="group flex h-full min-w-0 flex-1 items-end justify-center focus-visible:outline-offset-0"
              onMouseEnter={() => setAt(i)}
              onFocus={() => setAt(i)}
              onBlur={() => setAt(null)}
            >
              <span
                className={`block w-full max-w-6 rounded-t ${at === i ? "bg-steel" : "bg-steel-2"}`}
                style={{ height: `${top ? (b.total_cents / top) * 100 : 0}%`, minHeight: b.total_cents ? 2 : 0 }}
              />
            </button>
          ))}
          {shown && at !== null && (
            <div
              className="pointer-events-none absolute bottom-full z-10 mb-1 rounded-md border border-line bg-sheet px-3 py-2 whitespace-nowrap shadow-lg"
              style={at < bars.length / 2 ? { left: `${(at / bars.length) * 100}%` } : { right: `${((bars.length - 1 - at) / bars.length) * 100}%` }}
            >
              <p className="num text-xl font-bold">{money(shown.total_cents)}</p>
              <p className="text-[15px] text-steel-2">
                {label(shown)}, {plural(shown.orders, "order")}
              </p>
            </div>
          )}
        </div>
        <div className="mt-1 flex justify-between text-[15px] text-steel-2">
          <span>{dayLabel(bars[0].date)}</span>
          <span>{dayLabel(bars[bars.length - 1].date)}</span>
        </div>
      </div>
      <details className="mt-3">
        <summary className="inline-block min-h-10 cursor-pointer content-center text-[16px] underline underline-offset-4">Show as a table</summary>
        <div className="max-h-72 overflow-y-auto">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">{weekly ? "Week of" : "Day"}</th>
                <th scope="col" className="text-right">Orders</th>
                <th scope="col" className="text-right">Sales</th>
              </tr>
            </thead>
            <tbody>
              {[...bars].reverse().map((b) => (
                <tr key={b.date}>
                  <td>{dayLabel(b.date)}</td>
                  <td className="num text-right text-lg">{b.orders}</td>
                  <td className="num text-right text-lg">{money(b.total_cents)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}

export function byWeek(days: DayTotal[]): DayTotal[] {
  const out: DayTotal[] = [];
  days.forEach((d, i) => {
    if (i % 7 === 0) out.push({ ...d });
    else {
      const last = out[out.length - 1];
      last.orders += d.orders;
      last.total_cents += d.total_cents;
    }
  });
  return out;
}

/** The first round amount at or above the tallest bar: 1, 2, or 5 times a power of ten. */
export function niceTop(cents: number): number {
  if (cents <= 0) return 10_000;
  const power = 10 ** Math.floor(Math.log10(cents));
  return [1, 2, 5, 10].map((m) => m * power).find((v) => v >= cents)!;
}
