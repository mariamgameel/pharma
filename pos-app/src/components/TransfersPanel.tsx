import React, { useEffect, useState } from "react";
import { ArrowLeftRight, CheckCircle2, PackageCheck, RefreshCw, Send } from "lucide-react";
import { tr } from "../lib/i18n";
import { dispatchBranchTransfer, fetchIncomingTransfers, receiveBranchTransferApi, SyncConfig } from "../lib/sync";
import { InTransitTransfer, Language, PharmacyItem } from "../types/pharmacy";
import { TransferRequests } from "./TransferRequests";
import { ApproverOption, PinKeypadDialog } from "./PinKeypadDialog";

interface Props {
  lang: Language;
  config: SyncConfig;
  catalog: PharmacyItem[];
  approvers: ApproverOption[];
  verifyApproverPin: (approverName: string, pin: string) => Promise<{ ok: boolean; error?: string }>;
  onRefreshCatalog: () => void;
}

interface DispatchLine {
  itemCode: string;
  brandName: string;
  batchNo: string;
  qty: number;
}

export function TransfersPanel({ lang, config, catalog, approvers, verifyApproverPin, onRefreshCatalog }: Props) {
  const t = (ar: string, en: string, de: string) => tr(lang, ar, en, de);

  const [subTab, setSubTab] = useState<"dispatch" | "incoming" | "requests">("incoming");
  const [warehouses, setWarehouses] = useState<string[]>([]);
  const [inTransit, setInTransit] = useState<InTransitTransfer[]>([]);
  const [loading, setLoading] = useState(false);
  const [feedback, setFeedback] = useState<{ tone: "success" | "warning"; text: string } | null>(null);

  // Dispatch state
  const [sourceWarehouse, setSourceWarehouse] = useState("");
  const [inTransitWarehouse, setInTransitWarehouse] = useState("");
  const [selectedItemCode, setSelectedItemCode] = useState(catalog[0]?.itemCode || "");
  const [selectedBatchNo, setSelectedBatchNo] = useState("");
  const [dispatchQty, setDispatchQty] = useState(1);
  const [dispatchLines, setDispatchLines] = useState<DispatchLine[]>([]);
  const [pinOpen, setPinOpen] = useState(false);

  // Receive state
  const [destinationWarehouse, setDestinationWarehouse] = useState("");
  const [receivedMap, setReceivedMap] = useState<Record<string, Record<string, number>>>({});

  async function loadTransfers() {
    setLoading(true);
    const res = await fetchIncomingTransfers(config);
    setLoading(false);
    if (res.error) {
      setFeedback({ tone: "warning", text: res.error });
      return;
    }
    setWarehouses(res.warehouses);
    setInTransit(res.inTransit);
    if (!sourceWarehouse && res.warehouses.length > 0) setSourceWarehouse(res.warehouses[0]);
    if (!destinationWarehouse && res.warehouses.length > 0) setDestinationWarehouse(res.warehouses[0]);
    const transitWh = res.warehouses.find((w) => w.toLowerCase().includes("transit"));
    if (!inTransitWarehouse && (transitWh || res.warehouses[1])) {
      setInTransitWarehouse(transitWh || res.warehouses[1] || res.warehouses[0] || "");
    }
    const init: Record<string, Record<string, number>> = {};
    for (const trf of res.inTransit) {
      const m: Record<string, number> = {};
      for (const item of trf.items) {
        const key = item.batchNo ? `${item.itemCode}:${item.batchNo}` : item.itemCode;
        m[key] = item.qty;
      }
      init[trf.name] = m;
    }
    setReceivedMap(init);
  }

  useEffect(() => {
    void loadTransfers();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const pickedItem = catalog.find((i) => i.itemCode === selectedItemCode);

  function addDispatchLine() {
    if (!pickedItem || dispatchQty <= 0) return;
    const batch = selectedBatchNo || pickedItem.batches[0]?.batchNo || "";
    setDispatchLines((prev) => [
      ...prev,
      {
        itemCode: pickedItem.itemCode,
        brandName: lang === "ar" ? pickedItem.brandNameAr : pickedItem.brandNameEn,
        batchNo: batch,
        qty: dispatchQty,
      },
    ]);
    setDispatchQty(1);
  }

  async function submitDispatch() {
    if (!sourceWarehouse || !inTransitWarehouse || dispatchLines.length === 0) return;
    const res = await dispatchBranchTransfer(
      config,
      sourceWarehouse,
      inTransitWarehouse,
      dispatchLines.map((l) => ({ item_code: l.itemCode, batch_no: l.batchNo || undefined, qty: l.qty }))
    );
    if (res.error) {
      setFeedback({ tone: "warning", text: res.error });
      return;
    }
    setDispatchLines([]);
    setFeedback({
      tone: "success",
      text: t(`تم إرسال التحويل ${res.stockEntry}`, `Dispatched transfer ${res.stockEntry}`, `Transfer ${res.stockEntry} versendet`),
    });
    void loadTransfers();
    onRefreshCatalog();
  }

  async function handleReceive(transfer: InTransitTransfer) {
    if (!destinationWarehouse) {
      setFeedback({ tone: "warning", text: t("اختر مخزن الفرع المستلم.", "Select destination warehouse.", "Ziel-Lager wählen.") });
      return;
    }
    const qtys = receivedMap[transfer.name] || {};
    const res = await receiveBranchTransferApi(config, transfer.name, destinationWarehouse, qtys);
    if (res.error) {
      setFeedback({ tone: "warning", text: res.error });
      return;
    }
    const discCount = (res.discrepancies || []).length;
    setFeedback({
      tone: discCount > 0 ? "warning" : "success",
      text:
        discCount > 0
          ? t(
              `تم الاستلام (${res.stockEntry}) مع ${discCount} فروقات كمية.`,
              `Received (${res.stockEntry}) with ${discCount} quantity discrepancy(ies).`,
              `Empfangen (${res.stockEntry}) mit ${discCount} Abweichung(en).`
            )
          : t(`تم الاستلام بنجاح (${res.stockEntry}).`, `Received cleanly (${res.stockEntry}).`, `Vollständig empfangen (${res.stockEntry}).`),
    });
    void loadTransfers();
    onRefreshCatalog();
  }

  return (
    <div className="stack-md">
      <div className="card">
        <div className="row-between">
          <div className="row-inline">
            <button
              type="button"
              className={subTab === "incoming" ? "btn-primary btn-sm" : "btn-surface btn-sm"}
              onClick={() => setSubTab("incoming")}
            >
              <PackageCheck size={15} />
              {t("الوارد في الطريق", "Incoming in transit", "Eingehend")} ({inTransit.length})
            </button>
            <button
              type="button"
              className={subTab === "dispatch" ? "btn-primary btn-sm" : "btn-surface btn-sm"}
              onClick={() => setSubTab("dispatch")}
            >
              <Send size={15} />
              {t("إرسال إلى فرع", "Send to branch", "An Filiale senden")}
            </button>
            <button type="button" className={subTab === "requests" ? "btn-primary btn-sm" : "btn-surface btn-sm"} onClick={() => setSubTab("requests")}>
              <ArrowLeftRight size={15} />
              {t("طلب من فرع", "Ask a branch", "Von Filiale anfordern")}
            </button>
          </div>
          <button type="button" className="btn-surface btn-sm" onClick={() => void loadTransfers()} disabled={loading}>
            <RefreshCw size={14} />
            {t("تحديث", "Refresh", "Aktualisieren")}
          </button>
        </div>

        {feedback && (
          <div className={`banner ${feedback.tone === "success" ? "banner-success" : "banner-warning"}`} style={{ marginTop: 10 }}>
            <CheckCircle2 size={15} />
            <span>{feedback.text}</span>
          </div>
        )}
      </div>

      {subTab === "requests" ? (
        <TransferRequests lang={lang} erpConfig={config} catalog={catalog} warehouses={warehouses} />
      ) : subTab === "incoming" ? (
        <div className="stack-md">
          <div className="card row-inline">
            <label className="t-label">{t("مخزن الاستلام", "Destination warehouse", "Ziel-Lager")}:</label>
            <select value={destinationWarehouse} onChange={(e) => setDestinationWarehouse(e.target.value)} style={{ flex: 1, maxWidth: 340 }}>
              {warehouses.map((w) => (
                <option key={w} value={w}>{w}</option>
              ))}
            </select>
          </div>

          {inTransit.length === 0 ? (
            <div className="card t-caption">
              {t("لا توجد تحويلات في الطريق حالياً.", "No in-transit transfers waiting.", "Keine laufenden Transfers.")}
            </div>
          ) : (
            inTransit.map((trf) => {
              const qtys = receivedMap[trf.name] || {};
              return (
                <div key={trf.name} className="card stack-sm">
                  <div className="row-between">
                    <div>
                      <strong className="t-h3 ltr-num">{trf.name}</strong>
                      <div className="t-caption">
                        {trf.fromWarehouse} → {trf.inTransitWarehouse} · {trf.postingDate}
                      </div>
                    </div>
                    <button type="button" className="btn-primary btn-sm" onClick={() => void handleReceive(trf)}>
                      <PackageCheck size={14} />
                      {t("تأكيد الاستلام", "Confirm receipt", "Empfang bestätigen")}
                    </button>
                  </div>
                  <div className="stack-sm">
                    {trf.items.map((item) => {
                      const key = item.batchNo ? `${item.itemCode}:${item.batchNo}` : item.itemCode;
                      const rec = qtys[key] ?? item.qty;
                      const diff = rec - item.qty;
                      return (
                        <div key={key} className="card-nested row-between">
                          <div>
                            <strong>{item.itemName}</strong>{" "}
                            <span className="t-caption ltr-num">({item.itemCode}{item.batchNo ? ` · ${item.batchNo}` : ""})</span>
                          </div>
                          <div className="row-inline">
                            <span className="t-caption ltr-num">{t("المرسل", "Sent", "Gesendet")}: {item.qty}</span>
                            <input
                              type="number"
                              min={0}
                              step={1}
                              value={rec}
                              onChange={(e) =>
                                setReceivedMap((prev) => ({
                                  ...prev,
                                  [trf.name]: { ...(prev[trf.name] || {}), [key]: Number(e.target.value || 0) },
                                }))
                              }
                              style={{ width: 80 }}
                            />
                            {Math.abs(diff) > 0.001 && (
                              <span className="badge badge-warning ltr-num">
                                {diff > 0 ? `+${diff}` : diff}
                              </span>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })
          )}
        </div>
      ) : (
        <div className="card stack-md">
          <div className="row-inline" style={{ flexWrap: "wrap", gap: 8 }}>
            <div style={{ flex: 1, minWidth: 200 }}>
              <label className="t-caption">{t("من المخزن", "Source warehouse", "Quell-Lager")}</label>
              <select value={sourceWarehouse} onChange={(e) => setSourceWarehouse(e.target.value)} style={{ width: "100%" }}>
                {warehouses.map((w) => (
                  <option key={w} value={w}>{w}</option>
                ))}
              </select>
            </div>
            <div style={{ flex: 1, minWidth: 200 }}>
              <label className="t-caption">{t("مخزن العبور (In-Transit)", "In-Transit warehouse", "Transit-Lager")}</label>
              <select value={inTransitWarehouse} onChange={(e) => setInTransitWarehouse(e.target.value)} style={{ width: "100%" }}>
                {warehouses.map((w) => (
                  <option key={w} value={w}>{w}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="row-inline" style={{ flexWrap: "wrap", gap: 8 }}>
            <select
              value={selectedItemCode}
              onChange={(e) => {
                setSelectedItemCode(e.target.value);
                setSelectedBatchNo("");
              }}
              style={{ flex: 2, minWidth: 200 }}
            >
              {catalog.map((i) => (
                <option key={i.itemCode} value={i.itemCode}>
                  {lang === "ar" ? i.brandNameAr : i.brandNameEn} ({i.itemCode})
                </option>
              ))}
            </select>
            <select
              value={selectedBatchNo || pickedItem?.batches[0]?.batchNo || ""}
              onChange={(e) => setSelectedBatchNo(e.target.value)}
              style={{ flex: 1, minWidth: 140 }}
            >
              {(pickedItem?.batches || []).map((b) => (
                <option key={b.batchNo} value={b.batchNo}>
                  {b.batchNo} (exp {b.expiryDate} · {b.qtyInSmallestUnit})
                </option>
              ))}
            </select>
            <input
              type="number"
              min={1}
              value={dispatchQty}
              onChange={(e) => setDispatchQty(Math.max(1, Number(e.target.value || 1)))}
              style={{ width: 80 }}
            />
            <button type="button" className="btn-surface btn-sm" onClick={addDispatchLine}>
              <ArrowLeftRight size={14} />
              {t("إضافة", "Add line", "Hinzufügen")}
            </button>
          </div>

          {dispatchLines.length > 0 && (
            <div className="stack-sm">
              {dispatchLines.map((l, idx) => (
                <div key={`${l.itemCode}-${l.batchNo}-${idx}`} className="card-nested row-between">
                  <span>
                    <strong>{l.brandName}</strong> <span className="t-caption ltr-num">({l.batchNo || "—"})</span>
                  </span>
                  <div className="row-inline">
                    <span className="badge badge-neutral ltr-num">× {l.qty}</span>
                    <button
                      type="button"
                      className="btn-sm"
                      onClick={() => setDispatchLines((prev) => prev.filter((_, i) => i !== idx))}
                    >
                      ×
                    </button>
                  </div>
                </div>
              ))}
              <div className="row-between">
                <span className="t-caption">{t("يتطلب موافقة بالرقم السري قبل الإرسال.", "Requires PIN approval before dispatch.", "Erfordert PIN-Freigabe vor Versand.")}</span>
                <button type="button" className="btn-primary" onClick={() => setPinOpen(true)}>
                  <Send size={15} />
                  {t("اعتماد وإرسال التحويل", "Approve & dispatch", "Freigeben & senden")}
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {pinOpen && (
        <PinKeypadDialog
          lang={lang}
          title={t("اعتماد تحويل بين الفروع", "Approve branch transfer", "Filialtransfer freigeben")}
          reasonLine={t("أدخل الرقم السري للصيدلي أو المدير.", "Enter Pharmacist or Manager PIN.", "PIN von Apotheker oder Leitung eingeben.")}
          approvers={approvers}
          onVerify={async (approverName, pin) => {
            const res = await verifyApproverPin(approverName, pin);
            if (res.ok) {
              setPinOpen(false);
              void submitDispatch();
            }
            return res;
          }}
          onClose={() => setPinOpen(false)}
        />
      )}
    </div>
  );
}
