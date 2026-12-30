import React, { useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Edit3, Package, Plus, Search, X } from "lucide-react";
import { tr } from "../lib/i18n";
import { findAlternatives } from "../lib/expiry";
import { backofficeApi } from "../lib/backofficeApi";
import { SyncConfig } from "../lib/sync";
import { ItemForm, ItemHistory } from "./ItemCard";
import { ApproverOption, PinKeypadDialog } from "./PinKeypadDialog";
import { failed, StatusBanner } from "./StatusBanner";
import { Language, PharmacyItem, PriceHistoryEntry } from "../types/pharmacy";

interface Props {
  lang: Language;
  catalog: PharmacyItem[];
  priceHistory: PriceHistoryEntry[];
  currency: string;
  canViewCost: boolean;
  erpConfig: SyncConfig;
  canEdit: boolean;
  approvers: ApproverOption[];
  verifyApproverPin: (approverName: string, pin: string) => Promise<{ ok: boolean; error?: string }>;
  /** Changes these prices in the back office. Resolves to why it could not be done, or null. */
  onBulkAdjustPrice: (itemCodes: string[], pctDelta: number, approver: string, pin: string) => Promise<string | null>;
  onRefreshCatalog: () => void;
}

export function CatalogPanel({
  lang,
  catalog,
  priceHistory,
  currency,
  canViewCost,
  erpConfig,
  canEdit,
  approvers,
  verifyApproverPin,
  onBulkAdjustPrice,
  onRefreshCatalog,
}: Props) {
  const t = (ar: string, en: string, de: string) => tr(lang, ar, en, de);
  const [search, setSearch] = useState("");
  const [rxFilter, setRxFilter] = useState<"all" | "rx" | "otc" | "controlled">("all");
  const [stockFilter, setStockFilter] = useState<"all" | "in_stock" | "low" | "out">("all");
  const [selectedItem, setSelectedItem] = useState<PharmacyItem | null>(null);
  const [selectedCodes, setSelectedCodes] = useState<Record<string, boolean>>({});
  const [bulkPct, setBulkPct] = useState("5");
  const [showAddForm, setShowAddForm] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const [askPin, setAskPin] = useState(false);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return catalog.filter((item) => {
      if (q && !`${item.itemCode} ${item.brandNameAr} ${item.brandNameEn} ${item.genericName} ${item.gtin} ${item.egsCode}`.toLowerCase().includes(q)) {
        return false;
      }
      if (rxFilter === "rx" && !item.isRxOnly) return false;
      if (rxFilter === "otc" && item.isRxOnly) return false;
      if (rxFilter === "controlled" && item.controlledSchedule === "None") return false;
      const totalStock = item.batches.reduce((s, b) => s + b.qtyInSmallestUnit, 0);
      if (stockFilter === "out" && totalStock > 0) return false;
      if (stockFilter === "low" && (totalStock === 0 || totalStock > (item.minStock ?? 10))) return false;
      if (stockFilter === "in_stock" && totalStock <= 0) return false;
      return true;
    });
  }, [catalog, search, rxFilter, stockFilter]);

  const checkedCodes = Object.keys(selectedCodes).filter((k) => selectedCodes[k]);

  async function handleFixRegulatedMismatch(itemCode: string) {
    const res = await backofficeApi.fixRegulatedPriceMismatch(erpConfig, itemCode);
    setStatusMsg(
      res.ok
        ? t(`تمت مزامنة السعر الرسمي للصنف ${itemCode}`, `Synced regulated price for ${itemCode}`, `Regulierter Preis für ${itemCode} synchronisiert`)
        : failed(t(`لم يتغير السعر. ${res.error}`, `The price wasn't changed. ${res.error}`, `Preis nicht geändert. ${res.error}`))
    );
  }

  const selectedAlts = selectedItem ? findAlternatives(selectedItem, catalog, "stock") : [];
  const selectedHistory = selectedItem ? priceHistory.filter((h) => h.itemCode === selectedItem.itemCode) : [];

  return (
    <section className="stack-md">
      <div className="card">
        <div className="card-head">
          <h2 className="t-h2">{t("الأصناف", "Items", "Artikel")}</h2>
          <div className="row-inline">
            <button type="button" className="btn-primary" disabled={!canEdit} onClick={() => setShowAddForm((v) => !v)}>
              <Plus size={16} />
              {t("إضافة صنف", "Add item", "Artikel anlegen")}
            </button>
          </div>
        </div>

        <StatusBanner text={statusMsg} />

        {showAddForm && canEdit && <ItemForm lang={lang} currency={currency} erpConfig={erpConfig} onSaved={onRefreshCatalog} />}

        {/* Filters & Bulk Price Edit */}
        <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
          <div className="row-inline" style={{ flex: 1, minWidth: 220 }}>
            <Search size={16} />
            <input
              style={{ flex: 1 }}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t("ابحث بالاسم العربي أو الإنجليزي أو المادة الفعالة أو GTIN...", "Search AR/EN brand, generic INN, GTIN, EGS...", "Suche nach Name, Wirkstoff, GTIN...")}
            />
          </div>
          <div className="row-inline" style={{ flexWrap: "wrap", gap: 6 }}>
            <select value={rxFilter} onChange={(e) => setRxFilter(e.target.value as typeof rxFilter)}>
              <option value="all">{t("كل التصنيفات", "All types", "Alle Typen")}</option>
              <option value="rx">Rx Only</option>
              <option value="otc">OTC / Cosmetics</option>
              <option value="controlled">{t("أدوية جدول", "Controlled", "BtM")}</option>
            </select>
            <select value={stockFilter} onChange={(e) => setStockFilter(e.target.value as typeof stockFilter)}>
              <option value="all">{t("كل الأرصدة", "All stock", "Alle Bestände")}</option>
              <option value="in_stock">{t("متوفر", "In stock", "Auf Lager")}</option>
              <option value="low">{t("رصيد منخفض", "Low stock", "Niedrig")}</option>
              <option value="out">{t("نفد الرصيد", "Out of stock", "Leer")}</option>
            </select>
          </div>
        </div>

        {checkedCodes.length > 0 && (
          <div className="banner banner-info" style={{ justifyContent: "space-between" }}>
            <span>{t(`تم تحديد ${checkedCodes.length} صنف لتعديل السعر الجماعي`, `${checkedCodes.length} items selected for bulk price edit`, `${checkedCodes.length} Artikel ausgewählt`)}</span>
            <div className="row-inline">
              <input type="number" step="1" value={bulkPct} onChange={(e) => setBulkPct(e.target.value)} style={{ width: 72 }} />
              <span className="t-caption">%</span>
              <button
                type="button"
                className="btn-primary"
                disabled={!canEdit || !Number(bulkPct)}
                onClick={() => setAskPin(true)}
              >
                <Edit3 size={14} /> {t("تطبيق جماعي", "Bulk Apply", "Anwenden")}
              </button>
            </div>
          </div>
        )}

        <div className="stack-sm">
          {filtered.map((item) => {
            const totalUnits = item.batches.reduce((s, b) => s + b.qtyInSmallestUnit, 0);
            const margin = item.packPrice > 0 ? (((item.packPrice - item.costPerPack) / item.packPrice) * 100).toFixed(1) : "0.0";
            return (
              <div key={item.itemCode} className="drug-row">
                <div className="row-inline" style={{ alignItems: "flex-start", gap: 10 }}>
                  <input
                    type="checkbox"
                    checked={Boolean(selectedCodes[item.itemCode])}
                    onChange={(e) => setSelectedCodes((prev) => ({ ...prev, [item.itemCode]: e.target.checked }))}
                    aria-label={`Select ${item.brandNameEn}`}
                  />
                  <div className="drug-row-main">
                    <div className="drug-title-line">
                      <strong className="t-h3">{lang === "ar" ? item.brandNameAr : item.brandNameEn}</strong>
                      <span className="code-chip">{item.itemCode}</span>
                      <span className={`badge ${item.isRxOnly ? "badge-warning" : "badge-success"}`}>{item.isRxOnly ? "Rx" : "OTC"}</span>
                      {item.controlledSchedule !== "None" && <span className="badge badge-danger">{item.controlledSchedule}</span>}
                      <span className="badge badge-neutral">VAT {(item.vatRate * 100).toFixed(0)}%</span>
                    </div>
                    <span className="t-caption">
                      {item.genericName} · {item.dosageForm} · GTIN: <span className="ltr-num">{item.gtin}</span> · EGS: <span className="ltr-num">{item.egsCode}</span>
                    </span>
                  </div>
                </div>
                <div className="drug-actions ltr-num">
                  <div style={{ textAlign: "end" }}>
                    <strong>{item.packPrice.toFixed(2)} {currency}</strong>
                    <div className="t-caption">
                      {totalUnits} {lang === "ar" ? item.unitLabelAr : item.unitLabelEn}
                      {canViewCost ? ` · Margin ${margin}%` : ""}
                    </div>
                  </div>
                  <button type="button" className="btn-soft" onClick={() => setSelectedItem(item)}>
                    <Package size={14} /> {t("بطاقة الصنف", "Item Card", "Artikelkarte")}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Detailed Item Card Modal (SRS §4.14 Catalog -> Item card) */}
      {selectedItem && (
        <div className="overlay-backdrop" role="dialog" aria-modal="true">
          <div className="dialog-card dialog-wide" style={{ maxHeight: "88vh", overflowY: "auto" }}>
            <div className="card-head">
              <div>
                <h3 className="t-h2">{selectedItem.brandNameEn} · {selectedItem.brandNameAr}</h3>
                <span className="t-caption">{selectedItem.itemCode} · {selectedItem.genericName} · {selectedItem.dosageForm}</span>
              </div>
              <button type="button" className="btn-ghost" onClick={() => setSelectedItem(null)}><X size={18} /></button>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 8 }}>
              <div className="card-nested">
                <span className="t-caption">GTIN / EGS</span>
                <strong className="ltr-num">{selectedItem.gtin}</strong>
                <span className="t-caption ltr-num">{selectedItem.egsCode}</span>
              </div>
              <div className="card-nested">
                <span className="t-caption">{t("سعر العبوة / الوحدة", "Pack / Unit Price", "Packung / Einheit")}</span>
                <strong className="ltr-num">{selectedItem.packPrice.toFixed(2)} {currency}</strong>
                <span className="t-caption ltr-num">1 Pack = {selectedItem.unitsPerPack} {selectedItem.unitLabelEn}</span>
              </div>
              <div className="card-nested">
                <span className="t-caption">{t("الضريبة والرقابة", "VAT & Control", "MwSt & Kontrolle")}</span>
                <strong>{(selectedItem.vatRate * 100).toFixed(0)}% · {selectedItem.isRxOnly ? "Rx" : "OTC"}</strong>
                <span className="t-caption">{selectedItem.controlledSchedule}</span>
              </div>
              {canViewCost && (
                <div className="card-nested">
                  <span className="t-caption">{t("التكلفة والهامش", "Cost & Margin", "Einkauf & Marge")}</span>
                  <strong className="ltr-num">{selectedItem.costPerPack.toFixed(2)} {currency}</strong>
                  <span className="t-caption ltr-num">
                    {selectedItem.packPrice > 0 ? (((selectedItem.packPrice - selectedItem.costPerPack) / selectedItem.packPrice) * 100).toFixed(1) : "0"}%
                  </span>
                </div>
              )}
            </div>

            <div className="row-between">
              <strong className="t-label">{t("التشغيلات والرصيد", "Batches & Stock", "Chargen & Bestand")} ({selectedItem.batches.length})</strong>
              <button type="button" className="btn-soft" onClick={() => void handleFixRegulatedMismatch(selectedItem.itemCode)}>
                <AlertTriangle size={14} /> {t("مطابقة السعر الرسمي", "Sync Regulated Price", "Regulierten Preis prüfen")}
              </button>
            </div>
            <div className="stack-sm">
              {selectedItem.batches.length === 0 ? (
                <span className="t-caption">{t("لا توجد تشغيلات حالية.", "No active batches.", "Keine aktiven Chargen.")}</span>
              ) : (
                selectedItem.batches.map((b) => (
                  <div key={b.batchNo} className="row-between card-nested">
                    <span className="code-chip">{b.batchNo}</span>
                    <span className="t-caption ltr-num">Exp: {b.expiryDate}</span>
                    <strong className="ltr-num">{b.qtyInSmallestUnit} {selectedItem.unitLabelEn}</strong>
                    {canViewCost && <span className="t-caption ltr-num">Cost: {b.costPerSmallestUnit.toFixed(2)}</span>}
                  </div>
                ))
              )}
            </div>

            <strong className="t-label">{t("البدائل الدوائية", "Therapeutic Alternatives", "Alternativen")} ({selectedAlts.length})</strong>
            <div className="stack-sm">
              {selectedAlts.length === 0 ? (
                <span className="t-caption">{t("لا توجد بدائل بنفس التركيبة.", "No identical-ingredient alternatives in catalog.", "Keine Alternativen gefunden.")}</span>
              ) : (
                selectedAlts.map((alt) => (
                  <div key={alt.itemCode} className="row-between card-nested">
                    <span>{alt.brandNameEn} ({alt.itemCode})</span>
                    <strong className="ltr-num">{alt.packPrice.toFixed(2)} {currency}</strong>
                  </div>
                ))
              )}
            </div>

            <ItemHistory lang={lang} itemCode={selectedItem.itemCode} currency={currency} erpConfig={erpConfig} canViewCost={canViewCost} />
            {selectedHistory.length > 0 && <span className="t-caption">{t("تغييرات من هذا الجهاز", "Changed from this till", "Von dieser Kasse geändert")}: {selectedHistory.map((h) => `${h.changedAt.slice(0, 10)} ${h.oldPrice.toFixed(2)} → ${h.newPrice.toFixed(2)}`).join(" · ")}</span>}
            {canEdit && (
              <details>
                <summary className="t-label">{t("تعديل الصنف", "Edit item", "Artikel bearbeiten")}</summary>
                <ItemForm lang={lang} item={selectedItem} currency={currency} erpConfig={erpConfig} onSaved={onRefreshCatalog} />
              </details>
            )}

            <div className="row-between" style={{ marginTop: 8 }}>
              <button type="button" className="btn-primary" onClick={() => setSelectedItem(null)}>{t("إغلاق", "Close", "Schließen")}</button>
            </div>
          </div>
        </div>
      )}
      {askPin && (
        <PinKeypadDialog
          lang={lang}
          title={t("اعتماد الأسعار", "Approve prices", "Preise freigeben")}
          reasonLine={t(`تغيير ${checkedCodes.length} سعر بنسبة ${bulkPct}% في كل نقاط البيع`, `Change ${checkedCodes.length} prices by ${bulkPct}% on every till`, `${checkedCodes.length} Preise um ${bulkPct}% an allen Kassen ändern`)}
          approvers={approvers}
          onVerify={async (approver, pin) => {
            const res = await verifyApproverPin(approver, pin);
            if (!res.ok) return res;
            setAskPin(false);
            const problem = await onBulkAdjustPrice(checkedCodes, Number(bulkPct), approver, pin);
            setStatusMsg(problem ? failed(problem) : t("تم تغيير الأسعار.", "Prices changed.", "Preise geändert."));
            if (!problem) setSelectedCodes({});
            return { ok: true };
          }}
          onClose={() => setAskPin(false)}
        />
      )}
    </section>
  );
}
