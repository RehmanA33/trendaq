import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CheckCircle2, ChevronDown, ExternalLink, HelpCircle, LogOut, Plus, RotateCw, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { api, post, type Account, type AccountInfo, type AIKeyInfo, type AIModelChoice, type Settings } from "../api";
import { ago, money } from "../format";
import { useAccounts, useSaveSettings, useSettings } from "../queries";
import { useStore } from "../store";
import { Button, cx, Field, Input, Pill, Section, Seg, Sheet } from "../ui";

export const ModePill = ({ mode }: { mode: Account["mode"] }) => <Pill tone={mode === "live" ? "sell" : "info"}>{mode}</Pill>;

export const StatusDot = ({ status }: { status: Account["status"] }) => (
  <span className={cx("size-1.5 shrink-0 rounded-full", status === "connected" ? "bg-buy" : status === "connecting" ? "animate-pulse bg-warn" : "bg-sell")} />
);

// ------------------------------------------------------------------ header menu

export function AccountMenu({ onManage }: { onManage: () => void }) {
  const { data } = useAccounts();
  const { accountId, setAccount } = useStore();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  const list = data?.accounts ?? [];
  const cur = list.find((a) => a.id === accountId) || list[0];
  if (!cur) return <Button size="sm" onClick={onManage}><Plus className="size-3.5" /> Account</Button>;
  return (
    <div ref={ref} className="relative">
      <button onClick={() => setOpen((o) => !o)} className="flex h-8 items-center gap-2 rounded-md px-2 hover:bg-hover">
        <StatusDot status={cur.status} />
        <span className="num hidden max-w-36 truncate text-xs font-medium sm:inline">{cur.label || cur.login}</span>
        <ModePill mode={cur.mode} />
        <ChevronDown className="size-3 text-muted" />
      </button>
      {open && (
        <div className="absolute right-0 top-10 z-40 w-72 overflow-hidden rounded-lg border border-line bg-panel shadow-xl animate-in">
          <div className="p-1">
            {list.map((a) => (
              <button key={a.id} onClick={() => { setAccount(a.id); setOpen(false); }} className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left hover:bg-hover">
                <StatusDot status={a.status} />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5 text-sm font-medium"><span className="truncate">{a.label || a.info?.name || a.login}</span><ModePill mode={a.mode} /></div>
                  <div className="num truncate text-xs text-faint">{a.login} · {a.server}</div>
                </div>
                {a.info && <span className="num text-xs text-muted">{money(a.info.equity, a.info.currency)}</span>}
                {a.id === accountId && <Check className="size-3.5" />}
              </button>
            ))}
          </div>
          <button onClick={() => { setOpen(false); onManage(); }} className="flex w-full items-center gap-2 border-t border-line px-3.5 py-2.5 text-xs text-muted hover:bg-hover hover:text-fg">
            <Plus className="size-3.5" /> Manage accounts
          </button>
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ accounts sheet

export function AccountsSheet({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { data } = useAccounts();
  const qc = useQueryClient();
  const { accountId, setAccount } = useStore();
  const [confirm, setConfirm] = useState<number | null>(null);
  const list = data?.accounts ?? [];

  const remove = async (id: number) => {
    if (confirm !== id) return setConfirm(id);
    await api(`/accounts/${id}`, { method: "DELETE" });
    toast.success("Account removed");
    setConfirm(null);
    qc.invalidateQueries({ queryKey: ["accounts"] });
  };

  return (
    <Sheet open={open} onClose={onClose} title="Accounts">
      <Section title="Attached accounts">
        {!list.length ? (
          <p className="text-xs text-muted">No accounts yet. Add one below. Once attached it stays connected.</p>
        ) : (
          <div className="-mx-2 space-y-0.5">
            {list.map((a) => (
              <div key={a.id} className={cx("flex items-center gap-2.5 rounded-md px-2 py-2", a.id === accountId && "bg-raised")}>
                <StatusDot status={a.status} />
                <button onClick={() => setAccount(a.id)} className="min-w-0 flex-1 text-left">
                  <div className="flex items-center gap-1.5 text-sm font-medium"><span className="truncate">{a.label || a.info?.name || a.login}</span><ModePill mode={a.mode} /></div>
                  <div className="num truncate text-xs text-faint">{a.login} · {a.server}</div>
                  {a.error && <div className="text-xs text-sell">{a.error}</div>}
                </button>
                {a.info && <span className="num text-xs">{money(a.info.equity, a.info.currency)}</span>}
                <button title="Reconnect" onClick={async () => { await post(`/accounts/${a.id}/reconnect`); qc.invalidateQueries({ queryKey: ["accounts"] }); }} className="grid size-7 place-items-center rounded text-muted hover:bg-hover hover:text-fg"><RotateCw className="size-3.5" /></button>
                <button title="Remove" onClick={() => remove(a.id)} className={cx("flex h-7 items-center gap-1 rounded px-1.5 text-xs", confirm === a.id ? "bg-sell/10 text-sell" : "text-muted hover:text-sell")}>
                  <Trash2 className="size-3.5" />{confirm === a.id && "Confirm"}
                </button>
              </div>
            ))}
          </div>
        )}
      </Section>
      <AddAccount onDone={onClose} />
    </Sheet>
  );
}

function AddAccount({ onDone }: { onDone: () => void }) {
  const qc = useQueryClient();
  const setAccount = useStore((s) => s.setAccount);
  const empty = { account_id: "", api_key: "", secret_key: "", gateway: "api.exness.com", label: "" };
  const [form, setForm] = useState(empty);
  const [help, setHelp] = useState(false);
  const [adv, setAdv] = useState(false);
  const [tested, setTested] = useState<{ account: AccountInfo; mode: string; algo_trading: boolean; investor?: boolean } | null>(null);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => { setForm({ ...form, [k]: e.target.value.trim() }); setTested(null); };
  const body = () => ({ ...form, account_id: Number(form.account_id) });

  const test = useMutation({
    mutationFn: () => post<{ account: AccountInfo; mode: string; algo_trading: boolean; investor?: boolean }>("/accounts/test", body()),
    onSuccess: setTested,
    onError: (e) => toast.error((e as Error).message),
  });
  const save = useMutation({
    mutationFn: () => post<{ id: number }>("/accounts", body()),
    onSuccess: (a) => {
      toast.success("Account attached");
      setForm(empty);
      setTested(null);
      setAccount(a.id);
      qc.invalidateQueries({ queryKey: ["accounts"] });
      onDone();
    },
    onError: (e) => toast.error((e as Error).message),
  });
  const ready = /^\d+$/.test(form.account_id) && form.api_key.length > 10 && form.secret_key.length >= 64;

  return (
    <Section title={<>Connect an Exness account <button type="button" onClick={() => setHelp((h) => !h)} className="flex items-center gap-1 font-normal text-faint hover:text-fg"><HelpCircle className="size-3" /> Where do I get a key?</button></>}>
      <div className="space-y-3">
        {help && (
          <div className="space-y-1.5 rounded-md bg-raised p-3 text-xs leading-relaxed text-muted">
            <p className="font-medium text-fg">How to create an Exness API key</p>
            <p>1. <b className="text-fg">Exness Personal Area</b> → Profile → <b className="text-fg">API management</b> → <b className="text-fg">New API key</b>.</p>
            <p>2. Choose type <b className="text-fg">Trading</b> and select the trading account you want to use here.</p>
            <p>3. You get an <b className="text-fg">API key</b> (<span className="num text-fg">exnsk-…</span>) and a <b className="text-fg">Secret key</b>. The secret is shown only once, copy it right away.</p>
            <p>4. The <b className="text-fg">Account ID</b> is the number of the account you picked (also shown under My accounts).</p>
            <p className="text-faint">An API key needs a fully verified (KYC) Exness profile. No MT5 install needed.</p>
            <a href="https://my.exness.com" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent hover:underline">Exness Personal Area <ExternalLink className="size-3" /></a>
          </div>
        )}
        <div className="grid grid-cols-2 gap-2.5">
          <Field label="Account ID"><Input value={form.account_id} onChange={set("account_id")} inputMode="numeric" placeholder="12345678" /></Field>
          <Field label="Name (optional)"><Input value={form.label} onChange={set("label")} placeholder="Gold demo" /></Field>
        </div>
        <Field label="API key"><Input value={form.api_key} onChange={set("api_key")} placeholder="exnsk-…" autoComplete="off" spellCheck={false} /></Field>
        <Field label="Secret key" hint="Stored encrypted on the server. Never share it."><Input type="password" value={form.secret_key} onChange={set("secret_key")} placeholder="128 characters" autoComplete="new-password" spellCheck={false} /></Field>
        <button type="button" onClick={() => setAdv((v) => !v)} className="flex items-center gap-1 text-xs text-faint hover:text-fg">
          <ChevronDown className={cx("size-3 transition", adv && "rotate-180")} /> Advanced
        </button>
        {adv && <Field label="Gateway host" hint="'DNS hostnames → Main' on the API management page. Usually no need to change."><Input value={form.gateway} onChange={set("gateway")} /></Field>}
        {tested && (
          <div className="flex gap-2.5 rounded-md border border-buy/20 bg-buy/5 p-3">
            <CheckCircle2 className="mt-px size-4 shrink-0 text-buy" />
            <div className="min-w-0 text-xs">
              <div className="flex items-center gap-1.5 font-medium">{tested.account.name}<Pill tone={tested.mode === "live" ? "sell" : "info"}>{tested.mode}</Pill></div>
              <div className="num mt-0.5 text-muted">{money(tested.account.balance, tested.account.currency)} · 1:{tested.account.leverage} · {tested.account.company}</div>
              {tested.investor && <div className="mt-1 text-sell">Trading is disabled on this account (Exness settings). Prices are shown, orders will not be placed.</div>}
            </div>
          </div>
        )}
        <div className="grid grid-cols-2 gap-2">
          <Button disabled={!ready} loading={test.isPending} onClick={() => test.mutate()}>1. Test connection</Button>
          <Button variant="primary" disabled={!ready || !tested} loading={save.isPending} onClick={() => save.mutate()}>2. Save & connect</Button>
        </div>
        <p className="text-xs text-faint">Each user's key is only used for their own account. Demo and Real both work.</p>
      </div>
    </Section>
  );
}

// ------------------------------------------------------------------ auto analysis (each user's own, on their key)

interface AIUsage { used: number; limit: number; remaining: number }
interface WorkerStatus { running: boolean; interval_min: number; symbols: number; last_cycle: number | null; last_done: number; last_note: string | null; usage: AIUsage | null }

function AIWorkerControl({ open, hasKey }: { open: boolean; hasKey: boolean }) {
  const qc = useQueryClient();
  const st = useQuery({ queryKey: ["ai-worker"], queryFn: () => api<WorkerStatus>("/ai/worker"), enabled: open, staleTime: 0, refetchInterval: open ? 15000 : false });
  const toggle = useMutation({
    mutationFn: (on: boolean) => post<WorkerStatus>("/ai/worker", { on }),
    onSuccess: (d) => {
      qc.setQueryData(["ai-worker"], d);
      toast.success(d.running ? `Auto analysis started: your watchlist every ${d.interval_min} minutes` : "Auto analysis stopped");
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : "Error"),
  });
  const d = st.data;
  const lastAgo = d?.last_cycle ? ago(Math.max(0, Date.now() / 1000 - d.last_cycle)) : null;
  return (
    <div className="mt-4 rounded-lg border border-line p-3">
      <div className="flex items-center justify-between">
        <span className="text-sm font-medium">Auto analysis</span>
        {d ? <Pill tone={d.running ? "buy" : "muted"}>{d.running ? "Running" : "Stopped"}</Pill> : <Pill>checking</Pill>}
      </div>
      <p className="mt-1 text-xs leading-relaxed text-muted">
        When started, every {d?.interval_min ?? 5} minutes the symbols in your watchlist are analysed on your own key. Each symbol uses 1 AI request{d ? ` (${d.symbols} symbols ≈ ${Math.round((d.symbols * 1440) / (d.interval_min || 5))} requests / day)` : ""}.
      </p>
      {d && (
        <p className="mt-1 text-xs text-faint">
          {lastAgo ? `Last round ${lastAgo}: ${d.last_done} symbols` : "No round yet"}
          {d.usage ? ` · ${d.usage.remaining} free requests left today` : ""}
        </p>
      )}
      {d?.last_note && <p className="mt-1 text-xs text-warn">{d.last_note}</p>}
      {!hasKey && <p className="mt-1 text-xs text-warn">Add your Groq or OpenRouter key above first.</p>}
      <div className="mt-3 grid grid-cols-2 gap-2">
        <Button variant="buy" size="sm" disabled={!d || d.running || !hasKey} loading={toggle.isPending && toggle.variables === true} onClick={() => toggle.mutate(true)}>Start Model</Button>
        <Button variant="sell" size="sm" disabled={!d || !d.running} loading={toggle.isPending && toggle.variables === false} onClick={() => toggle.mutate(false)}>End Model</Button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ AI model (per user)

const shortName = (id: string) => id.split("/").pop()!.replace(/:free$/, "");

function AIModelSettings({ open }: { open: boolean }) {
  const s = useSettings();
  const save = useSaveSettings();
  const qc = useQueryClient();
  const d = s.data;
  const mode = d?.ai_mode ?? "free";
  const [keyInput, setKeyInput] = useState("");
  const [editKey, setEditKey] = useState(false);
  const [q, setQ] = useState("");
  const [list, setList] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!list) return;
    const close = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setList(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && (e.stopPropagation(), setList(false));
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc, true);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc, true); };
  }, [list]);

  const status = useQuery({
    queryKey: ["ai-model", d?.ai_key_last4, d?.ai_model, mode],
    queryFn: () => api<{ ok: boolean; model?: string; key?: AIKeyInfo; error?: string }>("/ai/model"),
    enabled: open && !!d?.ai_key_set,
  });
  const models = useQuery({
    queryKey: ["ai-models", mode],
    queryFn: () => api<{ models: AIModelChoice[]; recommended: string }>(`/ai/models?mode=${mode}`),
    enabled: open,
    staleTime: 30 * 60000,
  });

  const update = (v: Partial<Settings>, ok?: string) =>
    save.mutate(v, {
      onSuccess: () => { if (ok) toast.success(ok); qc.invalidateQueries({ queryKey: ["ai-model"] }); qc.invalidateQueries({ queryKey: ["analysis"] }); },
      onError: (e) => toast.error((e as Error).message),
    });
  const saveKey = () => update({ ai_key: keyInput.trim() }, "Key saved");

  const all = models.data?.models ?? [];
  const shown = all.filter((m) => !q || (m.id + m.name).toLowerCase().includes(q.toLowerCase())).slice(0, 40);
  const cur = all.find((m) => m.id === d?.ai_model);
  const k = status.data?.key;
  const perDay = cur && !cur.free ? cur.per_analysis * 50 : 0;

  if (!d) return null;
  return (
    <div className="space-y-3.5">
      {/* key */}
      <Field
        label={<>API key (Groq / OpenRouter) {d.ai_key_own ? <Pill tone="buy">Your key · ••••{d.ai_key_last4}</Pill> : <Pill tone="warn">No key</Pill>}</>}
        hint={d.ai_key_own ? undefined : <>The AI runs on your own key. Free Groq key (14,400 req/day): <a href="https://console.groq.com/keys" target="_blank" rel="noreferrer" className="text-accent hover:underline">console.groq.com/keys</a> or OpenRouter: <a href="https://openrouter.ai/keys" target="_blank" rel="noreferrer" className="text-accent hover:underline">openrouter.ai/keys</a></>}
      >
        {d.ai_key_own && !editKey ? (
          <div className="flex gap-2">
            <Button size="sm" onClick={() => setEditKey(true)}>Change key</Button>
            <Button size="sm" variant="ghost" loading={save.isPending} onClick={() => update({ ai_key: "" }, "Key removed")}>Remove</Button>
          </div>
        ) : (
          <div className="flex gap-2">
            <Input type="password" value={keyInput} onChange={(e) => setKeyInput(e.target.value)} placeholder="gsk_… or sk-or-v1-…" autoComplete="new-password" spellCheck={false} className="flex-1" />
            <Button size="sm" variant="primary" disabled={keyInput.trim().length < 20} loading={save.isPending} onClick={() => { saveKey(); setKeyInput(""); setEditKey(false); }}>Save</Button>
          </div>
        )}
      </Field>
      {k && (
        <div className={cx("-mt-2 space-y-0.5 text-xs", k.ok ? "text-faint" : "text-sell")}>
          {k.ok ? (
            <>
              <div>✓ Key OK · {k.provider ?? "Groq"}{k.credit_left != null ? ` · credit $${k.credit_left}` : ""}{k.free_limit && !k.remaining_tokens ? ` · free today ${k.free_used ?? 0}/${k.free_limit}` : ""}</div>
              {k.remaining_tokens != null && (
                <div className="flex items-center gap-2 text-muted">
                  <span>Tokens TPM: <strong className="text-fg">{Number(k.remaining_tokens).toLocaleString()}</strong> / {Number(k.limit_tokens ?? 8000).toLocaleString()} left</span>
                  {k.remaining_requests != null && <span>· Requests: <strong className="text-fg">{k.remaining_requests}</strong> / {k.limit_requests ?? 1000}</span>}
                </div>
              )}
            </>
          ) : (
            k.error
          )}
        </div>
      )}

      {/* free / paid */}
      <div className="flex items-center justify-between">
        <span className="text-xs text-muted">Model type</span>
        <Seg
          value={mode}
          onChange={(v) => (v === "paid" && !d.ai_key_own ? toast.error("Add your OpenRouter key first to use paid models") : update({ ai_mode: v }))}
          options={[{ value: "free", label: "Free" }, { value: "paid", label: "Paid" }]}
        />
      </div>

      {/* model dropdown */}
      <Field label="Model" hint={mode === "free" ? "Only models that can read the chart image." : "Vision models, cheapest first. The price is an estimate per analysis."}>
        <div ref={box} className="relative">
          <button type="button" onClick={() => setList((o) => !o)} className="flex h-9 w-full items-center gap-2 rounded-md border border-line bg-raised px-2.5 text-left text-sm">
            <span className="min-w-0 flex-1 truncate">{d.ai_model ? shortName(d.ai_model) : <span className="text-muted">Auto: best free model</span>}</span>
            {cur?.recommended && <Pill tone="info">Recommended</Pill>}
            <ChevronDown className="size-3.5 text-muted" />
          </button>
          {list && (
            <div className="absolute inset-x-0 top-10 z-40 overflow-hidden rounded-lg border border-line bg-panel shadow-xl animate-in">
              <div className="border-b border-line p-1.5"><Input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search models…" /></div>
              <div className="max-h-64 overflow-y-auto p-1">
                {mode === "free" && (
                  <button onClick={() => { update({ ai_model: "" }); setList(false); }} className="flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left text-sm hover:bg-hover">
                    <span className="flex-1">Auto: best free model</span>{!d.ai_model && <Check className="size-3.5" />}
                  </button>
                )}
                {models.isLoading && <p className="px-2.5 py-2 text-xs text-muted">Loading list…</p>}
                {shown.map((m) => (
                  <button key={m.id} onClick={() => { update({ ai_model: m.id }, `${shortName(m.id)} selected`); setList(false); }} className="flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left hover:bg-hover">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5 text-sm"><span className="truncate">{shortName(m.id)}</span>{m.recommended && <Pill tone="info">Recommended</Pill>}</div>
                      <div className="num text-xs text-faint">{m.id.split("/")[0]} · Chart ✓ · {m.free ? "Free" : `≈ $${m.per_analysis} / analysis`}</div>
                    </div>
                    {m.id === d.ai_model && <Check className="size-3.5" />}
                  </button>
                ))}
                {!models.isLoading && !shown.length && <p className="px-2.5 py-2 text-xs text-muted">No models found</p>}
              </div>
            </div>
          )}
        </div>
      </Field>

      {mode === "free" ? (
        <label className="flex cursor-pointer items-center justify-between gap-3">
          <span className="text-xs text-muted">If busy, try the next free model automatically</span>
          <input type="checkbox" checked={d.ai_fallback} onChange={(e) => update({ ai_fallback: e.target.checked })} className="size-4 accent-[var(--color-accent)]" />
        </label>
      ) : (
        cur && <p className="text-xs text-faint">Estimate: 1 analysis ≈ ${cur.per_analysis} · 50 analyses / day ≈ ${perDay.toFixed(2)}. A paid model runs alone, with no fallback when busy.</p>
      )}
      {status.data && <p className="text-xs text-faint">Running now: <span className="num text-fg">{status.data.model ? shortName(status.data.model) : "-"}</span></p>}
    </div>
  );
}

export function SettingsSheet({ open, onClose }: { open: boolean; onClose: () => void }) {
  const s = useSettings();
  const nav = useNavigate();

  return (
    <Sheet open={open} onClose={onClose} title="Settings">

      <Section title="AI Model">
        <AIModelSettings open={open} />
        <AIWorkerControl open={open} hasKey={!!s.data?.ai_key_own} />
      </Section>

      <Section title="Session">
        <Button variant="danger" size="sm" onClick={async () => { await post("/auth/logout"); nav("/login"); }}><LogOut className="size-3.5" /> Logout</Button>
      </Section>
    </Sheet>
  );
}
