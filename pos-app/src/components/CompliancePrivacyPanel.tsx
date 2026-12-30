import React, { useState } from "react";
import { RefreshCw } from "lucide-react";
import { backofficeApi } from "../lib/backofficeApi";
import { localDateTime } from "../lib/localTime";
import { SyncConfig } from "../lib/sync";
import { Language } from "../types/pharmacy";
import { Form, Loaded, Panel, Row, Table, Tabs, translator, useAction, useLoad } from "./officeKit";
import { ReportCentre } from "./ReportCentre";

interface Props {
  lang: Language;
  erpConfig: SyncConfig;
}

/** Tax documents, pack tracking and privacy duties, all as recorded in the back office (CMP-*, DP-01..10). */
export function CompliancePrivacyPanel({ lang, erpConfig }: Props) {
  const t = translator(lang);
  const act = useAction(lang);
  const [tab, setTab] = useState<"tax" | "tnt" | "privacy">("tax");
  const [sent, setSent] = useState(0);
  return (
    <Panel
      title={t("الامتثال وحماية البيانات", "Compliance and data protection", "Compliance und Datenschutz")}
      tabs={
        <Tabs
          value={tab}
          onChange={setTab}
          tabs={[
            ["tax", t("المستندات الضريبية", "Tax documents", "Steuerbelege")],
            ["tnt", t("تتبع الأدوية والنواقص", "Pack tracking and shortages", "Packungsverfolgung")],
            ["privacy", t("حماية البيانات", "Privacy", "Datenschutz")],
          ]}
        />
      }
    >
      {act.banner}
      {tab === "tax" && (
        <>
          <button
            type="button"
            className="btn-primary"
            style={{ alignSelf: "flex-start" }}
            disabled={act.busy}
            onClick={async () => {
              const ok = await act.run(() => backofficeApi.retryFailedCompliance(erpConfig), (d) => t(`أُعيدت جدولة ${d.requeued} مستندات.`, `${d.requeued} failed documents will be sent again.`, `${d.requeued} Belege werden erneut gesendet.`));
              if (ok) setSent((n) => n + 1);
            }}
          >
            <RefreshCw size={14} /> {t("إعادة إرسال الفاشل", "Send failed ones again", "Fehlgeschlagene erneut senden")}
          </button>
          <ReportCentre key={sent} lang={lang} erpConfig={erpConfig} only={["tax_log"]} />
        </>
      )}
      {tab === "tnt" && (
        <>
          <ReportCentre lang={lang} erpConfig={erpConfig} only={["track_and_trace_log", "serials"]} />
          <Shortages lang={lang} erpConfig={erpConfig} />
        </>
      )}
      {tab === "privacy" && <Privacy lang={lang} erpConfig={erpConfig} />}
    </Panel>
  );
}

function Shortages({ lang, erpConfig }: Props) {
  const t = translator(lang);
  const act = useAction(lang);
  const notices = useLoad(() => backofficeApi.listShortageNotices(erpConfig), []);
  return (
    <div className="stack-md">
      <h3 className="t-h3">{t("إشعارات نقص الدواء (السعودية: قبل 6 أشهر)", "Shortage notices (Saudi Arabia: 6 months ahead)", "Engpassmeldungen (Saudi-Arabien: 6 Monate vorher)")}</h3>
      {act.banner}
      <Form
        busy={act.busy}
        button={t("تسجيل الإشعار", "File notice", "Meldung abgeben")}
        fields={[
          { name: "item_code", label: t("كود الصنف", "Item code", "Artikelcode"), required: true },
          { name: "sfda_code", label: t("كود SFDA", "SFDA code", "SFDA-Code") },
          { name: "expected_date", label: t("تاريخ النقص المتوقع", "Shortage expected on", "Engpass erwartet am"), type: "date", required: true },
          { name: "reason", label: t("السبب", "Reason", "Grund"), required: true },
        ]}
        onSubmit={async (v) => {
          const ok = await act.run(() => backofficeApi.fileShortageNotice(erpConfig, v), t("تم التسجيل.", "Notice filed.", "Meldung gespeichert."));
          if (ok) void notices.reload();
          return Boolean(ok);
        }}
      />
      <Loaded lang={lang} of={notices}>
        {(rows) => (
          <Table lang={lang} rows={rows} columns={[
            { label: t("الصنف", "Item", "Artikel"), show: (r) => r.item_code },
            { label: t("متوقع في", "Expected", "Erwartet"), show: (r) => r.expected_date },
            { label: t("السبب", "Reason", "Grund"), show: (r) => r.reason },
            { label: t("المهلة", "Notice given", "Vorlauf"), show: (r) => <span className={`badge ${r.meets_rule ? "badge-success" : "badge-danger"}`}>{r.lead_days} {t("يوم", "days", "Tage")}{r.meets_rule ? "" : ` · ${t("أقل من 6 أشهر", "under 6 months", "unter 6 Monaten")}`}</span> },
            { label: t("حالة الإرسال", "Sending", "Versand"), show: (r) => r.service_status || "—" },
          ]} />
        )}
      </Loaded>
    </div>
  );
}

function Privacy({ lang, erpConfig }: Props) {
  const t = translator(lang);
  const act = useAction(lang);
  const [draft, setDraft] = useState("");
  const records = useLoad(() => backofficeApi.getPrivacyRecords(erpConfig), []);
  async function save(v: Row, done: string) {
    const ok = await act.run(() => backofficeApi.saveBreach(erpConfig, v), done);
    if (ok) void records.reload();
    return Boolean(ok);
  }
  const step = (b: Row, name: string, label: string) => (
    <button type="button" className="btn-soft btn-sm" disabled={act.busy} onClick={() => void save({ title: b.title, summary: b.summary || "", affected: b.affected_records_estimate || 0, name: b.name, step: name }, t("تم التسجيل.", "Recorded.", "Erfasst."))}>{label}</button>
  );
  const hoursLeft = (deadline: string) => Math.floor((new Date(String(deadline).replace(" ", "T")).getTime() - Date.now()) / 3_600_000);
  return (
    <div className="stack-md">
      {act.banner}
      <h3 className="t-h3">{t("حوادث تسرب البيانات (إخطار خلال 72 ساعة)", "Data breaches (report within 72 hours)", "Datenpannen (Meldung binnen 72 Stunden)")}</h3>
      <Form
        busy={act.busy}
        button={t("تسجيل حادث", "Record breach", "Vorfall erfassen")}
        fields={[
          { name: "title", label: t("العنوان", "Title", "Titel"), required: true },
          { name: "detected_at", label: t("وقت الاكتشاف (فارغ = الآن)", "Found at (empty = now)", "Entdeckt am (leer = jetzt)"), type: "datetime-local" },
          { name: "affected", label: t("عدد السجلات المتأثرة", "Records affected", "Betroffene Datensätze"), type: "number", min: 0, step: "1", required: true },
          { name: "summary", label: t("ماذا حدث؟", "What happened?", "Was ist passiert?"), type: "textarea", required: true },
        ]}
        onSubmit={(v) => save({ ...v, detected_at: v.detected_at ? `${v.detected_at.replace("T", " ")}:00` : null }, t("تم تسجيل الحادث.", "Breach recorded.", "Vorfall erfasst."))}
      />
      {draft && <pre className="receipt-paper" dir="auto" style={{ whiteSpace: "pre-wrap" }}>{draft}</pre>}
      <Loaded lang={lang} of={records}>
        {(p) => (
          <>
            <Table lang={lang} rows={p.breaches} empty={t("لا توجد حوادث مسجلة.", "No breaches recorded.", "Keine Vorfälle.")} columns={[
              { label: t("الحادث", "Breach", "Vorfall"), show: (b) => <><strong>{b.title}</strong><div className="t-caption">{b.name} · {b.status}</div></> },
              { label: t("اكتُشف", "Found", "Entdeckt"), show: (b) => localDateTime(String(b.detected_at).replace(" ", "T")) },
              { label: t("المهلة", "Deadline", "Frist"), show: (b) => b.authority_notified_at ? <span className="badge badge-success">{t("تم الإخطار", "Authority told", "Gemeldet")}</span> : <span className={`badge ${hoursLeft(b.deadline_72h) < 24 ? "badge-danger" : "badge-warning"}`}>{hoursLeft(b.deadline_72h) >= 0 ? t(`${hoursLeft(b.deadline_72h)} ساعة متبقية`, `${hoursLeft(b.deadline_72h)} hours left`, `noch ${hoursLeft(b.deadline_72h)} Stunden`) : t("انتهت المهلة", "Overdue", "Überfällig")}</span> },
              { label: "", show: (b) => (
                <div className="row-inline">
                  {(["authority", "data_subjects"] as const).map((who) => (
                    <button key={who} type="button" className="btn-soft btn-sm" disabled={act.busy} onClick={async () => {
                      const d = await act.run(() => backofficeApi.generateBreachDraft(erpConfig, b.name, who, lang), t("المسودة جاهزة بالأسفل.", "The draft is ready below.", "Entwurf steht unten."));
                      if (d) setDraft(`${d.subject}\n\n${d.body}`);
                    }}>{who === "authority" ? t("مسودة للجهة", "Draft for authority", "Entwurf Behörde") : t("مسودة للعملاء", "Draft for customers", "Entwurf Betroffene")}</button>
                  ))}
                  {!b.authority_notified_at && step(b, "authority", t("أُخطرت الجهة", "Authority told", "Behörde informiert"))}
                  {!b.subjects_notified_at && step(b, "subjects", t("أُخطر العملاء", "Customers told", "Betroffene informiert"))}
                  {b.status !== "Closed" && step(b, "closed", t("إغلاق", "Close", "Abschließen"))}
                </div>
              ) },
            ]} />
            <h3 className="t-h3">{t("مدة الاحتفاظ بالبيانات", "How long records are kept", "Aufbewahrungsfristen")}</h3>
            <Table lang={lang} rows={p.retention} columns={[
              { label: t("السجل", "Record", "Datensatz"), show: (r) => r.record_type },
              { label: t("السنوات", "Years", "Jahre"), number: true, show: (r) => r.retention_years },
              { label: t("إخفاء الهوية تلقائياً", "Identity removed automatically", "Automatisch anonymisiert"), show: (r) => (r.auto_anonymize_enabled ? t("نعم", "Yes", "Ja") : t("لا", "No", "Nein")) },
              { label: t("السند", "Legal basis", "Rechtsgrundlage"), show: (r) => r.legal_basis_note },
            ]} />
            <h3 className="t-h3">{t("سجل أنشطة المعالجة", "Register of data uses", "Verarbeitungsverzeichnis")}</h3>
            <Table lang={lang} rows={p.register} columns={[
              { label: t("النشاط", "Activity", "Tätigkeit"), show: (r) => <><strong>{r.activity_name}</strong><div className="t-caption">{r.purpose}</div></> },
              { label: t("السند", "Legal basis", "Rechtsgrundlage"), show: (r) => r.legal_basis },
              { label: t("البيانات", "Data", "Daten"), show: (r) => <>{r.data_categories}{r.contains_health_data ? <span className="badge badge-warning">{t("صحية", "health", "Gesundheit")}</span> : null}</> },
              { label: t("يصل إلى", "Shared with", "Empfänger"), show: (r) => r.recipients || "—" },
              { label: t("المدة", "Kept for", "Dauer"), show: (r) => r.retention_period || "—" },
            ]} />
            <Form
              busy={act.busy}
              button={t("إضافة نشاط", "Add activity", "Tätigkeit hinzufügen")}
              fields={[
                { name: "activity_name", label: t("النشاط", "Activity", "Tätigkeit"), required: true },
                { name: "purpose", label: t("الغرض", "Purpose", "Zweck"), required: true },
                { name: "legal_basis", label: t("السند القانوني", "Legal basis", "Rechtsgrundlage"), required: true, options: [["Explicit Consent", t("موافقة صريحة", "Explicit consent", "Einwilligung")], ["Legal Obligation", t("التزام قانوني", "Legal obligation", "Gesetzliche Pflicht")], ["Contract Performance", t("تنفيذ عقد", "Contract", "Vertrag")], ["Vital Interest", t("مصلحة حيوية", "Vital interest", "Lebenswichtiges Interesse")]] },
                { name: "data_categories", label: t("البيانات", "Data used", "Datenkategorien"), required: true },
                { name: "recipients", label: t("يصل إلى", "Shared with", "Empfänger") },
                { name: "retention_period", label: t("المدة", "Kept for", "Dauer") },
                { name: "contains_health_data", label: t("بيانات صحية", "Health data", "Gesundheitsdaten"), type: "checkbox" },
              ]}
              onSubmit={async (v) => {
                const ok = await act.run(() => backofficeApi.saveProcessingActivity(erpConfig, { ...v, contains_health_data: v.contains_health_data ? 1 : 0 }), t("تم الحفظ.", "Saved.", "Gespeichert."));
                if (ok) void records.reload();
                return Boolean(ok);
              }}
            />
          </>
        )}
      </Loaded>
    </div>
  );
}
