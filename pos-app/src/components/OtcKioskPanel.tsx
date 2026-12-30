import { CUR } from "../lib/currency";
import React, { useMemo, useRef, useState } from "react";
import { CheckCircle2, Lock, Minus, Plus, ShoppingBag, Unlock } from "lucide-react";
import { findUnsellableLine, maxQtyForLine, withCartReservations } from "../lib/cartRules";
import { pickFefoBatch } from "../lib/expiry";
import { MAX_ROWS } from "../lib/serverCatalog";
import { tr } from "../lib/i18n";
import { CartLine, Language, PaymentSplit, PharmacyItem } from "../types/pharmacy";
import { ApproverOption, PinKeypadDialog } from "./PinKeypadDialog";

interface Props {
  lang: Language;
  catalog: PharmacyItem[];
  locked: boolean;
  onToggleLock: (lock: boolean) => void;
  staffApprovers: ApproverOption[];
  verifyStaffPin: (approverName: string, pin: string) => Promise<{ ok: boolean; error?: string }>;
  onCompleteKioskSale: (lines: CartLine[], method: PaymentSplit["method"]) => Promise<string>;
}

/** §17 Standalone OTC Kiosk: 72px touch controls, radius-xl cards, pure white receipt, §9.4 PIN unlock. */
export function OtcKioskPanel({
  lang,
  catalog,
  locked,
  onToggleLock,
  staffApprovers,
  verifyStaffPin,
  onCompleteKioskSale,
}: Props) {
  const t = (ar: string, en: string, de: string) => tr(lang, ar, en, de);
  const [query, setQuery] = useState("");
  const otcItems = useMemo(
    () => catalog.filter((i) => !i.isRxOnly && i.controlledSchedule === "None"),
    [catalog]
  );

  const [kioskCart, setKioskCart] = useState<CartLine[]>([]);
  const [payMethod, setPayMethod] = useState<PaymentSplit["method"]>("Card");
  const [lastKioskReceipt, setLastKioskReceipt] = useState<string | null>(null);
  const payingRef = useRef(false);
  const [showUnlockDialog, setShowUnlockDialog] = useState(false);
  const [msg, setMsg] = useState<{ type: "success" | "danger"; text: string } | null>(null);

  const subtotal = kioskCart.reduce((s, l) => s + l.qty * l.unitPrice, 0);
  const taxTotal = kioskCart.reduce((s, l) => s + l.qty * l.unitPrice * l.vatRate, 0);
  const grandTotal = Number((subtotal + taxTotal).toFixed(2));

  function addOtcItem(item: PharmacyItem) {
    setMsg(null);
    const fefo = pickFefoBatch(withCartReservations(item, kioskCart).batches, item.unitsPerPack);
    if (!fefo) {
      setMsg({
        type: "danger",
        text: t("لا توجد كمية أخرى متاحة من هذا الصنف.", "No more of this item in stock.", "Dieser Artikel ist nicht mehr vorrätig."),
      });
      return;
    }
    setKioskCart((prev) => {
      const existing = prev.find((l) => l.itemCode === item.itemCode && l.batchNo === fefo.batchNo);
      if (existing) {
        return prev.map((l) => (l.id === existing.id ? { ...l, qty: l.qty + 1 } : l));
      }
      return [
        ...prev,
        {
          id: `KIOSK-${item.itemCode}-${Date.now()}`,
          itemCode: item.itemCode,
          brandNameAr: item.brandNameAr,
          brandNameEn: item.brandNameEn,
          batchNo: fefo.batchNo,
          expiryDate: fefo.expiryDate,
          sellingUnit: "pack",
          unitsPerPack: item.unitsPerPack,
          qty: 1,
          unitPrice: item.packPrice,
          discountPct: 0,
          vatRate: item.vatRate,
          isControlled: false,
          isRxOnly: false,
        },
      ];
    });
  }

  async function checkoutKiosk() {
    if (kioskCart.length === 0 || payingRef.current) return;
    if (findUnsellableLine(kioskCart, catalog)) {
      setMsg({
        type: "danger",
        text: t("تغيّر المخزون. قلل الكمية أو اطلب المساعدة.", "Stock has changed. Lower the quantity or ask staff.", "Bestand geändert. Menge verringern oder Personal fragen."),
      });
      return;
    }
    payingRef.current = true;
    let receiptText: string;
    try {
      receiptText = await onCompleteKioskSale(kioskCart, payMethod);
    } catch {
      setMsg({
        type: "danger",
        text: t("تعذر إتمام البيع. اطلب المساعدة من الموظف.", "The sale wasn't completed. Please ask staff for help.", "Verkauf nicht abgeschlossen. Bitte Personal fragen."),
      });
      return;
    } finally {
      payingRef.current = false;
    }
    setLastKioskReceipt(receiptText);
    setKioskCart([]);
    setMsg({
      type: "success",
      text: t("تم الدفع بنجاح وإصدار الإيصال.", "Payment complete. Your receipt is ready.", "Zahlung abgeschlossen. Ihr Beleg ist bereit."),
    });
  }

  return (
    <div className="stack-lg" data-density="kiosk">
      <section className="card">
        <div className="card-head">
          <div>
            <h2 className="t-h1">{t("الخدمة الذاتية (OTC والتجميل)", "Self-checkout kiosk (OTC & cosmetics)", "Selbstbedienungskasse (OTC & Kosmetik)")}</h2>
            <span className="t-caption">
              {t("الأدوية بالروشتة وأدوية الجدول محجوبة تلقائياً", "Prescription and controlled items are automatically excluded", "Rezeptpflichtige und BTM-Artikel sind automatisch ausgeblendet")}
            </span>
          </div>
          <div className="row-inline">
            {!locked ? (
              <button type="button" className="btn-soft btn-sm" onClick={() => onToggleLock(true)}>
                <Lock size={16} />
                {t("قفل وضع الكشك", "Lock kiosk mode", "Kiosk-Modus sperren")}
              </button>
            ) : (
              <button type="button" className="btn-surface btn-sm" onClick={() => setShowUnlockDialog(true)}>
                <Unlock size={16} />
                {t("فتح القفل (للموظفين)", "Staff unlock", "Mitarbeiter-Entsperrung")}
              </button>
            )}
          </div>
        </div>

        {msg && (
          <div className={`banner banner-${msg.type}`} role="status">
            <span className="banner-content">
              <CheckCircle2 size={20} />
              {msg.text}
            </span>
          </div>
        )}

        {otcItems.length > 12 && (
          <input
            id="kiosk-search"
            type="search"
            aria-label={t("ابحث عن منتج", "Find a product", "Produkt suchen")}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("ابحث عن منتج", "Find a product", "Produkt suchen")}
          />
        )}

        <div className="pos-layout">
          <div className="kiosk-grid">
            {otcItems
              .filter((i) => !query.trim() || [i.brandNameAr, i.brandNameEn, i.genericName].some((v) => v.toLowerCase().includes(query.trim().toLowerCase())))
              .slice(0, MAX_ROWS)
              .map((item) => (
              <div key={item.itemCode} className="kiosk-card">
                <div className="stack-sm">
                  <strong className="t-h2">{lang === "ar" ? item.brandNameAr : item.brandNameEn}</strong>
                  <span className="t-caption">{item.genericName}</span>
                  <div className="t-metric ltr-num">
                    {item.packPrice.toFixed(2)}
                    <span className="currency-unit">{CUR}</span>
                  </div>
                </div>
                <button type="button" className="btn-primary btn-block" onClick={() => addOtcItem(item)}>
                  <ShoppingBag size={20} />
                  {t("إضافة للسلة", "Add to kiosk cart", "In den Warenkorb")}
                </button>
              </div>
            ))}
          </div>

          <div className="card-nested pos-pay-sticky" style={{ padding: 20 }}>
            <h3 className="t-h2">{t("سلة الخدمة الذاتية", "Your basket", "Ihr Warenkorb")}</h3>
            {kioskCart.length === 0 ? (
              <p className="t-caption">{t("اضغط على أي منتج للبدء.", "Tap an item to begin self-checkout.", "Tippen Sie auf einen Artikel.")}</p>
            ) : (
              <div className="stack-sm">
                {kioskCart.map((line) => (
                  <div key={line.id} className="row-between" style={{ background: "var(--surface)", padding: 12, borderRadius: 12 }}>
                    <span className="t-label">{lang === "ar" ? line.brandNameAr : line.brandNameEn}</span>
                    <div className="row-inline">
                      <button
                        type="button"
                        className="btn-icon btn-sm"
                        aria-label="Decrease quantity"
                        onClick={() =>
                          setKioskCart((prev) =>
                            prev.map((l) => (l.id === line.id ? { ...l, qty: l.qty - 1 } : l)).filter((l) => l.qty > 0)
                          )
                        }
                      >
                        <Minus size={16} />
                      </button>
                      <strong className="ltr-num">{line.qty}</strong>
                      <button
                        type="button"
                        className="btn-icon btn-sm"
                        aria-label="Increase quantity"
                        disabled={line.qty >= maxQtyForLine(line, kioskCart, catalog)}
                        onClick={() =>
                          setKioskCart((prev) =>
                            prev.map((l) => (l.id === line.id ? { ...l, qty: l.qty + 1 } : l))
                          )
                        }
                      >
                        <Plus size={16} />
                      </button>
                      <strong className="ltr-num">{(line.qty * line.unitPrice).toFixed(2)} {CUR}</strong>
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div className="summary-list">
              <div className="summary-row">
                <span className="t-secondary">{t("المجموع", "Subtotal", "Zwischensumme")}</span>
                <span className="ltr-num">{subtotal.toFixed(2)} {CUR}</span>
              </div>
              <div className="summary-row">
                <span className="t-secondary">{t("الضريبة", "VAT", "MwSt.")}</span>
                <span className="ltr-num">{taxTotal.toFixed(2)} {CUR}</span>
              </div>
              <div className="summary-total-box" style={{ background: "var(--surface)" }}>
                <span className="t-h2">{t("الإجمالي", "Total", "Gesamt")}</span>
                <span className="t-metric ltr-num">
                  {grandTotal.toFixed(2)}
                  <span className="currency-unit">{CUR}</span>
                </span>
              </div>
            </div>

            <div>
              <label htmlFor="kiosk-pay-method" className="field-label">
                {t("طريقة الدفع", "Payment method", "Zahlungsart")}
              </label>
              <select
                id="kiosk-pay-method"
                name="kioskPayMethod"
                style={{ width: "100%" }}
                value={payMethod}
                onChange={(e) => setPayMethod(e.target.value as PaymentSplit["method"])}
              >
                <option value="Card">Card / Contactless</option>
                <option value="Vodafone Cash">Vodafone Cash</option>
                <option value="InstaPay">InstaPay</option>
                <option value="Apple Pay">Apple Pay</option>
                <option value="mada">mada</option>
              </select>
            </div>

            <button
              type="button"
              className="btn-primary btn-block"
              disabled={kioskCart.length === 0}
              onClick={checkoutKiosk}
            >
              {t("دفع وطباعة الإيصال", "Pay & print receipt", "Zahlen & Beleg drucken")}
            </button>

            {lastKioskReceipt && (
              <div className="receipt-paper" dangerouslySetInnerHTML={{ __html: lastKioskReceipt }} />
            )}
          </div>
        </div>
      </section>

      {showUnlockDialog && (
        <PinKeypadDialog
          lang={lang}
          title={t("فتح قفل الكشك", "Exit kiosk mode", "Kiosk-Modus beenden")}
          reasonLine={t("أدخل رمز PIN للموظف للعودة لواجهة الصيدلية", "Enter staff PIN to restore full pharmacy navigation", "Mitarbeiter-PIN eingeben, um den Kiosk zu verlassen")}
          approvers={staffApprovers}
          onVerify={async (approverName, pin) => {
            const res = await verifyStaffPin(approverName, pin);
            if (!res.ok) return { ok: false, error: res.error };
            setShowUnlockDialog(false);
            onToggleLock(false);
            return { ok: true };
          }}
          onClose={() => setShowUnlockDialog(false)}
        />
      )}
    </div>
  );
}
