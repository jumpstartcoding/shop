import { useMutation, useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Button, ErrorNote, Modal } from "../components/ui";
import { api } from "../lib/api";
import { type Vehicle, setVehicle, useVehicle, vehicleLabel } from "../lib/vehicle";

function useChoices<T>(query: Record<string, string | number | undefined>, enabled: boolean) {
  const { data } = useQuery({
    queryKey: ["vehicles", query],
    queryFn: () => api.get<T[]>("/public/catalog/vehicles", query),
    enabled,
    staleTime: 5 * 60_000,
  });
  return data ?? [];
}

/** Year, make, model, engine. Lists only vehicles the store has parts for. */
export function VehicleForm({ onDone, dark }: { onDone: (v: Vehicle) => void; dark?: boolean }) {
  const [year, setYear] = useState("");
  const [make, setMake] = useState("");
  const [model, setModel] = useState("");
  const [engine, setEngine] = useState("");
  const [vin, setVin] = useState<string | null>(null);
  const years = useChoices<number>({}, true);
  const makes = useChoices<string>({ year }, year !== "");
  const models = useChoices<string>({ year, make }, make !== "");
  const engines = useChoices<string>({ year, make, model }, model !== "");

  const decode = useMutation({
    mutationFn: (number: string) =>
      api.get<{ year: number | null; make: string | null; model: string | null; engine: string | null }>(`/public/vin/${encodeURIComponent(number.trim())}`),
    onSuccess: (v) => {
      // vPIC words engines its own way ("2.0L 4-cyl"); keep just the size, which is how parts are listed.
      const size = v.engine?.match(/^\d+\.\dL/)?.[0];
      if (v.year && v.make && v.model) onDone({ year: v.year, make: v.make, model: v.model, engine: size });
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (vin !== null) decode.mutate(vin);
    else onDone({ year: Number(year), make, model, engine: engine || undefined });
  };
  const label = `block text-[15px] font-medium ${dark ? "text-white/80" : "text-steel-2"}`;

  return (
    <form onSubmit={submit} className="space-y-3">
      {vin === null ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <label className={label}>
            Year
            <select
              className="field mt-1"
              value={year}
              onChange={(e) => {
                setYear(e.target.value);
                setMake("");
                setModel("");
                setEngine("");
              }}
            >
              <option value="">Choose</option>
              {years.map((y) => (
                <option key={y}>{y}</option>
              ))}
            </select>
          </label>
          <label className={label}>
            Make
            <select
              className="field mt-1"
              value={make}
              disabled={!year}
              onChange={(e) => {
                setMake(e.target.value);
                setModel("");
                setEngine("");
              }}
            >
              <option value="">Choose</option>
              {makes.map((m) => (
                <option key={m}>{m}</option>
              ))}
            </select>
          </label>
          <label className={label}>
            Model
            <select
              className="field mt-1"
              value={model}
              disabled={!make}
              onChange={(e) => {
                setModel(e.target.value);
                setEngine("");
              }}
            >
              <option value="">Choose</option>
              {models.map((m) => (
                <option key={m}>{m}</option>
              ))}
            </select>
          </label>
          <label className={label}>
            Engine, if you know it
            <select className="field mt-1" value={engine} disabled={engines.length === 0} onChange={(e) => setEngine(e.target.value)}>
              <option value="">Not sure</option>
              {engines.map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
        </div>
      ) : (
        <label className={label}>
          VIN (17 characters, on your dashboard or registration)
          <input
            className="field num mt-1 text-xl tracking-wider uppercase"
            maxLength={17}
            autoComplete="off"
            autoCapitalize="characters"
            value={vin}
            onChange={(e) => setVin(e.target.value)}
          />
        </label>
      )}
      <ErrorNote error={decode.error} />
      {decode.data && !decode.data.model && <ErrorNote error="That VIN didn't name a model. Pick your vehicle from the lists instead." />}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Button type="submit" variant="primary" busy={decode.isPending} disabled={vin === null ? !model : vin.trim().length !== 17}>
          Show parts that fit
        </Button>
        <button
          type="button"
          className={`min-h-11 underline underline-offset-4 ${dark ? "text-white" : ""}`}
          onClick={() => setVin(vin === null ? "" : null)}
        >
          {vin === null ? "Use my VIN instead" : "Pick from lists instead"}
        </button>
      </div>
    </form>
  );
}

/** The chosen vehicle, shown like a plate, on every page. */
export function VehicleButton() {
  const vehicle = useVehicle();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className="group flex min-h-11 items-center gap-2 py-1.5">
        {vehicle ? (
          <span className="num rounded border-2 border-safety px-2.5 text-lg leading-7 font-semibold text-safety group-hover:bg-safety group-hover:text-steel">
            {vehicleLabel(vehicle)}
          </span>
        ) : (
          <span className="underline decoration-safety decoration-2 underline-offset-4">Choose your vehicle</span>
        )}
      </button>
      {open && (
        <Modal title="Your vehicle" onClose={() => setOpen(false)}>
          {vehicle && (
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-md bg-concrete px-4 py-3">
              <p>
                Shopping for <strong>{vehicleLabel(vehicle)}</strong>
              </p>
              <Button
                onClick={() => {
                  setVehicle(null);
                  setOpen(false);
                }}
              >
                Clear
              </Button>
            </div>
          )}
          <VehicleForm
            onDone={(v) => {
              setVehicle(v);
              setOpen(false);
              navigate("/shop");
            }}
          />
        </Modal>
      )}
    </>
  );
}
