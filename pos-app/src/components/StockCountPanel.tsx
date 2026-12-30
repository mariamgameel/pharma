import { CUR } from "../lib/currency";
import React, { useMemo, useState } from "react";
import { CheckCircle2, ClipboardCheck, AlertTriangle } from "lucide-react";
import { tr } from "../lib/i18n";
import { parseGs1DataMatrix } from "../lib/gs1";
import type { Approval } from "../lib/approval";
import { localDateTime } from "../lib/localTime";
import { MAX_ROWS, StockChange } from "../lib/serverCatalog";
import { Language, PendingStockCount, PharmacyItem } from "../types/pharmacy";
import { ApproverOption, PinKeypadDialog } from "./PinKeypadDialog";

interface Props {
  lang: Language;
  catalog: PharmacyItem[];
  countedMap: Record<string, number>;
  pending: PendingStockCount | null;
  onUpdateCount: (batchKey: string, qty: number) => void;
  onSubmitCount: (deltas: Record<string, number>, value: number) => void;
  approvers: ApproverOption[];
  verifyApproverPin: (approverName: string, pin: string) => Promise<{ ok: boolean; label?: string; approval?: Approval; error?: string }>;
  onResolveCount: (approval: Approval | null) => void;
  /** Approved counts the back office has not posted yet. */
  unsent: StockChange[];
  onDiscard: (id: string) => void;
}

/** §12.8 Stock count workspace in compact density with persistent variance tracking. */
export function StockCountPanel({
  lang,
  catalog,
  countedMap,
  pending,
  onUpdateCount,
  onSubmitCount,
  approvers,
  verifyApproverPin,
  onResolveCount,
  unsent,
  onDiscard,
}: Props) {
  const [askPin, setAskPin] = useState(false);
  const [query, setQuery] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [shelfFilter, setShelfFilter] = useState("");
  const [scanInput, setScanInput] = useState("");
  const [adjItemKey, setAdjItemKey] = useState("");
  const [adjQty, setAdjQty] = useState("1");
  const [adjReason, setAdjReason] = useState<"Damage" | "Expiry" | "Theft" | "Sample">("Damage");
  const [doneMsg, setDoneMsg] = useState<string | null>(null);
  const t = (ar: string, en: string, de: string) => tr(lang, ar, en, de);

  const rows = useMemo(
    () =>
      catalog.flatMap((item) =>
        item.batches.map((b) => ({
          key: `${item.itemCode}:${b.batchNo}`,
          itemCode: item.itemCode,
          gtin: item.gtin,
          dosageForm: item.dosageForm,
          shelf: item.shelf || "",
          brand: lang === "ar" ? item.brandNameAr : item.brandNameEn,
          brandSecondary: lang === "ar" ? item.brandNameEn : item.brandNameAr,
          batchNo: b.batchNo,
          expiryDate: b.expiryDate,
          systemQty: b.qtyInSmallestUnit,
          unitsPerPack: item.unitsPerPack,
          unitLabel: lang === "ar" ? item.unitLabelAr : item.unitLabelEn,
          unitCost: b.costPerSmallestUnit,
        }))
      ),
    [catalog, lang]
  );

  const categories = useMemo(() => Array.from(new Set(rows.map((r) => r.dosageForm).filter(Boolean))), [rows]);

  const shelves = useMemo(() => Array.from(new Set(rows.map((r) => r.shelf).filter(Boolean))).sort(), [rows]);

  function handleScanToCount(e: React.FormEvent) {
    e.preventDefault();
    const raw = scanInput.trim();
    if (!raw) return;
    const parsed = parseGs1DataMatrix(raw);
    const match = rows.find(
      (r) =>
        (parsed.gtin && r.gtin && r.gtin.endsWith(parsed.gtin.slice(-13)) && (!parsed.batchNo || r.batchNo === parsed.batchNo)) ||
        r.gtin === raw ||
        r.itemCode.toLowerCase() === raw.toLowerCase() ||
        r.batchNo.toLowerCase() === raw.toLowerCase()
    );
    if (match) {
      const current = countedMap[match.key] ?? match.systemQty;
      onUpdateCount(match.key, current + 1);
      setDoneMsg(`${match.brand} (${match.batchNo}): ${current + 1}`);
    } else {
      setDoneMsg(t("لم يتم العثور على باركود مطابق.", "No matching batch found for scanned barcode.", "Kein passender Artikel gefunden."));
    }
    setScanInput("");
  }

  const totalVarianceValue = rows.reduce((sum, r) => {
    const counted = countedMap[r.key] ?? r.systemQty;
    return sum + (counted - r.systemQty) * r.unitCost;
  }, 0);

  const deltas = Object.fromEntries(
    rows.map((r) => [r.key, (countedMap[r.key] ?? r.systemQty) - r.systemQty] as const).filter(([, d]) => d !== 0)
  );
  const changedCount = Object.keys(deltas).length;
  const q = query.trim().toLowerCase();
  const shownRows = rows.filter((r) => {
    if (shelfFilter && r.shelf !== shelfFilter) return false;
    if (categoryFilter !== "ALL" && r.dosageForm !== categoryFilter) return false;
    return !q || [r.brand, r.brandSecondary, r.batchNo, r.itemCode].some((v) => v.toLowerCase().includes(q));
  });

  return (
    <section className="card" data-density="compact">
      <div className="card-head">
        <div>
          <h2 className="t-h2">{t("جرد الأرفف الدوري", "Shelf cycle count", "Regal-Inventur")}</h2>
          <span className="t-caption">
            {t(
              "الكميات بأصغر وحدة بيع (شريط/عبوة) وتُحفظ تلقائياً عند التنقل أو إعادة التحميل.",
              "Tracked in smallest sellable units and auto-saved across navigation and reloads.",
              "In kleinster Verkaufseinheit erfasst und automatisch gespeichert."
            )}
          </span>
        </div>

        <div className="row-inline">
          <span className={`badge ${Math.abs(totalVarianceValue) > 0.01 ? "badge-warning" : "badge-success"} ltr-num`}>
            {Math.abs(totalVarianceValue) > 0.01 ? <AlertTriangle size={12} /> : <CheckCircle2 size={12} />}
            {t("قيمة الفروق:", "Variance:", "Abweichung:")} {totalVarianceValue.toFixed(2)} {CUR}
          </span>
          <button
            type="button"
            className="btn-primary"
            disabled={changedCount === 0 || pending !== null}
            onClick={() => {
              setDoneMsg(null);
              onSubmitCount(deltas, Number(totalVarianceValue.toFixed(2)));
            }}
          >
            <ClipboardCheck size={16} strokeWidth={1.75} />
            {t("حفظ للموافقة", "Submit count for approval", "Zählung zur Freigabe einreichen")} ({changedCount})
          </button>
        </div>
      </div>

      {pending && (
        <div className="banner banner-warning" role="status">
          <span className="banner-content">
            <AlertTriangle size={18} />
            <span>
              {t(
                `${Object.keys(pending.deltas).length} تشغيلة بفرق ${pending.value.toFixed(2)} ${CUR} بانتظار الاعتماد. لم يتغير الرصيد بعد.`,
                `${Object.keys(pending.deltas).length} batches, variance ${pending.value.toFixed(2)} ${CUR}, waiting for approval. Stock hasn't changed yet.`,
                `${Object.keys(pending.deltas).length} Chargen, Abweichung ${pending.value.toFixed(2)} ${CUR}, warten auf Freigabe. Bestand noch unverändert.`
              )}{" "}
              <span className="ltr-num">
                {pending.submittedBy} · {localDateTime(pending.submittedAt)}
              </span>
            </span>
          </span>
          <span className="row-inline">
            <button type="button" className="btn-surface btn-sm" onClick={() => setAskPin(true)}>
              {t("اعتماد الفروق", "Approve variance", "Abweichung freigeben")}
            </button>
            <button type="button" className="btn-ghost btn-sm" onClick={() => onResolveCount(null)}>
              {t("إعادة للتعديل", "Back to counting", "Zurück zur Zählung")}
            </button>
          </span>
        </div>
      )}

      {unsent.map((c) => (
        <div key={c.id} className="banner banner-warning" role="status">
          <span className="banner-content">
            <AlertTriangle size={18} />
            <span>
              {c.note
                ? t(`رفض النظام الخلفي جرد ${localDateTime(c.createdAt)}: ${c.note}`, `The back office refused the count from ${localDateTime(c.createdAt)}: ${c.note}`, `Backoffice hat die Zählung vom ${localDateTime(c.createdAt)} abgelehnt: ${c.note}`)
                : t(`جرد ${localDateTime(c.createdAt)} بانتظار الإرسال إلى النظام الخلفي.`, `Count from ${localDateTime(c.createdAt)} is waiting to be sent to the back office.`, `Zählung vom ${localDateTime(c.createdAt)} wartet auf Übertragung.`)}
            </span>
          </span>
          {c.note && (
            <button type="button" className="btn-ghost btn-sm" onClick={() => onDiscard(c.id)}>
              {t("تجاهل هذا الجرد", "Discard this count", "Zählung verwerfen")}
            </button>
          )}
        </div>
      ))}

      {doneMsg && (
        <div className="banner banner-success" role="status">
          <span className="banner-content">
            <CheckCircle2 size={18} />
            {doneMsg}
          </span>
        </div>
      )}

      <div className="row-inline" style={{ flexWrap: "wrap", gap: 8 }}>
        <form onSubmit={handleScanToCount} className="row-inline" style={{ gap: 6, flex: 1 }}>
          <input
            aria-label={t("مسح باركود للجرد", "Scan barcode to count", "Barcode zum Zählen scannen")}
            value={scanInput}
            onChange={(e) => setScanInput(e.target.value)}
            placeholder={t("امسح باركود 1D/GS1 لزيادة العد +1...", "Scan 1D/GS1 barcode to increment count +1...", "1D/GS1-Barcode scannen (+1)...")}
            style={{ flex: 1 }}
          />
          <button type="submit" className="btn-soft btn-sm">{t("عد +1", "+1 Count", "+1")}</button>
        </form>
        {shelves.length > 0 && (
          <select aria-label={t("تصفية حسب الرف", "Filter by shelf", "Nach Regal filtern")} value={shelfFilter} onChange={(e) => setShelfFilter(e.target.value)}>
            <option value="">{t("كل الأرفف", "All shelves", "Alle Regale")}</option>
            {shelves.map((x) => <option key={x} value={x}>{x}</option>)}
          </select>
        )}
        <select
          aria-label={t("تصفية حسب الفئة", "Filter by category", "Nach Kategorie filtern")}
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
        >
          <option value="ALL">{t("كل الفئات", "All categories", "Alle Kategorien")}</option>
          {categories.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        <input
          id="count-search"
          type="search"
          aria-label={t("بحث في الجرد", "Search the count", "Inventur durchsuchen")}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t("اسم الصنف أو رقم التشغيلة", "Item name or batch number", "Artikelname oder Charge")}
        />
      </div>

      {/* STK-06: Ad-hoc Stock Adjustment (Damage / Expiry / Theft / Sample) */}
      <div className="card-nested row-inline" style={{ flexWrap: "wrap", gap: 8 }}>
        <strong className="t-label">{t("تسوية مخزون (STK-06):", "Stock adjustment (STK-06):", "Bestandskorrektur (STK-06):")}</strong>
        <select aria-label="Adjustment batch" value={adjItemKey} onChange={(e) => setAdjItemKey(e.target.value)}>
          <option value="">{t("اختر الصنف والتشغيلة...", "Choose item & batch...", "Artikel & Charge wählen...")}</option>
          {rows.slice(0, 50).map((r) => (
            <option key={r.key} value={r.key}>{r.brand} · {r.batchNo} ({r.systemQty})</option>
          ))}
        </select>
        <select aria-label="Adjustment reason" value={adjReason} onChange={(e) => setAdjReason(e.target.value as any)}>
          <option value="Damage">{t("تلف", "Damage", "Beschädigt")}</option>
          <option value="Expiry">{t("انتهاء صلاحية", "Expiry", "Abgelaufen")}</option>
          <option value="Theft">{t("عجز / سرقة", "Theft", "Schwund")}</option>
          <option value="Sample">{t("عينة طبية", "Sample", "Muster")}</option>
        </select>
        <input
          aria-label="Adjustment qty"
          type="number"
          min={1}
          value={adjQty}
          onChange={(e) => setAdjQty(e.target.value)}
          style={{ width: 76 }}
        />
        <button
          type="button"
          className="btn-soft btn-sm"
          disabled={!adjItemKey || pending !== null}
          onClick={() => {
            const target = rows.find((r) => r.key === adjItemKey);
            const qty = Math.max(1, Number(adjQty) || 1);
            if (!target) return;
            const nextQty = Math.max(0, (countedMap[target.key] ?? target.systemQty) - qty);
            onUpdateCount(target.key, nextQty);
            setDoneMsg(`${adjReason}: -${qty} ${target.brand} (${target.batchNo}) — submit for approval to post.`);
          }}
        >
          {t("تسجيل تسوية", "Record adjustment", "Korrektur erfassen")}
        </button>
      </div>
      {shownRows.length > MAX_ROWS && (
        <span className="t-caption">
          {t(`يظهر أول ${MAX_ROWS} من ${shownRows.length}. ابحث للوصول إلى الباقي.`, `Showing the first ${MAX_ROWS} of ${shownRows.length}. Search to find the rest.`, `Die ersten ${MAX_ROWS} von ${shownRows.length}. Für weitere bitte suchen.`)}
        </span>
      )}

      <div className="stack-sm">
        {shownRows.slice(0, MAX_ROWS).map((r) => {
          const counted = countedMap[r.key] ?? r.systemQty;
          const diff = counted - r.systemQty;
          const diffVal = diff * r.unitCost;
          return (
            <div key={r.key} className="drug-row">
              <div className="drug-row-main">
                <div className="drug-title-line">
                  <strong className="t-h3">{r.brand}</strong>
                  <span className="code-chip">
                    B# {r.batchNo} · {r.expiryDate}
                  </span>
                </div>
                <span className="t-caption ltr-num">
                  {t("النظام:", "System:", "System:")} {r.systemQty} {r.unitLabel} ({(r.systemQty / Math.max(1, r.unitsPerPack)).toFixed(1)} {t("علبة", "packs", "Pck.")}) · {t("التكلفة:", "Unit cost:", "EK:")} {r.unitCost.toFixed(2)} {CUR}
                </span>
              </div>

              <div className="drug-actions">
                <label htmlFor={`cnt-${r.key}`} className="t-caption">
                  {t("الفعلي", "Counted", "Gezählt")}
                </label>
                <input
                  id={`cnt-${r.key}`}
                  name={`cnt-${r.key}`}
                  type="number"
                  min={0}
                  disabled={pending !== null}
                  value={counted}
                  onChange={(e) => onUpdateCount(r.key, Math.max(0, Number(e.target.value)))}
                  className="qty-box ltr-num"
                />
                <span className={`badge ${diff === 0 ? "badge-success" : diff < 0 ? "badge-danger" : "badge-warning"} ltr-num`}>
                  {diff >= 0 ? `+${diff}` : diff} ({diffVal >= 0 ? `+${diffVal.toFixed(2)}` : diffVal.toFixed(2)} {CUR})
                </span>
              </div>
            </div>
          );
        })}
      </div>

      {askPin && pending && (
        <PinKeypadDialog
          lang={lang}
          title={t("اعتماد فروق الجرد", "Approve stock variance", "Inventurabweichung freigeben")}
          reasonLine={t(
            `تعديل الرصيد بقيمة ${pending.value.toFixed(2)} ${CUR}`,
            `Adjusts stock by ${pending.value.toFixed(2)} ${CUR} at cost`,
            `Bestandskorrektur ${pending.value.toFixed(2)} ${CUR}`
          )}
          approvers={approvers}
          onVerify={async (name, pin) => {
            const res = await verifyApproverPin(name, pin);
            if (!res.ok || !res.approval) return { ok: false, error: res.error };
            onResolveCount(res.approval);
            setAskPin(false);
            setDoneMsg(
              t(
                `اعتمد ${res.label} الفروق وتم تحديث الرصيد.`,
                `${res.label} approved the variance. Stock is updated.`,
                `${res.label} hat freigegeben. Bestand aktualisiert.`
              )
            );
            return { ok: true };
          }}
          onClose={() => setAskPin(false)}
        />
      )}
    </section>
  );
}
