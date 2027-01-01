import { beforeEach, describe, expect, it } from "vitest";
import { periods } from "../admin/Reports";
import { byWeek, niceTop } from "../components/SalesChart";
import { addressLines, hoursLines } from "../store/StoreLayout";
import { addToCart, clearCart, countItems, readCart, setQuantity } from "./cart";
import { toCents } from "./format";
import type { Fitment, PublicStore } from "./types";
import { checkFit } from "./vehicle";

const fit = (f: Partial<Fitment>): Fitment => ({ year_from: 2015, year_to: 2018, make: "Honda", model: "Civic", engine: null, notes: null, ...f });
const civic = { year: 2016, make: "honda", model: "CIVIC" };

describe("does it fit?", () => {
  const check = (fitments: Fitment[], v: typeof civic & { engine?: string }, universal = false) => checkFit({ universal, fitments }, v);
  it("compares years, makes, and models loosely", () => {
    expect(check([fit({})], civic)).toBe("yes");
    expect(check([fit({})], { ...civic, year: 2019 })).toBe("no");
    expect(check([fit({ make: "Ford", model: "F-150" })], { year: 2016, make: "Ford", model: "F150" })).toBe("yes");
  });
  it("is honest about engines", () => {
    const parts = [fit({ engine: "2.0L" })];
    expect(check(parts, { ...civic, engine: "2.0L" })).toBe("yes");
    expect(check(parts, { ...civic, engine: "1.5L" })).toBe("no");
    expect(check(parts, civic)).toBe("engine");
  });
  it("handles universal parts and missing facts", () => {
    expect(check([], civic, true)).toBe("universal");
    expect(check([], civic)).toBe("unknown");
    expect(checkFit({ universal: false, fitments: [fit({})] }, null)).toBe("unknown");
  });
});

describe("cart", () => {
  beforeEach(() => {
    localStorage.clear();
    clearCart();
  });
  it("adds, caps, and removes", () => {
    addToCart(1);
    addToCart(1, 2);
    addToCart(2, 500);
    expect(readCart()).toEqual([{ part_id: 1, quantity: 3 }, { part_id: 2, quantity: 99 }]);
    setQuantity(2, 0);
    expect(countItems(readCart())).toBe(3);
  });
  it("ignores damaged data", () => {
    for (const bad of ["{", '{"a":1}', '[{"part_id":"x"}]', '[{"part_id":1,"quantity":-2}]']) {
      localStorage.setItem("cart", bad);
      expect(readCart()).toEqual([]);
    }
  });
});

it("reads money", () => {
  expect(toCents("$1,234.5")).toBe(123450);
  expect(toCents("19.99")).toBe(1999);
  expect(toCents("1.999")).toBeNull();
  expect(toCents("abc")).toBeNull();
});

it("groups opening hours", () => {
  const day = { open: "08:00", close: "17:30" };
  const hours = { mon: day, tue: day, wed: day, thu: day, fri: day, sat: { open: "09:00", close: "12:00" } } as unknown as PublicStore["hours"];
  expect(hoursLines(hours).map(([d]) => d)).toEqual(["Mon–Fri", "Sat", "Sun"]);
  expect(hoursLines({})).toEqual([]);
});

it("skips blank address lines", () => {
  const s = { address_line1: "1 Main St", address_line2: null, city: "Austin", state: "TX", postal_code: "78701" } as PublicStore;
  expect(addressLines(s)).toEqual(["1 Main St", "Austin, TX 78701"]);
  expect(addressLines({ address_line1: null, address_line2: null, city: null, state: null, postal_code: null } as PublicStore)).toEqual([]);
});

it("names report periods", () => {
  const p = periods(new Date(2027, 0, 15));
  expect(p["Last month"]).toEqual({ start: "2026-12-01", end: "2026-12-31" });
  expect(p["This year"].start).toBe("2027-01-01");
});

it("scales the sales chart", () => {
  expect([0, 1, 4200, 10000, 10001].map(niceTop)).toEqual([10000, 1, 5000, 10000, 20000]);
  const days = Array.from({ length: 9 }, (_, i) => ({ date: `2027-01-0${i + 1}`, orders: 1, total_cents: 100 }));
  expect(byWeek(days).map((w) => w.orders)).toEqual([7, 2]);
});
