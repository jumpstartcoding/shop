import { persisted } from "./persist";
import type { Fitment } from "./types";

export type Vehicle = { year: number; make: string; model: string; engine?: string };

const isVehicle = (v: unknown): v is Vehicle | null => {
  const x = v as Vehicle | null;
  return x === null || (typeof x === "object" && Number.isInteger(x.year) && Boolean(x.make) && Boolean(x.model));
};
const store = persisted<Vehicle | null>("vehicle", null, isVehicle);

export const useVehicle = store.use;
export const setVehicle = store.write;
export const vehicleLabel = (v: Vehicle) => [v.year, v.make, v.model, v.engine].filter(Boolean).join(" ");

const key = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, "");

/** Does the part fit? "engine" means the model fits but only with a certain engine. */
export function checkFit(part: { universal: boolean; fitments: Fitment[] }, v: Vehicle | null) {
  if (part.universal) return "universal" as const;
  if (!v || part.fitments.length === 0) return "unknown" as const;
  const same = part.fitments.filter(
    (f) => f.year_from <= v.year && v.year <= f.year_to && key(f.make) === key(v.make) && key(f.model) === key(v.model),
  );
  if (same.length === 0) return "no" as const;
  if (same.some((f) => !f.engine || (v.engine && key(f.engine) === key(v.engine)))) return "yes" as const;
  return v.engine ? ("no" as const) : ("engine" as const);
}
