import React, { useCallback, useEffect, useRef, useState } from "react";
import { ApiResult } from "../lib/backofficeApi";
import { tr } from "../lib/i18n";
import { Language } from "../types/pharmacy";
import { failed, StatusBanner } from "./StatusBanner";

/** The parts every management screen is made of: load, show, fill in, and say honestly what happened. */

export type Row = Record<string, any>;
export const translator = (lang: Language) => (ar: string, en: string, de: string) => tr(lang, ar, en, de);
export const num = (v: unknown) => Number(v || 0);
export const money = (v: unknown) => num(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** Loads from the back office and again whenever `deps` change. An answer to an older question is dropped. */
export function useLoad<T>(ask: () => Promise<ApiResult<T>>, deps: unknown[]) {
  const [state, setState] = useState<{ data: T | null; error: string; loading: boolean }>({ data: null, error: "", loading: true });
  const latest = useRef(0);
  const reload = useCallback(async () => {
    const mine = ++latest.current;
    setState((s) => ({ ...s, loading: true }));
    const res = await ask();
    if (mine === latest.current) setState({ data: res.ok ? (res.data as T) : null, error: res.ok ? "" : res.error, loading: false });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => {
    void reload();
    return () => {
      latest.current++;
    };
  }, [reload]);
  return { ...state, reload };
}

/** Runs one action at a time and shows its outcome. */
export function useAction(lang: Language) {
  const t = translator(lang);
  const [text, setText] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  async function run<T>(action: Promise<ApiResult<T>> | (() => Promise<ApiResult<T>>), done: string | ((data: T) => string)): Promise<T | null> {
    if (running.current) return null;
    running.current = true;
    setBusy(true);
    setText(null);
    const res = await (typeof action === "function" ? action() : action).catch((e) => ({ ok: false as const, error: String(e?.message || e), data: undefined }));
    running.current = false;
    setBusy(false);
    if (!res.ok) {
      setText(failed(t(`لم يتم. ${res.error}`, `Not done. ${res.error}`, `Nicht erledigt. ${res.error}`)));
      return null;
    }
    setText(typeof done === "function" ? done(res.data as T) : done);
    return res.data as T;
  }
  return { run, busy, say: setText, fail: (why: string) => setText(failed(why)), banner: <StatusBanner text={text} /> };
}

export function Loaded<T>({ lang, of, children }: { lang: Language; of: { data: T | null; error: string; loading: boolean; reload: () => void }; children: (data: T) => React.ReactNode }) {
  const t = translator(lang);
  if (of.data !== null) return <>{children(of.data)}</>;
  if (of.loading) return <span className="t-caption" role="status">{t("جارٍ التحميل…", "Loading…", "Wird geladen…")}</span>;
  return (
    <div className="banner banner-danger" role="alert">
      <span className="banner-content">{of.error}</span>
      <button type="button" className="btn-surface btn-sm" onClick={of.reload}>{t("إعادة المحاولة", "Try again", "Erneut versuchen")}</button>
    </div>
  );
}

export function Tabs<K extends string>({ tabs, value, onChange }: { tabs: [K, string][]; value: K; onChange: (key: K) => void }) {
  return (
    <div className="segmented on-surface" style={{ flexWrap: "wrap" }}>
      {tabs.map(([key, label]) => (
        <button key={key} type="button" className={key === value ? "active" : ""} aria-pressed={key === value} onClick={() => onChange(key)}>{label}</button>
      ))}
    </div>
  );
}

export function Panel({ title, note, tabs, children }: { title: string; note?: string; tabs?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="card stack-md" data-density="comfortable">
      <div className="card-head" style={{ flexWrap: "wrap", gap: 8 }}>
        <div>
          <h2 className="t-h2">{title}</h2>
          {note && <span className="t-caption">{note}</span>}
        </div>
        {tabs}
      </div>
      {children}
    </section>
  );
}

export interface Column {
  label: string;
  show: (row: Row) => React.ReactNode;
  number?: boolean;
}

export function Table({ lang, columns, rows, empty, foot }: { lang: Language; columns: Column[]; rows: Row[]; empty?: string; foot?: React.ReactNode[] }) {
  const t = translator(lang);
  if (rows.length === 0) return <span className="t-caption">{empty || t("لا توجد بيانات.", "Nothing here yet.", "Noch keine Daten.")}</span>;
  return (
    <div className="office-scroll">
      <table className="office-table">
        <thead><tr>{columns.map((c) => <th key={c.label} className={c.number ? "num" : ""}>{c.label}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, n) => (
            <tr key={r.name || n}>{columns.map((c) => <td key={c.label} className={c.number ? "num ltr-num" : ""}>{c.show(r)}</td>)}</tr>
          ))}
        </tbody>
        {foot && <tfoot><tr>{foot.map((f, n) => <td key={n} className={columns[n]?.number ? "num ltr-num" : ""}>{f}</td>)}</tr></tfoot>}
      </table>
    </div>
  );
}

export interface Field {
  name: string;
  label: string;
  type?: "text" | "number" | "date" | "datetime-local" | "email" | "tel" | "checkbox" | "textarea" | "password";
  options?: [string, string][];
  required?: boolean;
  min?: number;
  max?: number;
  step?: string;
  list?: string;
}

/** A form that keeps what was typed until the work was really done. */
export function Form({ fields, initial, button, busy, onSubmit, keep, children }: {
  fields: Field[];
  initial?: Row;
  button: string;
  busy?: boolean;
  /** Return true when it worked, so the form empties. */
  onSubmit: (values: Row) => Promise<boolean | void> | boolean | void;
  keep?: boolean;
  children?: React.ReactNode;
}) {
  const first = (): Row => Object.fromEntries(fields.map((f) => [f.name, initial?.[f.name] ?? (f.type === "checkbox" ? false : f.options && f.required ? f.options[0]?.[0] ?? "" : "")]));
  const [values, setValues] = useState<Row>(first);
  const set = (name: string, v: unknown) => setValues((prev) => ({ ...prev, [name]: v }));
  return (
    <form
      className="card-nested stack-sm"
      onSubmit={async (e) => {
        e.preventDefault();
        if (busy) return;
        // A list that loaded after the form opened shows its first choice; send what is shown.
        const shown = Object.fromEntries(fields.map((f) => [f.name, f.options && f.required && !values[f.name] ? f.options[0]?.[0] ?? "" : values[f.name] ?? ""]));
        if ((await onSubmit(shown)) && !keep) setValues(first());
      }}
    >
      <div className="office-form">
        {fields.map((f) =>
          f.type === "checkbox" ? (
            <label key={f.name} className="row-inline t-label" style={{ flexWrap: "nowrap" }}><input type="checkbox" checked={Boolean(values[f.name])} onChange={(e) => set(f.name, e.target.checked)} />{f.label}</label>
          ) : (
            <label key={f.name} className="office-field">
              <span className="field-label">{f.label}{f.required ? " *" : ""}</span>
              {f.options ? (
                <select value={values[f.name] ?? ""} required={f.required} onChange={(e) => set(f.name, e.target.value)}>
                  {!f.required && <option value="">—</option>}
                  {f.options.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
                </select>
              ) : f.type === "textarea" ? (
                <textarea rows={2} value={values[f.name] ?? ""} required={f.required} onChange={(e) => set(f.name, e.target.value)} />
              ) : (
                <input type={f.type || "text"} value={values[f.name] ?? ""} required={f.required} min={f.min} max={f.max} step={f.step || (f.type === "number" ? "any" : undefined)} list={f.list} autoComplete="off" onChange={(e) => set(f.name, e.target.value)} />
              )}
            </label>
          )
        )}
      </div>
      <div className="row-inline">
        <button type="submit" className="btn-primary" disabled={busy}>{button}</button>
        {children}
      </div>
    </form>
  );
}

export function Stat({ label, value, note }: { label: string; value: React.ReactNode; note?: React.ReactNode }) {
  return (
    <div className="card-nested">
      <span className="t-caption">{label}</span>
      <div className="t-h2 ltr-num">{value}</div>
      {note && <span className="t-caption">{note}</span>}
    </div>
  );
}

export function PeriodPicker({ lang, from, to, onChange }: { lang: Language; from: string; to: string; onChange: (from: string, to: string) => void }) {
  const t = translator(lang);
  return (
    <div className="row-inline">
      <label className="row-inline t-caption">{t("من", "From", "Von")}<input type="date" value={from} max={to} onChange={(e) => e.target.value && onChange(e.target.value, to)} /></label>
      <label className="row-inline t-caption">{t("إلى", "To", "Bis")}<input type="date" value={to} min={from} onChange={(e) => e.target.value && onChange(from, e.target.value)} /></label>
    </div>
  );
}
