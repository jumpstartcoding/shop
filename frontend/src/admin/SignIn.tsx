import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { Button, ErrorNote, Field, useTitle } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import type { SessionInfo } from "../lib/types";

function Card({ title, children }: { title: string; children: ReactNode }) {
  useTitle(title);
  return (
    <main className="grid min-h-dvh place-items-center bg-steel px-4 py-10">
      <div className="w-full max-w-md rounded-xl bg-sheet p-6 sm:p-8">
        <h1 className="mb-5 font-display text-4xl font-bold">{title}</h1>
        {children}
      </div>
    </main>
  );
}

const onSubmit = (fn: () => void) => (e: FormEvent) => {
  e.preventDefault();
  fn();
};

export function Login() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from ?? "/admin";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const login = useMutation({
    mutationFn: () => api.post<SessionInfo>("/auth/login", { email, password }),
    onSuccess: (s) => {
      qc.setQueryData(["me"], s);
      navigate(from, { replace: true });
    },
  });
  if (user) return <Navigate to={from} replace />;
  return (
    <Card title="Staff sign in">
      <form className="space-y-4" onSubmit={onSubmit(login.mutate)}>
        <Field label="Email">
          {(p) => <input {...p} className="field" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />}
        </Field>
        <Field label="Password">
          {(p) => <input {...p} className="field" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />}
        </Field>
        <ErrorNote error={login.error} />
        <Button type="submit" variant="primary" className="w-full" busy={login.isPending}>
          Sign in
        </Button>
        <Link to="/admin/forgot" className="text-link inline-block min-h-11 content-center">
          Forgot your password?
        </Link>
      </form>
    </Card>
  );
}

export function Forgot() {
  const [email, setEmail] = useState("");
  const send = useMutation({ mutationFn: () => api.post("/auth/forgot-password", { email }) });
  return (
    <Card title="Reset your password">
      {send.isSuccess ? (
        <p role="status">If {email} has a staff account, a link is on its way. It works for 2 hours.</p>
      ) : (
        <form className="space-y-4" onSubmit={onSubmit(send.mutate)}>
          <Field label="Email">
            {(p) => <input {...p} className="field" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />}
          </Field>
          <ErrorNote error={send.error} />
          <Button type="submit" variant="primary" className="w-full" busy={send.isPending}>
            Email me a link
          </Button>
        </form>
      )}
    </Card>
  );
}

export function SetPassword() {
  // After "#", so the one-time token is never sent to a server log.
  const [token] = useState(() => window.location.hash.slice(1));
  const [password, setPassword] = useState("");
  const save = useMutation({ mutationFn: () => api.post("/auth/set-password", { token, password }) });
  return (
    <Card title="Choose a password">
      {save.isSuccess ? (
        <div role="status" className="space-y-4">
          <p>Your password is saved.</p>
          <Link to="/admin/login" className="text-link font-semibold">
            Sign in
          </Link>
        </div>
      ) : (
        <form className="space-y-4" onSubmit={onSubmit(save.mutate)}>
          <Field label="New password" hint="At least 12 characters. A few random words work well.">
            {(p) => <input {...p} className="field" type="password" autoComplete="new-password" required minLength={12} maxLength={200} value={password} onChange={(e) => setPassword(e.target.value)} />}
          </Field>
          <ErrorNote error={token ? save.error : "This link is incomplete. Open it again from your email."} />
          <Button type="submit" variant="primary" className="w-full" busy={save.isPending} disabled={!token}>
            Save password
          </Button>
        </form>
      )}
    </Card>
  );
}
