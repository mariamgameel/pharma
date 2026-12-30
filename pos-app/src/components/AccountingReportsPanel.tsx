import React, { useState } from "react";
import { Download } from "lucide-react";
import { backofficeApi } from "../lib/backofficeApi";
import { downloadBase64, downloadText } from "../lib/download";
import { localDateIso } from "../lib/localTime";
import { SyncConfig } from "../lib/sync";
import { Language } from "../types/pharmacy";
import { Form, Loaded, money, Panel, PeriodPicker, Row, Stat, Table, Tabs, translator, useAction, useLoad } from "./officeKit";
import { monthStart, ReportCentre, ReportSchedules, ReportView } from "./ReportCentre";

interface Props {
  lang: Language;
  currency: string;
  erpConfig: SyncConfig;
}

/** Books and reports (ACC-01..05, REP-01..06). Every figure comes from the back office's ledger. */
export function AccountingReportsPanel({ lang, currency, erpConfig }: Props) {
  const t = translator(lang);
  const [tab, setTab] = useState<"reports" | "books" | "expenses" | "credit" | "schedules" | "export">("reports");
  const [[from, to], setPeriod] = useState([monthStart(), localDateIso()]);
  return (
    <Panel
      title={t("المحاسبة والتقارير", "Accounting and reports", "Buchhaltung und Berichte")}
      tabs={
        <Tabs
          value={tab}
          onChange={setTab}
          tabs={[
            ["reports", t("التقارير", "Reports", "Berichte")],
            ["books", t("الأرباح والميزانية والضريبة", "Profit, balance and VAT", "GuV, Bilanz, USt")],
            ["expenses", t("المصروفات", "Expenses", "Ausgaben")],
            ["credit", t("ديون العملاء", "Customer credit", "Kundenkredit")],
            ["schedules", t("إرسال تلقائي", "Scheduled sending", "Automatischer Versand")],
            ["export", t("تصدير القيود", "Export entries", "Buchungsexport")],
          ]}
        />
      }
    >
      {(tab === "books" || tab === "export") && <PeriodPicker lang={lang} from={from} to={to} onChange={(a, b) => setPeriod([a, b])} />}
      {tab === "reports" && <ReportCentre lang={lang} erpConfig={erpConfig} />}
      {tab === "schedules" && <ReportSchedules lang={lang} erpConfig={erpConfig} />}
      {tab === "books" && <Books lang={lang} erpConfig={erpConfig} from={from} to={to} />}
      {tab === "expenses" && <Expenses lang={lang} erpConfig={erpConfig} currency={currency} />}
      {tab === "credit" && <CustomerCredit lang={lang} erpConfig={erpConfig} currency={currency} />}
      {tab === "export" && <JournalExport lang={lang} erpConfig={erpConfig} from={from} to={to} />}
    </Panel>
  );
}

function Books({ lang, erpConfig, from, to }: { lang: Language; erpConfig: SyncConfig; from: string; to: string }) {
  const t = translator(lang);
  const books = useLoad(() => backofficeApi.getFinancials(erpConfig, from, to), [from, to]);
  const names: Record<string, string> = {
    income: t("الإيرادات", "Income", "Erträge"), expense: t("التكاليف والمصروفات", "Costs and expenses", "Aufwendungen"),
    asset: t("الأصول", "Assets", "Vermögen"), liability: t("الالتزامات", "Liabilities", "Verbindlichkeiten"), equity: t("حقوق الملكية", "Equity", "Eigenkapital"),
  };
  return (
    <Loaded lang={lang} of={books}>
      {(b) => (
        <div className="stack-md">
          <div className="office-stats">
            <Stat label={names.income} value={`${money(b.totals.income)} ${b.currency}`} />
            <Stat label={names.expense} value={`${money(b.totals.expense)} ${b.currency}`} />
            <Stat label={t("صافي الربح", "Net profit", "Reingewinn")} value={`${money(b.net_profit)} ${b.currency}`} />
            <Stat label={t("الضريبة المستحقة", "VAT due", "USt-Zahllast")} value={`${money(b.vat.due)} ${b.currency}`} />
          </div>
          {["income", "expense", "asset", "liability", "equity"].map((side) => (
            <div key={side} className="stack-sm">
              <h3 className="t-h3">{names[side]}{side === "asset" && <span className="t-caption"> · {t("حتى", "as of", "zum")} {b.to_date}</span>}</h3>
              <Table lang={lang} rows={b[side]} foot={[t("الإجمالي", "Total", "Summe"), money(b.totals[side])]} columns={[{ label: t("الحساب", "Account", "Konto"), show: (r) => r.account }, { label: b.currency, number: true, show: (r) => money(r.amount) }]} />
            </div>
          ))}
          <span className="t-caption">{t("أرباح لم تُقفل بعد", "Profit not yet closed into equity", "Noch nicht abgeschlossener Gewinn")}: <span className="ltr-num">{money(b.profit_not_yet_closed)}</span></span>
          {Math.abs(b.difference) > 0.01 && <div className="banner banner-warning">{t("الميزانية غير متوازنة بفارق", "The balance sheet is off by", "Bilanzdifferenz")} {money(b.difference)}</div>}
          <h3 className="t-h3">{t("حسابات الضريبة", "VAT accounts", "USt-Konten")}</h3>
          <Table lang={lang} rows={b.vat.accounts} columns={[{ label: t("الحساب", "Account", "Konto"), show: (r) => r.account }, { label: t("محصلة", "Charged", "Vereinnahmt"), number: true, show: (r) => money(r.charged) }, { label: t("مدفوعة", "Paid", "Gezahlt"), number: true, show: (r) => money(r.paid) }]} />
        </div>
      )}
    </Loaded>
  );
}

function Expenses({ lang, erpConfig, currency }: { lang: Language; erpConfig: SyncConfig; currency: string }) {
  const t = translator(lang);
  const act = useAction(lang);
  const options = useLoad(() => backofficeApi.getExpenseOptions(erpConfig), []);
  const [saved, setSaved] = useState(0);
  return (
    <div className="stack-md">
      {act.banner}
      <Loaded lang={lang} of={options}>
        {(o) => (
          <Form
            busy={act.busy}
            button={t("تسجيل المصروف", "Record expense", "Ausgabe buchen")}
            initial={{ posting_date: localDateIso() }}
            fields={[
              { name: "account", label: t("نوع المصروف", "Expense", "Ausgabeart"), required: true, options: o.accounts.map((a: Row) => [a.name, a.account_name]) },
              { name: "amount", label: `${t("المبلغ", "Amount", "Betrag")} (${currency})`, type: "number", min: 0.01, required: true },
              { name: "paid_from", label: t("دُفع من", "Paid from", "Bezahlt aus"), required: true, options: o.paid_from.map((m: string) => [m, m]) },
              { name: "cost_center", label: t("الفرع", "Branch", "Filiale"), options: o.cost_centers.map((c: string) => [c, c]) },
              { name: "posting_date", label: t("التاريخ", "Date", "Datum"), type: "date", required: true },
              { name: "note", label: t("البيان", "What for", "Wofür"), required: true },
            ]}
            onSubmit={async (v) => {
              const ok = await act.run(() => backofficeApi.recordExpense(erpConfig, v), (d) => t(`تم التسجيل: ${d.name}`, `Recorded as ${d.name}`, `Gebucht als ${d.name}`));
              if (ok) setSaved((n) => n + 1);
              return Boolean(ok);
            }}
          />
        )}
      </Loaded>
      <ReportView key={saved} lang={lang} erpConfig={erpConfig} reportKey="expenses" from={monthStart()} to={localDateIso()} />
    </div>
  );
}

function CustomerCredit({ lang, erpConfig, currency }: { lang: Language; erpConfig: SyncConfig; currency: string }) {
  const t = translator(lang);
  const act = useAction(lang);
  const today = localDateIso();
  const owed = useLoad(() => backofficeApi.runReport(erpConfig, "customer_credit", today, today), []);
  const options = useLoad(() => backofficeApi.getExpenseOptions(erpConfig), []);
  return (
    <div className="stack-md">
      {act.banner}
      <Loaded lang={lang} of={owed}>
        {(d) => (
          <>
            {d.rows.length > 0 && options.data && (
              <Form
                key={d.rows.length}
                busy={act.busy}
                button={t("تسجيل السداد", "Record payment", "Zahlung buchen")}
                fields={[
                  { name: "customer", label: t("العميل", "Customer", "Kunde"), required: true, options: d.rows.map((r) => [r.customer, `${r.customer} (${money(r.total)})`]) },
                  { name: "amount", label: `${t("المبلغ", "Amount", "Betrag")} (${currency})`, type: "number", min: 0.01, required: true },
                  { name: "mode", label: t("طريقة الدفع", "Paid by", "Bezahlt mit"), required: true, options: options.data.paid_from.filter((m: string) => m !== "Customer Credit" && m !== "Insurance Share").map((m: string) => [m, m]) },
                ]}
                onSubmit={async (v) => {
                  const ok = await act.run(() => backofficeApi.receiveCustomerPayment(erpConfig, v), (r) => t(`تم. المتبقي ${money(r.still_owed)}`, `Recorded. Still owed: ${money(r.still_owed)}`, `Gebucht. Noch offen: ${money(r.still_owed)}`));
                  if (ok) void owed.reload();
                  return Boolean(ok);
                }}
              />
            )}
            <Table
              lang={lang}
              rows={d.rows}
              empty={t("لا توجد ديون على العملاء.", "No customer owes anything.", "Keine offenen Kundenkredite.")}
              columns={d.columns.map((c) => ({ label: c.label[lang], number: c.type === "money", show: (r) => (c.type === "money" ? money(r[c.field]) : r[c.field]) }))}
            />
          </>
        )}
      </Loaded>
    </div>
  );
}

function JournalExport({ lang, erpConfig, from, to }: { lang: Language; erpConfig: SyncConfig; from: string; to: string }) {
  const t = translator(lang);
  const act = useAction(lang);
  const [target, setTarget] = useState("daftra");
  async function save() {
    // Never a made-up file instead: it would be booked as if it were the real entries.
    const file = await act.run(() => backofficeApi.exportAccountingJournals(erpConfig, from, to, target), (d) => t(`تم تصدير ${d.count} سطراً.`, `Exported ${d.count} lines.`, `${d.count} Zeilen exportiert.`));
    if (!file) return;
    if (file.xlsx_base64) downloadBase64(file.filename, file.xlsx_base64);
    else downloadText(file.filename.replace(/\.xlsx$/, ".csv"), file.csv, "text/csv;charset=utf-8");
  }
  return (
    <div className="stack-sm">
      {act.banner}
      <div className="row-inline">
        <select aria-label={t("البرنامج", "Program", "Programm")} value={target} onChange={(e) => setTarget(e.target.value)}>
          <option value="daftra">Daftra (CSV)</option>
          <option value="qoyod">Qoyod (CSV)</option>
          <option value="odoo">Odoo (CSV)</option>
          <option value="datev">DATEV (EXTF)</option>
          <option value="xlsx">Excel (.xlsx)</option>
        </select>
        <button type="button" className="btn-primary" disabled={act.busy} onClick={() => void save()}><Download size={14} /> {t("تصدير", "Export", "Exportieren")}</button>
      </div>
    </div>
  );
}
