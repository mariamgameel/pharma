import React, { useEffect, useMemo, useState } from "react";
import { CheckCircle2, Download, Plus, Search, ShieldAlert, UserCheck, Users } from "lucide-react";
import { tr } from "../lib/i18n";
import { backofficeApi } from "../lib/backofficeApi";
import { downloadText } from "../lib/download";
import { localDateIso } from "../lib/localTime";
import { SyncConfig } from "../lib/sync";
import { failed, StatusBanner } from "./StatusBanner";
import { CustomerMessages, CustomerRecord } from "./CustomerRecord";
import { CustomerProfile, InsuranceContract, Language } from "../types/pharmacy";

interface FamilyMember {
  id: string;
  name: string;
  relationship: string;
}

interface Props {
  lang: Language;
  currency: string;
  customers: CustomerProfile[];
  contracts: InsuranceContract[];
  canManage: boolean;
  canViewPhi: boolean;
  erpConfig: SyncConfig;
  onUpdateCustomerConsent: (phone: string, purpose: "transactional" | "refill_reminders" | "marketing" | "ai_health_segments", granted: boolean) => void;
}

export function CustomersPanel({
  lang,
  currency,
  customers,
  contracts,
  canManage,
  canViewPhi,
  erpConfig,
  onUpdateCustomerConsent,
}: Props) {
  const t = (ar: string, en: string, de: string) => tr(lang, ar, en, de);
  const [search, setSearch] = useState("");
  const [selectedPhone, setSelectedPhone] = useState(customers[0]?.phone || "");
  const [familyByPhone, setFamilyByPhone] = useState<Record<string, FamilyMember[]>>({});
  const [newMemberName, setNewMemberName] = useState("");
  const [newMemberRel, setNewMemberRel] = useState("Child");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return customers.filter((c) => !q || `${c.name} ${c.phone} ${c.insurer || ""}`.toLowerCase().includes(q));
  }, [customers, search]);

  const selected = customers.find((c) => c.phone === selectedPhone) || filtered[0] || null;
  const [showMessages, setShowMessages] = useState(false);

  async function loadFamily(phone: string) {
    const res = await backofficeApi.listFamilyMembers(erpConfig, phone);
    if (!res.ok || !Array.isArray(res.data)) return;
    const members = res.data.map((m) => ({ id: m.name, name: m.member_name, relationship: m.relationship }));
    setFamilyByPhone((prev) => ({ ...prev, [phone]: members }));
  }

  useEffect(() => {
    if (canViewPhi && selected) void loadFamily(selected.phone);
  }, [canViewPhi, selected?.phone]);

  /** For actions on the customer's record: by its own ID, because two customers can share a name. */
  function recordId(): string | null {
    if (selected?.serverId) return selected.serverId;
    setStatusMsg(
      failed(t(
        "هذا العميل غير موجود بعد في النظام الخلفي، أو لا يوجد اتصال. لم يحدث شيء.",
        "This customer isn't in the back office yet, or there is no connection. Nothing was done.",
        "Dieser Kunde ist noch nicht im Backoffice oder keine Verbindung. Nichts geschehen."
      ))
    );
    return null;
  }

  async function handleAddFamily(e: React.FormEvent) {
    e.preventDefault();
    if (!selected || !newMemberName.trim()) return;
    const res = await backofficeApi.addFamilyMember(erpConfig, selected.phone, newMemberName.trim(), newMemberRel);
    if (!res.ok) return setStatusMsg(failed(t(`لم تتم الإضافة. ${res.error}`, `Not added. ${res.error}`, `Nicht hinzugefügt. ${res.error}`)));
    void loadFamily(selected.phone);
    setNewMemberName("");
    setStatusMsg(t(`تمت إضافة فرد العائلة ${newMemberName.trim()}`, `Added family member ${newMemberName.trim()}`, `Familienmitglied hinzugefügt`));
  }

  async function handleExportDsar() {
    const id = recordId();
    if (!id) return;
    const res = await backofficeApi.exportCustomerData(erpConfig, id);
    // What this till holds is only a part, so it is not handed out as the customer's data.
    if (!res.ok) return setStatusMsg(failed(t(`لم يتم التصدير. ${res.error}`, `Nothing was exported. ${res.error}`, `Nichts exportiert. ${res.error}`)));
    downloadText(`customer-data-${localDateIso()}.json`, JSON.stringify(res.data, null, 2), "application/json");
    setStatusMsg(t(`تم تصدير بيانات العميل`, `Exported customer DSAR data`, `DSGVO-Datenexport erstellt`));
  }

  async function handleAnonymize() {
    const id = recordId();
    if (!id || !selected) return;
    const sure = window.confirm(
      t(
        `إخفاء هوية ${selected.name} (${selected.phone}) نهائياً؟ لا يمكن التراجع.`,
        `Permanently remove the identity of ${selected.name} (${selected.phone})? This can't be undone.`,
        `Identität von ${selected.name} (${selected.phone}) endgültig entfernen? Das kann nicht rückgängig gemacht werden.`
      )
    );
    if (!sure) return;
    const res = await backofficeApi.anonymizeCustomer(erpConfig, id, "Customer Data Subject Erasure Request");
    if (!res.ok) return setStatusMsg(failed(t(`لم تُحذف البيانات. ${res.error}`, `Nothing was removed. ${res.error}`, `Nichts entfernt. ${res.error}`)));
    setStatusMsg(
      t(
        `تم إخفاء هوية العميل ${selected.name} (مع الاحتفاظ بالسجلات الضريبية والوصفات القانونية فقط)`,
        `Removed the identity of ${selected.name}. Tax and prescription records required by law are kept.`,
        `${selected.name} anonymisiert (gesetzliche Aufbewahrung bleibt bestehen)`
      )
    );
  }

  return (
    <section className="stack-md">
      <div className="card">
        <div className="card-head">
          <div>
            <h2 className="t-h2">{t("العملاء والولاء والعائلات والخصوصية", "Customers, Loyalty, Family & Privacy", "Kunden, Treue, Familie & Datenschutz")}</h2>
          </div>
          <div className="row-inline" style={{ minWidth: 240 }}>
            <Search size={16} />
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("بحث بالاسم أو الهاتف...", "Search name or phone...", "Name oder Telefon...")} />
          </div>
        </div>

        <StatusBanner text={statusMsg} />
        {canManage && (
          <div className="stack-md">
            <button type="button" className="btn-soft btn-sm" style={{ alignSelf: "flex-start" }} aria-expanded={showMessages} onClick={() => setShowMessages(!showMessages)}>
              {t("الرسائل والحملات", "Messages and campaigns", "Nachrichten und Kampagnen")}
            </button>
            {showMessages && <CustomerMessages lang={lang} erpConfig={erpConfig} />}
          </div>
        )}

        <div style={{ display: "grid", gridTemplateColumns: "minmax(240px, 1fr) minmax(320px, 2fr)", gap: 16 }}>
          {/* Customer Directory */}
          <div className="stack-sm">
            {filtered.map((c) => (
              <button
                key={c.phone}
                type="button"
                className={`card-nested ${selected?.phone === c.phone ? "active" : ""}`}
                style={{ textAlign: "start", cursor: "pointer", borderColor: selected?.phone === c.phone ? "var(--primary)" : undefined }}
                onClick={() => setSelectedPhone(c.phone)}
              >
                <div className="row-between">
                  <strong>{c.name}</strong>
                  <span className="badge badge-info ltr-num">{c.loyaltyPoints} pts</span>
                </div>
                <span className="t-caption ltr-num">{c.phone} {c.insurer ? `· ${c.insurer}` : ""}</span>
              </button>
            ))}
          </div>

          {/* Customer Profile Detail */}
          {selected && (
            <div className="card-nested stack-md">
              <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
                <div>
                  <h3 className="t-h2">{selected.name}</h3>
                  <span className="t-caption ltr-num">
                    {selected.phone} · {selected.insurer ? `${selected.insurer} (${selected.copayPct ?? 20}% co-pay)` : t("نقدي", "Cash customer", "Barzahler")}
                  </span>
                </div>
                <div className="row-inline">
                  <button type="button" className="btn-soft" onClick={() => void handleExportDsar()}>
                    <Download size={14} /> {t("تصدير البيانات", "Export Data", "Datenexport")}
                  </button>
                  <button type="button" className="btn-soft" onClick={() => void handleAnonymize()}>
                    <ShieldAlert size={14} /> {t("إخفاء الهوية", "Anonymize", "Anonymisieren")}
                  </button>
                </div>
              </div>

              <span className="badge badge-info ltr-num" style={{ width: "fit-content" }}>{t("نقاط الولاء", "Loyalty points", "Treuepunkte")}: {selected.loyaltyPoints}</span>
              {selected.serverId ? (
                <CustomerRecord key={selected.serverId} lang={lang} currency={currency} erpConfig={erpConfig} customer={selected.serverId} contracts={contracts} />
              ) : (
                <span className="t-caption">{t("تظهر الزيارات والتفاصيل بعد مزامنة العميل مع النظام الخلفي.", "Visits and details show once this customer has reached the back office.", "Besuche und Details erscheinen nach der Synchronisierung.")}</span>
              )}

              {/* Chronic Meds */}
              <div className="stack-sm">
                <strong className="t-label">{t("الأدوية المزمنة وتذكير إعادة الصرف", "Chronic Medicines & Refill Profile", "Dauermedikation")}</strong>
                {!canViewPhi ? (
                  <span className="t-caption">{t("مقيد للصيدلي ومدير الفرع والمالك فقط.", "Restricted to Pharmacist, Branch Manager, and Owner roles.", "Nur für Apotheker/Filialleiter sichtbar.")}</span>
                ) : (selected.chronicMeds || []).length === 0 ? (
                  <span className="t-caption">{t("لا توجد أدوية مزمنة مسجلة.", "No chronic medicines recorded.", "Keine Dauermedikation.")}</span>
                ) : (
                  <div className="row-inline" style={{ flexWrap: "wrap", gap: 6 }}>
                    {(selected.chronicMeds || []).map((m) => (
                      <span key={m} className="badge badge-info">{m}</span>
                    ))}
                  </div>
                )}
              </div>

              {/* Family Accounts */}
              <div className="stack-sm">
                <strong className="t-label"><Users size={14} /> {t("حسابات العائلة", "Family Accounts", "Familienkonto")}</strong>
                {(familyByPhone[selected.phone] || []).map((fm) => (
                  <div key={fm.id} className="row-between">
                    <span>{fm.name}</span>
                    <span className="badge badge-neutral">{fm.relationship}</span>
                  </div>
                ))}
                <form className="row-inline" onSubmit={handleAddFamily} style={{ gap: 6 }}>
                  <input value={newMemberName} onChange={(e) => setNewMemberName(e.target.value)} placeholder={t("اسم فرد العائلة...", "Family member name...", "Name...")} />
                  <select value={newMemberRel} onChange={(e) => setNewMemberRel(e.target.value)}>
                    <option value="Child">Child</option>
                    <option value="Spouse">Spouse</option>
                    <option value="Parent">Parent</option>
                    <option value="Dependent">Dependent</option>
                  </select>
                  <button type="submit" className="btn-soft"><Plus size={14} /> {t("إضافة", "Add", "Hinzufügen")}</button>
                </form>
              </div>

              {/* Granular Consents & 1-Click Opt-Out */}
              <div className="stack-sm">
                <div className="row-between">
                  <strong className="t-label"><UserCheck size={14} /> {t("موافقات الخصوصية", "Granular Privacy Consents", "Einwilligungen")}</strong>
                  <button
                    type="button"
                    className="btn-soft"
                    onClick={() => onUpdateCustomerConsent(selected.phone, "marketing", false)}
                  >
                    {t("إلغاء التسويق بضغطة واحدة", "1-Click Marketing Opt-Out", "Marketing abbestellen")}
                  </button>
                </div>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 6 }}>
                  {(["transactional", "refill_reminders", "marketing", "ai_health_segments"] as const).map((purpose) => (
                    <label key={purpose} className="row-inline t-caption">
                      <input
                        type="checkbox"
                        checked={Boolean(selected.consents?.[purpose])}
                        onChange={(e) => onUpdateCustomerConsent(selected.phone, purpose, e.target.checked)}
                      />
                      {{ transactional: t("إيصالات وطلبات", "Receipts and orders", "Belege und Bestellungen"), refill_reminders: t("تذكير إعادة الصرف", "Refill reminders", "Nachfüllerinnerungen"), marketing: t("عروض", "Offers", "Angebote"), ai_health_segments: t("تحليل المشتريات الصحية", "Analysis of health purchases", "Analyse von Gesundheitskäufen") }[purpose]}
                    </label>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
