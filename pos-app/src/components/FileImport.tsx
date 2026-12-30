import React, { useState } from "react";
import { FileUp } from "lucide-react";
import { backofficeApi, fileBase64 } from "../lib/backofficeApi";
import { SyncConfig } from "../lib/sync";
import { Language } from "../types/pharmacy";
import { money, Row, Table, translator, useAction, useLoad } from "./officeKit";

/** Excel or CSV from a supplier or the authority: match its columns, look at it, then import (CAT-06). */
export function FileImport({ lang, erpConfig, onImported }: { lang: Language; erpConfig: SyncConfig; onImported: () => void }) {
  const t = translator(lang);
  const act = useAction(lang);
  const columns = useLoad(() => backofficeApi.listImportColumns(erpConfig), []);
  const [file, setFile] = useState<{ name: string; data: string } | null>(null);
  const [preview, setPreview] = useState<Row | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  async function look(f: { name: string; data: string }, map: Record<string, string>) {
    setPreview(await act.run(() => backofficeApi.previewMappedImport(erpConfig, f.data, f.name, map), (d) => t(`${d.row_count} صف في الملف. راجعها ثم استورد.`, `${d.row_count} rows in the file. Check them, then import.`, `${d.row_count} Zeilen. Prüfen, dann importieren.`)));
  }
  return (
    <section className="card stack-md">
      <div className="card-head">
        <h2 className="t-h2">{t("استيراد من ملف Excel أو CSV", "Import an Excel or CSV file", "Excel- oder CSV-Datei importieren")}</h2>
        <label className="btn btn-primary" style={{ cursor: "pointer" }}>
          <FileUp size={16} /> {t("اختيار ملف", "Choose file", "Datei wählen")}
          <input type="file" accept=".xlsx,.csv" style={{ display: "none" }} onChange={async (e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (!f) return;
            const chosen = { name: f.name, data: await fileBase64(f) };
            setFile(chosen);
            setMapping({});
            void look(chosen, {});
          }} />
        </label>
      </div>
      {act.banner}
      {file && preview && (
        <>
          <strong className="t-label">{t("ما معنى كل عمود في الملف؟", "What is each column in the file?", "Was bedeutet jede Spalte?")}</strong>
          <div className="office-form">
            {preview.headers.map((h: string) => (
              <label key={h} className="office-field"><span className="field-label">{h}</span>
                <select value={mapping[h] ?? (columns.data?.includes(h.trim().toLowerCase()) ? h.trim().toLowerCase() : "_ignored")} onChange={(e) => {
                  const next = { ...mapping, [h]: e.target.value };
                  setMapping(next);
                  void look(file, next);
                }}>
                  <option value="_ignored">{t("تجاهل", "Leave out", "Ignorieren")}</option>
                  {(columns.data || []).map((c) => <option key={c} value={c}>{c.replace(/_/g, " ")}</option>)}
                </select>
              </label>
            ))}
          </div>
          {preview.problems.length > 0 && <div className="banner banner-warning"><ul style={{ margin: 0 }}>{preview.problems.map((p: string) => <li key={p}>{p}</li>)}</ul></div>}
          <Table lang={lang} rows={preview.rows.slice(0, 20)} columns={[
            { label: t("الكود", "Code", "Code"), show: (r) => r.item_code },
            { label: t("الاسم", "Name", "Name"), show: (r) => r.brand_name_en || r.brand_name_ar },
            { label: t("المادة الفعالة", "Active ingredient", "Wirkstoff"), show: (r) => r.generic_name },
            { label: t("السعر", "Price", "Preis"), number: true, show: (r) => money(r.regulated_price) },
          ]} />
          <button type="button" className="btn-primary" style={{ alignSelf: "flex-start" }} disabled={act.busy || preview.problems.length > 0 || !preview.rows.length} onClick={async () => {
            if (await act.run(() => backofficeApi.commitMappedImport(erpConfig, preview.rows, file.name), (d) => t(`تم: ${d.created ?? 0} جديد، ${d.updated ?? 0} سعر محدث.`, `Imported: ${d.created ?? 0} new, ${d.updated ?? 0} prices changed.`, `Importiert: ${d.created ?? 0} neu, ${d.updated ?? 0} Preise geändert.`))) {
              setFile(null);
              setPreview(null);
              onImported();
            }
          }}>{t(`استيراد ${preview.row_count} صف`, `Import ${preview.row_count} rows`, `${preview.row_count} Zeilen importieren`)}</button>
        </>
      )}
    </section>
  );
}
