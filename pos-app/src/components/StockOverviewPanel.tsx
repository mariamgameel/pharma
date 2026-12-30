import React, { useMemo, useState } from "react";
import { AlertTriangle, ArrowLeftRight, CheckCircle2, RotateCcw, Tag, Thermometer } from "lucide-react";
import { tr } from "../lib/i18n";
import { evaluateExpiry } from "../lib/expiry";
import { backofficeApi } from "../lib/backofficeApi";
import { SyncConfig } from "../lib/sync";
import { Form, num, Row } from "./officeKit";
import { ApproverOption, PinKeypadDialog } from "./PinKeypadDialog";
import { monthStart, ReportView } from "./ReportCentre";
import { failed, StatusBanner } from "./StatusBanner";
import { localDateIso } from "../lib/localTime";
import { FridgeReadingRecord, Language, PharmacyItem } from "../types/pharmacy";

interface Props {
  lang: Language;
  catalog: PharmacyItem[];
  currency: string;
  canViewCost: boolean;
  erpConfig: SyncConfig;
  fridgeReadings: FridgeReadingRecord[];
  onLogFridgeReading: (fridge: string, tempC: number, note?: string) => void;
  approvers: ApproverOption[];
  onRefreshCatalog: () => void;
  onJumpToTransfers: () => void;
}

export function StockOverviewPanel({
  lang,
  catalog,
  currency,
  canViewCost,
  erpConfig,
  fridgeReadings,
  onLogFridgeReading,
  approvers,
  onRefreshCatalog,
  onJumpToTransfers,
}: Props) {
  const t = (ar: string, en: string, de: string) => tr(lang, ar, en, de);
  const [subTab, setSubTab] = useState<"overview" | "expiry" | "adjustments" | "cold_chain">("overview");
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  // Adjustments: the back office takes them off stock once a second person has entered their PIN.
  const [pending, setPending] = useState<Row | null>(null);
  const [posted, setPosted] = useState(0);

  // Cold-chain state
  const [fridgeName, setFridgeName] = useState("");
  const [tempInput, setTempInput] = useState("");
  const [correctiveNote, setCorrectiveNote] = useState("");

  const allBatches = useMemo(() => {
    return catalog.flatMap((item) =>
      item.batches.map((b) => {
        const exp = evaluateExpiry(b.expiryDate, 90);
        const valueAtCost = Number((b.qtyInSmallestUnit * b.costPerSmallestUnit).toFixed(2));
        return { item, batch: b, ...exp, valueAtCost };
      })
    ).sort((a, b) => a.daysLeft - b.daysLeft);
  }, [catalog]);

  const expiryBuckets = useMemo(() => {
    const sums = { expired: 0, d30: 0, d60: 0, d90: 0, d180: 0 };
    for (const row of allBatches) {
      if (row.daysLeft <= 0) sums.expired += row.valueAtCost;
      else if (row.daysLeft <= 30) sums.d30 += row.valueAtCost;
      else if (row.daysLeft <= 60) sums.d60 += row.valueAtCost;
      else if (row.daysLeft <= 90) sums.d90 += row.valueAtCost;
      else if (row.daysLeft <= 180) sums.d180 += row.valueAtCost;
    }
    return sums;
  }, [allBatches]);

  async function handleNearExpiryReturn(itemCode: string, batchNo: string, qty: number) {
    const res = await backofficeApi.createSupplierReturn(erpConfig, erpConfig.warehouse || "", itemCode, batchNo, qty);
    if (!res.ok) return setActionMsg(failed(t(`لم يتم إنشاء المرتجع. ${res.error}`, `The return wasn't created. ${res.error}`, `Retoure nicht erstellt. ${res.error}`)));
    setActionMsg(t(`تم إنشاء مسودة مرتجع مورد للتشغيلة ${batchNo}`, `Drafted supplier return for batch ${batchNo}`, `Lieferantenretoure für Charge ${batchNo} erstellt`));
  }

  async function handleNearExpiryMarkdown(item: PharmacyItem) {
    if (item.isRxOnly) {
      setActionMsg(failed(t("لا يمكن تطبيق خصم ترويجي على دواء بروشتة مسعر جبرياً.", "Promotional markdown is blocked on regulated Rx-only drugs.", "Rabatt für rezeptpflichtige Artikel gesperrt.")));
      return;
    }
    const res = await backofficeApi.applyNearExpiryMarkdown(erpConfig, item.itemCode, 20);
    if (!res.ok) return setActionMsg(failed(t(`لم يُطبق الخصم. ${res.error}`, `The markdown wasn't applied. ${res.error}`, `Rabatt nicht angewendet. ${res.error}`)));
    setActionMsg(t(`تم تطبيق خصم قرب الصلاحية 20% على ${item.brandNameEn}`, `Applied 20% near-expiry markdown on ${item.brandNameEn}`, `20% Verfallsrabatt für ${item.brandNameEn} angewendet`));
  }

  return (
    <section className="stack-md">
      <div className="card">
        <div className="card-head">
          <div>
            <h2 className="t-h2">{t("إدارة المخزون والتشغيلات وسلسلة التبريد", "Stock Overview, Expiry, Adjustments & Cold Chain", "Bestand, Verfall, Korrekturen & Kühlkette")}</h2>
          </div>
          <div className="segmented on-surface">
            <button type="button" className={subTab === "overview" ? "active" : ""} onClick={() => setSubTab("overview")}>
              {t("نظرة عامة", "Stock Overview", "Übersicht")}
            </button>
            <button type="button" className={subTab === "expiry" ? "active" : ""} onClick={() => setSubTab("expiry")}>
              {t("التشغيلات والصلاحية", "Batch & Expiry", "Chargen & Verfall")}
            </button>
            <button type="button" className={subTab === "adjustments" ? "active" : ""} onClick={() => setSubTab("adjustments")}>
              {t("تسويات المخزون", "Adjustments", "Korrekturen")}
            </button>
            <button type="button" className={subTab === "cold_chain" ? "active" : ""} onClick={() => setSubTab("cold_chain")}>
              {t("سلسلة التبريد", "Cold Chain", "Kühlkette")}
            </button>
          </div>
        </div>

        <StatusBanner text={actionMsg} />

        {subTab === "overview" && (
          <div className="stack-sm">
            {catalog.map((item) => {
              const totalUnits = item.batches.reduce((s, b) => s + b.qtyInSmallestUnit, 0);
              const costVal = item.batches.reduce((s, b) => s + b.qtyInSmallestUnit * b.costPerSmallestUnit, 0);
              const retailVal = (totalUnits / Math.max(1, item.unitsPerPack)) * item.packPrice;
              const min = item.minStock ?? 10;
              const status = totalUnits === 0 ? "out" : totalUnits <= min ? "low" : "ok";
              return (
                <div key={item.itemCode} className="drug-row">
                  <div className="drug-row-main">
                    <div className="drug-title-line">
                      <strong>{lang === "ar" ? item.brandNameAr : item.brandNameEn}</strong>
                      <span className="code-chip">{item.itemCode}</span>
                      <span className={`badge ${status === "out" ? "badge-danger" : status === "low" ? "badge-warning" : "badge-success"}`}>
                        {status === "out" ? t("نفد", "Out", "Leer") : status === "low" ? t("تحت الحد", "Below Min", "Niedrig") : t("متوفر", "Healthy", "OK")}
                      </span>
                    </div>
                    <span className="t-caption">
                      {t("الحد الأدنى", "Minimum", "Minimum")}: {min} · {item.batches.length} {t("تشغيلة", "batches", "Chargen")}
                    </span>
                  </div>
                  <div className="drug-actions ltr-num">
                    <div style={{ textAlign: "end" }}>
                      <strong>{totalUnits} {item.unitLabelEn}</strong>
                      <div className="t-caption">
                        {t("بيع", "Retail", "VK")}: {retailVal.toFixed(0)} {currency}
                        {canViewCost ? ` · ${t("تكلفة", "Cost", "EK")}: ${costVal.toFixed(0)} ${currency}` : ""}
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {subTab === "expiry" && (
          <div className="stack-md">
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))", gap: 8 }}>
              {[
                { label: t("منتهي", "Expired", "Abgelaufen"), val: expiryBuckets.expired, cls: "badge-danger" },
                { label: "0–30d", val: expiryBuckets.d30, cls: "badge-danger" },
                { label: "31–60d", val: expiryBuckets.d60, cls: "badge-warning" },
                { label: "61–90d", val: expiryBuckets.d90, cls: "badge-info" },
                { label: "91–180d", val: expiryBuckets.d180, cls: "badge-neutral" },
              ].map((b) => (
                <div key={b.label} className="card-nested">
                  <span className={`badge ${b.cls}`}>{b.label}</span>
                  <strong className="t-h3 ltr-num">{b.val.toFixed(2)} {currency}</strong>
                </div>
              ))}
            </div>

            <div className="stack-sm">
              {allBatches.map(({ item, batch, daysLeft, isExpired, valueAtCost }) => (
                <div key={`${item.itemCode}:${batch.batchNo}`} className="drug-row">
                  <div className="drug-row-main">
                    <div className="drug-title-line">
                      <strong>{lang === "ar" ? item.brandNameAr : item.brandNameEn}</strong>
                      <span className="code-chip">{batch.batchNo}</span>
                      <span className={`badge ${isExpired ? "badge-danger" : daysLeft <= 60 ? "badge-warning" : "badge-success"}`}>
                        {isExpired ? t("منتهي الصلاحية", "Expired", "Abgelaufen") : `${daysLeft}d`}
                      </span>
                    </div>
                    <span className="t-caption ltr-num">
                      Exp: {batch.expiryDate} · Qty: {batch.qtyInSmallestUnit} {item.unitLabelEn}
                      {canViewCost ? ` · Value at cost: ${valueAtCost.toFixed(2)} ${currency}` : ""}
                    </span>
                  </div>
                  <div className="row-inline" style={{ flexWrap: "wrap", gap: 6 }}>
                    <button type="button" className="btn-soft" onClick={onJumpToTransfers}>
                      <ArrowLeftRight size={13} /> {t("تحويل لفرع", "Transfer", "Transfer")}
                    </button>
                    <button type="button" className="btn-soft" onClick={() => void handleNearExpiryReturn(item.itemCode, batch.batchNo, batch.qtyInSmallestUnit)}>
                      <RotateCcw size={13} /> {t("مرتجع مورد", "Return Supplier", "Retoure")}
                    </button>
                    <button type="button" className="btn-soft" onClick={() => void handleNearExpiryMarkdown(item)}>
                      <Tag size={13} /> {t("خصم", "Mark Down", "Rabatt")}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {subTab === "adjustments" && (
          <div className="stack-md">
            <Form
              key={posted}
              button={t("متابعة", "Continue", "Weiter")}
              fields={[
                { name: "batch", label: t("الصنف والتشغيلة", "Item and batch", "Artikel und Charge"), required: true, options: allBatches.map(({ item, batch }) => [`${item.itemCode}|${batch.batchNo}`, `${lang === "ar" ? item.brandNameAr : item.brandNameEn} · ${batch.batchNo} (${batch.qtyInSmallestUnit})`]) },
                { name: "qty", label: t("الكمية", "Quantity", "Menge"), type: "number", min: 1, step: "1", required: true },
                { name: "reason", label: t("السبب", "Reason", "Grund"), required: true, options: [["Damage", t("تلف", "Damaged", "Beschädigt")], ["Expiry", t("انتهاء صلاحية", "Expired", "Abgelaufen")], ["Theft", t("عجز أو سرقة", "Missing or stolen", "Fehlend oder gestohlen")], ["Sample", t("عينة", "Given as sample", "Als Muster abgegeben")], ["Found", t("وُجد زيادة (إضافة)", "Found extra (adds stock)", "Überbestand gefunden (Zugang)")]] },
              ]}
              keep
              onSubmit={(v) => {
                const [item_code, batch_no] = String(v.batch).split("|");
                setPending({ item_code, batch_no, qty: num(v.qty), reason: v.reason });
              }}
            />
            <strong className="t-label">{t("تسويات هذا الشهر", "Adjustments this month", "Korrekturen diesen Monat")}</strong>
            {canViewCost && <ReportView key={posted} lang={lang} erpConfig={erpConfig} reportKey="adjustments" from={monthStart()} to={localDateIso()} />}
          </div>
        )}

        {subTab === "cold_chain" && (
          <div className="stack-md">
            <div className="card-nested stack-sm">
              <strong className="t-label"><Thermometer size={15} /> {t("تسجيل قراءة ثلاجة (2°C – 8°C)", "Log Fridge Temperature Reading (2°C – 8°C)", "Kühlschranktemperatur erfassen (2–8°C)")}</strong>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 8 }}>
                <input value={fridgeName} onChange={(e) => setFridgeName(e.target.value)} placeholder="Fridge Name" />
                <input type="number" step="0.1" value={tempInput} onChange={(e) => setTempInput(e.target.value)} placeholder="Temp °C" />
                <input value={correctiveNote} onChange={(e) => setCorrectiveNote(e.target.value)} placeholder={t("إجراء تصحيحي (عند الخروج عن النطاق)", "Corrective action (if excursion)", "Korrekturmaßnahme")} />
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => {
                    const v = Number(tempInput);
                    if (!tempInput || !fridgeName.trim() || Number.isNaN(v)) return setActionMsg(failed(t("أدخل اسم الثلاجة والحرارة.", "Enter the fridge and its temperature.", "Kühlschrank und Temperatur eingeben.")));
                    onLogFridgeReading(fridgeName.trim(), v, correctiveNote.trim() || undefined);
                    setCorrectiveNote("");
                  }}
                >
                  {t("حفظ القراءة", "Record Reading", "Speichern")}
                </button>
              </div>
            </div>

            <div className="stack-sm">
              {fridgeReadings.length === 0 ? (
                <span className="t-caption">{t("لا توجد قراءات مسجلة بعد.", "No cold-chain readings logged yet.", "Noch keine Messwerte.")}</span>
              ) : (
                fridgeReadings.map((r) => (
                  <div key={r.id} className="row-between card-nested">
                    <div>
                      <strong>{r.fridgeWarehouse}</strong>
                      <div className="t-caption ltr-num">{r.recordedAt.slice(0, 16).replace("T", " ")}</div>
                    </div>
                    <div className="row-inline">
                      <strong className="ltr-num">{r.temperatureC.toFixed(1)} °C</strong>
                      {r.outOfRange ? (
                        <span className="badge badge-danger"><AlertTriangle size={12} /> {t("خارج النطاق!", "Excursion!", "Abweichung!")}</span>
                      ) : (
                        <span className="badge badge-success">{t("آمن", "Safe", "OK")}</span>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </div>
      {pending && (
        <PinKeypadDialog
          lang={lang}
          title={t("اعتماد التسوية", "Approve adjustment", "Korrektur freigeben")}
          reasonLine={`${pending.item_code} · ${pending.batch_no} · ${pending.reason === "Found" ? "+" : "−"}${pending.qty}`}
          approvers={approvers}
          onVerify={async (approver_user, pin) => {
            const res = await backofficeApi.adjustStock(erpConfig, { warehouse: erpConfig.warehouse || "", ...pending, approver_user, pin });
            if (!res.ok) return { ok: false, error: res.error };
            setPending(null);
            setPosted((n) => n + 1);
            setActionMsg(t(`تم التسجيل: ${res.data?.stock_entry}`, `Recorded as ${res.data?.stock_entry}`, `Gebucht als ${res.data?.stock_entry}`));
            onRefreshCatalog();
            return { ok: true };
          }}
          onClose={() => setPending(null)}
        />
      )}
    </section>
  );
}
