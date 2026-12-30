import React, { useState } from "react";
import { FileUp, Mail, Send, X } from "lucide-react";
import { backofficeApi, fileBase64 } from "../lib/backofficeApi";
import { SyncConfig } from "../lib/sync";
import { Language, PharmacyItem } from "../types/pharmacy";
import { Form, Loaded, money, num, Panel, Row, Table, Tabs, translator, useAction, useLoad } from "./officeKit";
import { ReportCentre } from "./ReportCentre";

interface Props {
  lang: Language;
  catalog: PharmacyItem[];
  currency: string;
  erpConfig: SyncConfig;
}
type Screen = Props & { suppliers: Row[]; reloadSuppliers: () => void };

/** Suppliers, orders, receiving and returns (PUR-01..07, BR-04). */
export function PurchasingPanel(props: Props) {
  const { lang, erpConfig, catalog } = props;
  const t = translator(lang);
  const [tab, setTab] = useState<"orders" | "receive" | "suppliers" | "compare" | "returns" | "reports">("orders");
  const suppliers = useLoad(() => backofficeApi.listSuppliers(erpConfig), []);
  return (
    <Panel
      title={t("المشتريات والموردون", "Purchasing and suppliers", "Einkauf und Lieferanten")}
      tabs={
        <Tabs
          value={tab}
          onChange={setTab}
          tabs={[
            ["orders", t("أوامر الشراء", "Orders", "Bestellungen")],
            ["receive", t("الاستلام", "Receive goods", "Wareneingang")],
            ["suppliers", t("الموردون", "Suppliers", "Lieferanten")],
            ["compare", t("مقارنة الأسعار", "Compare prices", "Preisvergleich")],
            ["returns", t("مرتجع لمورد", "Return to supplier", "Retoure")],
            ["reports", t("التقارير", "Reports", "Berichte")],
          ]}
        />
      }
    >
      <datalist id="office-items">{catalog.map((i) => <option key={i.itemCode} value={i.itemCode}>{lang === "ar" ? i.brandNameAr : i.brandNameEn}</option>)}</datalist>
      {tab === "reports" ? (
        <ReportCentre lang={lang} erpConfig={erpConfig} only={["supplier_ageing", "purchases_by_supplier", "open_purchase_orders"]} />
      ) : (
        <Loaded lang={lang} of={suppliers}>
          {(list) => {
            const p = { ...props, suppliers: list, reloadSuppliers: suppliers.reload };
            return tab === "orders" ? <Orders {...p} /> : tab === "receive" ? <Receive {...p} /> : tab === "suppliers" ? <Suppliers {...p} /> : tab === "compare" ? <Compare {...p} /> : <Returns {...p} />;
          }}
        </Loaded>
      )}
    </Panel>
  );
}

const choices = (suppliers: Row[]): [string, string][] => suppliers.map((s) => [s.name, s.supplier_name]);

function Orders({ lang, erpConfig, currency, suppliers }: Screen) {
  const t = translator(lang);
  const act = useAction(lang);
  const orders = useLoad(() => backofficeApi.listPurchaseOrders(erpConfig), []);
  const [supplier, setSupplier] = useState(suppliers[0]?.name || "");
  const [lines, setLines] = useState<{ item_code: string; qty: number; rate?: number }[]>([]);
  const [central, setCentral] = useState(erpConfig.warehouse || "");
  const warehouse = erpConfig.warehouse || "";
  async function suggest() {
    const rows = await act.run(() => backofficeApi.getSuggestedPos(erpConfig, warehouse), (d) => t(`${d.length} أصناف تحتاج طلباً.`, `${d.length} items need ordering.`, `${d.length} Artikel nachbestellen.`));
    if (rows) setLines((rows as Row[]).map((r) => ({ item_code: r.item_code, qty: num(r.suggested_qty ?? r.qty) })).filter((r) => r.qty > 0));
  }
  async function create() {
    const ok = await act.run(() => backofficeApi.createPurchaseOrder(erpConfig, warehouse, supplier, lines), (d) => t(`مسودة الأمر ${d.purchase_order} جاهزة للاعتماد.`, `Draft order ${d.purchase_order} is ready to approve.`, `Bestellentwurf ${d.purchase_order} zur Freigabe.`));
    if (ok) {
      setLines([]);
      void orders.reload();
    }
  }
  async function send(name: string, channel: "whatsapp" | "email" | "distributor") {
    await act.run(async () => {
      const res = await backofficeApi.sendPoToSupplier(erpConfig, name, channel);
      const sent = res.ok && ["sent", "queued", "accepted"].includes(String(res.data?.status));
      return sent ? res : { ok: false, error: res.error || res.data?.reason || res.data?.error || String(res.data?.status || "") };
    }, t("تم إرسال الأمر للمورد.", "The order was sent to the supplier.", "Bestellung gesendet."));
    void orders.reload();
  }
  return (
    <div className="stack-md">
      {act.banner}
      <div className="card-nested stack-sm">
        <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
          <strong className="t-label">{t("أمر شراء جديد", "New order", "Neue Bestellung")}</strong>
          <button type="button" className="btn-soft btn-sm" disabled={act.busy} onClick={() => void suggest()}>{t("ملء بالنواقص", "Fill in what is running low", "Fehlbestand einfügen")}</button>
        </div>
        <label className="row-inline t-label">{t("المورد", "Supplier", "Lieferant")}
          <select value={supplier} onChange={(e) => setSupplier(e.target.value)}>{choices(suppliers).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        </label>
        <Form
          button={t("إضافة سطر", "Add line", "Zeile hinzufügen")}
          fields={[
            { name: "item_code", label: t("الصنف", "Item", "Artikel"), required: true, list: "office-items" },
            { name: "qty", label: t("الكمية", "Quantity", "Menge"), type: "number", min: 1, required: true },
            { name: "rate", label: t("السعر (فارغ = سعر المورد)", "Price (empty = supplier's price)", "Preis (leer = Lieferantenpreis)"), type: "number", min: 0 },
          ]}
          onSubmit={(v) => {
            setLines([...lines.filter((l) => l.item_code !== v.item_code), { item_code: v.item_code.trim(), qty: num(v.qty), ...(v.rate !== "" ? { rate: num(v.rate) } : {}) }]);
            return true;
          }}
        />
        {lines.length > 0 && (
          <>
            <Table lang={lang} rows={lines} columns={[
              { label: t("الصنف", "Item", "Artikel"), show: (r) => r.item_code },
              { label: t("الكمية", "Quantity", "Menge"), number: true, show: (r) => r.qty },
              { label: t("السعر", "Price", "Preis"), number: true, show: (r) => (r.rate === undefined ? t("من قائمة المورد", "from supplier's list", "aus Liste") : money(r.rate)) },
              { label: "", show: (r) => <button type="button" className="btn-icon btn-ghost" aria-label={t("حذف", "Remove", "Entfernen")} onClick={() => setLines(lines.filter((l) => l !== r))}><X size={14} /></button> },
            ]} />
            <button type="button" className="btn-primary" disabled={act.busy || !supplier} onClick={() => void create()}>{t("إنشاء مسودة الأمر", "Create draft order", "Entwurf erstellen")}</button>
          </>
        )}
      </div>
      <Loaded lang={lang} of={orders}>
        {(rows) => (
          <Table lang={lang} rows={rows} empty={t("لا توجد أوامر مفتوحة.", "No open orders.", "Keine offenen Bestellungen.")} columns={[
            { label: t("الأمر", "Order", "Bestellung"), show: (r) => r.name },
            { label: t("المورد", "Supplier", "Lieferant"), show: (r) => r.supplier },
            { label: t("الأصناف", "Items", "Artikel"), show: (r) => <details><summary>{r.items.length}</summary>{r.items.map((i: Row, n: number) => <div key={n} className="t-caption">{i.item_name}: {i.received_qty}/{i.qty}{num(i.bonus_qty) ? ` +${i.bonus_qty} ${t("بونص", "bonus", "Bonus")}` : ""}</div>)}</details> },
            { label: `${t("الإجمالي", "Total", "Summe")} (${currency})`, number: true, show: (r) => money(r.grand_total) },
            { label: t("الحالة", "Status", "Status"), show: (r) => <>{r.docstatus === 0 ? t("مسودة", "Draft", "Entwurf") : r.status}{r.sent_to_supplier_at && <div className="t-caption">{t("أُرسل", "Sent", "Gesendet")} {String(r.sent_to_supplier_at).slice(0, 16)}</div>}</> },
            {
              label: "",
              show: (r) =>
                r.docstatus === 0 ? (
                  <button type="button" className="btn-primary btn-sm" disabled={act.busy} onClick={async () => { if (await act.run(() => backofficeApi.approvePurchaseOrder(erpConfig, r.name), t("تم اعتماد الأمر.", "Order approved.", "Bestellung freigegeben."))) void orders.reload(); }}>{t("اعتماد", "Approve", "Freigeben")}</button>
                ) : (
                  <div className="row-inline">
                    <button type="button" className="btn-soft btn-sm" disabled={act.busy} onClick={() => void send(r.name, "whatsapp")}><Send size={12} /> WhatsApp</button>
                    <button type="button" className="btn-soft btn-sm" disabled={act.busy} onClick={() => void send(r.name, "email")}><Mail size={12} /> Email</button>
                    <button type="button" className="btn-soft btn-sm" disabled={act.busy} onClick={() => void send(r.name, "distributor")}>{t("نظام الموزع", "Distributor", "Großhändler")}</button>
                  </div>
                ),
            },
          ]} />
        )}
      </Loaded>
      <div className="card-nested stack-sm">
        <strong className="t-label">{t("شراء مركزي وتوزيع على الفروع", "Buy centrally and share out to branches", "Zentral einkaufen und verteilen")}</strong>
        <div className="row-inline">
          <input aria-label={t("المخزن المركزي", "Central warehouse", "Zentrallager")} value={central} placeholder={t("المخزن المركزي", "Central warehouse", "Zentrallager")} onChange={(e) => setCentral(e.target.value)} />
          <button type="button" className="btn-soft" disabled={act.busy || !central || !supplier} onClick={async () => { if (await act.run(() => backofficeApi.allocateFromCentral(erpConfig, central, supplier), (d) => d.purchase_order ? t(`الأمر ${d.purchase_order} و${d.allocations.length} تحويلات كمسودات.`, `Order ${d.purchase_order} and ${d.allocations.length} branch transfers are ready as drafts.`, `Bestellung ${d.purchase_order} und ${d.allocations.length} Umlagerungen als Entwurf.`) : t("لا توجد نواقص في الفروع.", "No branch is short of anything.", "Kein Fehlbestand."))) void orders.reload(); }}>{t("تجميع النواقص", "Collect shortages", "Fehlbestände sammeln")}</button>
        </div>
      </div>
    </div>
  );
}

function Receive({ lang, erpConfig, currency }: Screen) {
  const t = translator(lang);
  const act = useAction(lang);
  const orders = useLoad(() => backofficeApi.listPurchaseOrders(erpConfig), []);
  const [po, setPo] = useState("");
  const [lines, setLines] = useState<Row[]>([]);
  const [invoice, setInvoice] = useState<Row | null>(null);
  return (
    <div className="stack-md">
      {act.banner}
      <Loaded lang={lang} of={orders}>
        {(all) => {
          const open = all.filter((o) => o.docstatus === 1);
          const order = open.find((o) => o.name === po) || open[0];
          if (!order) return <span className="t-caption">{t("لا توجد أوامر معتمدة للاستلام.", "No approved orders to receive.", "Keine freigegebenen Bestellungen.")}</span>;
          return (
            <>
              <label className="row-inline t-label">{t("الأمر", "Order", "Bestellung")}
                <select value={order.name} onChange={(e) => { setPo(e.target.value); setLines([]); }}>{open.map((o) => <option key={o.name} value={o.name}>{o.name} · {o.supplier}</option>)}</select>
              </label>
              <Form
                key={order.name}
                button={t("إضافة للتشغيلة المستلمة", "Add received batch", "Charge hinzufügen")}
                fields={[
                  { name: "item_code", label: t("الصنف", "Item", "Artikel"), required: true, options: order.items.map((i: Row) => [i.item_code, `${i.item_name} (${i.received_qty}/${i.qty})`]) },
                  { name: "batch_no", label: t("التشغيلة", "Batch", "Charge"), required: true },
                  { name: "expiry_date", label: t("الصلاحية", "Expiry", "Verfall"), type: "date", required: true },
                  { name: "qty", label: t("الكمية المدفوعة", "Paid quantity", "Bezahlte Menge"), type: "number", min: 0, required: true },
                  { name: "bonus_qty", label: t("البونص", "Bonus quantity", "Bonusmenge"), type: "number", min: 0 },
                  { name: "serials", label: t("أرقام تسلسلية (تفصلها مسافات)", "Serial numbers, separated by spaces", "Seriennummern, durch Leerzeichen getrennt") },
                ]}
                onSubmit={(v) => {
                  const { serials, ...line } = v;
                  setLines([...lines, { ...line, qty: num(v.qty), bonus_qty: num(v.bonus_qty), serial_no: String(serials || "").split(/[\s,]+/).filter(Boolean).join("\n") }]);
                  return true;
                }}
              />
              {lines.length > 0 && (
                <>
                  <Table lang={lang} rows={lines} columns={[
                    { label: t("الصنف", "Item", "Artikel"), show: (r) => r.item_code },
                    { label: t("التشغيلة", "Batch", "Charge"), show: (r) => r.batch_no },
                    { label: t("الصلاحية", "Expiry", "Verfall"), show: (r) => r.expiry_date },
                    { label: t("الكمية", "Quantity", "Menge"), number: true, show: (r) => `${r.qty}${r.bonus_qty ? ` + ${r.bonus_qty}` : ""}` },
                    { label: `${t("التكلفة بعد البونص", "Cost after bonus", "Kosten nach Bonus")} (${currency})`, number: true, show: (r) => { const rate = num(order.items.find((i: Row) => i.item_code === r.item_code)?.rate); return r.qty + r.bonus_qty > 0 ? money((r.qty * rate) / (r.qty + r.bonus_qty)) : "—"; } },
                    { label: "", show: (r) => <button type="button" className="btn-icon btn-ghost" aria-label={t("حذف", "Remove", "Entfernen")} onClick={() => setLines(lines.filter((l) => l !== r))}><X size={14} /></button> },
                  ]} />
                  <button type="button" className="btn-primary" disabled={act.busy} onClick={async () => {
                    if (await act.run(() => backofficeApi.receivePoScan(erpConfig, order.name, erpConfig.warehouse || "", lines), (d) => t(`تم الاستلام: ${d.purchase_receipt}`, `Received as ${d.purchase_receipt}`, `Eingang gebucht: ${d.purchase_receipt}`))) {
                      setLines([]);
                      void orders.reload();
                    }
                  }}>{t("تسجيل الاستلام وفاتورة المورد", "Record receipt and supplier invoice", "Wareneingang und Rechnung buchen")}</button>
                </>
              )}
            </>
          );
        }}
      </Loaded>
      <div className="card-nested stack-sm">
        <label className="btn btn-soft" style={{ cursor: "pointer", width: "fit-content" }}>
          <FileUp size={15} /> {t("قراءة فاتورة إلكترونية ألمانية (XRechnung / ZUGFeRD)", "Read a German e-invoice (XRechnung / ZUGFeRD)", "E-Rechnung einlesen (XRechnung / ZUGFeRD)")}
          <input type="file" accept=".xml,.pdf" style={{ display: "none" }} onChange={async (e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) setInvoice(await act.run(async () => backofficeApi.readSupplierInvoice(erpConfig, await fileBase64(file), file.name), t("تمت القراءة والأرشفة.", "Read and archived.", "Gelesen und archiviert.")));
          }} />
        </label>
        {invoice && <span className="ltr-num">{invoice.invoice_id} · {invoice.supplier} · {invoice.issue_date} · {money(invoice.total)} {invoice.currency}</span>}
      </div>
    </div>
  );
}

function Suppliers({ lang, erpConfig, currency, suppliers, reloadSuppliers }: Screen) {
  const t = translator(lang);
  const act = useAction(lang);
  const [edit, setEdit] = useState<Row | null>(null);
  const [ledgerOf, setLedgerOf] = useState("");
  return (
    <div className="stack-md">
      {act.banner}
      <Form
        key={edit?.name || "new"}
        busy={act.busy}
        initial={edit || {}}
        button={edit ? t("حفظ المورد", "Save supplier", "Lieferant speichern") : t("إضافة مورد", "Add supplier", "Lieferant anlegen")}
        fields={[
          { name: "supplier_name", label: t("الاسم", "Name", "Name"), required: true },
          { name: "mobile_no", label: t("واتساب", "WhatsApp", "WhatsApp"), type: "tel" },
          { name: "email_id", label: "Email", type: "email" },
          { name: "payment_terms", label: t("شروط الدفع (كما في النظام الخلفي)", "Payment terms (as in the back office)", "Zahlungsbedingungen (wie im Backoffice)") },
          { name: "pharmacy_discount_pct", label: t("الخصم %", "Discount %", "Rabatt %"), type: "number", min: 0, max: 99.9 },
          { name: "bonus_buy_qty", label: t("بونص: لكل", "Bonus: for every", "Bonus: je"), type: "number", min: 0, step: "1" },
          { name: "bonus_free_qty", label: t("مجاناً", "get free", "gratis"), type: "number", min: 0, step: "1" },
          { name: "distributor_code", label: t("كود الموزع", "Distributor code", "Großhändler-Code") },
          { name: "distributor_account_no", label: t("رقم حسابنا لديه", "Our account number there", "Unsere Kundennummer") },
        ]}
        onSubmit={async (v) => {
          const ok = await act.run(() => backofficeApi.saveSupplier(erpConfig, v.supplier_name, v, edit?.name), t("تم حفظ المورد.", "Supplier saved.", "Lieferant gespeichert."));
          if (ok) {
            setEdit(null);
            reloadSuppliers();
          }
          return Boolean(ok);
        }}
      >
        {edit && <button type="button" className="btn-ghost" onClick={() => setEdit(null)}>{t("إلغاء", "Cancel", "Abbrechen")}</button>}
      </Form>
      {ledgerOf && <Ledger key={ledgerOf} lang={lang} erpConfig={erpConfig} supplier={ledgerOf} onClose={() => setLedgerOf("")} />}
      <Table lang={lang} rows={suppliers} columns={[
        { label: t("المورد", "Supplier", "Lieferant"), show: (s) => <>{s.supplier_name}<div className="t-caption ltr-num">{s.mobile_no}</div></> },
        { label: t("الشروط", "Terms", "Konditionen"), show: (s) => [s.payment_terms, num(s.pharmacy_discount_pct) ? `${s.pharmacy_discount_pct}%` : "", num(s.bonus_buy_qty) ? `${s.bonus_buy_qty}+${s.bonus_free_qty}` : ""].filter(Boolean).join(" · ") || "—" },
        { label: `${t("الرصيد", "We owe", "Offen")} (${currency})`, number: true, show: (s) => money(s.balance) },
        { label: t("متأخر", "Overdue", "Überfällig"), number: true, show: (s) => money(s.overdue) },
        { label: "", show: (s) => <div className="row-inline"><button type="button" className="btn-soft btn-sm" onClick={() => setEdit(s)}>{t("تعديل", "Edit", "Bearbeiten")}</button><button type="button" className="btn-soft btn-sm" onClick={() => setLedgerOf(s.name)}>{t("كشف الحساب", "Ledger", "Kontoauszug")}</button></div> },
      ]} />
    </div>
  );
}

function Ledger({ lang, erpConfig, supplier, onClose }: { lang: Language; erpConfig: SyncConfig; supplier: string; onClose: () => void }) {
  const t = translator(lang);
  const ledger = useLoad(() => backofficeApi.getSupplierLedger(erpConfig, supplier), [supplier]);
  return (
    <div className="card-nested stack-sm">
      <div className="row-between"><strong>{t("كشف حساب", "Ledger", "Kontoauszug")}: {supplier}</strong><button type="button" className="btn-ghost btn-sm" onClick={onClose}>{t("إغلاق", "Close", "Schließen")}</button></div>
      <Loaded lang={lang} of={ledger}>
        {(rows) => <Table lang={lang} rows={rows} columns={[
          { label: t("التاريخ", "Date", "Datum"), show: (r) => r.day },
          { label: t("المستند", "Document", "Beleg"), show: (r) => r.document },
          { label: t("مشتريات", "Bought", "Einkauf"), number: true, show: (r) => money(r.bought) },
          { label: t("مدفوع", "Paid", "Bezahlt"), number: true, show: (r) => money(r.paid) },
          { label: t("الرصيد", "Balance", "Saldo"), number: true, show: (r) => money(r.balance) },
        ]} />}
      </Loaded>
    </div>
  );
}

function Compare({ lang, erpConfig, currency, suppliers }: Screen) {
  const t = translator(lang);
  const act = useAction(lang);
  const [item, setItem] = useState("");
  const [rows, setRows] = useState<Row[] | null>(null);
  const load = async (code: string) => setRows((await act.run(() => backofficeApi.compareSupplierPrices(erpConfig, code), "")) as Row[] | null);
  return (
    <div className="stack-md">
      {act.banner}
      <form className="row-inline" onSubmit={(e) => { e.preventDefault(); void load(item.trim()); }}>
        <input aria-label={t("كود الصنف", "Item code", "Artikelcode")} placeholder={t("كود الصنف", "Item code", "Artikelcode")} list="office-items" value={item} required onChange={(e) => { setItem(e.target.value); setRows(null); }} />
        <button type="submit" className="btn-primary" disabled={act.busy}>{t("مقارنة", "Compare", "Vergleichen")}</button>
      </form>
      {rows && (
        <>
          <Table lang={lang} rows={rows} empty={t("لا توجد أسعار موردين لهذا الصنف.", "No supplier price for this item yet.", "Noch keine Lieferantenpreise.")} columns={[
            { label: t("المورد", "Supplier", "Lieferant"), show: (r) => r.supplier },
            ...Object.keys(rows[0] || {}).filter((k) => typeof rows[0][k] === "number").map((k) => ({ label: k.replace(/_/g, " "), number: true, show: (r: Row) => money(r[k]) })),
          ]} />
          <Form
            busy={act.busy}
            button={t("حفظ سعر مورد", "Save supplier price", "Preis speichern")}
            fields={[
              { name: "supplier", label: t("المورد", "Supplier", "Lieferant"), required: true, options: choices(suppliers) },
              { name: "rate", label: `${t("السعر", "Price", "Preis")} (${currency})`, type: "number", min: 0.01, required: true },
            ]}
            onSubmit={async (v) => {
              const ok = await act.run(() => backofficeApi.saveSupplierPrice(erpConfig, v.supplier, item.trim(), v.rate), t("تم حفظ السعر.", "Price saved.", "Preis gespeichert."));
              if (ok) setRows(((await backofficeApi.compareSupplierPrices(erpConfig, item.trim())).data as Row[]) || null);
              return Boolean(ok);
            }}
          />
        </>
      )}
    </div>
  );
}

function Returns({ lang, erpConfig, suppliers, catalog }: Screen) {
  const t = translator(lang);
  const act = useAction(lang);
  const batches = catalog.flatMap((i) => i.batches.map((b) => [`${i.itemCode}|${b.batchNo}`, `${lang === "ar" ? i.brandNameAr : i.brandNameEn} · ${b.batchNo} · ${b.expiryDate} (${b.qtyInSmallestUnit})`] as [string, string]));
  return (
    <div className="stack-md">
      {act.banner}
      <Form
        busy={act.busy}
        button={t("إنشاء مسودة المرتجع", "Create draft return", "Retourenentwurf erstellen")}
        fields={[
          { name: "batch", label: t("الصنف والتشغيلة", "Item and batch", "Artikel und Charge"), required: true, options: batches },
          { name: "qty", label: t("الكمية", "Quantity", "Menge"), type: "number", min: 1, required: true },
          { name: "supplier", label: t("المورد (فارغ = من اشتريت منه)", "Supplier (empty = who it came from)", "Lieferant (leer = Herkunft)"), options: choices(suppliers) },
        ]}
        onSubmit={async (v) => {
          const [code, batch] = v.batch.split("|");
          // The credit note is made from this return, at the price that was really paid.
          return Boolean(await act.run(() => backofficeApi.createSupplierReturn(erpConfig, erpConfig.warehouse || "", code, batch, num(v.qty), v.supplier || undefined), (d) => t(`المرتجع ${d.purchase_receipt} جاهز للمراجعة في النظام الخلفي.`, `Return ${d.purchase_receipt} is ready for review in the back office.`, `Retoure ${d.purchase_receipt} liegt im Backoffice zur Prüfung.`)));
        }}
      />
    </div>
  );
}
