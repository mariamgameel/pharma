import React, { useEffect, useState } from "react";
import { tr } from "../lib/i18n";
import { TILL_DISCONNECTED } from "../lib/sync";
import { connectTill, loadTill } from "../lib/tillIdentity";
import { Language } from "../types/pharmacy";

function savedLang(): Language {
  try {
    const saved = localStorage.getItem("nexus_pos_lang");
    if (saved === "en" || saved === "de") return saved;
  } catch {
    // ignore
  }
  return "ar";
}

/** Shows the till only on a computer that is connected as one, and offers connecting again when the back office no longer knows it. */
export function TillGate({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<"loading" | "unconnected" | "connected" | "unreadable">("loading");
  const [lost, setLost] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const t = (ar: string, en: string, de: string) => tr(savedLang(), ar, en, de);

  useEffect(() => {
    void loadTill().then((known) => setState(known ? "connected" : "unconnected"), () => setState("unreadable"));
    const onLost = () => setLost(true);
    window.addEventListener(TILL_DISCONNECTED, onLost);
    return () => window.removeEventListener(TILL_DISCONNECTED, onLost);
  }, []);

  if (state === "loading") return null;
  if (state === "unreadable") {
    return (
      <div className="banner banner-danger" role="alert">
        {t(
          "تعذرت قراءة بيانات هذا الجهاز. لا تمسح بيانات المتصفح، واطلب الدعم.",
          "This till's stored data couldn't be read. Don't clear the browser's data; ask for support.",
          "Gespeicherte Daten nicht lesbar. Browserdaten nicht löschen; bitte Support kontaktieren."
        )}
      </div>
    );
  }
  if (state === "unconnected") return <ConnectScreen t={t} onDone={() => setState("connected")} />;
  return (
    <>
      {lost && !connecting && (
        // Above every dialog: without the key nobody can sign in, so this must stay within reach.
        <div className="banner banner-danger row-between" role="alert" style={{ position: "fixed", insetInline: 12, top: 12, zIndex: 1000 }}>
          <span>
            {t(
              "هذا الجهاز لم يعد متصلاً بالنظام الخلفي. المبيعات محفوظة هنا ولن تُرسل حتى يُعاد ربطه.",
              "This till is no longer connected to the back office. Sales are kept here and will be sent once it is connected again.",
              "Diese Kasse ist nicht mehr verbunden. Verkäufe bleiben hier gespeichert, bis sie wieder verbunden ist."
            )}
          </span>
          <button type="button" className="btn-sm" onClick={() => setConnecting(true)}>
            {t("إعادة الربط", "Connect again", "Neu verbinden")}
          </button>
        </div>
      )}
      {children}
      {/* Reloading starts every screen with the new key. */}
      {connecting && <ConnectScreen t={t} onDone={() => window.location.reload()} onClose={() => setConnecting(false)} />}
    </>
  );
}

function ConnectScreen({ t, onDone, onClose }: { t: (ar: string, en: string, de: string) => string; onDone: () => void; onClose?: () => void }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    const res = await connectTill(code).catch(() => ({ ok: false, reason: undefined }));
    setBusy(false);
    if (res.ok) return onDone();
    setError(
      res.reason ||
        t("تعذر الوصول إلى النظام الخلفي. تحقق من الإنترنت.", "Couldn't reach the back office. Check the internet connection.", "Backoffice nicht erreichbar. Internetverbindung prüfen.")
    );
  }

  return (
    <div className="overlay-backdrop" role="dialog" aria-modal="true" aria-labelledby="connect-title" style={{ zIndex: 1000 }}>
      <form className="dialog-card stack-md" data-own-keys onSubmit={submit}>
        <h1 id="connect-title" className="t-h2">{t("ربط هذا الجهاز", "Connect this till", "Kasse verbinden")}</h1>
        <p>
          {t(
            "في النظام الخلفي افتح POS Device Registry ثم الجهاز، واضغط Connect a computer، واكتب الرمز هنا.",
            "In the back office, open POS Device Registry, choose this till, press Connect a computer, and type the code here.",
            "Im Backoffice POS Device Registry öffnen, Kasse wählen, „Connect a computer“ drücken und den Code hier eingeben."
          )}
        </p>
        <label htmlFor="connect-code" className="field-label">{t("رمز الربط", "Connection code", "Verbindungscode")}</label>
        <input
          id="connect-code"
          name="connectCode"
          className="ltr-num"
          dir="ltr"
          autoFocus
          autoComplete="off"
          autoCapitalize="characters"
          maxLength={12}
          placeholder="ABCD-2345"
          value={code}
          onChange={(e) => setCode(e.target.value.toUpperCase())}
        />
        {error && <div className="banner banner-danger" role="alert"><span>{error}</span></div>}
        <button type="submit" className="btn-primary btn-block" disabled={busy || code.replace(/[^A-Z0-9]/g, "").length < 8}>
          {busy ? t("جارٍ الربط…", "Connecting…", "Wird verbunden…") : t("ربط", "Connect", "Verbinden")}
        </button>
        {onClose && (
          <button type="button" className="btn-ghost btn-block" disabled={busy} onClick={onClose}>{t("إلغاء", "Cancel", "Abbrechen")}</button>
        )}
      </form>
    </div>
  );
}
