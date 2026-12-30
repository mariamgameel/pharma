import React, { useState } from "react";
import { Download } from "lucide-react";
import { backofficeApi, ReportData } from "../lib/backofficeApi";
import { downloadBase64 } from "../lib/download";
import { localDateIso } from "../lib/localTime";
import { SyncConfig } from "../lib/sync";
import { Language } from "../types/pharmacy";
import { Form, Loaded, money, num, PeriodPicker, Row, Table, translator, useAction, useLoad } from "./officeKit";

const cell = (type: string, v: any) =>
  v === null || v === undefined || v === "" ? "—" : type === "money" ? money(v) : type === "percent" ? `${num(v).toFixed(1)}%` : type === "number" ? num(v).toLocaleString("en-US", { maximumFractionDigits: 2 }) : String(v);

export function ReportTable({ lang, data }: { lang: Language; data: ReportData }) {
  const t = translator(lang);
  const cols = data.columns;
  const hasTotals = data.rows.length > 0 && Object.keys(data.totals).length > 0;
  return (
    <>
      <Table
        lang={lang}
        columns={cols.map((c) => ({ label: c.label[lang] || c.label.en, number: c.type !== "text" && c.type !== "date", show: (r) => cell(c.type, r[c.field]) }))}
        rows={data.rows}
        empty={t("لا توجد بيانات في هذه الفترة.", "Nothing in this period.", "Keine Daten in diesem Zeitraum.")}
        foot={hasTotals ? cols.map((c, n) => (c.field in data.totals ? money(data.totals[c.field]) : n === 0 ? t("الإجمالي", "Total", "Summe") : "")) : undefined}
      />
      {data.cut_off && <span className="t-caption">{t("يظهر أول جزء فقط. اختر فترة أقصر لرؤية الكل.", "Only the first rows are shown. Choose a shorter period to see all.", "Nur die ersten Zeilen. Kürzeren Zeitraum wählen.")}</span>}
    </>
  );
}

/** One report for a period, with its file downloads. Also opened from the dashboard and other screens. */
export function ReportView({ lang, erpConfig, reportKey, from, to, branch }: { lang: Language; erpConfig: SyncConfig; reportKey: string; from: string; to: string; branch?: string }) {
  const t = translator(lang);
  const report = useLoad(() => backofficeApi.runReport(erpConfig, reportKey, from, to, branch), [reportKey, from, to, branch]);
  const act = useAction(lang);
  async function save(format: string) {
    const file = await act.run(() => backofficeApi.exportReport(erpConfig, reportKey, format, from, to, lang, branch), t("تم حفظ الملف.", "File saved.", "Datei gespeichert."));
    if (file) downloadBase64(file.filename, file.content_base64);
  }
  return (
    <div className="stack-sm">
      {act.banner}
      <div className="row-inline">
        {["xlsx", "csv", "pdf"].map((f) => (
          <button key={f} type="button" className="btn-soft btn-sm" disabled={act.busy || !report.data} onClick={() => void save(f)}><Download size={13} /> {f === "xlsx" ? "Excel" : f.toUpperCase()}</button>
        ))}
      </div>
      <Loaded lang={lang} of={report}>{(data) => <ReportTable lang={lang} data={data} />}</Loaded>
    </div>
  );
}

export const monthStart = () => `${localDateIso().slice(0, 8)}01`;

export function ReportCentre({ lang, erpConfig, only, start }: { lang: Language; erpConfig: SyncConfig; only?: string[]; start?: string }) {
  const t = translator(lang);
  const [[from, to], setPeriod] = useState([monthStart(), localDateIso()]);
  const [chosen, setChosen] = useState(start || "");
  const list = useLoad(() => backofficeApi.listReports(erpConfig), []);
  return (
    <div className="stack-md">
      <Loaded lang={lang} of={list}>
        {(all) => {
          const reports = only ? all.filter((r) => only.includes(r.key)) : all;
          const key = reports.some((r) => r.key === chosen) ? chosen : reports[0]?.key;
          return (
            <>
              <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
                <label className="row-inline t-label">{t("التقرير", "Report", "Bericht")}
                  <select value={key} onChange={(e) => setChosen(e.target.value)}>
                    {reports.map((r) => <option key={r.key} value={r.key}>{r.title[lang] || r.title.en}</option>)}
                  </select>
                </label>
                <PeriodPicker lang={lang} from={from} to={to} onChange={(a, b) => setPeriod([a, b])} />
              </div>
              {key && <ReportView lang={lang} erpConfig={erpConfig} reportKey={key} from={from} to={to} />}
            </>
          );
        }}
      </Loaded>
    </div>
  );
}

export function ReportSchedules({ lang, erpConfig }: { lang: Language; erpConfig: SyncConfig }) {
  const t = translator(lang);
  const act = useAction(lang);
  const reports = useLoad(() => backofficeApi.listReports(erpConfig), []);
  const schedules = useLoad(() => backofficeApi.listReportSchedules(erpConfig), []);
  const often: [string, string][] = [["Daily", t("يومياً", "Daily", "Täglich")], ["Weekly", t("أسبوعياً", "Weekly", "Wöchentlich")], ["Monthly", t("شهرياً", "Monthly", "Monatlich")]];
  const title = (key: string) => {
    const r = reports.data?.find((x) => x.key === key);
    return r ? r.title[lang] || r.title.en : key;
  };
  async function save(v: Row, name?: string) {
    const ok = await act.run(() => backofficeApi.saveReportSchedule(erpConfig, { ...v, language: v.language || lang, name }), t("تم الحفظ.", "Saved.", "Gespeichert."));
    if (ok) void schedules.reload();
    return Boolean(ok);
  }
  return (
    <div className="stack-md">
      {act.banner}
      <Loaded lang={lang} of={reports}>
        {(all) => (
          <Form
            busy={act.busy}
            button={t("إضافة موعد", "Add schedule", "Zeitplan hinzufügen")}
            fields={[
              { name: "report_key", label: t("التقرير", "Report", "Bericht"), required: true, options: all.map((r) => [r.key, r.title[lang] || r.title.en]) },
              { name: "frequency", label: t("التكرار", "How often", "Häufigkeit"), required: true, options: often },
              { name: "channel", label: t("عبر", "Send by", "Senden per"), required: true, options: [["Email", "Email"], ["WhatsApp", "WhatsApp"]] },
              { name: "recipient", label: t("البريد أو الهاتف", "Email or phone", "E-Mail oder Telefon"), required: true },
              { name: "file_format", label: t("نوع الملف", "File", "Datei"), required: true, options: [["xlsx", "Excel"], ["pdf", "PDF"]] },
            ]}
            onSubmit={(v) => save(v)}
          />
        )}
      </Loaded>
      <Loaded lang={lang} of={schedules}>
        {(rows) => (
          <Table
            lang={lang}
            rows={rows}
            empty={t("لا توجد تقارير مجدولة.", "No reports are scheduled.", "Keine geplanten Berichte.")}
            columns={[
              { label: t("التقرير", "Report", "Bericht"), show: (r) => title(r.report_key) },
              { label: t("التكرار", "How often", "Häufigkeit"), show: (r) => often.find(([k]) => k === r.frequency)?.[1] },
              { label: t("إلى", "To", "An"), show: (r) => `${r.channel}: ${r.recipient}` },
              { label: t("آخر إرسال", "Last sent", "Zuletzt"), show: (r) => `${r.last_sent_on || "—"} ${r.last_result || ""}` },
              {
                label: "",
                show: (r) => (
                  <button type="button" className="btn-soft btn-sm" disabled={act.busy} onClick={() => void save({ report_key: r.report_key, frequency: r.frequency, channel: r.channel, recipient: r.recipient, file_format: r.file_format, language: r.language, branch: r.branch_warehouse, active: !r.active }, r.name)}>
                    {r.active ? t("إيقاف", "Stop", "Stoppen") : t("تشغيل", "Start", "Starten")}
                  </button>
                ),
              },
            ]}
          />
        )}
      </Loaded>
    </div>
  );
}
