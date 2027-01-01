import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { Button } from "../components/ui";
import { useAuth, useCan } from "../lib/auth";

// [address, label, permission needed]
const NAV: [string, [string, string, string?][]][] = [
  ["", [["/admin", "Today"], ["/admin/orders", "Orders", "orders.view"], ["/admin/returns", "Returns", "orders.view"]]],
  [
    "Stock",
    [
      ["/admin/parts", "Parts"],
      ["/admin/receive", "Receive stock", "stock.edit"],
      ["/admin/reorder", "Reorder list", "stock.edit"],
      ["/admin/vendors", "Suppliers", "stock.edit"],
      ["/admin/import", "Import and export", "catalog.edit"],
    ],
  ],
  ["People", [["/admin/customers", "Customers", "customers.view"], ["/admin/messages", "Messages", "customers.view"]]],
  ["Money", [["/admin/reports", "Reports", "reports.view"], ["/admin/expenses", "Expenses", "reports.view"]]],
  ["Setup", [["/admin/settings", "Store settings", "settings.edit"], ["/admin/emails", "Email wording", "settings.edit"], ["/admin/staff", "Staff", "staff.manage"]]],
];

export function AdminLayout() {
  const { user, logout } = useAuth();
  const can = useCan();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    setOpen(false);
    window.scrollTo(0, 0);
  }, [pathname]);

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[15rem_1fr]">
      <div className="bg-steel text-white print:hidden">
        <div className="lg:sticky lg:top-0 lg:flex lg:h-dvh lg:flex-col lg:overflow-y-auto">
          <div className="flex min-h-14 items-center justify-between px-4">
            <Link to="/admin" className="font-display text-xl font-bold">
              Dashboard
            </Link>
            <button type="button" className="min-h-11 rounded px-3 font-semibold hover:bg-white/10 lg:hidden" aria-expanded={open} onClick={() => setOpen(!open)}>
              {open ? "Close" : "Menu"}
            </button>
          </div>
          <nav aria-label="Dashboard" className={`${open ? "block" : "hidden"} px-2 pb-3 lg:block lg:flex-1`}>
            {NAV.map(([group, links]) => {
              const shown = links.filter(([, , need]) => !need || can(need));
              return (
                shown.length > 0 && (
                  <div key={group} className="mb-3">
                    {group && <p className="px-3 pt-1 pb-0.5 text-[14px] text-white/60">{group}</p>}
                    {shown.map(([to, label]) => (
                      <NavLink
                        key={to}
                        to={to}
                        end={to === "/admin"}
                        className={({ isActive }) => `flex min-h-10 items-center rounded px-3 ${isActive ? "bg-safety font-semibold text-steel" : "hover:bg-white/10"}`}
                      >
                        {label}
                      </NavLink>
                    ))}
                  </div>
                )
              );
            })}
          </nav>
          <div className={`${open ? "block" : "hidden"} border-t border-white/15 p-4 lg:block`}>
            <p className="font-medium">{user?.name}</p>
            <div className="mt-1 flex gap-4 text-[16px]">
              <Link to="/" className="py-1 underline underline-offset-4">
                View store
              </Link>
              <button type="button" className="py-1 underline underline-offset-4" onClick={logout}>
                Sign out
              </button>
            </div>
          </div>
        </div>
      </div>
      <main className="min-w-0 px-4 py-6 sm:px-6 lg:px-8">
        <div className="mx-auto max-w-6xl">
          <Outlet />
        </div>
      </main>
    </div>
  );
}

/** A button that asks once before doing something that can't be undone. */
export function ConfirmButton({ children, confirm, onConfirm, busy }: { children: string; confirm: string; onConfirm: () => void; busy?: boolean }) {
  const [asking, setAsking] = useState(false);
  if (!asking)
    return (
      <Button variant="danger" busy={busy} onClick={() => setAsking(true)}>
        {children}
      </Button>
    );
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button
        variant="danger"
        autoFocus
        onClick={() => {
          setAsking(false);
          onConfirm();
        }}
      >
        {confirm}
      </Button>
      <Button variant="quiet" onClick={() => setAsking(false)}>
        No
      </Button>
    </span>
  );
}
