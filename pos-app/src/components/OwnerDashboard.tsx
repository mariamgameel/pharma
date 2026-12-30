import React, { useState } from "react";
import { AlertTriangle, CalendarClock, CheckCircle2, Cloud, CloudOff, PackageX, Receipt, ShieldAlert, Sparkles, Thermometer, TrendingUp, Truck, Umbrella, Wallet, X } from "lucide-react";
import { backofficeApi } from "../lib/backofficeApi";
import { localDateIso } from "../lib/localTime";
import { computeOwnerDashboardSnapshot } from "../lib/phase1Helpers";
import { SyncConfig } from "../lib/sync";
import { DeliveryOrderItem, FridgeReadingRecord, Language, OfflineSaleRecord, PharmacyItem } from "../types/pharmacy";
import { money, num, PeriodPicker, Row, translator, useAction, useLoad } from "./officeKit";
import { monthStart, ReportView } from "./ReportCentre";

interface Props {
  lang: Language;
  currency: string;
  sales: OfflineSaleRecord[];
  catalog: PharmacyItem[];
  releasedReturnIds: Set<string>;
  deliveryOrders: DeliveryOrderItem[];
  /** Null until the back office has answered once. */
  aiPendingCount: number | null;
  fridgeReadings?: FridgeReadingRecord[];
  erpConfig: SyncConfig;
  onLogFridgeReading?: (fridgeWarehouse: string, temperatureC: number) => void;
  onSyncNow: () => void;
  onNavigateTab: (tab: "pos" | "quarantine" | "stock_count" | "delivery" | "ai" | "purchasing" | "insurance") => void;
}

/** Heights only: one measure, one colour, each bar named on hover and in the report behind it. */
export function Bars({ data, label }: { data: { name: string; value: number }[]; label: string }) {
  const top = Math.max(1, ...data.map((d) => d.value));
  return (
    <div>
      <div className="week-bars" role="img" aria-label={`${label}: ${data.map((d) => `${d.name} ${money(d.value)}`).join(", ")}`}>
        {data.map((d) => <div key={d.name} title={`${d.name}: ${money(d.value)}`} style={{ height: `${Math.max(0, (d.value / top) * 100)}%` }} />)}
      </div>
      <div className="row-between t-caption ltr-num"><span>{data[0]?.name}</span><span>{data[data.length - 1]?.name}</span></div>
    </div>
  );
}

/** The owner's home screen (SRS 4.13). Figures come from the back office; without it, this till's own, and it says so. */
export function OwnerDashboard({ lang, currency, sales, catalog, releasedReturnIds, deliveryOrders, aiPendingCount, fridgeReadings = [], erpConfig, onLogFridgeReading, onSyncNow, onNavigateTab }: Props) {
  const t = translator(lang);
  const act = useAction(lang);
  const today = localDateIso();
  const [branch, setBranch] = useState("");
  const [[from, to], setPeriod] = useState([today, today]);
  const [topBy, setTopBy] = useState<"revenue" | "qty">("revenue");
  const [report, setReport] = useState("");
  const [fridge, setFridge] = useState("");
  const [temp, setTemp] = useState("");
  const home = useLoad(() => backofficeApi.getHomeDashboard(erpConfig, from, to, branch), [from, to, branch, sales.length]);
  const d = home.data;
  const snap = computeOwnerDashboardSnapshot(sales, catalog, releasedReturnIds, today, "today", deliveryOrders);
  const s = d
    ? d.sales
    : { revenue_today: snap.netRevenueToday, revenue_last_week: snap.revenueLastWeek, vs_last_week_pct: snap.revenueLastWeek > 0 ? Math.round(((snap.netRevenueToday - snap.revenueLastWeek) / snap.revenueLastWeek) * 100) : 0, invoice_count: snap.invoiceCount, average_basket: snap.avgBasket, gross_profit_today: snap.grossProfitToday, gross_margin_pct: snap.marginPct };
  const cash: [string, number][] = d ? d.cash_position.map((r: Row) => [r.mode_of_payment, num(r.total)]) : Object.entries(snap.byPaymentMethod);
  const split: [string, number][] = d ? d.rx_otc_split.map((r: Row) => [r.segment, num(r.revenue)]) : [["Rx", snap.rxRevenue], ["OTC", snap.otcRevenue], ["Cosmetics", snap.cosmeticsRevenue]];
  const splitTotal = Math.max(0.01, split.reduce((a, [, v]) => a + v, 0));
  const top: { code: string; name: string; qty: number; revenue: number }[] = d
    ? (topBy === "revenue" ? d.top_items : d.top_items_by_qty).map((r: Row) => ({ code: r.item_code, name: r.item_name, qty: num(r.qty_sold), revenue: num(r.revenue) }))
    : [...snap.topItems].sort((a, b) => (topBy === "revenue" ? b.revenue - a.revenue : b.qty - a.qty)).slice(0, 10).map((r) => ({ code: r.itemCode, name: lang === "ar" ? r.brandNameAr : r.brandNameEn, qty: r.qty, revenue: r.revenue }));
  const expiry = d ? [d.expiry_risk_at_cost.days_30, d.expiry_risk_at_cost.days_60, d.expiry_risk_at_cost.days_90].map(num) : [snap.expiryRisk30d, snap.expiryRisk60d, snap.expiryRisk90d];
  const waiting = d ? num(d.compliance_health.eta_queued) : snap.etaQueuedCount;
  const refused = d ? num(d.compliance_health.eta_failed) : 0;
  const out = d ? d.stock_alerts.out_of_stock : snap.outOfStockCount;
  const low = d ? d.stock_alerts.low_stock : snap.lowStockCount;
  const amount = (v: number) => <>{money(v)}<span className="currency-unit">{currency}</span></>;
  const open = (key: string) => d && (
    <button type="button" className="btn-ghost btn-sm" onClick={() => setReport(key)}>{t("التفاصيل", "Details", "Details")}</button>
  );
  const head = (label: string, icon: React.ReactNode) => (
    <div className="row-between"><span className="t-label t-secondary">{label}</span><span className="icon-tile">{icon}</span></div>
  );
  const presets: [string, string, string][] = [[t("اليوم", "Today", "Heute"), today, today], [t("7 أيام", "7 days", "7 Tage"), localDateIso(new Date(Date.now() - 6 * 86_400_000)), today], [t("هذا الشهر", "This month", "Dieser Monat"), monthStart(), today]];

  return (
    <div className="stack-lg" data-density="comfortable">
      <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
        <div className="row-inline">
          <label className="row-inline t-label t-secondary">{t("الفرع", "Branch", "Filiale")}
            <select value={branch} onChange={(e) => setBranch(e.target.value)}>
              {(!d || d.all_branches_allowed) && <option value="">{t("جميع الفروع", "All branches", "Alle Filialen")}</option>}
              {(d?.branches || (branch ? [branch] : [])).map((b: string) => <option key={b} value={b}>{b}</option>)}
            </select>
          </label>
          <div className="segmented" role="group" aria-label={t("الفترة", "Period", "Zeitraum")}>
            {presets.map(([label, a, b]) => <button key={label} type="button" className={from === a && to === b ? "active" : ""} onClick={() => setPeriod([a, b])}>{label}</button>)}
          </div>
          <PeriodPicker lang={lang} from={from} to={to} onChange={(a, b) => setPeriod([a, b])} />
        </div>
      </div>
      {act.banner}
      {!d && !home.loading && (
        <div className="banner banner-warning" role="alert">
          <span className="banner-content"><AlertTriangle size={16} />{t("الأرقام أدناه لهذا الجهاز ولليوم فقط.", "The figures below are for this till and today only.", "Die Zahlen unten gelten nur für diese Kasse und heute.")} {home.error}</span>
          <button type="button" className="btn-surface btn-sm" onClick={() => void home.reload()}>{t("إعادة المحاولة", "Try again", "Erneut versuchen")}</button>
        </div>
      )}

      <div className="dash-grid" aria-busy={home.loading}>
        <article className="card-hero col-3">
          <div className="row-between"><span className="t-label">{t("المبيعات", "Sales", "Umsatz")}</span><span className="icon-tile"><TrendingUp size={20} /></span></div>
          <div className="t-metric ltr-num">{amount(s.revenue_today)}</div>
          <div className="hero-sub t-caption ltr-num">{s.invoice_count} {t("فاتورة", "invoices", "Belege")} · {t("متوسط السلة", "Avg basket", "Ø Bon")} {money(s.average_basket)}</div>
          <div className="hero-sub t-caption">{num(s.revenue_last_week) > 0 ? `${s.vs_last_week_pct >= 0 ? "+" : ""}${s.vs_last_week_pct}% ${t("مقارنة بنفس الأيام سابقاً", "vs the same weekdays before", "ggü. denselben Wochentagen zuvor")}` : t("لا مبيعات سابقة للمقارنة", "No earlier sales to compare with", "Keine früheren Umsätze zum Vergleich")}</div>
          {open("sales_by_day")}
        </article>
        <article className="card col-3">
          {head(t("مجمل الربح", "Gross profit", "Bruttogewinn"), <Receipt size={20} />)}
          <div className="t-metric ltr-num">{amount(s.gross_profit_today)}</div>
          <span className="t-caption ltr-num">{t("الهامش", "Margin", "Marge")} {s.gross_margin_pct}%</span>
          {open("profit_by_item")}
        </article>
        <article className="card col-3">
          {head(t("النقدية حسب طريقة الدفع", "Takings by payment", "Einnahmen nach Zahlart"), <Wallet size={20} />)}
          {cash.length === 0 && <span className="t-caption">{t("لا مدفوعات في هذه الفترة.", "No payments in this period.", "Keine Zahlungen.")}</span>}
          {cash.map(([m, v]) => <div key={m} className="row-between"><span className="t-caption">{m}</span><strong className="t-label ltr-num">{money(v)}</strong></div>)}
          {open("sales_by_payment")}
        </article>
        <article className="card col-3">
          {head(t("المستندات الضريبية", "Tax documents", "Steuerbelege"), waiting + refused > 0 ? <CloudOff size={20} /> : <Cloud size={20} />)}
          <span className={`badge ${refused ? "badge-danger" : waiting ? "badge-warning" : "badge-success"}`}>
            {waiting + refused > 0 ? <AlertTriangle size={12} /> : <CheckCircle2 size={12} />}
            {waiting + refused > 0 ? t(`${waiting} تنتظر، ${refused} فشلت`, `${waiting} waiting, ${refused} failed`, `${waiting} wartend, ${refused} fehlgeschlagen`) : t("أُرسل الكل", "All sent", "Alle gesendet")}
          </span>
          <div className="row-inline">
            <button type="button" className="btn-soft btn-sm" disabled={act.busy} onClick={async () => {
              onSyncNow();
              if (refused && (await act.run(() => backofficeApi.retryFailedCompliance(erpConfig), (r) => t(`أُعيدت جدولة ${r.requeued}.`, `${r.requeued} will be sent again.`, `${r.requeued} werden erneut gesendet.`)))) void home.reload();
            }}>{t("إعادة الإرسال", "Send again", "Erneut senden")}</button>
            {open("tax_log")}
          </div>
        </article>

        <article className="card col-3">
          {head(t("تنتظر الموافقة", "Waiting for approval", "Offene Freigaben"), <ShieldAlert size={20} />)}
          <div className="row-between"><span className="t-caption">{t("مرتجعات في الحجر", "Returns in quarantine", "Quarantäne-Retouren")}</span><button type="button" className="btn-soft btn-sm ltr-num" onClick={() => onNavigateTab("quarantine")}>{d ? d.pending_approvals.quarantine_returns : snap.quarantinePendingCount}</button></div>
          {d && <div className="row-between"><span className="t-caption">{t("أوامر شراء", "Purchase orders", "Bestellungen")}</span><button type="button" className="btn-soft btn-sm ltr-num" onClick={() => onNavigateTab("purchasing")}>{d.pending_approvals.purchase_orders}</button></div>}
          {d && <div className="row-between"><span className="t-caption">{t("مبيعات تعذر تسجيلها", "Sales that couldn't be posted", "Nicht gebuchte Verkäufe")}</span><strong className="ltr-num">{d.pending_approvals.sync_conflicts}</strong></div>}
        </article>
        <article className="card col-3">
          {head(t("المخزون", "Stock", "Bestand"), <PackageX size={20} />)}
          <div className="row-between"><span className="t-caption">{t("نفد", "Out of stock", "Nicht vorrätig")}</span><span className={`badge ${out ? "badge-danger" : "badge-success"} ltr-num`}>{out}</span></div>
          <div className="row-between"><span className="t-caption">{t("تحت الحد الأدنى", "Below minimum", "Unter Mindestbestand")}</span><span className={`badge ${low ? "badge-warning" : "badge-success"} ltr-num`}>{low}</span></div>
          {open("low_stock")}
        </article>
        <article className="card col-3">
          {head(t("طلبات أونلاين", "Online orders", "Online-Bestellungen"), <Truck size={20} />)}
          <div className="row-between"><span className="t-caption">{t("جديدة", "New", "Neu")}</span><strong className="ltr-num">{d ? d.online_orders.new : snap.onlineOrdersPending}</strong></div>
          {d && <div className="row-between"><span className="t-caption">{t("في الطريق", "Out for delivery", "Unterwegs")}</span><strong className="ltr-num">{d.online_orders.out_for_delivery}</strong></div>}
          {d && <div className="row-between"><span className="t-caption">{t("تم تسليمها", "Delivered", "Zugestellt")}</span><strong className="ltr-num">{d.online_orders.delivered_today}</strong></div>}
          <button type="button" className="btn-soft btn-sm" onClick={() => onNavigateTab("delivery")}>{t("فتح الطلبات", "Open orders", "Bestellungen öffnen")}</button>
        </article>
        <article className="card col-3">
          {head(t("التأمين والموردون", "Insurers and suppliers", "Versicherer und Lieferanten"), <Umbrella size={20} />)}
          <div className="row-between"><span className="t-caption">{t("مستحق من التأمين", "Owed by insurers", "Von Versicherern offen")}</span><strong className="ltr-num">{money(d ? d.insurance_summary.receivable_amount : snap.insuranceReceivable)}</strong></div>
          {d && <div className="row-between"><span className="t-caption">{t("مطالبات مرفوضة", "Rejected claims", "Abgelehnte Ansprüche")}</span><strong className="ltr-num">{d.insurance_summary.rejected_claims}</strong></div>}
          {d && <div className="row-between"><span className="t-caption">{t("مستحق للموردين خلال 7 أيام", "Due to suppliers in 7 days", "An Lieferanten in 7 Tagen fällig")}</span><strong className="ltr-num">{money(d.supplier_dues_this_week)}</strong></div>}
          <div className="row-inline">{open("insurance_ageing")}{d && <button type="button" className="btn-ghost btn-sm" onClick={() => setReport("supplier_ageing")}>{t("الموردون", "Suppliers", "Lieferanten")}</button>}</div>
        </article>

        {d && d.daily.length > 1 && (
          <article className="card col-12">
            <h2 className="t-h2">{t("المبيعات يومياً", "Sales by day", "Umsatz pro Tag")}</h2>
            <Bars label={t("المبيعات يومياً", "Sales by day", "Umsatz pro Tag")} data={d.daily.map((r: Row) => ({ name: r.day, value: num(r.total) }))} />
          </article>
        )}
        <article className="card col-5">
          <div className="card-head"><h2 className="t-h2">{t("مخزون يقترب من انتهاء الصلاحية (بالتكلفة)", "Stock close to expiry (at cost)", "Bestand kurz vor Verfall (Einkauf)")}</h2><CalendarClock size={20} /></div>
          {[t("1–30 يوماً", "1–30 days", "1–30 Tage"), t("31–60 يوماً", "31–60 days", "31–60 Tage"), t("61–90 يوماً", "61–90 days", "61–90 Tage")].map((label, n) => (
            <div key={label} className="bar-row">
              <div className="row-between"><span className="t-caption">{label}</span><strong className="t-label ltr-num">{money(expiry[n])}</strong></div>
              <div className="bar-track"><div className="bar-fill" style={{ width: `${(expiry[n] / Math.max(1, ...expiry)) * 100}%`, background: "var(--chart-1)" }} /></div>
            </div>
          ))}
          {open("batch_expiry")}
        </article>
        <article className="card col-3">
          <h2 className="t-h2">{t("بروشتة وبدونها", "Prescription and OTC", "Rezept und OTC")}</h2>
          <div className="stacked-bar" style={{ gap: 2 }}>{split.map(([k, v], n) => <div key={k} title={`${k}: ${money(v)}`} style={{ width: `${(v / splitTotal) * 100}%`, background: `var(--split-${n + 1})` }} />)}</div>
          {split.map(([k, v], n) => (
            <div key={k} className="row-between"><span className="t-caption"><span aria-hidden="true" style={{ display: "inline-block", width: 10, height: 10, borderRadius: 2, marginInlineEnd: 6, background: `var(--split-${n + 1})` }} />{k}</span><strong className="t-label ltr-num">{money(v)}</strong></div>
          ))}
          {open("sales_by_category")}
        </article>
        <article className="card col-4">
          <div className="card-head">
            <h2 className="t-h2">{t("أكثر 10 أصناف", "Top 10 items", "Top 10 Artikel")}</h2>
            <div className="segmented on-surface">
              <button type="button" className={topBy === "revenue" ? "active" : ""} onClick={() => setTopBy("revenue")}>{t("بالقيمة", "Value", "Umsatz")}</button>
              <button type="button" className={topBy === "qty" ? "active" : ""} onClick={() => setTopBy("qty")}>{t("بالكمية", "Quantity", "Menge")}</button>
            </div>
          </div>
          {top.length === 0 && <span className="t-caption">{t("لا مبيعات في هذه الفترة.", "No sales in this period.", "Keine Verkäufe.")}</span>}
          {top.map((r, n) => <div key={r.code} className="row-between"><span className="t-caption"><span className="ltr-num">{n + 1}.</span> {r.name}</span><strong className="t-label ltr-num">{topBy === "revenue" ? money(r.revenue) : r.qty}</strong></div>)}
          {open("sales_by_item")}
        </article>

        <article className="card-ai col-12">
          <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
            <span className="row-inline"><span className="badge badge-ai"><Sparkles size={12} />{t("تحليلات", "Insights", "Analysen")}</span>
              {aiPendingCount === null ? t("لم يتم تحميل التحليلات بعد.", "Insights haven't loaded yet.", "Noch keine Analysen geladen.") : aiPendingCount === 0 ? t("لا يوجد ما يحتاج انتباهك الآن.", "Nothing needs your attention right now.", "Derzeit nichts zu tun.") : t(`للمراجعة: ${aiPendingCount}`, `To review: ${aiPendingCount}`, `Zu prüfen: ${aiPendingCount}`)}</span>
            <button type="button" className="btn-surface btn-sm" onClick={() => onNavigateTab("ai")}>{t("عرض التحليلات", "View insights", "Analysen ansehen")}</button>
          </div>
        </article>

        {onLogFridgeReading && (
          <article className="card col-12">
            <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
              <div className="row-inline"><span className="icon-tile"><Thermometer size={20} /></span><div><h2 className="t-h2">{t("حرارة الثلاجات (2–8°م)", "Fridge temperatures (2–8°C)", "Kühlschranktemperaturen (2–8°C)")}</h2><span className="t-caption">{t("سجل القراءة مرتين يومياً.", "Record it twice a day.", "Zweimal täglich erfassen.")}</span></div></div>
              <form className="row-inline" onSubmit={(e) => { e.preventDefault(); onLogFridgeReading(fridge.trim(), Number(temp)); setTemp(""); }}>
                <input aria-label={t("الثلاجة", "Fridge", "Kühlschrank")} placeholder={t("الثلاجة", "Fridge", "Kühlschrank")} value={fridge} required onChange={(e) => setFridge(e.target.value)} />
                <input aria-label="°C" placeholder="°C" type="number" step="0.1" value={temp} required style={{ width: 90 }} onChange={(e) => setTemp(e.target.value)} />
                <button type="submit" className="btn-primary btn-sm">{t("تسجيل", "Record", "Speichern")}</button>
              </form>
            </div>
            <div className="row-inline" style={{ flexWrap: "wrap", gap: 8 }}>{fridgeReadings.slice(0, 6).map((r) => <span key={r.id} className={`badge ${r.outOfRange ? "badge-danger" : "badge-success"} ltr-num`}>{r.fridgeWarehouse}: {r.temperatureC.toFixed(1)}°C</span>)}{open("cold_chain")}</div>
          </article>
        )}
      </div>

      {report && (
        <div className="overlay-backdrop" role="dialog" aria-modal="true" onClick={(e) => e.target === e.currentTarget && setReport("")}>
          <div className="dialog-card dialog-wide" style={{ maxHeight: "88vh", overflowY: "auto" }}>
            <button type="button" className="btn-icon btn-ghost" style={{ alignSelf: "flex-end" }} aria-label={t("إغلاق", "Close", "Schließen")} onClick={() => setReport("")}><X size={18} /></button>
            <ReportView lang={lang} erpConfig={erpConfig} reportKey={report} from={from} to={to} branch={branch} />
          </div>
        </div>
      )}
    </div>
  );
}
