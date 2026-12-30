import React from "react";
import { backofficeApi } from "../lib/backofficeApi";
import { SyncConfig } from "../lib/sync";
import { Language, PharmacyItem } from "../types/pharmacy";
import { Form, Loaded, money, num, Row, Table, translator, useAction, useLoad } from "./officeKit";
import { Bars } from "./OwnerDashboard";

const FORMS = ["Tablet", "Capsule", "Syrup", "Suspension", "Injection", "Cream", "Ointment", "Drops", "Inhaler", "Suppository", "Sachet", "Patch", "Device", "Cosmetic"];

/** Adding or changing an item in the back office's master list (CAT-01, CAT-02, CAT-05, STK-04). */
export function ItemForm({ lang, item, currency, erpConfig, onSaved }: { lang: Language; item?: PharmacyItem; currency: string; erpConfig: SyncConfig; onSaved: () => void }) {
  const t = translator(lang);
  const act = useAction(lang);
  return (
    <div className="stack-sm">
      {act.banner}
      <Form
        keep={Boolean(item)}
        key={item?.itemCode || "new"}
        busy={act.busy}
        button={item ? t("حفظ الصنف", "Save item", "Artikel speichern") : t("إضافة الصنف", "Add item", "Artikel anlegen")}
        initial={item && { brand_name_ar: item.brandNameAr, brand_name_en: item.brandNameEn, generic_scientific_name: item.genericName, dosage_form: item.dosageForm, shelf_location: item.shelf ?? "", egs_gs1_item_code: item.egsCode, is_rx_only: item.isRxOnly, min_qty: item.minStock ?? "" }}
        fields={[
          ...(item ? [] : [{ name: "code", label: t("كود الصنف", "Item code", "Artikelcode"), required: true }]),
          { name: "brand_name_en", label: t("الاسم بالإنجليزية", "Name in English", "Name (Englisch)"), required: true },
          { name: "brand_name_ar", label: t("الاسم بالعربية", "Name in Arabic", "Name (Arabisch)") },
          { name: "generic_scientific_name", label: t("المادة الفعالة", "Active ingredient", "Wirkstoff") },
          { name: "dosage_form", label: t("الشكل", "Form", "Darreichungsform"), options: [...new Set([...(item?.dosageForm ? [item.dosageForm] : []), ...FORMS])].map((f) => [f, f] as [string, string]) },
          { name: "shelf_location", label: t("الرف", "Shelf", "Regal") },
          { name: "price", label: `${item ? t("سعر جديد (فارغ = بلا تغيير)", "New price (empty = no change)", "Neuer Preis (leer = unverändert)") : t("السعر", "Price", "Preis")} (${currency})`, type: "number", min: 0.01, required: !item },
          { name: "barcode", label: item ? t("باركود إضافي", "Another barcode", "Weiterer Barcode") : t("الباركود", "Barcode", "Barcode") },
          { name: "egs_gs1_item_code", label: t("الكود الضريبي (EGS/GS1)", "Tax code (EGS/GS1)", "Steuercode (EGS/GS1)") },
          { name: "drug_registration_no", label: t("رقم التسجيل (فارغ = بلا تغيير)", "Registration number (empty = no change)", "Zulassungsnummer (leer = unverändert)") },
          { name: "min_qty", label: t("الحد الأدنى في هذا الفرع", "Minimum in this branch", "Mindestbestand dieser Filiale"), type: "number", min: 0 },
          { name: "order_qty", label: t("كمية الطلب", "Order quantity", "Bestellmenge"), type: "number", min: 0 },
          { name: "is_rx_only", label: t("بروشتة فقط", "Prescription only", "Rezeptpflichtig"), type: "checkbox" },
        ]}
        onSubmit={async ({ code, ...v }) => {
          const sent = Object.fromEntries(Object.entries({ ...v, is_rx_only: v.is_rx_only ? 1 : 0, warehouse: erpConfig.warehouse || "" }).filter(([k, x]) => x !== "" || k === "shelf_location"));
          const ok = await act.run(() => backofficeApi.saveItem(erpConfig, item?.itemCode || String(code).trim(), sent), t("تم حفظ الصنف.", "Item saved.", "Artikel gespeichert."));
          if (ok) onSaved();
          return Boolean(ok);
        }}
      />
    </div>
  );
}

/** Weekly sales, stock everywhere, prices and suppliers of one item (SRS 4.14 item card). */
export function ItemHistory({ lang, itemCode, currency, erpConfig, canViewCost }: { lang: Language; itemCode: string; currency: string; erpConfig: SyncConfig; canViewCost: boolean }) {
  const t = translator(lang);
  const card = useLoad(() => backofficeApi.getItemCard(erpConfig, itemCode), [itemCode]);
  return (
    <Loaded lang={lang} of={card}>
      {(c) => (
        <div className="stack-md">
          <h4 className="t-h3">{t("المبيعات في آخر 12 أسبوعاً (بالكمية)", "Quantity sold, last 12 weeks", "Verkaufte Menge, letzte 12 Wochen")}</h4>
          <Bars label={t("المبيعات", "Sold", "Verkauft")} data={c.weekly_sales.map((v: any, n: number) => ({ name: t(`قبل ${11 - n} أسبوع`, n === 11 ? "This week" : `${11 - n} weeks ago`, n === 11 ? "Diese Woche" : `vor ${11 - n} Wochen`), value: num(typeof v === "object" && v ? v.qty : v) }))} />
          <h4 className="t-h3">{t("الرصيد في الفروع", "Stock by branch", "Bestand je Filiale")}</h4>
          <Table lang={lang} rows={c.stock} columns={[{ label: t("الفرع", "Branch", "Filiale"), show: (r) => r.warehouse }, { label: t("الكمية", "Quantity", "Menge"), number: true, show: (r) => r.qty }, { label: t("الحد الأدنى", "Minimum", "Minimum"), number: true, show: (r) => r.min_qty ?? "—" }, { label: t("كمية الطلب", "Order quantity", "Bestellmenge"), number: true, show: (r) => r.order_qty ?? "—" }]} />
          <h4 className="t-h3">{t("سجل الأسعار", "Price history", "Preisverlauf")}</h4>
          <Table lang={lang} rows={c.prices} columns={[{ label: t("التاريخ", "Date", "Datum"), show: (r) => r.effective_date }, { label: t("قبل", "Before", "Vorher"), number: true, show: (r) => money(r.old_price) }, { label: t("بعد", "After", "Nachher"), number: true, show: (r) => money(r.new_price) }, { label: "%", number: true, show: (r) => `${num(r.change_pct).toFixed(1)}%` }]} />
          {canViewCost && (
            <>
              <h4 className="t-h3">{t("الموردون", "Suppliers", "Lieferanten")}</h4>
              <Table lang={lang} rows={c.suppliers as Row[]} columns={[{ label: t("المورد", "Supplier", "Lieferant"), show: (r) => r.supplier }, { label: `${t("السعر", "Price", "Preis")} (${currency})`, number: true, show: (r) => money(r.price_list_rate) }]} />
            </>
          )}
        </div>
      )}
    </Loaded>
  );
}
