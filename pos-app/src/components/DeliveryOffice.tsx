import React, { useState } from "react";
import { backofficeApi } from "../lib/backofficeApi";
import { SyncConfig } from "../lib/sync";
import { Language } from "../types/pharmacy";
import { Form, Loaded, money, num, Row, Table, translator, useAction, useLoad } from "./officeKit";

interface Props {
  lang: Language;
  erpConfig: SyncConfig;
}

/** For one order: hand it to a courier company, or give it to the branch nearest the customer (DEL-04, DEL-05). */
export function OrderRouting({ lang, erpConfig, order, onDone }: Props & { order: string; onDone: () => void }) {
  const t = translator(lang);
  const act = useAction(lang);
  const [city, setCity] = useState("");
  const [nearest, setNearest] = useState<{ branch: string | null; current: string } | null>(null);
  return (
    <details>
      <summary className="t-caption">{t("شركة شحن أو فرع آخر", "Courier company or another branch", "Kurierdienst oder andere Filiale")}</summary>
      <div className="stack-sm">
        {act.banner}
        <div className="row-inline" style={{ flexWrap: "wrap" }}>
          <input aria-label={t("المدينة", "City", "Stadt")} placeholder={t("المدينة", "City", "Stadt")} value={city} onChange={(e) => setCity(e.target.value)} />
          <button type="button" className="btn-soft btn-sm" disabled={act.busy || !city.trim()} onClick={async () => {
            const ok = await act.run(async () => {
              const res = await backofficeApi.sendToCourier(erpConfig, order, city.trim());
              return res.ok && res.data?.status !== "sent" ? { ok: false, error: res.data?.reason || String(res.data?.status) } : res;
            }, (d) => t(`مع شركة الشحن. رقم التتبع ${d.tracking_no}`, `With the courier. Tracking number ${d.tracking_no}`, `Beim Kurier. Sendungsnummer ${d.tracking_no}`));
            if (ok) onDone();
          }}>{t("إرسال لشركة الشحن", "Send to courier", "An Kurier übergeben")}</button>
          <button type="button" className="btn-ghost btn-sm" disabled={act.busy} onClick={() => void act.run(() => backofficeApi.checkCourier(erpConfig, order), (d) => `${d.tracking_no || ""} ${d.status}`)}>{t("تتبع", "Track", "Verfolgen")}</button>
          <button type="button" className="btn-soft btn-sm" disabled={act.busy} onClick={async () => setNearest(await act.run(() => backofficeApi.suggestBranch(erpConfig, order), (d) => (!d.branch ? t("لا يوجد فرع لديه كل الأصناف.", "No branch has everything in stock.", "Keine Filiale hat alles vorrätig.") : d.branch !== d.current ? t(`الأقرب: ${d.branch}`, `Nearest: ${d.branch}`, `Nächste: ${d.branch}`) : t("هذا الفرع هو الأنسب.", "This branch is the best one.", "Diese Filiale passt am besten."))))}>{t("أقرب فرع", "Nearest branch", "Nächste Filiale")}</button>
          {nearest?.branch && nearest.branch !== nearest.current && (
            <button type="button" className="btn-primary btn-sm" disabled={act.busy} onClick={async () => {
              if (await act.run(() => backofficeApi.moveOrder(erpConfig, order, nearest.branch!), t("نُقل الطلب.", "Order moved.", "Bestellung verschoben."))) onDone();
            }}>{t(`نقل إلى ${nearest.branch}`, `Move to ${nearest.branch}`, `Nach ${nearest.branch} verschieben`)}</button>
          )}
        </div>
      </div>
    </details>
  );
}

/** Drivers' cash and delivery zones (DEL-03, DEL-04). */
export function DeliveryOffice({ lang, erpConfig, currency }: Props & { currency: string }) {
  const t = translator(lang);
  const act = useAction(lang);
  const cash = useLoad(() => backofficeApi.getDriverSettlement(erpConfig), []);
  const zones = useLoad(() => backofficeApi.listDeliveryZones(erpConfig), []);
  const [given, setGiven] = useState<Record<string, string>>({});
  const [zone, setZone] = useState<Row | null>(null);
  return (
    <div className="stack-md" style={{ marginTop: 12 }}>
      {act.banner}
      <h3 className="t-h3">{t("نقدية السائقين", "Drivers' cash", "Bargeld der Fahrer")}</h3>
      <Loaded lang={lang} of={cash}>
        {(c) => (
          <Table lang={lang} rows={c.drivers as Row[]} empty={t("لا توجد نقدية مع السائقين.", "No driver is holding cash.", "Kein Fahrer hat offenes Bargeld.")} columns={[
            { label: t("السائق", "Driver", "Fahrer"), show: (r) => r.driver },
            { label: t("في الطريق", "Out", "Unterwegs"), number: true, show: (r) => r.out_for_delivery },
            { label: t("تم التسليم", "Delivered", "Zugestellt"), number: true, show: (r) => r.delivered },
            { label: `${t("معه", "Holding", "Offen")} (${currency})`, number: true, show: (r) => money(r.cod_cash_held) },
            { label: t("سلّم", "Hands in", "Gibt ab"), show: (r) => r.driver !== "Unassigned" && r.delivered > 0 && (
              <div className="row-inline">
                <input type="number" min={0} step="0.01" style={{ width: 110 }} aria-label={`${t("سلّم", "Hands in", "Gibt ab")} ${r.driver}`} value={given[r.driver] ?? ""} onChange={(e) => setGiven({ ...given, [r.driver]: e.target.value })} />
                <button type="button" className="btn-primary btn-sm" disabled={act.busy || (given[r.driver] ?? "") === ""} onClick={async () => {
                  if (await act.run(() => backofficeApi.settleDriverCod(erpConfig, r.driver, num(given[r.driver])), (d: Row) => t(`تمت التسوية. الفرق ${money(d.variance)}`, `Settled. Difference: ${money(d.variance)}`, `Abgerechnet. Differenz: ${money(d.variance)}`))) {
                    setGiven({ ...given, [r.driver]: "" });
                    void cash.reload();
                  }
                }}>{t("تسوية", "Settle", "Abrechnen")}</button>
              </div>
            ) },
          ]} />
        )}
      </Loaded>
      <h3 className="t-h3">{t("مناطق التوصيل", "Delivery zones", "Liefergebiete")}</h3>
      <Loaded lang={lang} of={zones}>
        {(rows) => (
          <Table lang={lang} rows={rows} columns={[
            { label: t("المنطقة", "Zone", "Gebiet"), show: (r) => r.zone_name },
            { label: t("الفرع", "Branch", "Filiale"), show: (r) => r.branch_warehouse },
            { label: t("الرسوم", "Fee", "Gebühr"), number: true, show: (r) => money(r.delivery_fee) },
            { label: t("مجاني من", "Free from", "Gratis ab"), number: true, show: (r) => (num(r.free_delivery_threshold) ? money(r.free_delivery_threshold) : "—") },
            { label: t("دقائق", "Minutes", "Minuten"), number: true, show: (r) => r.eta_minutes || "—" },
            { label: "", show: (r) => <button type="button" className="btn-soft btn-sm" onClick={() => setZone(r)}>{t("تعديل", "Edit", "Bearbeiten")}</button> },
          ]} />
        )}
      </Loaded>
      <Form
        key={zone?.name || "new"}
        busy={act.busy}
        initial={zone ? { ...zone, active: Boolean(zone.active) } : { active: true, branch_warehouse: erpConfig.warehouse || "" }}
        button={zone ? t("حفظ المنطقة", "Save zone", "Gebiet speichern") : t("إضافة منطقة", "Add zone", "Gebiet hinzufügen")}
        fields={[
          { name: "zone_name", label: t("المنطقة", "Zone", "Gebiet"), required: true },
          { name: "branch_warehouse", label: t("الفرع", "Branch", "Filiale"), required: true },
          { name: "delivery_fee", label: `${t("الرسوم", "Fee", "Gebühr")} (${currency})`, type: "number", min: 0, required: true },
          { name: "free_delivery_threshold", label: t("توصيل مجاني من", "Free delivery from", "Gratis ab"), type: "number", min: 0 },
          { name: "eta_minutes", label: t("الوقت (دقائق)", "Time (minutes)", "Dauer (Minuten)"), type: "number", min: 0, step: "1" },
          { name: "distance_km", label: t("المسافة (كم)", "Distance (km)", "Entfernung (km)"), type: "number", min: 0 },
          { name: "active", label: t("تعمل", "Active", "Aktiv"), type: "checkbox" },
        ]}
        onSubmit={async ({ zone_name, branch_warehouse, ...v }) => {
          const ok = await act.run(() => backofficeApi.saveDeliveryZone(erpConfig, branch_warehouse, zone_name, { ...v, active: v.active ? 1 : 0 }, zone?.name), t("تم حفظ المنطقة.", "Zone saved.", "Gebiet gespeichert."));
          if (ok) {
            setZone(null);
            void zones.reload();
          }
          return Boolean(ok);
        }}
      >
        {zone && <button type="button" className="btn-ghost" onClick={() => setZone(null)}>{t("إلغاء", "Cancel", "Abbrechen")}</button>}
      </Form>
    </div>
  );
}
