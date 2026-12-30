import React, { useState } from "react";
import { backofficeApi } from "../lib/backofficeApi";
import { localDateIso } from "../lib/localTime";
import { pushSupported, turnOnPush } from "../lib/push";
import { SyncConfig } from "../lib/sync";
import { Language } from "../types/pharmacy";
import { Form, Loaded, Panel, PeriodPicker, Row, Table, Tabs, translator, useAction, useLoad } from "./officeKit";

interface Props {
  lang: Language;
  erpConfig: SyncConfig;
  onOpenPrinterDialog: () => void;
  onSaved: () => void;
}

/** What the back office holds about the company, its people, places and devices (ROLE-*, NFR-06..09, NOT-*). */
export function SettingsAdminPanel({ lang, erpConfig, onOpenPrinterDialog, onSaved }: Props) {
  const t = translator(lang);
  const act = useAction(lang);
  const [tab, setTab] = useState<"company" | "people" | "devices" | "integrations" | "audit">("company");
  const all = useLoad(() => backofficeApi.getSettings(erpConfig), []);
  const yes = t("نعم", "Yes", "Ja");
  const no = t("لا", "No", "Nein");
  return (
    <Panel
      title={t("الإعدادات", "Settings", "Einstellungen")}
      tabs={
        <Tabs
          value={tab}
          onChange={setTab}
          tabs={[
            ["company", t("الشركة", "Company", "Firma")],
            ["people", t("المستخدمون", "People", "Benutzer")],
            ["devices", t("الفروع والأجهزة", "Branches and devices", "Filialen und Geräte")],
            ["integrations", t("التكاملات والتنبيهات", "Integrations and alerts", "Integrationen und Hinweise")],
            ["audit", t("سجل التدقيق", "Audit log", "Audit-Log")],
          ]}
        />
      }
    >
      {act.banner}
      {tab === "audit" ? (
        <AuditLog lang={lang} erpConfig={erpConfig} />
      ) : (
        <Loaded lang={lang} of={all}>
          {(s) => (
            <>
              {tab === "company" && (
                <>
                  <span className="t-caption">
                    {[s.settings.country_pack, s.settings.default_currency, s.settings.subscription_plan, s.settings.ai_analytics_addon ? t("مع تحليلات الذكاء الاصطناعي", "with AI analytics", "mit KI-Analyse") : "", s.settings.data_region].filter(Boolean).join(" · ")}
                    {" — "}{t("تتغير الدولة والخطة من النظام الخلفي.", "Country and plan are changed in the back office.", "Land und Tarif werden im Backoffice geändert.")}
                  </span>
                  <Form
                    keep
                    busy={act.busy || !s.can_edit}
                    initial={{ ...s.settings, adjacent_retail_mode: Boolean(s.settings.adjacent_retail_mode), arabic_digits: Boolean(s.settings.arabic_digits), benchmark_opt_in: Boolean(s.settings.benchmark_opt_in) }}
                    button={t("حفظ", "Save", "Speichern")}
                    fields={[
                      { name: "trade_name_ar", label: t("الاسم التجاري بالعربية", "Trade name in Arabic", "Handelsname (Arabisch)") },
                      { name: "tax_id", label: t("الرقم الضريبي", "Tax number", "Steuernummer") },
                      { name: "pharmacy_license_no", label: t("رقم الترخيص", "Licence number", "Lizenznummer") },
                      { name: "receipt_footer", label: t("تذييل الإيصال", "Receipt footer", "Belegfußzeile") },
                      { name: "expiry_warning_days", label: t("التنبيه قبل انتهاء الصلاحية (أيام)", "Warn before expiry (days)", "Warnung vor Verfall (Tage)"), type: "number", min: 0, step: "1" },
                      { name: "prescription_valid_days", label: t("صلاحية الوصفة (أيام)", "Prescription valid for (days)", "Rezept gültig (Tage)"), type: "number", min: 1, step: "1" },
                      { name: "stock_adjustment_pin_threshold", label: t("رمز PIN لتسوية بقيمة أعلى من", "PIN for stock adjustments worth over", "PIN bei Korrekturen über"), type: "number", min: 0 },
                      { name: "owner_alert_channel", label: t("تنبيهات المالك عبر", "Alert the owner by", "Inhaber benachrichtigen per"), required: true, options: [["Off", t("بدون", "Off", "Aus")], ["WhatsApp", "WhatsApp"], ["SMS", "SMS"]] },
                      { name: "owner_alert_discount_pct", label: t("نبّه عند خصم أعلى من %", "Alert on discounts over %", "Hinweis bei Rabatt über %"), type: "number", min: 0, max: 100 },
                      { name: "owner_alert_cash_diff", label: t("نبّه عند فرق نقدية أعلى من", "Alert on a cash difference over", "Hinweis bei Kassendifferenz über"), type: "number", min: 0 },
                      { name: "adjacent_retail_mode", label: t("متجر بدون أدوية بروشتة", "Shop without prescription medicines", "Laden ohne rezeptpflichtige Arzneimittel"), type: "checkbox" },
                      { name: "arabic_digits", label: t("أرقام عربية (٠١٢)", "Arabic digits (٠١٢)", "Arabische Ziffern (٠١٢)"), type: "checkbox" },
                      { name: "benchmark_opt_in", label: t("المشاركة في مقارنة مجهولة مع صيدليات أخرى", "Take part in anonymous comparison with other pharmacies", "Am anonymen Apothekenvergleich teilnehmen"), type: "checkbox" },
                    ]}
                    onSubmit={async (v) => {
                      const ok = await act.run(() => backofficeApi.saveSettings(erpConfig, Object.fromEntries(Object.entries(v).map(([k, x]) => [k, typeof x === "boolean" ? Number(x) : x]))), t("تم الحفظ.", "Saved.", "Gespeichert."));
                      if (ok) onSaved();
                      return Boolean(ok);
                    }}
                  >
                    {!s.can_edit && <span className="t-caption">{t("يغيرها مالك الصيدلية فقط.", "Only the pharmacy owner can change these.", "Nur der Inhaber kann das ändern.")}</span>}
                  </Form>
                </>
              )}
              {tab === "people" && (
                <>
                  <span className="t-caption">{t("تُضاف الأدوار والمستخدمون والدخول الموحد في النظام الخلفي بحساب مسؤول.", "People, roles and single sign-on are changed in the back office with an administrator's account.", "Benutzer, Rollen und SSO werden im Backoffice mit Administratorkonto geändert.")}</span>
                  <Table lang={lang} rows={s.people} columns={[
                    { label: t("الاسم", "Name", "Name"), show: (r) => <>{r.full_name}{!r.enabled && <span className="badge badge-neutral">{t("موقوف", "Disabled", "Deaktiviert")}</span>}</> },
                    { label: t("الأدوار", "Roles", "Rollen"), show: (r) => (r.roles || []).join(", ") },
                    { label: t("الفروع", "Branches", "Filialen"), show: (r) => (r.branches || []).join(", ") || t("الكل", "All", "Alle") },
                    { label: t("أقصى خصم", "Discount limit", "Rabattgrenze"), number: true, show: (r) => (r.max_cashier_discount_pct ? `${r.max_cashier_discount_pct}%` : "—") },
                    { label: t("آخر نشاط", "Last active", "Zuletzt aktiv"), show: (r) => String(r.last_active || "—").slice(0, 16) },
                  ]} />
                </>
              )}
              {tab === "devices" && (
                <>
                  <h3 className="t-h3">{t("الفروع", "Branches", "Filialen")}</h3>
                  <Table lang={lang} rows={s.branches} columns={[
                    { label: t("الفرع", "Branch", "Filiale"), show: (r) => r.name },
                    { label: t("النوع", "Kind", "Art"), show: (r) => r.pharmacy_location_type || "—" },
                    { label: t("الترخيص", "Licence", "Lizenz"), show: (r) => r.branch_license_no || "—" },
                    { label: t("يعمل", "Open", "Aktiv"), show: (r) => (r.disabled ? no : yes) },
                  ]} />
                  <h3 className="t-h3">{t("نقاط البيع", "Tills", "Kassen")}</h3>
                  <Table lang={lang} rows={s.devices} columns={[
                    { label: t("الجهاز", "Device", "Gerät"), show: (r) => r.device_code },
                    { label: t("الفرع", "Branch", "Filiale"), show: (r) => r.branch_warehouse },
                    { label: t("رقم الجهاز الضريبي", "Tax device number", "Steuer-Geräte-Nr."), show: (r) => r.eta_pos_serial || "—" },
                    { label: t("آخر مزامنة", "Last sync", "Letzte Synchronisierung"), show: (r) => String(r.last_sync_at || "—").slice(0, 16) },
                    { label: t("يعمل", "Active", "Aktiv"), show: (r) => (r.active ? yes : no) },
                  ]} />
                  <button type="button" className="btn-primary" style={{ alignSelf: "flex-start" }} onClick={onOpenPrinterDialog}>{t("إعداد الطابعة ودرج النقدية", "Set up printer and cash drawer", "Drucker und Kassenlade einrichten")}</button>
                </>
              )}
              {tab === "integrations" && (
                <>
                  <Table lang={lang} rows={s.integrations} columns={[
                    { label: t("الخدمة", "Service", "Dienst"), show: (r) => r.name },
                    { label: t("الحالة", "Status", "Status"), show: (r) => <span className={`badge ${r.ready ? "badge-success" : "badge-neutral"}`}>{r.ready ? t("تم الضبط", "Set up", "Eingerichtet") : t("غير مضبوطة", "Not set up", "Nicht eingerichtet")}</span> },
                  ]} />
                  <span className="t-caption">{t("تُضبط المفاتيح على الخادم، ولا تُكتب هنا أبداً.", "Keys are set on the server and never typed here.", "Schlüssel werden auf dem Server gesetzt, nie hier.")}</span>
                  {pushSupported() && (
                    <button type="button" className="btn-primary" style={{ alignSelf: "flex-start" }} disabled={act.busy} onClick={() => void act.run(() => turnOnPush(erpConfig), t("ستصل التنبيهات إلى هذا الجهاز.", "Alerts will now show on this device.", "Hinweise erscheinen jetzt auf diesem Gerät."))}>
                      {t("تشغيل التنبيهات على هذا الجهاز", "Show alerts on this device", "Hinweise auf diesem Gerät")}
                    </button>
                  )}
                </>
              )}
            </>
          )}
        </Loaded>
      )}
    </Panel>
  );
}

function AuditLog({ lang, erpConfig }: { lang: Language; erpConfig: SyncConfig }) {
  const t = translator(lang);
  const today = localDateIso();
  const [[from, to], setPeriod] = useState([today, today]);
  const [search, setSearch] = useState("");
  const [asked, setAsked] = useState("");
  const log = useLoad(() => backofficeApi.listAuditLog(erpConfig, from, to, asked), [from, to, asked]);
  const values = (r: Row) => [r.before_json, r.after_json].filter((x) => x && x !== "{}");
  return (
    <>
      <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
        <PeriodPicker lang={lang} from={from} to={to} onChange={(a, b) => setPeriod([a, b])} />
        <form className="row-inline" onSubmit={(e) => { e.preventDefault(); setAsked(search.trim()); }}>
          <input type="search" aria-label={t("بحث", "Search", "Suchen")} placeholder={t("مستخدم أو إجراء أو مستند", "Person, action or document", "Person, Aktion oder Beleg")} value={search} onChange={(e) => setSearch(e.target.value)} />
          <button type="submit" className="btn-soft">{t("بحث", "Search", "Suchen")}</button>
        </form>
      </div>
      <Loaded lang={lang} of={log}>
        {(rows) => (
          <Table lang={lang} rows={rows} columns={[
            { label: t("الوقت", "Time", "Zeit"), show: (r) => String(r.creation).slice(0, 19) },
            { label: t("المستخدم", "Person", "Person"), show: (r) => r.user },
            { label: t("الإجراء", "Action", "Aktion"), show: (r) => String(r.action).replace(/_/g, " ") },
            { label: t("المستند", "Document", "Beleg"), show: (r) => `${r.reference_doctype || ""} ${r.reference_name || ""}` },
            { label: t("التفاصيل", "Details", "Details"), show: (r) => values(r).length > 0 && <details><summary>{t("قبل / بعد", "Before / after", "Vorher / nachher")}</summary>{values(r).map((v, n) => <code key={n} style={{ display: "block", whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{v}</code>)}</details> },
          ]} />
        )}
      </Loaded>
    </>
  );
}
