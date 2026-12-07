import { ArrowRight, Lock, ShieldCheck, User as UserIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { api, post } from "../api";
import Logo from "../components/Logo";
import { useStore, type User } from "../store";
import { Button, Field, Input } from "../ui";

export default function Login() {
  const nav = useNavigate();
  const setUser = useStore((s) => s.setUser);
  const [tab, setTab] = useState<"login" | "register">("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // If already logged in (persistent 1-year cookie), redirect straight to terminal
  useEffect(() => {
    api<{ ok: boolean; user?: User }>("/auth/me")
      .then((res) => {
        if (res?.ok && res?.user) {
          setUser(res.user);
          nav("/", { replace: true });
        }
      })
      .catch(() => {});
  }, [nav, setUser]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!username.trim() || !password) {
      setError("Username and password are required");
      return;
    }
    if (tab === "register" && (username.trim().length < 3 || password.length < 6)) {
      setError("Username needs at least 3 characters and password at least 6");
      return;
    }

    setBusy(true);
    setError("");
    try {
      const endpoint = tab === "login" ? "/auth/login" : "/auth/register";
      const res = await post<{ ok: boolean; user?: { id: number; username: string } }>(endpoint, {
        username: username.trim(),
        password,
      });
      if (res.user) {
        setUser(res.user);
      }
      nav("/", { replace: true });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-full flex-col px-5 selection:bg-buy selection:text-white">
      <div className="flex h-16 items-center justify-between border-b border-line px-2">
        <div className="flex items-center gap-2">
          <Logo size={28} />
          <span className="text-xs font-semibold uppercase tracking-wider text-muted">Trading Terminal</span>
        </div>
        <div className="flex items-center gap-1.5 text-xs text-faint">
          <ShieldCheck className="size-3.5 text-buy" />
          <span>Multi-user · keys encrypted</span>
        </div>
      </div>

      <div className="grid flex-1 place-items-center py-12">
        <div className="w-full max-w-[360px] rounded-xl border border-line bg-panel p-6 shadow-xl">
          {/* Tabs */}
          <div className="mb-6 grid grid-cols-2 gap-1 rounded-lg border border-line bg-bg p-1 text-xs font-medium">
            <button
              type="button"
              onClick={() => {
                setTab("login");
                setError("");
              }}
              className={`rounded-md py-1.5 transition-colors ${
                tab === "login" ? "bg-panel text-fg shadow-sm" : "text-muted hover:text-fg"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setTab("register");
                setError("");
              }}
              className={`rounded-md py-1.5 transition-colors ${
                tab === "register" ? "bg-panel text-fg shadow-sm" : "text-muted hover:text-fg"
              }`}
            >
              Create Account
            </button>
          </div>

          <form onSubmit={submit} className="space-y-4">
            <div>
              <h1 className="text-xl font-semibold tracking-tight">
                {tab === "login" ? "Welcome back" : "Create your account"}
              </h1>
              <p className="mt-1 text-xs text-muted">
                {tab === "login"
                  ? "Sign in with your Trendaq user. First time? Use Create Account."
                  : "Choose a username and password. Each user's accounts and keys are private."}
              </p>
            </div>

            <div className="space-y-3 pt-2">
              <Field label="Username">
                <div className="relative">
                  <Input
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="username"
                    autoComplete="username"
                    autoFocus
                  />
                  <UserIcon className="pointer-events-none absolute right-3 top-2.5 size-4 text-faint" />
                </div>
              </Field>

              <Field label="Password">
                <div className="relative">
                  <Input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••"
                    autoComplete={tab === "login" ? "current-password" : "new-password"}
                  />
                  <Lock className="pointer-events-none absolute right-3 top-2.5 size-4 text-faint" />
                </div>
              </Field>
            </div>

            {error && (
              <div className="rounded-md border border-sell/30 bg-sell/10 p-2.5 text-xs text-sell">
                {error}
              </div>
            )}

            <Button variant="primary" size="lg" className="w-full gap-2 font-medium" loading={busy}>
              {tab === "login" ? "Sign In" : "Register & Start"} <ArrowRight className="size-4" />
            </Button>

            <div className="pt-2 text-center text-[11px] leading-relaxed text-faint">
              You stay signed in on this device for <span className="font-medium text-fg">1 year</span> unless
              you log out.
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}
