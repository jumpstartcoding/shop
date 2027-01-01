import { useMutation, useQuery } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useState } from "react";
import { StateSelect } from "../components/StateSelect";
import { Badge, Button, Check, ErrorNote, Field, Loading, Modal, PageHeader, Sheet, useTitle } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { dateTime, sentence } from "../lib/format";
import { shrinkPhoto } from "../lib/photos";
import type { Hours } from "../lib/types";
import { MoneyInput } from "./bits";

type Settings = {
  name: string; tagline: string | null; phone: string | null; email: string | null; address_line1: string | null; address_line2: string | null;
  city: string | null; state: string | null; postal_code: string | null; timezone: string; hours: Hours; about_text: string | null;
  shipping_policy: string | null; returns_policy: string | null; privacy_policy: string | null; terms_text: string | null; return_window_days: number;
  tax_mode: string; tax_rate: string; tax_state: string | null; tax_shipping: boolean;
  ship_flat_cents: number; ship_free_over_cents: number | null; ship_heavy_over_lb: number; ship_heavy_cents: number; ship_remote_cents: number; ship_remote: boolean;
  pickup_enabled: boolean; pickup_instructions: string | null; online_payments_enabled: boolean; notify_by_email: boolean; cart_reminders: boolean;
  has_logo: boolean;
};

const ZONES: [string, string][] = [
  ["America/New_York", "Eastern"], ["America/Chicago", "Central"], ["America/Denver", "Mountain"], ["America/Phoenix", "Arizona"],
  ["America/Los_Angeles", "Pacific"], ["America/Anchorage", "Alaska"], ["Pacific/Honolulu", "Hawaii"],
];
const DAYS = [["mon", "Monday"], ["tue", "Tuesday"], ["wed", "Wednesday"], ["thu", "Thursday"], ["fri", "Friday"], ["sat", "Saturday"], ["sun", "Sunday"]] as const;

export function SettingsPage() {
  const { data, error } = useQuery({ queryKey: ["settings"], queryFn: () => api.get<Settings>("/settings") });
  useTitle("Store settings");
  if (error) return <ErrorNote error={error} />;
  return data ? <Form initial={data} /> : <Loading />;
}

function Form({ initial }: { initial: Settings }) {
  const [s, setS] = useState(initial);
  const [saved, setSaved] = useState(false);
  const save = useMutation({
    mutationFn: () => {
      const { has_logo: _, ...body } = s;
      return api.patch<Settings>("/settings", body);
    },
    onSuccess: (x) => {
      setS(x);
      setSaved(true);
    },
  });
  const set = (c: Partial<Settings>) => {
    setS({ ...s, ...c });
    setSaved(false);
  };
  type Key = keyof Settings;
  const input = (k: Key, label: string, extra: Record<string, unknown> = {}, hint?: string) => (
    <Field label={label} hint={hint}>
      {(p) => <input {...p} className="field" value={(s[k] as string | number | null) ?? ""} onChange={(e) => set({ [k]: e.target.value })} {...extra} />}
    </Field>
  );
  const area = (k: Key, label: string, hint?: string, rows = 5) => (
    <Field label={label} hint={hint}>
      {(p) => <textarea {...p} className="field" rows={rows} value={(s[k] as string | null) ?? ""} onChange={(e) => set({ [k]: e.target.value })} />}
    </Field>
  );
  const dollars = (k: Key, label: string, hint?: string, optional?: boolean) => (
    <Field label={label} hint={hint}>
      {(p) => <MoneyInput {...p} required={!optional} cents={s[k] as number | null} onCents={(c) => set({ [k]: c })} />}
    </Field>
  );
  const tick = (k: Key, label: string, hint?: string) => <Check label={label} hint={hint} checked={s[k] as boolean} onChange={(v) => set({ [k]: v })} />;

  return (
    <form
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <PageHeader title="Store settings" />
      <div className="space-y-5">
        <Section title="Store">
          {input("name", "Store name", { required: true, maxLength: 160 })}
          {input("tagline", "Headline", { maxLength: 200 }, "The large line on your home page.")}
          {input("phone", "Phone", { type: "tel" })}
          {input("email", "Email", { type: "email" }, "New-order notices go here, and customers' replies.")}
          {input("address_line1", "Street address")}
          {input("address_line2", "Suite or unit")}
          {input("city", "City")}
          <div className="grid grid-cols-2 gap-3">
            <Field label="State">{(p) => <StateSelect {...p} value={s.state ?? ""} onChange={(v) => set({ state: v || null })} />}</Field>
            {input("postal_code", "ZIP code")}
          </div>
          <Field label="Time zone">
            {(p) => (
              <select {...p} className="field" value={s.timezone} onChange={(e) => set({ timezone: e.target.value })}>
                {!ZONES.some(([z]) => z === s.timezone) && <option>{s.timezone}</option>}
                {ZONES.map(([z, label]) => (
                  <option key={z} value={z}>
                    {label}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Logo has={s.has_logo} onChange={(has_logo) => setS({ ...s, has_logo })} />
          <Wide>{area("about_text", "About us")}</Wide>
        </Section>

        <Section title="Opening hours">
          <Wide>
            <div className="space-y-2">
              {DAYS.map(([d, label]) => {
                const h = s.hours[d];
                const change = (v: Hours[string]) => set({ hours: { ...s.hours, [d]: v } });
                return (
                  <div key={d} className="flex min-h-12 flex-wrap items-center gap-3">
                    <label className="flex w-36 items-center gap-3">
                      <input type="checkbox" className="size-5 accent-steel" checked={Boolean(h)} onChange={(e) => change(e.target.checked ? { open: "08:00", close: "17:00" } : null)} />
                      {label}
                    </label>
                    {h ? (
                      <>
                        <input type="time" aria-label={`${label} opens`} className="field w-auto" required value={h.open} onChange={(e) => change({ ...h, open: e.target.value })} />
                        to
                        <input type="time" aria-label={`${label} closes`} className="field w-auto" required value={h.close} onChange={(e) => change({ ...h, close: e.target.value })} />
                      </>
                    ) : (
                      <span className="text-steel-2">Closed</span>
                    )}
                  </div>
                );
              })}
            </div>
          </Wide>
        </Section>

        <Section title="Shipping and pickup">
          {dollars("ship_flat_cents", "Standard shipping")}
          {dollars("ship_free_over_cents", "Free when parts come to", "Leave blank to always charge.", true)}
          {input("ship_heavy_over_lb", "Heavy means over, in pounds", { type: "number", min: 1, max: 150, required: true })}
          {dollars("ship_heavy_cents", "Extra for heavy orders")}
          <div>{tick("ship_remote", "Ship to Alaska and Hawaii")}</div>
          {s.ship_remote && dollars("ship_remote_cents", "Extra for Alaska and Hawaii")}
          <Wide>
            {tick("pickup_enabled", "Offer free store pickup")}
            {s.pickup_enabled && area("pickup_instructions", "Pickup instructions", "Sent when an order is ready.", 2)}
          </Wide>
        </Section>

        <Section title="Sales tax">
          <Field label="How to charge it" hint={s.tax_mode === "stripe" ? "Turn on Stripe Tax in your Stripe dashboard first. Stripe charges a fee for it." : "Right when you only have to collect in your home state."}>
            {(p) => (
              <select {...p} className="field" value={s.tax_mode} onChange={(e) => set({ tax_mode: e.target.value })}>
                <option value="manual">One rate, in one state</option>
                <option value="stripe">Every state, worked out by Stripe Tax</option>
              </select>
            )}
          </Field>
          {s.tax_mode === "manual" && (
            <>
              <div className="grid grid-cols-2 gap-3">
                {input("tax_rate", "Rate (%)", { type: "number", min: 0, max: 20, step: "any", required: true })}
                <Field label="State">{(p) => <StateSelect {...p} required={Number(s.tax_rate) > 0} value={s.tax_state ?? ""} onChange={(v) => set({ tax_state: v || null })} />}</Field>
              </div>
              <div>{tick("tax_shipping", "Shipping is taxed too", "It depends on your state.")}</div>
            </>
          )}
        </Section>

        <Section title="Policies">
          {input("return_window_days", "Days customers can ask for a return", { type: "number", min: 0, max: 365, required: true })}
          <Wide>{area("returns_policy", "Returns")}</Wide>
          <Wide>{area("shipping_policy", "Shipping")}</Wide>
          <Wide>{area("privacy_policy", "Privacy")}</Wide>
          <Wide>{area("terms_text", "Terms")}</Wide>
        </Section>

        <Section title="Switches">
          <Wide>
            {tick("online_payments_enabled", "Take orders online", "Turn off to pause the store. Customers can still browse.")}
            {tick("notify_by_email", "Email me about new orders and problems")}
            {tick("cart_reminders", "Remind shoppers about unfinished orders", "One email, only to people who ticked the box at checkout.")}
          </Wide>
        </Section>
      </div>
      <div className="sticky bottom-0 mt-5 flex flex-wrap items-center gap-3 border-t border-line bg-concrete py-3">
        <Button type="submit" variant="primary" busy={save.isPending}>
          Save settings
        </Button>
        <span role="status" className="text-go">
          {saved && "Saved"}
        </span>
        <ErrorNote error={save.error} />
      </div>
    </form>
  );
}

const Wide = ({ children }: { children: ReactNode }) => <div className="sm:col-span-2">{children}</div>;
const Section = ({ title, children }: { title: string; children: ReactNode }) => (
  <Sheet title={title}>
    <div className="grid gap-4 p-4 sm:grid-cols-2">{children}</div>
  </Sheet>
);

function Logo({ has, onChange }: { has: boolean; onChange: (has: boolean) => void }) {
  const put = useMutation({
    mutationFn: async (file: File) => {
      const small = file.type === "image/png" && file.size < 1_500_000 ? file : await shrinkPhoto(file);
      const image = await new Promise<string>((done, fail) => {
        const r = new FileReader();
        r.onload = () => done(r.result as string);
        r.onerror = () => fail(r.error);
        r.readAsDataURL(small);
      });
      await api.put("/settings/logo", { image });
    },
    onSuccess: () => onChange(true),
  });
  const remove = useMutation({ mutationFn: () => api.del("/settings/logo"), onSuccess: () => onChange(false) });
  return (
    <div>
      <p className="mb-1 text-[15px] font-medium text-steel-2">Logo</p>
      <div className="flex flex-wrap items-center gap-3">
        <label className="inline-flex min-h-12 cursor-pointer items-center rounded-md border border-line px-4 font-medium focus-within:outline-3 focus-within:outline-safety-deep hover:border-steel">
          {put.isPending ? "Uploading" : has ? "Replace" : "Upload"}
          <input
            type="file"
            accept="image/png,image/jpeg"
            className="sr-only"
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f) put.mutate(f);
            }}
          />
        </label>
        {has && (
          <Button variant="quiet" onClick={() => remove.mutate()}>
            Remove
          </Button>
        )}
      </div>
      <p className="mt-1 text-[15px] text-steel-2">A light logo on a clear background looks best on the dark header.</p>
      <ErrorNote error={put.error ?? remove.error} />
    </div>
  );
}

type Template = { key: string; label: string; subject: string; body: string; edited: boolean };

export function Emails() {
  const { data, error } = useQuery({ queryKey: ["templates"], queryFn: () => api.get<Template[]>("/email-templates") });
  const [editing, setEditing] = useState<Template | null>(null);
  useTitle("Email wording");
  return (
    <>
      <PageHeader title="Email wording" sub="What customers get, and when" />
      <ErrorNote error={error} />
      {!data ? (
        !error && <Loading />
      ) : (
        <Sheet>
          <ul className="divide-y divide-line">
            {data.map((t) => (
              <li key={t.key} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                <div>
                  <p className="font-semibold">
                    {t.label} {t.edited && <Badge>Your wording</Badge>}
                  </p>
                  <p className="text-[15px] text-steel-2">{t.subject}</p>
                </div>
                <Button onClick={() => setEditing(t)}>Edit</Button>
              </li>
            ))}
          </ul>
        </Sheet>
      )}
      {editing && <TemplateDialog template={editing} onClose={() => setEditing(null)} />}
    </>
  );
}

function TemplateDialog({ template, onClose }: { template: Template; onClose: () => void }) {
  const [subject, setSubject] = useState(template.subject);
  const [body, setBody] = useState(template.body);
  const path = `/email-templates/${template.key}`;
  const save = useMutation({ mutationFn: () => api.put(path, { subject, body }), onSuccess: onClose });
  const reset = useMutation({ mutationFn: () => api.del(path), onSuccess: onClose });
  return (
    <Modal title={template.label} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <Field label="Subject">{(p) => <input {...p} className="field" required maxLength={200} value={subject} onChange={(e) => setSubject(e.target.value)} />}</Field>
        <Field label="Message" hint="Words in {braces} are filled in for each order. Keep {link} so the button works.">
          {(p) => <textarea {...p} className="field" rows={14} required maxLength={10000} value={body} onChange={(e) => setBody(e.target.value)} />}
        </Field>
        <ErrorNote error={save.error ?? reset.error} />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="primary" busy={save.isPending}>
            Save wording
          </Button>
          {template.edited && (
            <Button busy={reset.isPending} onClick={() => reset.mutate()}>
              Go back to the original
            </Button>
          )}
        </div>
      </form>
    </Modal>
  );
}

type Person = { id: number; name: string; email: string; role: string; is_active: boolean; invited: boolean; last_login_at: string | null };
type StaffData = { roles: Record<string, string>; staff: Person[] };

export function Staff() {
  const { user } = useAuth();
  const { data, error } = useQuery({ queryKey: ["staff"], queryFn: () => api.get<StaffData>("/staff") });
  const [editing, setEditing] = useState<Person | "new" | null>(null);
  const link = useMutation({ mutationFn: (id: number) => api.post(`/staff/${id}/send-link`) });
  useTitle("Staff");
  return (
    <>
      <PageHeader title="Staff" actions={<Button variant="primary" onClick={() => setEditing("new")}>Invite someone</Button>} />
      <ErrorNote error={error ?? link.error} />
      {link.isSuccess && (
        <p role="status" className="mb-4 rounded-md bg-go-wash px-4 py-3 text-go">
          A password link is on its way.
        </p>
      )}
      {!data ? (
        !error && <Loading />
      ) : (
        <Sheet>
          <ul className="divide-y divide-line">
            {data.staff.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                <div>
                  <p className="flex flex-wrap items-center gap-2 font-semibold">
                    {p.name} {p.id === user?.id && "(you)"}
                    {!p.is_active && <Badge>Turned off</Badge>}
                    {p.is_active && p.invited && <Badge tone="hold">Invited</Badge>}
                  </p>
                  <p>{data.roles[p.role] ?? sentence(p.role)}</p>
                  <p className="text-[15px] text-steel-2">
                    {p.email}
                    {p.last_login_at && `, last signed in ${dateTime(p.last_login_at)}`}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  {p.is_active && (
                    <Button busy={link.isPending && link.variables === p.id} onClick={() => link.mutate(p.id)}>
                      {p.invited ? "Send the invitation again" : "Send a password link"}
                    </Button>
                  )}
                  <Button onClick={() => setEditing(p)}>Edit</Button>
                </div>
              </li>
            ))}
          </ul>
        </Sheet>
      )}
      {editing && data && <StaffDialog person={editing === "new" ? null : editing} roles={data.roles} onClose={() => setEditing(null)} />}
    </>
  );
}

function StaffDialog({ person, roles, onClose }: { person: Person | null; roles: Record<string, string>; onClose: () => void }) {
  const [name, setName] = useState(person?.name ?? "");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState(person?.role ?? "shipping");
  const [active, setActive] = useState(person?.is_active ?? true);
  const save = useMutation({
    mutationFn: () => (person ? api.patch(`/staff/${person.id}`, { name, role, is_active: active }) : api.post("/staff", { name, email, role })),
    onSuccess: onClose,
  });
  return (
    <Modal title={person ? person.name : "Invite someone"} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <Field label="Name">{(p) => <input {...p} className="field" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        {!person && (
          <Field label="Email" hint="They'll get a link to choose a password.">
            {(p) => <input {...p} className="field" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}
          </Field>
        )}
        <fieldset>
          <legend className="text-[15px] font-medium text-steel-2">What they can do</legend>
          {Object.entries(roles).map(([id, label]) => (
            <label key={id} className="flex min-h-11 items-center gap-3">
              <input type="radio" name="role" className="size-5 accent-steel" checked={role === id} onChange={() => setRole(id)} />
              {label}
            </label>
          ))}
        </fieldset>
        {person && <Check label="Can sign in" hint="Turning this off signs them out everywhere." checked={active} onChange={setActive} />}
        <ErrorNote error={save.error} />
        <Button type="submit" variant="primary" busy={save.isPending}>
          {person ? "Save" : "Send invitation"}
        </Button>
      </form>
    </Modal>
  );
}
