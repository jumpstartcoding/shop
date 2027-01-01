import { STATES } from "../lib/usa";

export function StateSelect({ value, onChange, ...rest }: { id?: string; value: string; onChange: (v: string) => void; autoComplete?: string; required?: boolean }) {
  return (
    <select {...rest} className="field" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">Choose</option>
      {STATES.map(([code, name]) => (
        <option key={code} value={code}>
          {name}
        </option>
      ))}
    </select>
  );
}
