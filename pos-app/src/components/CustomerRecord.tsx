import React, { useState } from "react";
import { backofficeApi } from "../lib/backofficeApi";
import { SyncConfig } from "../lib/sync";
import { InsuranceContract, Language } from "../types/pharmacy";
import { Form, Loaded, money, num, Stat, Table, translator, useAction, useLoad } from "./officeKit";

/** What the back office knows about one customer: totals, details, consent history and habits (CUS-01, AI-CUS-01). */
export function CustomerRecord({ lang, currency, erpConfig, customer, contracts }: { lang: Language; currency: string; erpConfig: SyncConfig; customer: string; contracts: InsuranceContract[] }) {
  const t = translator(lang);
  const act = useAction(lang);
  const profile = useLoad(() => backofficeApi.getCustomerProfile(erpConfig, customer), [customer]);
  const habits = useLoad(() => backofficeApi.getCustomer360(erpConfig, customer), [customer]);
  const list = (v: any) => (Array.isArray(v) ? v.map((x) => (typeof x === "object" && x ? x.name || x.category || x.method || Object.values(x)[0] : x)).join(", ") : v) || "—";
  return (
    <div className="stack-md">
      {act.banner}
      <Loaded lang={lang} of={profile}>
        {(p) => (
          <>
            <div className="office-stats">
              <Stat label={t("الزيارات", "Visits", "Besuche")} value={p.visits} note={p.last_visit ? `${t("آخر زيارة", "Last", "Zuletzt")} ${p.last_visit}` : undefined} />
              <Stat label={t("إجمالي الإنفاق", "Total spent", "Gesamtumsatz")} value={`${money(p.spend)} ${currency}`} />
              <Stat label={t("الشريحة", "Group", "Segment")} value={p.segment || "—"} />
            </div>
            <Form
              keep
              key={customer}
              busy={act.busy}
              initial={p}
              button={t("حفظ البيانات", "Save details", "Daten speichern")}
              fields={[
                { name: "national_id", label: t("الرقم القومي", "National ID", "Ausweisnummer") },
                { name: "address", label: t("العنوان", "Address", "Adresse") },
                { name: "insurance_contract", label: t("عقد التأمين", "Insurance", "Versicherung"), options: contracts.map((c) => [c.name, `${c.insurerName} ${c.policyClass || ""}`]) },
                { name: "member_card_no", label: t("رقم بطاقة التأمين", "Insurance card number", "Versichertennummer") },
                ...(p.notes === null ? [] : [{ name: "notes", label: t("ملاحظات الصيدلي", "Pharmacist's notes", "Notizen"), type: "textarea" as const }]),
              ]}
              onSubmit={async (v) => Boolean(await act.run(() => backofficeApi.saveCustomerDetails(erpConfig, customer, v), t("تم الحفظ.", "Saved.", "Gespeichert.")))}
            />
            <Loaded lang={lang} of={habits}>
              {(h) =>
                h.available ? (
                  <div className="office-stats">
                    <Stat label={t("متوسط السلة", "Average basket", "Ø Warenkorb")} value={`${money(h.avg_basket)} ${currency}`} />
                    <Stat label={t("الفرع المفضل", "Usual branch", "Stammfiliale")} value={h.preferred_branch || "—"} />
                    <Stat label={t("أفضل ساعة للمراسلة", "Best hour to write", "Beste Sendezeit")} value={`${h.best_send_hour}:00`} />
                    <Stat label={t("حصة التأمين", "Paid by insurance", "Versicherungsanteil")} value={`${num(h.insurance_share_pct).toFixed(0)}%`} />
                    <Stat label={t("طرق الدفع", "Pays with", "Zahlarten")} value={list(h.payment_methods)} />
                    <Stat label={t("يشتري غالباً", "Buys most", "Kauft meist")} value={list(h.top_categories)} />
                  </div>
                ) : null
              }
            </Loaded>
            <details>
              <summary className="t-label">{t("سجل الموافقات", "Consent history", "Einwilligungsverlauf")} ({p.consents.length})</summary>
              <Table lang={lang} rows={p.consents} columns={Object.keys(p.consents[0] || {}).map((k) => ({ label: k.replace(/_/g, " "), show: (r) => String(r[k] ?? "—").slice(0, 40) }))} />
            </details>
          </>
        )}
      </Loaded>
    </div>
  );
}

/** Refill reminders and marketing messages (RX-06, CUS-04). Nothing is sent before a manager approves it. */
export function CustomerMessages({ lang, erpConfig }: { lang: Language; erpConfig: SyncConfig }) {
  const t = translator(lang);
  const act = useAction(lang);
  const campaigns = useLoad(() => backofficeApi.listCampaigns(erpConfig), []);
  const audiences: [string, string][] = [["All", t("كل من وافق", "Everyone who agreed", "Alle mit Einwilligung")], ["High spenders", t("الأعلى إنفاقاً", "High spenders", "Umsatzstarke")], ["At risk", t("قد لا يعودون", "At risk of leaving", "Abwanderungsgefährdet")], ["Lost", t("لم يعودوا", "Lost", "Verloren")], ["New", t("جدد", "New", "Neu")]];
  return (
    <div className="stack-md">
      {act.banner}
      <Form
        keep
        busy={act.busy}
        initial={{ days: 3 }}
        button={t("إرسال تذكير إعادة الصرف", "Send refill reminders", "Nachfüllerinnerungen senden")}
        fields={[{ name: "days", label: t("لمن يحين موعدهم خلال (أيام)", "For refills due within (days)", "Fällig innerhalb (Tage)"), type: "number", min: 0, max: 30, step: "1", required: true }]}
        onSubmit={async (v) => void (await act.run(() => backofficeApi.sendRefillReminders(erpConfig, num(v.days)), (d) => t(`أُرسل ${d.sent}، وتُرك ${d.skipped}.`, `Sent ${d.sent}, left out ${d.skipped}.`, `${d.sent} gesendet, ${d.skipped} ausgelassen.`)))}
      />
      <Form
        busy={act.busy}
        button={t("حفظ كمسودة", "Save as draft", "Als Entwurf speichern")}
        fields={[
          { name: "title", label: t("اسم الحملة", "Campaign name", "Kampagnenname"), required: true },
          { name: "audience", label: t("إلى", "To", "An"), required: true, options: audiences },
          { name: "channel", label: t("عبر", "By", "Per"), required: true, options: [["WhatsApp", "WhatsApp"], ["SMS", "SMS"]] },
          { name: "message", label: t("الرسالة", "Message", "Nachricht"), type: "textarea", required: true },
        ]}
        onSubmit={async (v) => {
          const ok = await act.run(() => backofficeApi.saveCampaign(erpConfig, v), t("تم حفظ المسودة. لن تُرسل قبل اعتمادها.", "Draft saved. It isn't sent until it is approved.", "Entwurf gespeichert. Versand erst nach Freigabe."));
          if (ok) void campaigns.reload();
          return Boolean(ok);
        }}
      />
      <Loaded lang={lang} of={campaigns}>
        {(rows) => (
          <Table lang={lang} rows={rows} empty={t("لا توجد حملات.", "No campaigns yet.", "Noch keine Kampagnen.")} columns={[
            { label: t("الحملة", "Campaign", "Kampagne"), show: (r) => <><strong>{r.title}</strong><div className="t-caption">{r.message}</div></> },
            { label: t("إلى", "To", "An"), show: (r) => `${audiences.find(([k]) => k === r.audience)?.[1] || r.audience} · ${r.channel}` },
            { label: t("النتيجة", "Result", "Ergebnis"), show: (r) => `${r.status} · ${t("أُرسل", "sent", "gesendet")} ${r.sent_count} · ${t("تُرك", "left out", "ausgelassen")} ${r.skipped_count} · ${t("فشل", "failed", "fehlgeschlagen")} ${r.failed_count}` },
            { label: "", show: (r) => r.status === "Draft" && (
              <button type="button" className="btn-primary btn-sm" disabled={act.busy} onClick={async () => {
                if (!window.confirm(t(`إرسال «${r.title}» إلى العملاء الآن؟`, `Send "${r.title}" to customers now?`, `„${r.title}“ jetzt an Kunden senden?`))) return;
                if (await act.run(() => backofficeApi.approveCampaign(erpConfig, r.name), t("تم الاعتماد وسيبدأ الإرسال.", "Approved. Sending starts now.", "Freigegeben. Versand startet."))) void campaigns.reload();
              }}>{t("اعتماد وإرسال", "Approve and send", "Freigeben und senden")}</button>
            ) },
          ]} />
        )}
      </Loaded>
    </div>
  );
}
