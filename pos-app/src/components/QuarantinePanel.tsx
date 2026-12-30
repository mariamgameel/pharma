import React, { useState } from "react";
import { CheckCircle2, ShieldAlert, Trash2 } from "lucide-react";
import { evaluateExpiry } from "../lib/expiry";
import { tr } from "../lib/i18n";
import type { Approval } from "../lib/approval";
import { localDateTime } from "../lib/localTime";
import { StockChange } from "../lib/serverCatalog";
import { Language, OfflineSaleRecord, QuarantineDecision } from "../types/pharmacy";
import { ApproverOption, PinKeypadDialog } from "./PinKeypadDialog";

interface Props {
  lang: Language;
  sales: OfflineSaleRecord[];
  quarantineDecisions: QuarantineDecision[];
  pharmacistApprovers: ApproverOption[];
  verifyApproverPin: (approverName: string, pin: string, change: StockChange) => Promise<{ ok: boolean; approval?: Approval; error?: string }>;
  prepareDecision: (returnRecord: OfflineSaleRecord, action: "release" | "dispose") => StockChange;
  onResolveQuarantine: (returnRecord: OfflineSaleRecord, change: StockChange, approval: Approval) => void;
  /** Decisions the back office has not posted yet. */
  unsent: StockChange[];
}

/** §12.3 Quarantine queue: sunken cards, seal/storage/expiry checklist, §9.4 PIN pad for Release or Dispose. */
export function QuarantinePanel({
  lang,
  sales,
  quarantineDecisions,
  pharmacistApprovers,
  verifyApproverPin,
  prepareDecision,
  onResolveQuarantine,
  unsent,
}: Props) {
  const t = (ar: string, en: string, de: string) => tr(lang, ar, en, de);
  const [checks, setChecks] = useState<Record<string, { seal: boolean; storage: boolean; expiry: boolean }>>({});
  const [pendingAction, setPendingAction] = useState<{ ret: OfflineSaleRecord; action: "release" | "dispose" } | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const resolvedMap = new Map(quarantineDecisions.map((d) => [d.returnId, d]));
  const pendingReturns = sales.filter((s) => s.isReturn && !resolvedMap.has(s.offlineClientId));

  function getChecklist(id: string) {
    return checks[id] || { seal: false, storage: false, expiry: false };
  }

  function toggleCheck(id: string, field: "seal" | "storage" | "expiry") {
    setChecks((prev) => {
      const cur = prev[id] || { seal: false, storage: false, expiry: false };
      return { ...prev, [id]: { ...cur, [field]: !cur[field] } };
    });
  }

  return (
    <div className="stack-lg" data-density="comfortable">
      <section className="card">
        <div className="card-head">
          <div>
            <h2 className="t-h2">{t("مخزن الحجر الصحي للمرتجعات", "Quarantine queue", "Retouren-Quarantäne")}</h2>
            <span className="t-caption">
              {t(
                "كل مرتجع يدخل الحجر تلقائياً ولا يُفرج عنه إلا بعد فحص الصيدلي وتأكيد رمز PIN.",
                "Returned items enter quarantine automatically until a pharmacist checks seal, storage and expiry and approves with PIN.",
                "Retouren gelangen automatisch in Quarantäne, bis ein Apotheker Siegel, Lagerung & Ablauf per PIN freigibt."
              )}
            </span>
          </div>
          <span className={`badge ${pendingReturns.length > 0 ? "badge-warning" : "badge-success"}`}>
            <ShieldAlert size={12} strokeWidth={2} />
            {pendingReturns.length} {t("بانتظار الفحص", "waiting review", "warten auf Prüfung")}
          </span>
        </div>

        {unsent.map((c) => (
          <div key={c.id} className={`banner ${c.note ? "banner-danger" : "banner-warning"}`} role="status">
            <span>
              <span className="ltr-num">{c.returnId}</span>:{" "}
              {c.note
                ? t(`رفض النظام الخلفي القرار وسيُعاد إرساله: ${c.note}`, `The back office refused this decision and it will be sent again: ${c.note}`, `Backoffice hat die Entscheidung abgelehnt, sie wird erneut gesendet: ${c.note}`)
                : t("يُسجل القرار في النظام الخلفي بعد إغلاق وردية المرتجع.", "This decision posts in the back office once the return's shift is closed.", "Wird im Backoffice gebucht, sobald die Schicht der Retoure geschlossen ist.")}
            </span>
          </div>
        ))}

        {feedback && (
          <div className="banner banner-success" role="status">
            <span className="banner-content">
              <CheckCircle2 size={18} />
              {feedback}
            </span>
          </div>
        )}

        {pendingReturns.length === 0 ? (
          <div className="card-nested" style={{ alignItems: "center", textAlign: "center", padding: "32px 20px" }}>
            <span className="icon-tile">
              <CheckCircle2 size={20} strokeWidth={1.75} />
            </span>
            <p className="t-label" style={{ margin: 0 }}>
              {t("لا توجد مرتجعات معلقة في الحجر حالياً.", "No returns waiting in quarantine.", "Keine offenen Retouren in Quarantäne.")}
            </p>
          </div>
        ) : (
          <div className="stack-md">
            {pendingReturns.map((ret) => {
              const chk = getChecklist(ret.offlineClientId);
              const hasExpired = ret.lines.some((l) => evaluateExpiry(l.expiryDate).isExpired);
              const canRelease = !hasExpired && chk.seal && chk.storage && chk.expiry;
              return (
                <div key={ret.offlineClientId} className="card-nested">
                  <div className="row-between">
                    <div className="row-inline">
                      <span className="code-chip">{ret.offlineClientId}</span>
                      <span className="badge badge-warning">
                        <ShieldAlert size={12} />
                        {t("محجوز بالحجر", "Quarantined", "In Quarantäne")}
                      </span>
                    </div>
                    <span className="t-caption ltr-num">{localDateTime(ret.createdAt)}</span>
                  </div>

                  <div className="t-label">{ret.returnReason}</div>
                  <div className="t-caption ltr-num">
                    {t("الأصل:", "Original:", "Original:")} {ret.returnAgainst} ·{" "}
                    {ret.lines.map((l) => `${l.brandNameEn} ×${Math.abs(l.qty)} ${l.sellingUnit} [B# ${l.batchNo}]`).join(", ")}
                  </div>

                  {/* §12.3 Pharmacist inspection checklist */}
                  <div className="row-inline" style={{ marginTop: 4 }}>
                    <label htmlFor={`seal-${ret.offlineClientId}`} className="row-inline t-caption" style={{ cursor: "pointer" }}>
                      <input
                        id={`seal-${ret.offlineClientId}`}
                        type="checkbox"
                        checked={chk.seal}
                        onChange={() => toggleCheck(ret.offlineClientId, "seal")}
                      />
                      {t("الختم سليم", "Seal intact", "Siegel intakt")}
                    </label>
                    <label htmlFor={`stor-${ret.offlineClientId}`} className="row-inline t-caption" style={{ cursor: "pointer" }}>
                      <input
                        id={`stor-${ret.offlineClientId}`}
                        type="checkbox"
                        checked={chk.storage}
                        onChange={() => toggleCheck(ret.offlineClientId, "storage")}
                      />
                      {t("التخزين مطابق", "Storage verified", "Lagerung geprüft")}
                    </label>
                    <label htmlFor={`exp-${ret.offlineClientId}`} className="row-inline t-caption" style={{ cursor: "pointer" }}>
                      <input
                        id={`exp-${ret.offlineClientId}`}
                        type="checkbox"
                        disabled={hasExpired}
                        checked={!hasExpired && chk.expiry}
                        onChange={() => toggleCheck(ret.offlineClientId, "expiry")}
                      />
                      {t("الصلاحية سارية", "Expiry valid", "Haltbarkeit gültig")}
                    </label>
                  </div>

                  <div className="row-between" style={{ marginTop: 6 }}>
                    <span className="t-caption">
                      {hasExpired
                        ? t("انتهت الصلاحية: الإعدام فقط", "Expired: can only be disposed", "Abgelaufen: nur Entsorgung möglich")
                        : !canRelease &&
                        t("أكمل قائمة الفحص للإفراج للرف", "Complete checklist above to enable Release to shelf", "Checkliste ausfüllen für Freigabe")}
                    </span>
                    <div className="row-inline">
                      <button
                        type="button"
                        className="btn-primary btn-sm"
                        disabled={!canRelease}
                        onClick={() => setPendingAction({ ret, action: "release" })}
                      >
                        <CheckCircle2 size={15} />
                        {t("إفراج للرف", "Release to shelf", "Für Verkauf freigeben")}
                      </button>
                      <button
                        type="button"
                        className="btn-danger btn-sm"
                        onClick={() => setPendingAction({ ret, action: "dispose" })}
                      >
                        <Trash2 size={15} />
                        {t("إعدام", "Dispose", "Entsorgen")}
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {quarantineDecisions.length > 0 && (
        <section className="card">
          <h3 className="t-h2">{t("سجل قرارات الحجر", "Quarantine audit log", "Quarantäne-Protokoll")}</h3>
          <div className="stack-sm">
            {[...quarantineDecisions].reverse().map((d) => (
              <div key={d.returnId} className="card-nested">
                <div className="row-between">
                  <div className="row-inline">
                    <span className="code-chip">{d.returnId}</span>
                    <span className={`badge ${d.action === "release" ? "badge-success" : "badge-neutral"}`}>
                      {d.action === "release" ? t("أُفرج للرف", "Released to shelf", "Freigegeben") : t("أُعدم", "Disposed", "Entsorgt")}
                    </span>
                  </div>
                  <span className="t-caption ltr-num">
                    {d.resolvedBy} · {localDateTime(d.resolvedAt)}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {pendingAction && (
        <PinKeypadDialog
          lang={lang}
          title={t("يلزم اعتماد صيدلي", "Approval needed", "Freigabe erforderlich")}
          reasonLine={
            pendingAction.action === "release"
              ? t(`إفراج المرتجع ${pendingAction.ret.offlineClientId} للرف القابل للبيع`, `Release ${pendingAction.ret.offlineClientId} back to sellable stock`, `Retoure ${pendingAction.ret.offlineClientId} für Verkauf freigeben`)
              : t(`إعدام وشطب المرتجع ${pendingAction.ret.offlineClientId} من الحجر`, `Dispose ${pendingAction.ret.offlineClientId} from quarantine`, `Retoure ${pendingAction.ret.offlineClientId} aus Quarantäne entsorgen`)
          }
          approvers={pharmacistApprovers}
          onVerify={async (approverName, pin) => {
            const change = prepareDecision(pendingAction.ret, pendingAction.action);
            const res = await verifyApproverPin(approverName, pin, change);
            if (!res.ok || !res.approval) return { ok: false, error: res.error };
            onResolveQuarantine(pendingAction.ret, change, res.approval);
            setFeedback(
              pendingAction.action === "release"
                ? t(`تم الإفراج عن ${pendingAction.ret.offlineClientId} وإعادة المخزون للرف.`, `Released ${pendingAction.ret.offlineClientId} and restored shelf stock.`, `${pendingAction.ret.offlineClientId} freigegeben und Bestand wiederhergestellt.`)
                : t(`تم شطب ${pendingAction.ret.offlineClientId} من الحجر الصحي.`, `Disposed ${pendingAction.ret.offlineClientId} from quarantine.`, `${pendingAction.ret.offlineClientId} aus Quarantäne entsorgt.`)
            );
            setPendingAction(null);
            return { ok: true };
          }}
          onClose={() => setPendingAction(null)}
        />
      )}
    </div>
  );
}
