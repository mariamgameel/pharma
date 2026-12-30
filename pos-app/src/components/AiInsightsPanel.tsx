import { CUR } from "../lib/currency";
import React, { useEffect, useState } from "react";
import { CheckCircle2, Search, ShieldAlert, Sparkles } from "lucide-react";
import { AnswerRow, answerFromLocalData } from "../lib/assistantAnswer";
import { tr } from "../lib/i18n";
import { money, num, Row, Stat, Table } from "./officeKit";
import { Insight, InsightsAnswer } from "../lib/insights";
import { AiServiceAnalytics, executeAssistantQueryApi, fetchAiServiceAnalytics, SyncConfig } from "../lib/sync";
import { Language, OfflineSaleRecord, PharmacyItem } from "../types/pharmacy";

const LOCAL_MEDICAL_BLOCK_REGEX =
  /(\bdiagnos\w*|\bprescribe\b|what dose|\bdosage\b|should i take|\btreat\b|\bcure\b|side effect|safe during pregnancy|breastfeeding|\boverdose\b|contraindicat|drug interaction|how many mg|medicine for\b|symptoms of\b|تشخيص|جرعة|أعالج|اعالج|أخد دواء|اخد دواء|آخذ دواء|أخذ دواء|دواء للحامل|دواء ل|علاج ل|روشتة ل|أفضل مضاد حيوي|افضل مضاد حيوي|مضاد حيوي ل|أحسن دواء|احسن دواء|ينفع أخد|ينفع اخد)/i;

interface Props {
  lang: Language;
  sales: OfflineSaleRecord[];
  catalog: PharmacyItem[];
  answer: InsightsAnswer | null;
  cards: Insight[];
  /** The last refresh failed, so the cards may be out of date. */
  stale: boolean;
  syncConfig?: SyncConfig;
  onCreateDraft: (id: string) => Promise<void>;
  onDismiss: (id: string) => void;
}

/** §9.14 AI cards on amber-soft with sparkles, rule-based cold-start notice, draft review CTAs, & collapsed SQL. */
export function AiInsightsPanel({ lang, sales, catalog, answer, cards, stale, syncConfig, onCreateDraft, onDismiss }: Props) {
  const t = (ar: string, en: string, de: string) => tr(lang, ar, en, de);
  const [askInput, setAskInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [askResult, setAskResult] = useState<{ allowed: boolean; answer: string; sql?: string; source?: string; rows?: AnswerRow[] } | null>(null);
  const [savingId, setSavingId] = useState<string | null>(null);
  const [aiAnalytics, setAiAnalytics] = useState<AiServiceAnalytics | null>(null);

  useEffect(() => {
    if (!syncConfig) return;
    let active = true;
    void fetchAiServiceAnalytics(syncConfig).then((res) => {
      if (active) setAiAnalytics(res);
    });
    return () => {
      active = false;
    };
  }, [syncConfig]);

  async function createDraft(id: string) {
    setSavingId(id);
    try {
      await onCreateDraft(id);
    } finally {
      setSavingId(null);
    }
  }

  function describe(c: Insight): { label: string; title: string; meta: string } {
    const name = lang === "ar" ? c.name_ar : c.name_en;
    if (c.kind === "reorder") {
      const range = c.packs_low === c.packs_high ? "" : ` (${c.packs_low}–${c.packs_high})`;
      const error = c.error_pct;
      return {
        label: t("إعادة طلب", "Reorder", "Nachbestellen"),
        title: t(
          `${name}: المخزون يكفي ${c.days_left} يوماً تقريباً. الكمية المقترحة: ${c.packs} علبة${range}`,
          `${name}: about ${c.days_left} days of stock left. Suggested order: ${c.packs} packs${range}`,
          `${name}: Bestand reicht noch etwa ${c.days_left} Tage. Vorschlag: ${c.packs} Packungen${range}`
        ),
        meta:
          t(`تكفي ${c.cover_days} يوماً بعد الاستلام`, `Lasts ${c.cover_days} days after delivery`, `Reicht ${c.cover_days} Tage nach Lieferung`) +
          (error === null ? "" : t(` · خطأ التوقع في آخر 7 أيام ${error}%`, ` · Forecast error, last 7 days: ${error}%`, ` · Prognosefehler der letzten 7 Tage: ${error}%`)),
      };
    }
    if (c.kind === "expiry") {
      const value = c.value.toFixed(2);
      return {
        label: t("صلاحية", "Expiry", "Verfall"),
        title:
          c.days <= 0
            ? t(
                `${name}: ${c.units} وحدة منتهية الصلاحية ما زالت بالمخزون، بتكلفة ${value} ${CUR}`,
                `${name}: ${c.units} expired units still in stock, cost ${value} ${CUR}`,
                `${name}: ${c.units} abgelaufene Einheiten noch im Bestand, Kosten ${value} ${CUR}`
              )
            : c.rate_known
              ? t(
                  `${name}: ${c.units} وحدة قد لا تُباع قبل انتهاء الصلاحية خلال ${c.days} يوماً، بتكلفة ${value} ${CUR}`,
                  `${name}: ${c.units} units may not sell before they expire in ${c.days} days, cost ${value} ${CUR}`,
                  `${name}: ${c.units} Einheiten werden vor Ablauf in ${c.days} Tagen evtl. nicht verkauft, Kosten ${value} ${CUR}`
                )
              : t(
                  `${name}: ${c.units} وحدة تنتهي خلال ${c.days} يوماً، بتكلفة ${value} ${CUR}`,
                  `${name}: ${c.units} units expire in ${c.days} days, cost ${value} ${CUR}`,
                  `${name}: ${c.units} Einheiten laufen in ${c.days} Tagen ab, Kosten ${value} ${CUR}`
                ),
        meta:
          t(`التشغيلة ${c.batch_no}`, `Batch ${c.batch_no}`, `Charge ${c.batch_no}`) +
          (c.to_warehouse ? t(` · يُباع أسرع في ${c.to_warehouse}`, ` · Sells faster at ${c.to_warehouse}`, ` · Verkauft sich schneller in ${c.to_warehouse}`) : ""),
      };
    }
    const other = lang === "ar" ? c.other_ar : c.other_en;
    return {
      label: t("يُشتريان معاً", "Bought together", "Zusammen gekauft"),
      title: t(
        `${c.share_pct}% من مشتري ${name} اشتروا أيضاً ${other}. يمكن عرضهما متجاورين.`,
        `${c.share_pct}% of sales with ${name} also had ${other}. Consider placing them together.`,
        `${c.share_pct}% der Verkäufe mit ${name} enthielten auch ${other}. Nebeneinander platzieren?`
      ),
      meta: t(`${c.together} من ${c.baskets} فاتورة`, `${c.together} of ${c.baskets} sales`, `${c.together} von ${c.baskets} Verkäufen`),
    };
  }

  async function runAssistantQuestion(e: React.FormEvent) {
    e.preventDefault();
    const q = askInput.trim();
    if (!q) return;

    setLoading(true);
    const rows = answerFromLocalData(q, sales, catalog, lang === "ar");
    if (syncConfig) {
      const liveSql = await executeAssistantQueryApi(syncConfig, q);
      if (liveSql) {
        setAskResult({
          allowed: liveSql.allowed,
          answer: liveSql.answer,
          sql: liveSql.sql_query || undefined,
          source: liveSql.source || "erp-live-sql",
          rows: liveSql.allowed ? (liveSql.rows && liveSql.rows.length > 0 ? liveSql.rows : rows) : undefined,
        });
        setLoading(false);
        return;
      }
    }
    if (LOCAL_MEDICAL_BLOCK_REGEX.test(q)) {
      setAskResult({
        allowed: false,
        answer: t(
          "لا يمكنني تقديم نصيحة طبية. يمكن للصيدلي مساعدتك.",
          "I can't give medical advice. A pharmacist can help you.",
          "Ich kann keine medizinische Beratung geben. Ein Apotheker hilft Ihnen gerne weiter."
        ),
        source: "offline-guardrail",
      });
      setLoading(false);
      return;
    }

    const low = q.toLowerCase();
    let answer: string;
    if (/(expir|صلاحية|تنتهي|verfall)/i.test(low)) {
      answer = t(
        "التشغيلات التي تنتهي صلاحيتها خلال 60 يوماً:",
        "Batches expiring in the next 60 days:",
        "Chargen mit Ablauf in den nächsten 60 Tagen:"
      );
    } else if (/(antibiotic|مضاد|top|أكثر|best selling|الأعلى)/i.test(low)) {
      answer = t(
        "أكثر الأصناف مبيعاً من هذا الجهاز خلال آخر 30 يوماً:",
        "Top-selling items on this till over the last 30 days:",
        "Meistverkaufte Artikel dieser Kasse, letzte 30 Tage:"
      );
    } else {
      answer = t(
        "مبيعات هذا الجهاز لآخر 7 أيام:",
        "Sales on this till over the last 7 days:",
        "Umsatz dieser Kasse, letzte 7 Tage:"
      );
    }

    setAskResult({ allowed: true, answer, source: "offline-fallback", rows });
    setLoading(false);
  }

  return (
    <div className="stack-lg" data-density="comfortable">
      {/* Data Assistant Card (§9.14) */}
      <section className="card">
        <div className="card-head">
          <div>
            <h2 className="t-h2">{t("مساعد بيانات الصيدلية", "Pharmacy data assistant", "Apotheken-Datenassistent")}</h2>
            <span className="t-caption">
              {t("إشراف بشري إلزامي · بيانات مستعارة الهوية · لا يقدم أي نصيحة طبية", "Human-in-the-loop · Pseudonymized · Never gives medical advice", "Menschliche Freigabe · Pseudonymisiert · Keine medizinische Beratung")}
            </span>
          </div>
          <span className="badge badge-ai">
            <Sparkles size={12} />
            AI-ASK
          </span>
        </div>

        <form onSubmit={runAssistantQuestion} className="row-inline">
          <div className="search-pill">
            <Search size={18} strokeWidth={1.75} color="var(--ink-3)" />
            <input
              id="ai-ask-input"
              name="aiAskInput"
              aria-label={t("اسأل بياناتك", "Ask your pharmacy data", "Datenfrage stellen")}
              value={askInput}
              onChange={(e) => setAskInput(e.target.value)}
              placeholder={t(
                "اسأل بياناتك بالعربية أو الإنجليزية (مثال: أكثر المضادات الحيوية مبيعاً الشهر الماضي؟)",
                "Ask your data in Arabic or English (e.g. Top-selling antibiotics last month?)",
                "Stellen Sie Geschäftsfragen (z. B. Meistverkaufte Antibiotika?)"
              )}
            />
          </div>
          <button type="submit" className="btn-primary" disabled={loading}>
            <Sparkles size={16} />
            {loading ? "..." : t("اسأل البيانات", "Ask data", "Fragen")}
          </button>
        </form>

        {askResult && (
          <div className={askResult.allowed ? "card-nested" : "banner banner-danger"} role={askResult.allowed ? "status" : "alert"}>
            <div className="row-between" style={{ width: "100%" }}>
              <span className="banner-content">
                {!askResult.allowed && <ShieldAlert size={18} />}
                <strong>{askResult.answer}</strong>
              </span>
              {askResult.source && <span className="badge badge-neutral ltr-num">{askResult.source}</span>}
            </div>
            {askResult.rows && (
              <div className="stack-sm">
                {askResult.rows.length === 0 && (
                  <span className="t-caption">
                    {t("لا توجد بيانات مطابقة على هذا الجهاز.", "No matching data on this device.", "Keine passenden Daten auf diesem Gerät.")}
                  </span>
                )}
                {askResult.rows.map((r) => (
                  <div key={r.label} className="row-between">
                    <span className="t-label">{r.label}</span>
                    <strong className="t-label ltr-num">{r.value}</strong>
                  </div>
                ))}
                <span className="t-caption">
                  {t("المصدر: مبيعات ومخزون هذا الجهاز.", "Source: this device's sales and stock.", "Quelle: Verkäufe und Bestand dieses Geräts.")}
                </span>
              </div>
            )}
            {askResult.sql && (
              <details style={{ marginTop: 8 }}>
                <summary className="t-caption" style={{ cursor: "pointer" }}>
                  {t("عرض استعلام SQL للقراءة فقط", "Show read-only SQL query", "Schreibgeschützte SQL-Abfrage anzeigen")}
                </summary>
                <pre className="receipt-paper" dir="ltr" style={{ marginTop: 8 }}>
                  {askResult.sql}
                </pre>
              </details>
            )}
          </div>
        )}
      </section>

      {/* Calculated from the back office's sales and stock (§9.14) */}
      <section className="card-nested" role="status">
        <span className="t-label">
          {!answer
            ? t("لم يتم تحميل التحليلات بعد. يلزم الاتصال بالنظام الخلفي.", "Insights haven't loaded yet. The till needs to reach the back office.", "Noch keine Analysen. Die Kasse braucht Verbindung zum Backoffice.")
            : answer.history_days < answer.needed_days
              ? t(
                  `يوجد ${answer.history_days} يوم مبيعات مكتمل. اقتراحات الطلب والمشتريات المشتركة تبدأ بعد ${answer.needed_days} يوماً.`,
                  `${answer.history_days} full days of sales so far. Order suggestions and items bought together start after ${answer.needed_days} days.`,
                  `Bisher ${answer.history_days} volle Verkaufstage. Bestellvorschläge und Kombinationen beginnen nach ${answer.needed_days} Tagen.`
                )
              : cards.length === 0
                ? t("لا يوجد ما يحتاج انتباهك الآن.", "Nothing needs your attention right now.", "Derzeit nichts zu tun.")
                : t(`محسوبة من آخر ${answer.history_days} يوم مبيعات.`, `Calculated from the last ${answer.history_days} days of sales.`, `Berechnet aus den letzten ${answer.history_days} Verkaufstagen.`)}
        </span>
        {answer && (
          <span className="t-caption">
            {t(`آخر تحديث ${answer.as_of}`, `Updated ${answer.as_of}`, `Stand ${answer.as_of}`)}
            {stale && t(" · تعذر التحديث الآن", " · Couldn't refresh just now", " · Aktualisierung fehlgeschlagen")}
          </span>
        )}
      </section>

      <div className="dash-grid">
        {cards.map((card) => {
          const text = describe(card);
          const canDraft = card.kind === "reorder" || (card.kind === "expiry" && card.to_warehouse);
          return (
            <article key={card.id} className="card-ai col-6">
              <div className="row-between">
                <span className="badge badge-ai">
                  <Sparkles size={12} strokeWidth={2} />
                  {card.kind === "expiry" && (card.days <= 0 || !card.rate_known) ? t("من المخزون", "From stock", "Aus Bestand") : t("تقدير", "Estimate", "Schätzung")}
                </span>
                <span className="badge badge-neutral">{text.label}</span>
              </div>
              <p className="t-h3" style={{ margin: 0 }}>{text.title}</p>
              <span className="t-caption">{text.meta}</span>
              <div className="row-inline" style={{ marginTop: 4 }}>
                {card.draft ? (
                  <span className="badge badge-success">
                    <CheckCircle2 size={14} />
                    {t(`مسودة ${card.draft} بانتظار المراجعة`, `Draft ${card.draft} awaiting review`, `Entwurf ${card.draft} zu prüfen`)}
                  </span>
                ) : (
                  <>
                    {canDraft && (
                      <button type="button" className="btn-surface btn-sm" disabled={savingId !== null} onClick={() => void createDraft(card.id)}>
                        {savingId === card.id
                          ? "..."
                          : card.kind === "reorder"
                            ? t("إنشاء مسودة طلب شراء", "Create draft order request", "Bestellentwurf anlegen")
                            : t("إنشاء مسودة تحويل", "Create draft transfer", "Umlagerungsentwurf anlegen")}
                      </button>
                    )}
                    <button type="button" className="btn-ghost btn-sm" onClick={() => onDismiss(card.id)}>
                      {t("إخفاء اليوم", "Hide for today", "Heute ausblenden")}
                    </button>
                  </>
                )}
              </div>
            </article>
          );
        })}
      </div>

      <AiFindings lang={lang} data={aiAnalytics} />
    </div>
  );
}

const SEGMENTS: Record<string, [string, string]> = {
  "High spenders": ["الأعلى إنفاقاً", "Umsatzstarke"], "Regular refill buyers": ["إعادة صرف منتظمة", "Regelmäßige Nachfüller"], "Chronic category buyers": ["أدوية مزمنة", "Chronische Medikation"],
  "Seasonal buyers": ["موسميون", "Saisonkäufer"], "Mother and baby": ["الأم والطفل", "Mutter und Kind"], "Beauty and cosmetics": ["تجميل", "Kosmetik"], "At risk": ["قد لا يعودون", "Gefährdet"], Lost: ["لم يعودوا", "Verloren"], New: ["جدد", "Neu"],
};

/** What the analytics service worked out (AI-CUS-02..05, AI-ALR-*). Only suggestions: a person decides. */
function AiFindings({ lang, data }: { lang: Language; data: AiServiceAnalytics | null }) {
  const t = (ar: string, en: string, de: string) => tr(lang, ar, en, de);
  if (!data) return null;
  if (!data.available)
    return (
      <section className="card-nested">
        <span className="t-label">
          {data.addon === false
            ? t("شرائح العملاء وتوقعاتهم جزء من إضافة الذكاء الاصطناعي.", "Customer groups and predictions are part of the AI add-on.", "Kundensegmente und Prognosen gehören zum KI-Add-on.")
            : t("خدمة التحليلات غير متاحة الآن.", "The analytics service can't be reached right now.", "Der Analysedienst ist derzeit nicht erreichbar.")}
        </span>
      </section>
    );
  const block = (title: string, table: React.ReactNode) => <div className="stack-sm"><h3 className="t-h3">{title}</h3>{table}</div>;
  const months = [...new Set(data.cohorts.flatMap((c) => Object.keys(c.retention_pct)))].sort((a, b) => Number(a.slice(1)) - Number(b.slice(1)));
  return (
    <section className="card stack-lg">
      <div>
        <h2 className="t-h2">{t("العملاء والتنبيهات", "Customers and alerts", "Kunden und Hinweise")}</h2>
        <span className="t-caption">
          {t(`${data.customers_analyzed} عميل، بدون إرسال أسمائهم للخدمة. اقتراحات فقط، والقرار لك.`, `${data.customers_analyzed} customers, whose names are never sent to the service. These are suggestions; you decide.`, `${data.customers_analyzed} Kunden, deren Namen nie an den Dienst gehen. Nur Vorschläge, Sie entscheiden.`)}
          {data.partial ? ` ${t("بعض النتائج غير متاحة الآن.", "Some results aren't available right now.", "Einige Ergebnisse fehlen derzeit.")}` : ""}
        </span>
      </div>
      <div className="office-stats">
        {Object.entries(SEGMENTS).map(([seg, [ar, de]]) => <Stat key={seg} label={t(ar, seg, de)} value={data.segment_counts[seg] ?? 0} />)}
        <Stat label={t("دقة توقع الطلب", "Demand forecast error", "Prognosefehler")} value={data.accuracy ? `${data.accuracy.mape_pct}%` : "—"} note={data.accuracy ? t(`${data.accuracy.items} صنف، آخر ${data.accuracy.days} يوم`, `${data.accuracy.items} items, last ${data.accuracy.days} days`, `${data.accuracy.items} Artikel, letzte ${data.accuracy.days} Tage`) : t("بيانات غير كافية", "Not enough data yet", "Zu wenig Daten")} />
      </div>
      {block(t("عملاء قد لا يعودون", "Customers who may not come back", "Abwanderungsgefährdete Kunden"), <Table lang={lang} rows={data.winback} columns={[{ label: t("العميل", "Customer", "Kunde"), show: (r) => r.name || r.customer }, { label: t("الاحتمال خلال 60 يوماً", "Risk within 60 days", "Risiko in 60 Tagen"), number: true, show: (r) => `${Math.round(num(r.risk) <= 1 ? num(r.risk) * 100 : num(r.risk))}%` }, { label: t("عرض مقترح", "Suggested offer", "Angebot"), show: (r) => r.offer }]} />)}
      {block(t("مبيعات غير معتادة", "Unusual sales days", "Ungewöhnliche Umsatztage"), <Table lang={lang} rows={data.sales_anomalies} columns={[{ label: t("اليوم", "Day", "Tag"), show: (r) => r.date }, { label: t("الفرع", "Branch", "Filiale"), show: (r) => r.branch }, { label: t("المبيعات", "Sales", "Umsatz"), number: true, show: (r) => money(r.revenue) }, { label: t("المعتاد", "Usual", "Üblich"), number: true, show: (r) => money(r.baseline_mean) }]} />)}
      {block(t("كاشير يحتاج مراجعة", "Tills to check", "Kassen zu prüfen"), <Table lang={lang} rows={data.cashier_anomalies} columns={[{ label: t("الكاشير", "Cashier", "Kassierer"), show: (r) => r.cashier }, { label: t("السبب", "Reason", "Grund"), show: (r) => r.reason }]} />)}
      {block(t("تغير أسعار الموردين", "Supplier price changes", "Preisänderungen der Lieferanten"), <Table lang={lang} rows={data.price_alerts} columns={[{ label: t("الصنف", "Item", "Artikel"), show: (r) => r.item_code }, { label: t("المورد", "Supplier", "Lieferant"), show: (r) => r.supplier }, { label: t("آخر شراء", "Last paid", "Zuletzt gezahlt"), number: true, show: (r) => money(r.last_purchase_price) }, { label: t("السعر الآن", "Now", "Jetzt"), number: true, show: (r) => money(r.current_supplier_price) }, { label: "%", number: true, show: (r) => `${r.change_pct}%` }]} />)}
      {block(t("كم عميلاً يعود بعد أول شراء", "How many customers come back, by first month", "Wiederkehrende Kunden nach Erstmonat"), <Table lang={lang} rows={data.cohorts} columns={[{ label: t("أول شراء", "First bought in", "Erstkauf"), show: (r) => r.cohort_month }, { label: t("العدد", "Customers", "Kunden"), number: true, show: (r) => r.cohort_size }, ...months.map((m) => ({ label: `+${m.slice(1)}`, number: true, show: (r: Row) => (r.retention_pct[m] === undefined ? "—" : `${r.retention_pct[m]}%`) }))]} />)}
      {data.benchmark && <span className="t-caption">{data.benchmark}</span>}
    </section>
  );
}
