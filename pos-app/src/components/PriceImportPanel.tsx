import { CUR } from "../lib/currency";
import React, { useState } from "react";
import { CheckCircle2, FileUp, PlusCircle, RefreshCw } from "lucide-react";
import { tr } from "../lib/i18n";
import { localDateTime } from "../lib/localTime";
import { PriceDiffPreviewRow, parsePriceCsv } from "../lib/phase1Helpers";
import { SyncConfig } from "../lib/sync";
import { FileImport } from "./FileImport";
import { ServerCatalog } from "../lib/serverCatalog";
import { Language, PharmacyItem, PriceHistoryEntry } from "../types/pharmacy";
import { ApproverOption, PinKeypadDialog } from "./PinKeypadDialog";

interface Props {
  lang: Language;
  catalog: PharmacyItem[];
  history: PriceHistoryEntry[];
  onApplyPriceDiffs: (diffs: PriceDiffPreviewRow[]) => void;
  /** Set when prices belong to the back office. Returns a message when it failed. */
  onSendPrices?: (diffs: PriceDiffPreviewRow[], approver: string, pin: string) => Promise<string | null>;
  /** Back-office items the till can't sell. */
  skipped: ServerCatalog["skipped"];
  approvers: ApproverOption[];
  verifyApproverPin: (approverName: string, pin: string) => Promise<{ ok: boolean; error?: string }>;
  erpConfig: SyncConfig;
  onImported: () => void;
}

/** §12.7 Imports & price updates with segmented preview tabs (All / New / Price update) & CSV upload. */
export function PriceImportPanel({ lang, catalog, history, onApplyPriceDiffs, onSendPrices, skipped, approvers, verifyApproverPin, erpConfig, onImported }: Props) {
  const t = (ar: string, en: string, de: string) => tr(lang, ar, en, de);
  const [csvText, setCsvText] = useState("");
  const [filterTab, setFilterTab] = useState<"all" | "price_update" | "new_item">("all");
  const [appliedMsg, setAppliedMsg] = useState<string | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);
  const [askPin, setAskPin] = useState(false);
  const [busy, setBusy] = useState(false);
  const [colMap, setColMap] = useState<Record<string, string>>({});

  // CAT-06: Extract source headers & apply user column mapping before parsing diffs
  const rawLines = csvText.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  const sourceHeaders = rawLines.length > 0 ? rawLines[0].split(",").map((h) => h.trim()) : [];
  const mappedCsvText =
    Object.keys(colMap).length > 0 && rawLines.length > 1
      ? [sourceHeaders.map((h) => colMap[h] || h).join(","), ...rawLines.slice(1)].join("\n")
      : csvText;

  const { diffs, invalidRows } = parsePriceCsv(mappedCsvText, catalog);
  const visibleDiffs = filterTab === "all" ? diffs : diffs.filter((d) => d.action === filterTab);
  const newCount = diffs.filter((d) => d.action === "new_item").length;
  const updCount = diffs.filter((d) => d.action === "price_update").length;

  const MAX_CSV_BYTES = 2 * 1024 * 1024;

  function handleFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setSendError(null);
    if (!/\.(csv|txt)$/i.test(file.name)) {
      setSendError(
        t(
          "يُسمح فقط بملفات CSV أو TXT.",
          "Only .csv and .txt files are allowed.",
          "Nur .csv- und .txt-Dateien sind erlaubt."
        )
      );
      e.target.value = "";
      return;
    }
    if (file.size > MAX_CSV_BYTES) {
      setSendError(
        t(
          "حجم الملف يتجاوز الحد الأقصى المسموح (2 ميجابايت).",
          "File exceeds the 2 MB maximum size limit.",
          "Die Datei überschreitet das Limit von 2 MB."
        )
      );
      e.target.value = "";
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setCsvText(reader.result);
        setAppliedMsg(null);
      }
    };
    reader.readAsText(file);
    e.target.value = ""; // let the same file be chosen again after an edit
  }

  function applyNow() {
    if (diffs.length === 0) return;
    setSendError(null);
    setAppliedMsg(null);
    if (onSendPrices) {
      setAskPin(true);
      return;
    }
    onApplyPriceDiffs(diffs);
    showApplied();
  }

  async function send(approver: string, pin: string) {
    if (!onSendPrices) return;
    setBusy(true);
    const problem = await onSendPrices(diffs, approver, pin);
    setBusy(false);
    if (problem) setSendError(problem);
    else showApplied();
  }

  function showApplied() {
    setAppliedMsg(
      t(
        `تم تطبيق التسعيرة الرسمية: تحديث ${updCount} صنف حالي وإضافة ${newCount} صنف جديد.`,
        `Applied official prices: updated ${updCount} items and added ${newCount} new items.`,
        `Offizielle Preise angewendet: ${updCount} aktualisiert, ${newCount} neu hinzugefügt.`
      )
    );
  }

  return (
    <div className="stack-lg">
    <FileImport lang={lang} erpConfig={erpConfig} onImported={onImported} />
    <section className="card" data-density="compact">
      <div className="card-head">
        <div>
          <h2 className="t-h2">{t("تحديث الأسعار الرسمية (EDA CSV)", "Official price updates", "Offizielle Preisupdates")}</h2>
          <span className="t-caption">
            {t("ارفع ملف التسعيرة أو عدّل البيانات لمعاينة الفروق قبل الاعتماد.", "Upload a CSV or edit below to preview changes side by side before applying.", "CSV hochladen oder bearbeiten, um Änderungen vor der Übernahme zu prüfen.")}
          </span>
        </div>

        <div className="row-inline">
          <label htmlFor="eda-csv-file" className="btn btn-soft" style={{ cursor: "pointer" }}>
            <FileUp size={16} strokeWidth={1.75} />
            {t("رفع ملف CSV", "Upload CSV", "CSV hochladen")}
            <input
              id="eda-csv-file"
              name="edaCsvFile"
              type="file"
              accept=".csv,.txt"
              onChange={handleFileUpload}
              style={{ display: "none" }}
            />
          </label>
          <button type="button" className="btn-primary" disabled={diffs.length === 0 || busy} onClick={applyNow}>
            <RefreshCw size={16} strokeWidth={1.75} />
            {t("تطبيق التغييرات", "Apply price updates", "Änderungen anwenden")} ({diffs.length})
          </button>
        </div>
      </div>

      <div>
        <label htmlFor="eda-csv-text" className="field-label">
          {t("محتوى CSV (item_code,brand_name_en,regulated_price)", "CSV rows (item_code,brand_name_en,regulated_price)", "CSV-Zeilen (item_code,brand_name_en,regulated_price)")}
        </label>
        <textarea
          id="eda-csv-text"
          name="edaCsvText"
          rows={4}
          value={csvText}
          onChange={(e) => setCsvText(e.target.value)}
          style={{ width: "100%", fontFamily: "var(--font-code)" }}
          dir="ltr"
        />
      </div>

      {sourceHeaders.length > 0 && (
        <div className="card-nested stack-sm">
          <strong className="t-label">{t("ربط الأعمدة", "Column Mapping", "Spaltenzuordnung")}</strong>
          <div className="row-inline" style={{ flexWrap: "wrap", gap: 8 }}>
            {sourceHeaders.map((hdr) => (
              <label key={hdr} className="row-inline t-caption" style={{ gap: 4 }}>
                <span className="code-chip">{hdr}</span>
                <span>→</span>
                <select
                  aria-label={`Map column ${hdr}`}
                  value={colMap[hdr] || hdr}
                  onChange={(e) => setColMap((prev) => ({ ...prev, [hdr]: e.target.value }))}
                  style={{ fontSize: 12, padding: "2px 6px" }}
                >
                  <option value={hdr}>{hdr}</option>
                  <option value="item_code">item_code</option>
                  <option value="brand_name_en">brand_name_en</option>
                  <option value="brand_name_ar">brand_name_ar</option>
                  <option value="regulated_price">regulated_price</option>
                  <option value="gtin">gtin</option>
                  <option value="is_rx_only">is_rx_only</option>
                </select>
              </label>
            ))}
          </div>
        </div>
      )}

      <span className="t-caption">
        {t(
          "أعمدة اختيارية: gtin و is_rx_only (0/1). الصنف الجديد يُضاف بدون رصيد ويُعامل كدواء بروشتة ما لم تكن القيمة 0.",
          "Optional columns: gtin, is_rx_only (0/1). New items start with no stock and count as prescription-only unless is_rx_only is 0.",
          "Optionale Spalten: gtin, is_rx_only (0/1). Neue Artikel starten ohne Bestand und gelten als rezeptpflichtig, außer is_rx_only ist 0."
        )}
      </span>

      {invalidRows > 0 && (
        <div className="banner banner-warning" role="status">
          <span>
            {t(
              `تم تجاهل ${invalidRows} صف بدون كود أو بسعر غير صالح.`,
              `Skipped ${invalidRows} rows with a missing code or invalid price.`,
              `${invalidRows} Zeilen ohne Code oder mit ungültigem Preis übersprungen.`
            )}
          </span>
        </div>
      )}

      {sendError && (
        <div className="banner banner-danger" role="alert">
          <span>{sendError}</span>
        </div>
      )}

      {skipped.length > 0 && (
        <div className="banner banner-warning" role="status">
          <span>
            {t("أصناف في النظام الخلفي لا تظهر هنا:", "Back-office items not shown on the till:", "Backoffice-Artikel, die hier fehlen:")}{" "}
            {skipped
              .slice(0, 10)
              .map((s) => `${s.name} (${s.reason === "no_price" ? t("بدون سعر", "no price", "kein Preis") : t("بدون تشغيلات", "no batch tracking", "ohne Chargen")})`)
              .join(", ")}
            {skipped.length > 10 && ` +${skipped.length - 10}`}
          </span>
        </div>
      )}

      {appliedMsg && (
        <div className="banner banner-success" role="status">
          <span className="banner-content">
            <CheckCircle2 size={18} />
            {appliedMsg}
          </span>
        </div>
      )}

      <div className="row-between">
        <div className="segmented on-surface">
          <button type="button" className={filterTab === "all" ? "active" : ""} onClick={() => setFilterTab("all")}>
            {t("الكل", "All", "Alle")} ({diffs.length})
          </button>
          <button type="button" className={filterTab === "price_update" ? "active" : ""} onClick={() => setFilterTab("price_update")}>
            {t("تحديث سعر", "Updated", "Geändert")} ({updCount})
          </button>
          <button type="button" className={filterTab === "new_item" ? "active" : ""} onClick={() => setFilterTab("new_item")}>
            {t("أصناف جديدة", "New", "Neu")} ({newCount})
          </button>
        </div>
      </div>

      {visibleDiffs.length === 0 ? (
        <div className="card-nested" style={{ alignItems: "center", textAlign: "center", padding: "24px" }}>
          <span className="t-caption">
            {t("جميع الأسعار والأصناف مطابقة للكتالوج الحالي.", "All prices and items already match the catalog.", "Alle Preise und Artikel entsprechen dem Katalog.")}
          </span>
        </div>
      ) : (
        <div className="stack-sm">
          {visibleDiffs.map((d) => (
            <div key={d.itemCode} className="drug-row">
              <div className="drug-row-main">
                <div className="drug-title-line">
                  <strong className="t-h3">{d.brandNameEn}</strong>
                  <span className="code-chip">{d.itemCode}</span>
                  <span className={`badge ${d.action === "new_item" ? "badge-success" : "badge-info"}`}>
                    {d.action === "new_item" ? <PlusCircle size={12} /> : <RefreshCw size={12} />}
                    {d.action === "new_item" ? t("صنف جديد", "New item", "Neu") : t("تحديث سعر", "Price update", "Preisupdate")}
                  </span>
                </div>
              </div>
              <div className="drug-actions ltr-num">
                <span className="t-caption">{d.oldPrice.toFixed(2)} {CUR} →</span>
                <strong className="t-h3">{d.newPrice.toFixed(2)} {CUR}</strong>
                {d.action === "price_update" && (
                  <span className={`badge ${d.changePct > 0 ? "badge-warning" : "badge-success"}`}>
                    {d.changePct >= 0 ? `+${d.changePct}%` : `${d.changePct}%`}
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {history.length > 0 && (
        <div className="stack-sm">
          <h3 className="t-h2">{t("سجل الأسعار", "Price history", "Preisverlauf")}</h3>
          {history.slice(-20).reverse().map((h, i) => (
            <div key={`${h.changedAt}-${h.itemCode}-${i}`} className="row-between">
              <span className="t-label">{h.brandNameEn}</span>
              <span className="t-caption ltr-num">
                {h.oldPrice.toFixed(2)} → {h.newPrice.toFixed(2)} {CUR} · {localDateTime(h.changedAt)} · {h.changedBy}
              </span>
            </div>
          ))}
        </div>
      )}
      {askPin && (
        <PinKeypadDialog
          lang={lang}
          title={t("اعتماد الأسعار", "Approve prices", "Preise freigeben")}
          reasonLine={t("تتغير الأسعار في كل نقاط البيع", "This changes prices on every till", "Ändert die Preise an allen Kassen")}
          approvers={approvers}
          onVerify={async (approver, pin) => {
            const res = await verifyApproverPin(approver, pin);
            if (!res.ok) return res;
            setAskPin(false);
            void send(approver, pin);
            return { ok: true };
          }}
          onClose={() => setAskPin(false)}
        />
      )}
    </section>
    </div>
  );
}
