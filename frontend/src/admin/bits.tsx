import { useEffect, useState } from "react";
import { Button } from "../components/ui";
import { toCents } from "../lib/format";

export function SearchField({ value, placeholder, onSearch }: { value: string; placeholder: string; onSearch: (v: string) => void }) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  return (
    <form
      role="search"
      className="flex min-w-0 gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        onSearch(text.trim());
      }}
    >
      <input type="search" aria-label="Search" placeholder={placeholder} className="field w-72 min-w-0" value={text} onChange={(e) => setText(e.target.value)} />
      <Button type="submit">Search</Button>
    </form>
  );
}

export function Tabs({ tabs, current, onChange }: { tabs: [string, string, number?][]; current: string; onChange: (id: string) => void }) {
  return (
    <div className="mb-4 flex gap-1 overflow-x-auto border-b border-line" role="group" aria-label="Show">
      {tabs.map(([id, label, n]) => (
        <button
          key={id}
          type="button"
          aria-pressed={id === current}
          onClick={() => onChange(id)}
          className={`min-h-11 shrink-0 border-b-4 px-3 ${id === current ? "border-safety font-semibold" : "border-transparent text-steel-2 hover:border-line"}`}
        >
          {label}
          {!!n && <span className="num ml-1.5 rounded bg-steel px-1.5 text-[16px] text-white">{n}</span>}
        </button>
      ))}
    </div>
  );
}

/** A dollar amount. Reports cents, or null while the text isn't a valid amount. */
export function MoneyInput({ cents, onCents, ...rest }: { cents: number | null; onCents: (c: number | null) => void; id?: string; required?: boolean; "aria-label"?: string }) {
  const show = (c: number | null) => (c === null ? "" : (c / 100).toFixed(2));
  const [text, setText] = useState(show(cents));
  useEffect(() => {
    if (toCents(text) !== cents) setText(show(cents));
    // Only follow changes made elsewhere, not the person's own typing.
  }, [cents]);
  return (
    <div className="relative">
      <span className="pointer-events-none absolute inset-y-0 left-3 flex items-center text-steel-2">$</span>
      <input
        {...rest}
        inputMode="decimal"
        className="field pl-7"
        value={text}
        pattern="[0-9,]*(\.[0-9]{0,2})?"
        title="Dollars and cents, like 24.99"
        onChange={(e) => {
          setText(e.target.value);
          onCents(toCents(e.target.value));
        }}
      />
    </div>
  );
}
