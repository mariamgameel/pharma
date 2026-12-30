import React, { useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import { backofficeApi } from "../lib/backofficeApi";
import { downloadBase64, downloadText } from "../lib/download";
import { localDateIso } from "../lib/localTime";
import { SyncConfig } from "../lib/sync";
import { InsuranceContract, Language } from "../types/pharmacy";
import { Form, Loaded, money, num, Panel, Row, Stat, Table, Tabs, translator, useAction, useLoad } from "./officeKit";
import { ReportCentre } from "./ReportCentre";

interface Props {
  lang: Language;
  currency: string;
  countryPack?: string;
  contracts: InsuranceContract[];
  erpConfig: SyncConfig;
}

const OPEN = ["Submitted", "Resubmitted", "Approved"];

/** Insurers, cover checks, claims, answers, payments and ageing (INS-01..05). */
export function InsurancePanel({ lang, currency, countryPack, contracts, erpConfig }: Props) {
  const t = translator(lang);
  const [tab, setTab] = useState<"claims" | "payment" | "eligibility" | "contracts" | "reports">("claims");
  return (
    <Panel
      title={t("التأمين والمطالبات", "Insurance and claims", "Versicherung und Ansprüche")}
      tabs={
        <Tabs
          value={tab}
          onChange={setTab}
          tabs={[
            ["claims", t("المطالبات", "Claims", "Ansprüche")],
            ["payment", t("مطابقة السداد", "Match a payment", "Zahlung zuordnen")],
            ["eligibility", t("فحص التغطية", "Check cover", "Deckung prüfen")],
            ["contracts", t("العقود", "Contracts", "Verträge")],
            ["reports", t("التقارير", "Reports", "Berichte")],
          ]}
        />
      }
    >
      {tab === "claims" && <Claims lang={lang} currency={currency} erpConfig={erpConfig} saudi={countryPack === "Saudi Arabia"} />}
      {tab === "payment" && <PaymentMatch lang={lang} currency={currency} erpConfig={erpConfig} />}
      {tab === "eligibility" && <Eligibility lang={lang} erpConfig={erpConfig} />}
      {tab === "reports" && <ReportCentre lang={lang} erpConfig={erpConfig} only={["insurance_ageing", "insurance_rejections", "claims"]} />}
      {tab === "contracts" && (
        <Table
          lang={lang}
          rows={contracts as unknown as Row[]}
          columns={[
            { label: t("الشركة", "Insurer", "Versicherer"), show: (c) => c.insurerName },
            { label: t("الكود", "Code", "Code"), show: (c) => c.contractCode },
            { label: t("الفئة", "Class", "Klasse"), show: (c) => c.policyClass },
            { label: t("نسبة التحمل", "Co-pay", "Zuzahlung"), number: true, show: (c) => `${c.copayPct}%` },
            { label: t("أقصى تحمل", "Co-pay limit", "Obergrenze"), number: true, show: (c) => (c.maxCopayCap ? `${money(c.maxCopayCap)} ${currency}` : "—") },
          ]}
        />
      )}
    </Panel>
  );
}

function Claims({ lang, currency, erpConfig, saudi }: { lang: Language; currency: string; erpConfig: SyncConfig; saudi: boolean }) {
  const t = translator(lang);
  const act = useAction(lang);
  const [status, setStatus] = useState("");
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const [open, setOpen] = useState("");
  const [nphies, setNphies] = useState<Row | null>(null);
  const claims = useLoad(() => backofficeApi.listClaims(erpConfig, status), [status]);
  const names = Object.keys(picked).filter((k) => picked[k]);
  const statuses: Record<string, string> = {
    Draft: t("مسودة", "Draft", "Entwurf"), Submitted: t("مُرسلة", "Submitted", "Eingereicht"), Approved: t("مقبولة", "Approved", "Genehmigt"),
    Rejected: t("مرفوضة", "Rejected", "Abgelehnt"), Resubmitted: t("أُعيد إرسالها", "Resubmitted", "Erneut eingereicht"), Paid: t("مدفوعة", "Paid", "Bezahlt"),
  };
  async function after(ok: unknown) {
    if (ok) await claims.reload();
    return Boolean(ok);
  }
  async function exportBatch(format: "csv" | "xlsx" | "pdf") {
    const res = await act.run(() => backofficeApi.exportTpaBatch(erpConfig, names, format), t("تم حفظ الملف.", "File saved.", "Datei gespeichert."));
    if (!res) return;
    const file = res[`${format}_base64`];
    if (file) downloadBase64(res.filename, file);
    else downloadText(res.filename.replace(/\.(xlsx|pdf)$/, ".csv"), res.csv, "text/csv;charset=utf-8");
    setPicked({});
    await claims.reload();
  }
  return (
    <div className="stack-md">
      {act.banner}
      <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
        <select aria-label={t("الحالة", "Status", "Status")} value={status} onChange={(e) => { setStatus(e.target.value); setPicked({}); }}>
          <option value="">{t("كل الحالات", "All statuses", "Alle Status")}</option>
          {Object.entries(statuses).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </select>
        <div className="row-inline">
          <span className="t-caption">{t(`محدد: ${names.length}`, `${names.length} selected`, `${names.length} ausgewählt`)}</span>
          {(["xlsx", "csv", "pdf"] as const).map((f) => (
            <button key={f} type="button" className="btn-soft btn-sm" disabled={!names.length || act.busy} onClick={() => void exportBatch(f)}><Download size={13} /> {f === "xlsx" ? "Excel" : f.toUpperCase()}</button>
          ))}
        </div>
      </div>
      <Loaded lang={lang} of={claims}>
        {(rows) => {
          const current = rows.find((r) => r.name === open);
          return (
            <>
              <div className="office-stats">
                <Stat label={t("مستحق من الشركات", "Owed by insurers", "Offen bei Versicherern")} value={`${money(rows.filter((r) => OPEN.includes(r.status)).reduce((s, r) => s + num(r.insurer_share), 0))} ${currency}`} />
                <Stat label={t("مرفوضة", "Rejected", "Abgelehnt")} value={rows.filter((r) => r.status === "Rejected").length} />
              </div>
              {current && (
                <div className="card-nested stack-sm">
                  <div className="row-between"><strong>{current.name} · {current.insurer_name}</strong><button type="button" className="btn-ghost btn-sm" onClick={() => setOpen("")}>{t("إغلاق", "Close", "Schließen")}</button></div>
                  <span className="t-caption">{t("الفاتورة", "Sale", "Beleg")}: {current.pos_invoice} · {t("حصة المريض", "Patient pays", "Patientenanteil")}: {money(current.patient_share)}{current.prior_auth_status ? ` · ${t("الموافقة المسبقة", "Prior approval", "Vorabgenehmigung")}: ${current.prior_auth_status}` : ""}</span>
                  {current.rejection_reason && <span className="t-caption" style={{ whiteSpace: "pre-wrap" }}>{current.rejection_reason}</span>}
                  {current.status === "Rejected" ? (
                    <Form
                      key={`fix-${current.name}`}
                      busy={act.busy}
                      button={t("إعادة الإرسال", "Send again", "Erneut einreichen")}
                      fields={[
                        { name: "note", label: t("ما الذي تم تصحيحه؟", "What was corrected?", "Was wurde korrigiert?"), required: true },
                        { name: "amount", label: t("المبلغ المصحح (اختياري)", "Corrected amount (optional)", "Korrigierter Betrag (optional)"), type: "number", min: 0.01 },
                      ]}
                      onSubmit={async (v) => after(await act.run(() => backofficeApi.resubmitClaim(erpConfig, current.name, v.note, v.amount ? num(v.amount) : undefined), t("أُعيد إرسال المطالبة.", "The claim was sent again.", "Anspruch erneut eingereicht.")))}
                    />
                  ) : (
                    <Form
                      key={`answer-${current.name}`}
                      busy={act.busy}
                      button={t("حفظ رد الشركة", "Save the insurer's answer", "Antwort speichern")}
                      fields={[
                        { name: "decision", label: t("الرد", "Answer", "Antwort"), required: true, options: [...(OPEN.includes(current.status) ? ([["Approved", statuses.Approved], ["Rejected", statuses.Rejected]] as [string, string][]) : []), ["Prior Approved", t("وافقت مسبقاً", "Prior approval given", "Vorabgenehmigung erteilt")], ["Prior Refused", t("رفضت الموافقة المسبقة", "Prior approval refused", "Vorabgenehmigung verweigert")]] },
                        { name: "reason", label: t("السبب (عند الرفض)", "Reason (when refused)", "Grund (bei Ablehnung)") },
                        { name: "no", label: t("رقم المطالبة لدى الشركة", "Insurer's claim number", "Nummer beim Versicherer") },
                      ]}
                      onSubmit={async (v) => after(await act.run(() => backofficeApi.decideClaim(erpConfig, current.name, v.decision, v.reason, v.no), t("تم الحفظ.", "Saved.", "Gespeichert.")))}
                    />
                  )}
                  {saudi && (
                    <div className="row-inline">
                      <button type="button" className="btn-soft btn-sm" disabled={act.busy} onClick={async () => after(await act.run(() => backofficeApi.submitNphiesClaim(erpConfig, current.name, "preauthorization"), t("طُلبت الموافقة المسبقة.", "Prior approval requested.", "Vorabgenehmigung angefragt.")))}>{t("طلب موافقة مسبقة (NPHIES)", "Request prior approval (NPHIES)", "Vorabgenehmigung anfragen (NPHIES)")}</button>
                      <button type="button" className="btn-soft btn-sm" disabled={act.busy} onClick={async () => after(await act.run(() => backofficeApi.submitNphiesClaim(erpConfig, current.name, "claim"), t("المطالبة في الطريق إلى NPHIES.", "The claim is on its way to NPHIES.", "Anspruch wird an NPHIES gesendet.")))}>{t("إرسال المطالبة (NPHIES)", "Send claim (NPHIES)", "Anspruch senden (NPHIES)")}</button>
                      <button type="button" className="btn-ghost btn-sm" disabled={act.busy} onClick={async () => setNphies(await act.run(() => backofficeApi.getNphiesStatus(erpConfig, current.name), t("تم التحديث.", "Updated.", "Aktualisiert.")))}><RefreshCw size={13} /> {t("الحالة", "Status", "Status")}</button>
                      {nphies && <span className="t-caption">{[nphies.queue_status, nphies.test_only && t("اختبار فقط", "test only", "nur Test"), nphies.service?.status, nphies.message].filter(Boolean).join(" · ")}</span>}
                    </div>
                  )}
                </div>
              )}
              <Table
                lang={lang}
                rows={rows}
                columns={[
                  { label: "", show: (r) => <input type="checkbox" aria-label={r.name} checked={Boolean(picked[r.name])} onChange={(e) => setPicked({ ...picked, [r.name]: e.target.checked })} /> },
                  { label: t("المطالبة", "Claim", "Anspruch"), show: (r) => r.name },
                  { label: t("التاريخ", "Date", "Datum"), show: (r) => r.day },
                  { label: t("الشركة", "Insurer", "Versicherer"), show: (r) => r.insurer_name },
                  { label: t("الحالة", "Status", "Status"), show: (r) => <span className={`badge ${r.status === "Rejected" ? "badge-danger" : ["Paid", "Approved"].includes(r.status) ? "badge-success" : "badge-neutral"}`}>{statuses[r.status] || r.status}</span> },
                  { label: t("على الشركة", "Insurer pays", "Versicherer zahlt"), number: true, show: (r) => money(r.insurer_share) },
                  { label: t("المدفوع", "Paid", "Bezahlt"), number: true, show: (r) => (r.paid_on ? money(r.paid_amount) : "—") },
                  { label: "", show: (r) => (r.status === "Paid" ? null : <button type="button" className="btn-soft btn-sm" onClick={() => { setOpen(r.name); setNphies(null); }}>{t("فتح", "Open", "Öffnen")}</button>) },
                ]}
              />
            </>
          );
        }}
      </Loaded>
    </div>
  );
}

function PaymentMatch({ lang, currency, erpConfig }: { lang: Language; currency: string; erpConfig: SyncConfig }) {
  const t = translator(lang);
  const act = useAction(lang);
  const [paid, setPaid] = useState<Record<string, string>>({});
  const claims = useLoad(() => backofficeApi.listClaims(erpConfig), []);
  const options = useLoad(() => backofficeApi.getExpenseOptions(erpConfig), []);
  const lines = Object.entries(paid).filter(([, a]) => num(a) > 0).map(([claim, amount]) => ({ claim, amount }));
  return (
    <div className="stack-md">
      {act.banner}
      <Loaded lang={lang} of={claims}>
        {(rows) => (
          <>
            <Table
              lang={lang}
              rows={rows.filter((r) => OPEN.includes(r.status))}
              empty={t("لا توجد مطالبات تنتظر السداد.", "No claims are waiting for payment.", "Keine offenen Ansprüche.")}
              columns={[
                { label: t("المطالبة", "Claim", "Anspruch"), show: (r) => r.name },
                { label: t("الشركة", "Insurer", "Versicherer"), show: (r) => r.insurer_name },
                { label: t("المستحق", "Due", "Fällig"), number: true, show: (r) => money(r.insurer_share) },
                { label: t("المدفوع في هذه الدفعة", "Paid in this payment", "In dieser Zahlung"), number: true, show: (r) => <input type="number" min={0} step="0.01" style={{ width: 120 }} aria-label={r.name} value={paid[r.name] ?? ""} onChange={(e) => setPaid({ ...paid, [r.name]: e.target.value })} /> },
                { label: "", show: (r) => <button type="button" className="btn-ghost btn-sm" onClick={() => setPaid({ ...paid, [r.name]: String(r.insurer_share) })}>{t("كامل", "In full", "Voll")}</button> },
              ]}
            />
            <strong className="ltr-num">{t("إجمالي الدفعة", "Payment total", "Summe")}: {money(lines.reduce((s, l) => s + num(l.amount), 0))} {currency}</strong>
          </>
        )}
      </Loaded>
      <Loaded lang={lang} of={options}>
        {(o) => (
          <Form
            busy={act.busy || !lines.length}
            button={t("تسجيل الدفعة", "Record payment", "Zahlung buchen")}
            initial={{ day: localDateIso() }}
            fields={[
              { name: "ref", label: t("رقم الدفعة لدى الشركة", "Insurer's payment number", "Zahlungsreferenz"), required: true },
              { name: "mode", label: t("وصلت إلى", "Received in", "Eingang auf"), required: true, options: o.paid_from.filter((m: string) => !["Customer Credit", "Insurance Share"].includes(m)).map((m: string) => [m, m]) },
              { name: "day", label: t("التاريخ", "Date", "Datum"), type: "date", required: true },
            ]}
            onSubmit={async (v) => {
              const ok = await act.run(() => backofficeApi.matchClaimPayment(erpConfig, v.ref, lines, v.mode, v.day), (d) =>
                t(`تم تسجيل ${money(d.total)} على ${d.claims} مطالبة. ناقصة: ${d.short.length}`, `Recorded ${money(d.total)} on ${d.claims} claims. Paid short: ${d.short.length}`, `${money(d.total)} auf ${d.claims} Ansprüche gebucht. Unterzahlt: ${d.short.length}`));
              if (ok) {
                setPaid({});
                void claims.reload();
              }
              return Boolean(ok);
            }}
          />
        )}
      </Loaded>
    </div>
  );
}

function Eligibility({ lang, erpConfig }: { lang: Language; erpConfig: SyncConfig }) {
  const t = translator(lang);
  const act = useAction(lang);
  const [answer, setAnswer] = useState<Row | null>(null);
  return (
    <div className="stack-md">
      {act.banner}
      <Form
        keep
        busy={act.busy}
        button={t("فحص", "Check", "Prüfen")}
        fields={[
          { name: "member", label: t("رقم العضوية", "Member number", "Mitgliedsnummer"), required: true },
          { name: "payer", label: t("رقم الشركة لدى NPHIES", "Insurer's NPHIES number", "NPHIES-Nummer des Versicherers"), required: true },
          { name: "patient", label: t("اسم المريض", "Patient's name", "Name des Patienten"), required: true },
        ]}
        onSubmit={async (v) => {
          setAnswer(null);
          // An unanswered check is never "covered": the pharmacy would be left with the bill.
          setAnswer(await act.run(() => backofficeApi.checkNphiesEligibility(erpConfig, v.member, v.payer, v.patient), t("وصل الرد.", "Answer received.", "Antwort erhalten.")));
        }}
      />
      {answer && (
        <Table lang={lang} rows={Object.entries(answer).filter(([, v]) => v !== null && typeof v !== "object").map(([k, v]) => ({ name: k, v }))} columns={[{ label: t("البيان", "Detail", "Angabe"), show: (r) => r.name.replace(/_/g, " ") }, { label: t("القيمة", "Answer", "Wert"), show: (r) => String(r.v) }]} />
      )}
    </div>
  );
}
