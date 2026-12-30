import React, { useState } from "react";
import { X } from "lucide-react";
import { backofficeApi } from "../lib/backofficeApi";
import { SyncConfig } from "../lib/sync";
import { Language, PharmacyItem } from "../types/pharmacy";
import { Form, Loaded, num, Table, translator, useAction, useLoad } from "./officeKit";

/** A branch asks another for goods; whoever sends them uses "Send to branch" (BR-02). */
export function TransferRequests({ lang, erpConfig, catalog, warehouses }: { lang: Language; erpConfig: SyncConfig; catalog: PharmacyItem[]; warehouses: string[] }) {
  const t = translator(lang);
  const act = useAction(lang);
  const requests = useLoad(() => backofficeApi.listTransferRequests(erpConfig), []);
  const places = warehouses.filter((w) => !/transit/i.test(w));
  const [to, setTo] = useState("");
  const [from, setFrom] = useState("");
  const [lines, setLines] = useState<{ item_code: string; name: string; qty: number }[]>([]);
  const dest = to || erpConfig.warehouse || places[0] || "";
  const source = from || places.find((w) => w !== dest) || "";
  return (
    <div className="card stack-md">
      {act.banner}
      <div className="row-inline" style={{ flexWrap: "wrap" }}>
        <label className="row-inline t-label">{t("من", "From", "Von")}<select value={source} onChange={(e) => setFrom(e.target.value)}>{places.map((w) => <option key={w}>{w}</option>)}</select></label>
        <label className="row-inline t-label">{t("إلى", "To", "Nach")}<select value={dest} onChange={(e) => setTo(e.target.value)}>{places.map((w) => <option key={w}>{w}</option>)}</select></label>
      </div>
      <Form
        button={t("إضافة سطر", "Add line", "Zeile hinzufügen")}
        fields={[
          { name: "item", label: t("الصنف", "Item", "Artikel"), required: true, options: catalog.map((i) => [i.itemCode, lang === "ar" ? i.brandNameAr : i.brandNameEn]) },
          { name: "qty", label: t("الكمية", "Quantity", "Menge"), type: "number", min: 1, required: true },
        ]}
        onSubmit={(v) => {
          const item = catalog.find((i) => i.itemCode === v.item);
          setLines([...lines.filter((l) => l.item_code !== v.item), { item_code: v.item, name: item?.brandNameEn || v.item, qty: num(v.qty) }]);
          return true;
        }}
      />
      {lines.length > 0 && (
        <>
          <Table lang={lang} rows={lines.map((l) => ({ ...l, name: l.item_code, label: l.name }))} columns={[
            { label: t("الصنف", "Item", "Artikel"), show: (r) => r.label },
            { label: t("الكمية", "Quantity", "Menge"), number: true, show: (r) => r.qty },
            { label: "", show: (r) => <button type="button" className="btn-icon btn-ghost" aria-label={t("حذف", "Remove", "Entfernen")} onClick={() => setLines(lines.filter((l) => l.item_code !== r.item_code))}><X size={14} /></button> },
          ]} />
          <button type="button" className="btn-primary" style={{ alignSelf: "flex-start" }} disabled={act.busy || !source || source === dest} onClick={async () => {
            if (await act.run(() => backofficeApi.createTransferRequest(erpConfig, dest, source, lines.map(({ item_code, qty }) => ({ item_code, qty }))), t("أُرسل الطلب.", "Request sent.", "Anforderung gesendet."))) {
              setLines([]);
              void requests.reload();
            }
          }}>{t("إرسال الطلب", "Send request", "Anforderung senden")}</button>
        </>
      )}
      <Loaded lang={lang} of={requests}>
        {(rows) => (
          <Table lang={lang} rows={rows.map((r) => ({ ...r, name: `${r.name}/${r.item_code}`, request: r.name }))} empty={t("لا توجد طلبات مفتوحة.", "No open requests.", "Keine offenen Anforderungen.")} columns={[
            { label: t("الطلب", "Request", "Anforderung"), show: (r) => r.request },
            { label: t("التاريخ", "Date", "Datum"), show: (r) => r.day },
            { label: t("من", "From", "Von"), show: (r) => r.from_place || "—" },
            { label: t("إلى", "To", "Nach"), show: (r) => r.to_place || "—" },
            { label: t("الصنف", "Item", "Artikel"), show: (r) => r.item_name },
            { label: t("الكمية", "Quantity", "Menge"), number: true, show: (r) => r.qty },
          ]} />
        )}
      </Loaded>
    </div>
  );
}
