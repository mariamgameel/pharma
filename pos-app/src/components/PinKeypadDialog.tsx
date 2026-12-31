import React, { useEffect, useRef, useState } from "react";
import { Check, Delete, ShieldCheck, X } from "lucide-react";
import { tr } from "../lib/i18n";
import { Language } from "../types/pharmacy";

export interface ApproverOption {
  name: string;
  label: string;
}

interface Props {
  lang: Language;
  title: string;
  reasonLine: string;
  detailLine?: string;
  approvers: ApproverOption[];
  defaultApprover?: string;
  onVerify: (approverName: string, pin: string) => Promise<{ ok: boolean; error?: string }>;
  /** Absent when there is nothing to go back to, as on the sign-in screen. */
  onClose?: () => void;
  approverLabel?: string;
}

/** §9.4 PIN approval dialog: 64px keypad, LTR digits, dot indicators, clear reason + attempts left. */
export function PinKeypadDialog({
  lang,
  title,
  reasonLine,
  detailLine,
  approvers,
  defaultApprover,
  onVerify,
  onClose,
  approverLabel,
}: Props) {
  const t = (ar: string, en: string, de: string) => tr(lang, ar, en, de);
  const [selectedApprover, setSelectedApprover] = useState(defaultApprover || approvers[0]?.name || "");
  const [pin, setPin] = useState("");
  const formRef = useRef<HTMLFormElement | null>(null);
  const [error, setError] = useState<string | null>(null);
  // While checking, the dialog can't be closed: the approval may already be on its way.
  const [checking, setChecking] = useState(false);
  const checkingRef = useRef(false);

  // Take focus, so Enter can't also press the button behind the dialog.
  useEffect(() => formRef.current?.focus(), []);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      // Someone is typing a connection code on top of this dialog.
      if (e.target instanceof HTMLElement && e.target.closest("[data-own-keys]")) return;
      if (checkingRef.current) {
        e.preventDefault();
        e.stopImmediatePropagation();
        return;
      }
      const onCancel = e.target instanceof HTMLElement && e.target.closest("[data-pin-cancel]");
      if (e.key === "Enter" && onCancel) return;
      if (/^\d$/.test(e.key) || e.key === "Backspace" || e.key === "Enter") e.preventDefault();
      if (e.key === "Escape") {
        onClose?.();
      } else if (/^\d$/.test(e.key) && pin.length < 6) {
        setPin((p) => p + e.key);
        setError(null);
      } else if (e.key === "Backspace") {
        setPin((p) => p.slice(0, -1));
      } else if (e.key === "Enter" && pin.length >= 4) {
        void submitPin(pin);
      }
    }
    // Before the page's own shortcuts, so Escape can't close the dialog while a PIN is being checked.
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  });

  function pressDigit(d: string) {
    if (pin.length >= 6 || checkingRef.current) return;
    setError(null);
    setPin((p) => p + d);
  }

  async function submitPin(code = pin) {
    if (checkingRef.current) return;
    if (code.length < 4) {
      setError(t("أدخل رمزاً مكوناً من 4 أرقام على الأقل.", "Enter at least 4 digits.", "Mindestens 4 Ziffern eingeben."));
      return;
    }
    checkingRef.current = true;
    setChecking(true);
    setError(null);
    const res = await onVerify(selectedApprover, code).catch(() => ({
      ok: false,
      error: t("تعذر التحقق من الرمز. حاول مرة أخرى.", "Couldn't check the PIN. Try again.", "PIN konnte nicht geprüft werden. Erneut versuchen."),
    }));
    checkingRef.current = false;
    setChecking(false);
    if (!res.ok) {
      setPin("");
      setError(
        res.error || t("رمز PIN غير صحيح.", "Incorrect PIN.", "Falsche PIN.")
      );
    }
  }

  return (
    <div className="overlay-backdrop" role="dialog" aria-modal="true" aria-label={title}>
      <form
        ref={formRef}
        tabIndex={-1}
        style={{ outline: "none" }}
        className="dialog-card"
        onSubmit={(e) => {
          e.preventDefault();
          void submitPin();
        }}
      >
        <div className="row-between">
          <div className="row-inline">
            <span className="icon-tile">
              <ShieldCheck size={20} strokeWidth={1.75} />
            </span>
            <div>
              <h3 className="t-h2">{title}</h3>
              <div className="t-caption">{reasonLine}</div>
            </div>
          </div>
          {onClose && (
            <button type="button" className="btn-icon btn-ghost" data-pin-cancel aria-label="Close" disabled={checking} onClick={onClose}>
              <X size={18} strokeWidth={1.75} />
            </button>
          )}
        </div>

        {detailLine && (
          <div className="banner banner-warning" role="status">
            <span>{detailLine}</span>
          </div>
        )}

        {approvers.length === 0 && (
          <div className="banner banner-warning" role="status">
            <span>{t("يلزم صيدلي أو مدير آخر لاعتماد هذا.", "Another pharmacist or manager has to approve this.", "Ein anderer Apotheker oder die Leitung muss dies freigeben.")}</span>
          </div>
        )}

        <div>
          <label htmlFor="pin-approver-select" className="field-label">
            {approverLabel || t("المُعتمد", "Approver", "Freigeber")}
          </label>
          <select
            id="pin-approver-select"
            name="pinApprover"
            style={{ width: "100%" }}
            value={selectedApprover}
            disabled={checking}
            onChange={(e) => {
              setSelectedApprover(e.target.value);
              setPin("");
              setError(null);
            }}
          >
            {approvers.map((a) => (
              <option key={a.name} value={a.name}>
                {a.label}
              </option>
            ))}
          </select>
        </div>

        {/* Hidden accessible password input for keyboard/assistive tech parity */}
        <input
          id="pin-hidden-input"
          name="pinCode"
          type="password"
          autoComplete="off"
          aria-label={t("رمز PIN", "PIN code", "PIN-Code")}
          value={pin}
          onChange={(e) => setPin(e.target.value.replace(/\D/g, "").slice(0, 6))}
          style={{ position: "absolute", opacity: 0, pointerEvents: "none", width: 1, height: 1 }}
        />

        <div className="pin-dots" aria-hidden="true">
          {Array.from({ length: Math.max(4, pin.length) }, (_, idx) => idx).map((idx) => (
            <span key={idx} className={`pin-dot ${idx < pin.length ? "filled" : ""}`} />
          ))}
        </div>

        {error && (
          <div className="banner banner-danger" role="alert">
            <span>{error}</span>
          </div>
        )}

        <div className="pin-keypad">
          {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((d) => (
            <button key={d} type="button" className="pin-key" onClick={() => pressDigit(d)}>
              {d}
            </button>
          ))}
          <button
            type="button"
            className="pin-key"
            aria-label={t("مسح", "Backspace", "Löschen")}
            onClick={() => setPin((p) => p.slice(0, -1))}
          >
            <Delete size={20} strokeWidth={1.75} />
          </button>
          <button type="button" className="pin-key" onClick={() => pressDigit("0")}>
            0
          </button>
          <button
            type="submit"
            className="pin-key confirm"
            disabled={checking}
            aria-label={t("تأكيد الرمز", "Confirm PIN", "PIN bestätigen")}
          >
            <Check size={22} strokeWidth={2} />
          </button>
        </div>

        {checking && (
          <span className="t-caption" role="status">
            {t("جارٍ التحقق…", "Checking…", "Wird geprüft…")}
          </span>
        )}
        {onClose && (
          <button type="button" className="btn-ghost btn-block" data-pin-cancel disabled={checking} onClick={onClose}>
            {t("إلغاء", "Cancel", "Abbrechen")}
          </button>
        )}
      </form>
    </div>
  );
}
