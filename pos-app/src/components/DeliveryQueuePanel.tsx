import React, { useState } from "react";
import { CheckCircle2, FileText, Plus, Printer, Truck, Undo2, X, XCircle } from "lucide-react";
import { DeliverySettings, isOpenOrder, orderTotal } from "../lib/delivery";
import { tr } from "../lib/i18n";
import type { Approval } from "../lib/approval";
import { localDateTime } from "../lib/localTime";
import { CustomerProfile, DeliveryOrderItem, Language, PaymentSplit, PharmacyItem } from "../types/pharmacy";
import { SyncConfig } from "../lib/sync";
import { DeliveryOffice, OrderRouting } from "./DeliveryOffice";
import { ApproverOption, PinKeypadDialog } from "./PinKeypadDialog";

type Outcome = Promise<string | null>;

interface Props {
  lang: Language;
  orders: DeliveryOrderItem[];
  catalog: PharmacyItem[];
  customers: CustomerProfile[];
  settings: DeliverySettings;
  currency: string;
  erpConfig: SyncConfig;
  canManage: boolean;
  onRefreshCatalog: () => void;
  staffLabel: (user: string) => string;
  activeUser: string;
  activeRoleIsPharmacist: boolean;
  pharmacistApprovers: ApproverOption[];
  verifyApproverPin: (approverName: string, pin: string, order: DeliveryOrderItem, reference: string) => Promise<{ ok: boolean; approval?: Approval; error?: string }>;
  /** Each resolves to why it could not be done, or null. */
  onSave: (order: DeliveryOrderItem) => Outcome;
  onApproveRx: (order: DeliveryOrderItem, reference: string, approval: Approval) => Outcome;
  onDispatch: (order: DeliveryOrderItem, driver: string) => Outcome;
  onCameBack: (order: DeliveryOrderItem) => Outcome;
  onDelivered: (order: DeliveryOrderItem, method: PaymentSplit["method"], receivedBy: string) => Outcome;
  onPrint: (order: DeliveryOrderItem) => void;
}

const CHANNELS: DeliveryOrderItem["channel"][] = ["Phone", "WhatsApp", "Customer App", "Web Widget"];
const METHODS: PaymentSplit["method"][] = ["Cash", "Card", "Vodafone Cash", "InstaPay"];
const CLOSED_SHOWN = 20;

const columns: React.CSSProperties = {
  display: "grid",
  gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
  gap: 12,
};

interface DraftLine {
  itemCode: string;
  qty: string;
  unit: "pack" | "unit";
}

/** Orders from every channel: take, check the prescription, send with a driver, record payment (DEL-01..03, §12.9). */
export function DeliveryQueuePanel(props: Props) {
  const { lang, orders, catalog, customers, settings, staffLabel, activeUser, activeRoleIsPharmacist } = props;
  const t = (ar: string, en: string, de: string) => tr(lang, ar, en, de);
  const nameOf = (i: PharmacyItem) => (lang === "ar" ? i.brandNameAr : i.brandNameEn);

  const emptyDraft = () => ({
    channel: "Phone" as DeliveryOrderItem["channel"],
    customerName: "",
    phone: "",
    address: "",
    note: "",
    fee: String(settings.fee),
    lines: [] as DraftLine[],
  });
  const [draft, setDraft] = useState<ReturnType<typeof emptyDraft> | null>(null);
  const [itemQuery, setItemQuery] = useState("");
  const [draftError, setDraftError] = useState<string | null>(null);
  /** What is typed on each order's card, by order and field. */
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [confirmCancel, setConfirmCancel] = useState<string | null>(null);
  const [pinFor, setPinFor] = useState<{ order: DeliveryOrderItem; mode: "approve" | "reject" } | null>(null);
  const [feedback, setFeedback] = useState<{ id: string; ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const value = (o: DeliveryOrderItem, field: string, fallback = "") => typed[`${o.id}:${field}`] ?? fallback;
  const type = (o: DeliveryOrderItem, field: string, v: string) => setTyped((prev) => ({ ...prev, [`${o.id}:${field}`]: v }));

  async function run(order: DeliveryOrderItem, action: Outcome, done: string) {
    setBusy(true);
    const problem = await action;
    setBusy(false);
    setConfirmCancel(null);
    setFeedback({ id: order.id, ok: !problem, text: problem || done });
  }

  function decideRx(order: DeliveryOrderItem, mode: "approve" | "reject", pharmacist: string, approval?: Approval) {
    if (mode === "approve") {
      if (!approval) return;
      void run(order, props.onApproveRx(order, value(order, "rx", order.prescriptionRef), approval), t("تم اعتماد الوصفة.", "Prescription approved.", "Rezept freigegeben."));
    } else {
      void run(
        order,
        props.onSave({ ...order, status: "Cancelled", cancelReason: `Prescription rejected by ${staffLabel(pharmacist)}` }),
        t("تم رفض الوصفة وإلغاء الطلب.", "Prescription rejected and order cancelled.", "Rezept abgelehnt, Bestellung storniert.")
      );
    }
  }

  function askRx(order: DeliveryOrderItem, mode: "approve" | "reject") {
    // Approving always takes a PIN: it is what proves it to the back office.
    if (activeRoleIsPharmacist && mode === "reject") decideRx(order, mode, activeUser);
    else setPinFor({ order, mode });
  }

  const matches = itemQuery.trim()
    ? catalog
        .filter((i) => [i.brandNameAr, i.brandNameEn, i.genericName, i.gtin].some((v) => v.toLowerCase().includes(itemQuery.trim().toLowerCase())))
        .filter((i) => !draft?.lines.some((l) => l.itemCode === i.itemCode))
        .slice(0, 6)
    : [];

  async function saveDraft() {
    if (!draft) return;
    const phone = draft.phone.replace(/[\s-]/g, "");
    const fee = Number(draft.fee || 0);
    const items = draft.lines.map((l) => {
      const item = catalog.find((i) => i.itemCode === l.itemCode)!;
      return { item, units: Number(l.qty) * (l.unit === "pack" ? Math.max(1, item.unitsPerPack) : 1) };
    });
    const problem = !draft.customerName.trim() || !draft.address.trim()
      ? t("أدخل اسم العميل والعنوان.", "Enter the customer's name and address.", "Name und Adresse eingeben.")
      : !/^\+?\d{8,15}$/.test(phone)
        ? t("أدخل رقم هاتف صحيح.", "Enter a valid phone number.", "Gültige Telefonnummer eingeben.")
        : items.length === 0
          ? t("أضف صنفاً واحداً على الأقل.", "Add at least one item.", "Mindestens einen Artikel hinzufügen.")
          : items.some((i) => !Number.isInteger(i.units) || i.units < 1)
            ? t("أدخل كمية صحيحة لكل صنف.", "Enter a whole quantity for every item.", "Für jeden Artikel eine ganze Menge eingeben.")
            : !(fee >= 0)
              ? t("رسوم التوصيل غير صحيحة.", "The delivery fee isn't valid.", "Liefergebühr ungültig.")
              : null;
    if (problem) {
      setDraftError(problem);
      return;
    }
    const hasRx = items.some((i) => i.item.isRxOnly);
    const order: DeliveryOrderItem = {
      id: `DEL-T${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      channel: draft.channel,
      customerName: draft.customerName.trim(),
      phone,
      address: draft.address.trim(),
      note: draft.note.trim() || undefined,
      items: items.map((i) => ({ itemCode: i.item.itemCode, units: i.units })),
      hasRx,
      deliveryFee: fee,
      createdAt: new Date().toISOString(),
      status: hasRx ? "Rx Review" : "Confirmed",
      syncStatus: "queued",
    };
    setBusy(true);
    const failed = await props.onSave(order);
    setBusy(false);
    setDraftError(failed);
    if (failed) return;
    setDraft(null);
    setItemQuery("");
    setFeedback({ id: order.id, ok: true, text: t("تم حفظ الطلب.", "Order saved.", "Bestellung gespeichert.") });
  }

  const statuses: Record<DeliveryOrderItem["status"], { tone: string; icon: React.ReactNode; label: string }> = {
    New: { tone: "info", icon: <Plus size={12} />, label: t("جديد", "New", "Neu") },
    "Rx Review": { tone: "clinical", icon: <FileText size={12} />, label: t("مراجعة الوصفة", "Prescription check", "Rezeptprüfung") },
    Confirmed: { tone: "info", icon: <CheckCircle2 size={12} />, label: t("جاهز للإرسال", "Ready to send", "Versandbereit") },
    "Out for Delivery": { tone: "warning", icon: <Truck size={12} />, label: t("خرج للتوصيل", "Out for delivery", "In Zustellung") },
    Delivered: { tone: "success", icon: <CheckCircle2 size={12} />, label: t("تم التسليم", "Delivered", "Zugestellt") },
    Cancelled: { tone: "danger", icon: <XCircle size={12} />, label: t("ملغي", "Cancelled", "Storniert") },
  };

  const closed = orders.filter((o) => !isOpenOrder(o)).sort((a, b) => b.createdAt.localeCompare(a.createdAt));
  const shown = [...orders.filter(isOpenOrder), ...closed.slice(0, CLOSED_SHOWN)];

  const field = (id: string, label: string, input: React.ReactNode) => (
    <div className="stack-sm">
      <label className="field-label" htmlFor={id}>{label}</label>
      {input}
    </div>
  );

  function card(o: DeliveryOrderItem) {
    const status = statuses[o.status];
    const total = o.codAmount ?? orderTotal(o, catalog, settings.fee_vat_rate);
    const driver = settings.drivers.find((d) => d.name === o.driver)?.full_name || o.driver;
    const chosenDriver = value(o, "driver", settings.drivers[0]?.name);
    return (
      <div key={o.id} className="card-nested stack-sm" style={o.status === "Rx Review" ? { borderInlineStart: "4px solid var(--clinical-solid)" } : undefined}>
        <div className="row-between">
          <div className="row-inline">
            <span className="code-chip">{o.id}</span>
            <span className="badge badge-neutral">{o.channel}</span>
            <span className={`badge badge-${status.tone}`}>{status.icon}{status.label}</span>
            {o.syncStatus === "queued" && <span className="badge badge-warning">{t("لم يُرسل بعد", "Not sent yet", "Nicht gesendet")}</span>}
          </div>
          <strong className="t-h3 ltr-num">
            {total.toFixed(2)} <span className="currency-unit">{props.currency}</span>
          </strong>
        </div>

        <div className="t-label">
          {o.customerName} · <bdi className="ltr-num">{o.phone}</bdi> · {o.address}
        </div>
        {o.note && <div className="t-caption">{o.note}</div>}
        <ul className="t-caption" style={{ margin: 0, paddingInlineStart: 18 }}>
          {o.items.map((i, n) => {
            const item = catalog.find((c) => c.itemCode === i.itemCode);
            return (
              <li key={n}>
                <span className="ltr-num">{i.units}</span> {item ? (lang === "ar" ? item.unitLabelAr : item.unitLabelEn) : ""} · {item ? nameOf(item) : i.itemCode}
                {i.batchNo && <span className="ltr-num"> · B# {i.batchNo}</span>}
              </li>
            );
          })}
          {o.deliveryFee > 0 && <li>{t("رسوم التوصيل", "Delivery fee", "Liefergebühr")} <span className="ltr-num">{o.deliveryFee.toFixed(2)}</span></li>}
        </ul>

        {(o.rxVerifiedBy || driver || o.receivedBy || o.deliveredAt || o.cancelReason) && (
          <div className="row-inline">
            {o.rxVerifiedBy && <span className="badge badge-success">{t("اعتمد الوصفة", "Prescription approved by", "Rezept freigegeben von")}: {staffLabel(o.rxVerifiedBy)}</span>}
            {driver && <span className="badge badge-info"><Truck size={12} />{driver}</span>}
            {o.receivedBy && <span className="badge badge-neutral">{t("استلمه", "Received by", "Empfangen von")}: {o.receivedBy}</span>}
            {o.deliveredAt && <span className="t-caption ltr-num">{localDateTime(o.deliveredAt)}</span>}
            {o.cancelReason && <span className="badge badge-danger">{o.cancelReason}</span>}
          </div>
        )}

        {o.changedElsewhere && (
          <div className="banner banner-warning" role="status">
            {t("تغيّر هذا الطلب في مكان آخر، فلم يُحفظ آخر تعديل من هنا.", "This order was changed somewhere else, so your last change was not kept.", "Diese Bestellung wurde anderswo geändert; Ihre letzte Änderung wurde nicht übernommen.")}
          </div>
        )}
        {o.syncNote && (
          <div className="banner banner-danger" role="alert">
            {t("رفض النظام الخلفي التعديل: ", "The back office refused this change: ", "Backoffice hat abgelehnt: ")}{o.syncNote}
          </div>
        )}
        {feedback?.id === o.id && !(feedback.ok && o.changedElsewhere) && (
          <div className={`banner banner-${feedback.ok ? "success" : "danger"}`} role="status">{feedback.text}</div>
        )}

        {o.status === "Rx Review" && (
          <>
            {o.hasScan && <span className="t-caption">{t("صورة الوصفة مرفقة بالطلب في النظام الخلفي.", "The prescription photo is on the order in the back office.", "Das Rezeptfoto liegt der Bestellung im Backoffice bei.")}</span>}
            <div className="row-inline" style={{ alignItems: "flex-end" }}>
              {field(`rx-${o.id}`, t("رقم الوصفة", "Prescription number", "Rezeptnummer"),
                <input id={`rx-${o.id}`} type="text" dir="ltr" placeholder="RX-T…" value={value(o, "rx", o.prescriptionRef)} onChange={(e) => type(o, "rx", e.target.value)} />)}
              <button type="button" className="btn-primary btn-sm" disabled={busy || !value(o, "rx", o.prescriptionRef).trim()} onClick={() => askRx(o, "approve")}>
                <CheckCircle2 size={15} />{t("اعتماد الوصفة", "Approve prescription", "Rezept freigeben")}
              </button>
              <button type="button" className="btn-danger btn-sm" disabled={busy} onClick={() => askRx(o, "reject")}>
                <XCircle size={15} />{t("رفض", "Reject", "Ablehnen")}
              </button>
            </div>
            <span className="t-caption">{t("يسجل الصيدلي الوصفة أولاً في شاشة الوصفات.", "A pharmacist records the prescription under Prescriptions first.", "Das Rezept wird zuerst unter Rezepte erfasst.")}</span>
          </>
        )}

        {(o.status === "New" || o.status === "Confirmed") && (
          <div className="row-inline" style={{ alignItems: "flex-end" }}>
            {settings.drivers.length > 0 ? (
              <>
                {field(`driver-${o.id}`, t("السائق", "Driver", "Fahrer"),
                  <select id={`driver-${o.id}`} value={chosenDriver} onChange={(e) => type(o, "driver", e.target.value)}>
                    {settings.drivers.map((d) => <option key={d.name} value={d.name}>{d.full_name}</option>)}
                  </select>)}
                <button type="button" className="btn-primary btn-sm" disabled={busy || o.items.length === 0} onClick={() => void run(o, props.onDispatch(o, chosenDriver), t("خرج الطلب مع السائق وحُجز المخزون.", "Order sent out. Its stock is set aside.", "Bestellung unterwegs, Bestand reserviert."))}>
                  <Truck size={15} />{t("إرسال", "Send out", "Losschicken")}
                </button>
              </>
            ) : (
              <span className="t-caption">{t("لا يوجد سائقون. أضف مستخدماً بدور Delivery Driver في النظام الخلفي.", "No drivers yet. Add a user with the Delivery Driver role in the back office.", "Keine Fahrer. Im Backoffice einen Benutzer mit der Rolle Delivery Driver anlegen.")}</span>
            )}
          </div>
        )}

        {o.status === "Out for Delivery" && (
          <div className="row-inline" style={{ alignItems: "flex-end" }}>
            {o.paidOnline ? <span className="badge badge-success">{t("مدفوع أونلاين: لا تحصيل", "Paid online: collect nothing", "Online bezahlt: nichts kassieren")}</span> : field(`method-${o.id}`, t("طريقة الدفع", "Paid by", "Bezahlt mit"),
              <select id={`method-${o.id}`} value={value(o, "method", "Cash")} onChange={(e) => type(o, "method", e.target.value)}>
                {METHODS.map((m) => <option key={m} value={m}>{m}</option>)}
              </select>)}
            {field(`got-${o.id}`, t("اسم المستلم", "Received by", "Empfangen von"),
              <input id={`got-${o.id}`} type="text" value={value(o, "got")} placeholder={o.customerName} onChange={(e) => type(o, "got", e.target.value)} />)}
            <button type="button" className="btn-primary btn-sm" disabled={busy} onClick={() => void run(o, props.onDelivered(o, value(o, "method", "Cash") as PaymentSplit["method"], value(o, "got", o.customerName) || o.customerName), t("تم التسليم وتسجيل البيع.", "Delivered, and the sale is recorded.", "Zugestellt, Verkauf erfasst."))}>
              <CheckCircle2 size={15} />{t("تم التسليم والدفع", "Delivered and paid", "Zugestellt und bezahlt")}
            </button>
            <button type="button" className="btn-surface btn-sm" disabled={busy} onClick={() => void run(o, props.onCameBack(o), t("عادت الأصناف إلى الرف.", "The items are back on the shelf.", "Artikel zurück im Regal."))}>
              <Undo2 size={15} />{t("لم يُسلّم وعاد", "Came back", "Zurückgekommen")}
            </button>
          </div>
        )}

        {(o.status === "New" || o.status === "Confirmed") && o.syncStatus !== "queued" && (
          <OrderRouting lang={lang} erpConfig={props.erpConfig} order={o.id} onDone={props.onRefreshCatalog} />
        )}

        {isOpenOrder(o) && (
          <div className="row-inline">
            <button type="button" className="btn-ghost btn-sm" onClick={() => props.onPrint(o)}>
              <Printer size={15} />{t("طباعة ورقة التوصيل", "Print delivery slip", "Lieferschein drucken")}
            </button>
            {o.status !== "Out for Delivery" && (
              <button
                type="button"
                className={confirmCancel === o.id ? "btn-danger btn-sm" : "btn-ghost btn-sm"}
                disabled={busy}
                onClick={() =>
                  confirmCancel === o.id
                    ? void run(o, props.onSave({ ...o, status: "Cancelled", cancelReason: `Cancelled by ${staffLabel(activeUser)}` }), t("تم إلغاء الطلب.", "Order cancelled.", "Bestellung storniert."))
                    : setConfirmCancel(o.id)
                }
              >
                <X size={15} />{confirmCancel === o.id ? t("تأكيد الإلغاء", "Confirm cancel", "Stornierung bestätigen") : t("إلغاء الطلب", "Cancel order", "Stornieren")}
              </button>
            )}
          </div>
        )}
      </div>
    );
  }

  return (
    <section className="card" data-density="comfortable">
      <div className="card-head">
        <div>
          <h2 className="t-h2">{t("الطلبات والتوصيل", "Orders and delivery", "Bestellungen und Lieferung")}</h2>
          <span className="t-caption">
            {t("يُحجز المخزون عند خروج الطلب، ويُسجل البيع عند التسليم والدفع.", "Stock is set aside when an order leaves. The sale is recorded when it is delivered and paid.", "Bestand wird beim Versand reserviert, der Verkauf bei Zustellung und Zahlung erfasst.")}
          </span>
        </div>
        {!draft && (
          <button type="button" className="btn-primary btn-sm" onClick={() => { setDraft(emptyDraft()); setDraftError(null); }}>
            <Plus size={15} />{t("طلب جديد", "New order", "Neue Bestellung")}
          </button>
        )}
      </div>

      {draft && (
        <div className="card-nested stack-md">
          <div style={columns}>
            {field("del-phone", t("الهاتف", "Phone", "Telefon"),
              <input id="del-phone" type="tel" dir="ltr" value={draft.phone} onChange={(e) => {
                const known = customers.find((c) => c.phone === e.target.value.trim());
                const last = [...orders].reverse().find((o) => o.phone === e.target.value.trim());
                setDraft({ ...draft, phone: e.target.value, customerName: known?.name || last?.customerName || draft.customerName, address: draft.address || last?.address || "" });
              }} />)}
            {field("del-name", t("اسم العميل", "Customer name", "Name"),
              <input id="del-name" type="text" value={draft.customerName} onChange={(e) => setDraft({ ...draft, customerName: e.target.value })} />)}
            {field("del-channel", t("مصدر الطلب", "Ordered by", "Bestellt über"),
              <select id="del-channel" value={draft.channel} onChange={(e) => setDraft({ ...draft, channel: e.target.value as DeliveryOrderItem["channel"] })}>
                {CHANNELS.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>)}
            {field("del-fee", `${t("رسوم التوصيل", "Delivery fee", "Liefergebühr")} (${props.currency})`,
              <input id="del-fee" type="number" min={0} value={draft.fee} onChange={(e) => setDraft({ ...draft, fee: e.target.value })} />)}
          </div>
          {field("del-address", t("العنوان", "Address", "Adresse"),
            <input id="del-address" type="text" value={draft.address} onChange={(e) => setDraft({ ...draft, address: e.target.value })} />)}
          {field("del-note", t("ملاحظة (اختياري)", "Note (optional)", "Notiz (optional)"),
            <input id="del-note" type="text" value={draft.note} onChange={(e) => setDraft({ ...draft, note: e.target.value })} />)}

          {draft.lines.map((l, n) => {
            const item = catalog.find((i) => i.itemCode === l.itemCode);
            if (!item) return null;
            const change = (over: Partial<DraftLine>) => setDraft({ ...draft, lines: draft.lines.map((x, m) => (m === n ? { ...x, ...over } : x)) });
            return (
              <div key={l.itemCode} className="row-between">
                <span className="t-label">{nameOf(item)} {item.isRxOnly && <span className="badge badge-clinical">Rx</span>}</span>
                <div className="row-inline">
                  <input type="number" min={1} className="qty-box ltr-num" aria-label={t("الكمية", "Quantity", "Menge")} value={l.qty} onChange={(e) => change({ qty: e.target.value })} />
                  {item.unitsPerPack > 1 && (
                    <select aria-label={t("الوحدة", "Unit", "Einheit")} value={l.unit} onChange={(e) => change({ unit: e.target.value as DraftLine["unit"] })}>
                      <option value="pack">{t("علبة", "Pack", "Packung")}</option>
                      <option value="unit">{lang === "ar" ? item.unitLabelAr : item.unitLabelEn}</option>
                    </select>
                  )}
                  <button type="button" className="btn-icon btn-ghost" aria-label={t("حذف", "Remove", "Entfernen")} onClick={() => setDraft({ ...draft, lines: draft.lines.filter((_, m) => m !== n) })}>
                    <X size={16} />
                  </button>
                </div>
              </div>
            );
          })}
          {field("del-item", t("إضافة صنف", "Add an item", "Artikel hinzufügen"),
            <input id="del-item" type="search" value={itemQuery} placeholder={t("اسم الصنف أو الباركود", "Item name or barcode", "Artikelname oder Barcode")} onChange={(e) => setItemQuery(e.target.value)} />)}
          {matches.length > 0 && (
            <div className="row-inline">
              {matches.map((i) =>
                i.controlledSchedule !== "None" ? (
                  <span key={i.itemCode} className="t-caption">{nameOf(i)}: {t("يُسلم في الصيدلية فقط", "pharmacy pickup only", "nur in der Apotheke")}</span>
                ) : (
                  <button key={i.itemCode} type="button" className="btn-soft btn-sm" onClick={() => {
                    setDraft({ ...draft, lines: [...draft.lines, { itemCode: i.itemCode, qty: "1", unit: "pack" }] });
                    setItemQuery("");
                  }}>
                    <Plus size={14} />{nameOf(i)}
                  </button>
                )
              )}
            </div>
          )}

          {draftError && <div className="banner banner-danger" role="alert">{draftError}</div>}
          <div className="row-inline">
            <button type="button" className="btn-primary" disabled={busy} onClick={() => void saveDraft()}>{t("حفظ الطلب", "Save order", "Bestellung speichern")}</button>
            <button type="button" className="btn-ghost" onClick={() => setDraft(null)}>{t("إغلاق", "Discard", "Verwerfen")}</button>
          </div>
        </div>
      )}

      <div className="stack-md">
        {shown.length === 0 && !draft && <span className="t-caption">{t("لا توجد طلبات.", "No orders yet.", "Keine Bestellungen.")}</span>}
        {shown.map(card)}
      </div>

      {props.canManage && <DeliveryOffice lang={lang} currency={props.currency} erpConfig={props.erpConfig} />}

      {pinFor && (
        <PinKeypadDialog
          lang={lang}
          title={t("يلزم اعتماد صيدلي", "Pharmacist approval needed", "Apotheker-Freigabe erforderlich")}
          reasonLine={t(`وصفة الطلب ${pinFor.order.id}`, `Prescription for order ${pinFor.order.id}`, `Rezept für Bestellung ${pinFor.order.id}`)}
          detailLine={t("لا يمكن للكاشير اعتماد الوصفات.", "Cashiers cannot approve prescriptions.", "Kassierer dürfen keine Rezepte freigeben.")}
          approvers={props.pharmacistApprovers}
          onVerify={async (approver, pin) => {
            const res = await props.verifyApproverPin(approver, pin, pinFor.order, value(pinFor.order, "rx", pinFor.order.prescriptionRef));
            if (!res.ok) return { ok: false, error: res.error };
            decideRx(pinFor.order, pinFor.mode, approver, res.approval);
            setPinFor(null);
            return { ok: true };
          }}
          onClose={() => setPinFor(null)}
        />
      )}
    </section>
  );
}
