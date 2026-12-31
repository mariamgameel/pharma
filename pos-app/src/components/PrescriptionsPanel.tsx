import React, { useState } from "react";
import { CheckCircle2, FileText, Plus, Printer, Search, ShoppingCart, X } from "lucide-react";
import { localDateIso } from "../lib/localTime";
import { tr } from "../lib/i18n";
import { newPrescriptionId, prescriptionLines, readScan } from "../lib/prescriptions";
import { buildRxLabelsHtml, buildRxLabelsZpl } from "../lib/rxLabels";
import { CustomerProfile, Language, OfflineSaleRecord, PharmacyInfo, PharmacyItem, PrescriptionRecord } from "../types/pharmacy";
import { ApproverOption, PinKeypadDialog } from "./PinKeypadDialog";

interface Props {
  lang: Language;
  catalog: PharmacyItem[];
  customers: CustomerProfile[];
  sales: OfflineSaleRecord[];
  prescriptions: PrescriptionRecord[];
  pharmacyInfo?: PharmacyInfo | null;
  recordedBy: string;
  pharmacistApprovers: ApproverOption[];
  verifyApproverPin: (approverName: string, pin: string) => Promise<{ ok: boolean; label?: string; error?: string }>;
  /** False when the device could not store it. */
  onSave: (rx: PrescriptionRecord) => Promise<boolean>;
  /** Returns a message when nothing was found or the lookup failed. */
  onFindInBackOffice: (reference: string, approver: string, pin: string) => Promise<string | null>;
  onDispense: (rx: PrescriptionRecord) => void;
}

interface DraftLine {
  key: number;
  itemCode: string;
  qty: string;
  unit: "pack" | "unit";
  doseAr: string;
  doseEn: string;
  warnings: string;
}

const emptyLine = (key: number): DraftLine => ({ key, itemCode: "", qty: "1", unit: "pack", doseAr: "", doseEn: "", warnings: "" });
const emptyDraft = () => ({
  patientName: "",
  patientPhone: "",
  patientNationalId: "",
  prescriberName: "",
  prescriberLicenseNo: "",
  date: localDateIso(),
  scan: undefined as string | undefined,
  scanName: "",
  lines: [emptyLine(1)],
});

const MAX_SCAN_BYTES = 5 * 1024 * 1024;
const ALLOWED_SCAN_DATA_PREFIXES = [
  "data:image/jpeg;base64,",
  "data:image/png;base64,",
  "data:image/webp;base64,",
  "data:application/pdf;base64,",
];

function isSafeScanDataUrl(scan: string | undefined): scan is string {
  return Boolean(scan && ALLOWED_SCAN_DATA_PREFIXES.some((prefix) => scan.startsWith(prefix)));
}

const twoColumns: React.CSSProperties = {
  display: "grid",
  gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))",
  gap: 12,
};

/** Prescriptions: record (RX-01), find, and dispense what is still owed (RX-02, RX-07). Health data: pharmacist only (ROLE-03). */
export function PrescriptionsPanel({
  lang,
  catalog,
  customers,
  sales,
  prescriptions,
  pharmacyInfo,
  recordedBy,
  pharmacistApprovers,
  verifyApproverPin,
  onSave,
  onFindInBackOffice,
  onDispense,
}: Props) {
  const t = (ar: string, en: string, de: string) => tr(lang, ar, en, de);
  const [draft, setDraft] = useState<ReturnType<typeof emptyDraft> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [query, setQuery] = useState("");
  const [askPin, setAskPin] = useState(false);
  const [busy, setBusy] = useState(false);

  const nameOf = (code: string) => {
    const item = catalog.find((i) => i.itemCode === code);
    return item ? (lang === "ar" ? item.brandNameAr : item.brandNameEn) : code;
  };
  const unitOf = (code: string) => {
    const item = catalog.find((i) => i.itemCode === code);
    return item ? (lang === "ar" ? item.unitLabelAr : item.unitLabelEn) : "";
  };

  const q = query.trim().toLowerCase();
  const shown = prescriptions.filter((r) =>
    [r.id, r.serverName, r.patientName, r.patientPhone].some((v) => v?.toLowerCase().includes(q))
  );

  function patch(change: Partial<ReturnType<typeof emptyDraft>>) {
    setDraft((d) => d && { ...d, ...change });
  }
  function patchLine(key: number, change: Partial<DraftLine>) {
    setDraft((d) => d && { ...d, lines: d.lines.map((l) => (l.key === key ? { ...l, ...change } : l)) });
  }

  async function attach(file: File | undefined) {
    if (!file) return;
    setError(null);
    if (file.size > MAX_SCAN_BYTES) {
      setError(t("حجم الملف أكبر من 5 ميجابايت.", "The file is larger than 5 MB.", "Die Datei ist größer als 5 MB."));
      return;
    }
    try {
      patch({ scan: await readScan(file), scanName: file.name });
    } catch (e) {
      setError(
        (e as Error).message === "too_large"
          ? t("حجم الملف أكبر من 5 ميجابايت.", "The file is larger than 5 MB.", "Die Datei ist größer als 5 MB.")
          : t("تعذر قراءة الملف. استخدم صورة أو PDF.", "Couldn't read that file. Use a photo or a PDF.", "Datei nicht lesbar. Bitte Foto oder PDF verwenden.")
      );
    }
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!draft || busy) return;
    const phone = draft.patientPhone.trim();
    const nationalId = draft.patientNationalId.trim();
    const codes = draft.lines.map((l) => l.itemCode);
    const controlled = codes.some((c) => (catalog.find((i) => i.itemCode === c)?.controlledSchedule ?? "None") !== "None");
    const problem = !draft.patientName.trim() || !draft.prescriberName.trim()
      ? t("أدخل اسم المريض واسم الطبيب.", "Enter the patient's and the prescriber's names.", "Namen von Patient und Arzt eingeben.")
      : !/^\+?\d{8,15}$/.test(phone)
        ? t("أدخل رقم هاتف صحيح للمريض.", "Enter a valid phone number for the patient.", "Gültige Telefonnummer des Patienten eingeben.")
        : !draft.date || draft.date > localDateIso()
          ? t("تاريخ الوصفة لا يمكن أن يكون في المستقبل.", "The prescription date can't be in the future.", "Das Rezeptdatum darf nicht in der Zukunft liegen.")
          : draft.lines.some((l) => !l.itemCode || !Number.isInteger(Number(l.qty)) || Number(l.qty) < 1)
            ? t("اختر الدواء وكمية صحيحة لكل سطر.", "Choose a medicine and a whole quantity on every line.", "In jeder Zeile Arzneimittel und ganze Menge wählen.")
            : new Set(codes).size !== codes.length
              ? t("نفس الدواء مكرر. اجمع الكمية في سطر واحد.", "The same medicine is listed twice. Put it on one line.", "Ein Arzneimittel ist doppelt. Bitte in einer Zeile zusammenfassen.")
              : controlled && !nationalId
                ? t("دواء الجدول يحتاج الرقم القومي للمريض.", "A controlled drug needs the patient's national ID.", "Für BTM ist die Ausweisnummer des Patienten nötig.")
                : null;
    if (problem) {
      setError(problem);
      return;
    }
    setBusy(true);
    const rx: PrescriptionRecord = {
      id: newPrescriptionId(prescriptions),
      patientName: draft.patientName.trim(),
      patientPhone: phone,
      patientNationalId: nationalId || undefined,
      prescriberName: draft.prescriberName.trim(),
      prescriberLicenseNo: draft.prescriberLicenseNo.trim(),
      date: draft.date,
      items: draft.lines.map((l) => ({
        itemCode: l.itemCode,
        qty: Number(l.qty) * (l.unit === "pack" ? Math.max(1, catalog.find((i) => i.itemCode === l.itemCode)?.unitsPerPack || 1) : 1),
        dispensedBefore: 0,
        doseAr: l.doseAr.trim(),
        doseEn: l.doseEn.trim(),
        warnings: l.warnings.trim(),
      })),
      scan: draft.scan,
      recordedBy,
      createdAt: new Date().toISOString(),
      syncStatus: "queued",
    };
    const saved = await onSave(rx);
    setBusy(false);
    if (!saved) {
      setError(t("تعذر الحفظ على هذا الجهاز. تحقق من مساحة التخزين.", "Couldn't save on this device. Check storage space.", "Speichern fehlgeschlagen. Speicherplatz prüfen."));
      return;
    }
    setDraft(null);
    setError(null);
    setQuery("");
    setNotice({ ok: true, text: t(`تم حفظ الوصفة برقم ${rx.id}.`, `Prescription saved as ${rx.id}.`, `Rezept als ${rx.id} gespeichert.`) });
  }

  async function find(approver: string, pin: string) {
    setBusy(true);
    const problem = await onFindInBackOffice(query.trim(), approver, pin);
    setBusy(false);
    setNotice(problem ? { ok: false, text: problem } : { ok: true, text: t("تم تحديث الوصفة من النظام الخلفي.", "Prescription loaded from the back office.", "Rezept aus dem Backoffice geladen.") });
  }

  const field = (id: string, label: string, value: string, onChange: (v: string) => void, extra: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <div>
      <label htmlFor={id} className="field-label">{label}</label>
      <input id={id} type="text" style={{ width: "100%" }} value={value} onChange={(e) => onChange(e.target.value)} {...extra} />
    </div>
  );

  return (
    <div className="stack-lg" data-density="comfortable">
      <section className="card">
        <div className="card-head">
          <h2 className="t-h2">{draft ? t("وصفة جديدة", "New prescription", "Neues Rezept") : t("الوصفات الطبية", "Prescriptions", "Rezepte")}</h2>
          {!draft && (
            <button type="button" className="btn-primary" onClick={() => { setDraft(emptyDraft()); setNotice(null); setError(null); }}>
              <Plus size={16} />
              {t("وصفة جديدة", "New prescription", "Neues Rezept")}
            </button>
          )}
        </div>

        {notice && (
          <div className={`banner ${notice.ok ? "banner-success" : "banner-warning"}`} role="status">
            <span className="banner-content">
              {notice.ok && <CheckCircle2 size={18} />}
              {notice.text}
            </span>
          </div>
        )}

        {draft ? (
          <form className="stack-lg" onSubmit={(e) => void save(e)}>
            <div style={twoColumns}>
              {field("rx-phone", t("هاتف المريض *", "Patient phone *", "Telefon des Patienten *"), draft.patientPhone, (v) => {
                const known = customers.find((c) => c.phone === v.trim());
                patch({ patientPhone: v, ...(known ? { patientName: known.name } : {}) });
              }, { type: "tel", dir: "ltr", maxLength: 16 })}
              {field("rx-patient", t("اسم المريض *", "Patient name *", "Name des Patienten *"), draft.patientName, (v) => patch({ patientName: v }), { maxLength: 120 })}
              {field("rx-national-id", t("الرقم القومي (لأدوية الجدول)", "National ID (controlled drugs)", "Ausweisnummer (BTM)"), draft.patientNationalId, (v) => patch({ patientNationalId: v }), { dir: "ltr", maxLength: 30, autoComplete: "off" })}
              {field("rx-doctor", t("اسم الطبيب *", "Prescriber *", "Arzt *"), draft.prescriberName, (v) => patch({ prescriberName: v }), { maxLength: 120 })}
              {field("rx-license", t("رقم ترخيص الطبيب", "Prescriber licence no.", "Arztnummer"), draft.prescriberLicenseNo, (v) => patch({ prescriberLicenseNo: v }), { dir: "ltr", maxLength: 60 })}
              {field("rx-date", t("تاريخ الوصفة *", "Prescription date *", "Rezeptdatum *"), draft.date, (v) => patch({ date: v }), { type: "date", max: localDateIso() })}
            </div>

            <div className="stack-md">
              {draft.lines.map((l, idx) => (
                <div key={l.key} className="card-nested">
                  <div className="row-between">
                    <strong className="t-label">{t("دواء", "Medicine", "Arzneimittel")} {idx + 1}</strong>
                    {draft.lines.length > 1 && (
                      <button type="button" className="btn-icon btn-ghost btn-sm" aria-label={t(`حذف الدواء ${idx + 1}`, `Remove medicine ${idx + 1}`, `Arzneimittel ${idx + 1} entfernen`)} onClick={() => patch({ lines: draft.lines.filter((x) => x.key !== l.key) })}>
                        <X size={16} />
                      </button>
                    )}
                  </div>
                  <div style={twoColumns}>
                    <div>
                      <label htmlFor={`rx-item-${l.key}`} className="field-label">{t("الدواء *", "Medicine *", "Arzneimittel *")}</label>
                      <select id={`rx-item-${l.key}`} style={{ width: "100%" }} value={l.itemCode} onChange={(e) => patchLine(l.key, { itemCode: e.target.value })}>
                        <option value="">{t("اختر…", "Choose…", "Wählen…")}</option>
                        {catalog.map((i) => <option key={i.itemCode} value={i.itemCode}>{nameOf(i.itemCode)}</option>)}
                      </select>
                    </div>
                    <div>
                      <label htmlFor={`rx-qty-${l.key}`} className="field-label">{t("الكمية *", "Quantity *", "Menge *")}</label>
                      <div className="row-inline" style={{ flexWrap: "nowrap" }}>
                        <input id={`rx-qty-${l.key}`} type="number" min={1} step={1} className="qty-box ltr-num" value={l.qty} onChange={(e) => patchLine(l.key, { qty: e.target.value })} />
                        <select aria-label={t("الوحدة", "Unit", "Einheit")} value={l.unit} onChange={(e) => patchLine(l.key, { unit: e.target.value as DraftLine["unit"] })}>
                          <option value="pack">{t("علبة", "Pack", "Packung")}</option>
                          <option value="unit">{unitOf(l.itemCode) || t("وحدة", "Unit", "Einheit")}</option>
                        </select>
                      </div>
                    </div>
                    {field(`rx-dose-ar-${l.key}`, t("الجرعة بالعربية", "Dose (Arabic)", "Dosierung (Arabisch)"), l.doseAr, (v) => patchLine(l.key, { doseAr: v }), { dir: "rtl", maxLength: 140 })}
                    {field(`rx-dose-en-${l.key}`, t("الجرعة بالإنجليزية", "Dose (English)", "Dosierung (Englisch)"), l.doseEn, (v) => patchLine(l.key, { doseEn: v }), { dir: "ltr", maxLength: 140 })}
                    {field(`rx-warn-${l.key}`, t("تحذيرات الملصق", "Label warnings", "Warnhinweise"), l.warnings, (v) => patchLine(l.key, { warnings: v }), { maxLength: 140 })}
                  </div>
                </div>
              ))}
              <div>
                <button type="button" className="btn-soft btn-sm" onClick={() => patch({ lines: [...draft.lines, emptyLine(Math.max(...draft.lines.map((l) => l.key)) + 1)] })}>
                  {t("+ إضافة دواء", "+ Add medicine", "+ Arzneimittel hinzufügen")}
                </button>
              </div>
            </div>

            <div>
              <label htmlFor="rx-scan" className="field-label">{t("صورة الوصفة أو PDF", "Photo or PDF of the prescription", "Foto oder PDF des Rezepts")}</label>
              <input id="rx-scan" type="file" accept="image/jpeg,image/png,image/webp,application/pdf" onChange={(e) => void attach(e.target.files?.[0])} />
              {draft.scan && <div className="t-caption">{t("تم الإرفاق:", "Attached:", "Angehängt:")} {draft.scanName}</div>}
            </div>

            {error && <div className="banner banner-danger" role="alert"><span>{error}</span></div>}

            <div className="row-inline">
              <button type="submit" className="btn-primary" disabled={busy}>{t("حفظ الوصفة", "Save prescription", "Rezept speichern")}</button>
              <button type="button" onClick={() => { setDraft(null); setError(null); }}>{t("إلغاء", "Cancel", "Abbrechen")}</button>
            </div>
          </form>
        ) : (
          <>
            <form className="row-inline" onSubmit={(e) => { e.preventDefault(); if (query.trim()) setAskPin(true); }}>
              <div className="search-pill">
                <Search size={18} strokeWidth={1.75} color="var(--ink-3)" />
                <input
                  id="rx-search"
                  aria-label={t("بحث في الوصفات", "Search prescriptions", "Rezepte suchen")}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder={t("رقم الوصفة أو اسم المريض أو الهاتف", "Prescription number, patient or phone", "Rezeptnummer, Patient oder Telefon")}
                />
              </div>
              <button type="submit" className="btn-soft" disabled={busy || !query.trim()}>
                {t("بحث بالرقم في النظام الخلفي", "Find number in back office", "Nummer im Backoffice suchen")}
              </button>
            </form>

            {shown.length === 0 ? (
              <div className="card-nested" style={{ alignItems: "center", textAlign: "center", padding: "32px 20px" }}>
                <span className="icon-tile"><FileText size={20} strokeWidth={1.75} /></span>
                <p className="t-label" style={{ margin: 0 }}>
                  {q
                    ? t("لا توجد وصفة مطابقة على هذا الجهاز.", "No matching prescription on this till.", "Kein passendes Rezept auf dieser Kasse.")
                    : t("لا توجد وصفات على هذا الجهاز بعد.", "No prescriptions on this till yet.", "Noch keine Rezepte auf dieser Kasse.")}
                </p>
              </div>
            ) : (
              <div className="stack-md">
                {shown.map((rx) => {
                  const lines = prescriptionLines(rx, sales, catalog);
                  const owed = lines.some((l) => l.remaining > 0);
                  const started = lines.some((l) => l.dispensed > 0);
                  return (
                    <article key={rx.id} className="card-nested" aria-label={rx.id}>
                      <div className="row-between">
                        <div>
                          <strong className="t-h3">{rx.patientName}</strong>{" "}
                          <span className="t-caption ltr-num">{rx.patientPhone}</span>
                          <div className="t-caption">
                            <span className="code-chip">{rx.id}</span>{" "}
                            {rx.serverName && rx.serverName !== rx.id && <span className="code-chip">{rx.serverName}</span>}{" "}
                            {rx.prescriberName} · <span className="ltr-num">{rx.date}</span>
                          </div>
                        </div>
                        <div className="row-inline">
                          {rx.syncStatus === "queued" && <span className="badge badge-warning">{t("لم تُرسل بعد", "Not sent yet", "Noch nicht gesendet")}</span>}
                          <span className={`badge ${!owed ? "badge-success" : started ? "badge-warning" : "badge-info"}`}>
                            {!owed ? t("صُرفت بالكامل", "Filled", "Vollständig abgegeben") : started ? t("صرف جزئي", "Partly filled", "Teilweise abgegeben") : t("جديدة", "New", "Neu")}
                          </span>
                        </div>
                      </div>
                      {lines.map((l) => (
                        <div key={l.itemCode} className="row-between">
                          <span className="t-label">
                            {nameOf(l.itemCode)}
                            <span className="t-caption"> {(lang === "ar" ? l.doseAr || l.doseEn : l.doseEn || l.doseAr)}</span>
                          </span>
                          <span className="t-caption">
                            {t(`صُرف ${l.dispensed} من ${l.qty}`, `${l.dispensed} of ${l.qty} dispensed`, `${l.dispensed} von ${l.qty} abgegeben`)} ({unitOf(l.itemCode)})
                          </span>
                        </div>
                      ))}
                      <div className="row-inline" style={{ flexWrap: "wrap", gap: 6 }}>
                        <button type="button" className="btn-primary btn-sm" disabled={!owed} onClick={() => onDispense(rx)}>
                          <ShoppingCart size={14} />
                          {t("صرف المتبقي", "Dispense what's owed", "Rest abgeben")}
                        </button>
                        <button
                          type="button"
                          className="btn-surface btn-sm"
                          onClick={() => {
                            const html = buildRxLabelsHtml(rx, catalog, pharmacyInfo);
                            const w = window.open("", "_blank", "width=400,height=520");
                            if (!w) return;
                            w.document.write(html);
                            w.document.close();
                            w.focus();
                            w.print();
                          }}
                        >
                          <Printer size={14} />
                          {t("طباعة الملصقات (50×30مم)", "Print labels (50×30mm)", "Etiketten drucken")}
                        </button>
                        <button
                          type="button"
                          className="btn-sm"
                          onClick={() => {
                            const zpl = buildRxLabelsZpl(rx, catalog, pharmacyInfo);
                            const blob = new Blob([zpl], { type: "text/plain;charset=utf-8" });
                            const url = URL.createObjectURL(blob);
                            const a = document.createElement("a");
                            a.href = url;
                            a.download = `${rx.id}-labels.zpl`;
                            a.click();
                            URL.revokeObjectURL(url);
                          }}
                        >
                          ZPL
                        </button>
                        {isSafeScanDataUrl(rx.scan) && (
                          <div className="row-inline" style={{ gap: 6 }}>
                            {rx.scan.startsWith("data:image/") && (
                              <img src={rx.scan} alt={`Rx ${rx.id}`} style={{ width: 44, height: 44, objectFit: "cover", borderRadius: 6, border: "1px solid var(--border)" }} />
                            )}
                            <a className="btn-sm" href={rx.scan} download={`${rx.id}.${rx.scan.startsWith("data:application/pdf;base64,") ? "pdf" : "jpg"}`}>
                              {t("تنزيل الصورة", "Download scan", "Scan herunterladen")}
                            </a>
                          </div>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </>
        )}
      </section>

      {/* Controlled Drugs Register (RX-03) & National e-Rx Ingestion (RX-05) */}
      <section className="card stack-md">
        <div className="card-head">
          <div>
            <h3 className="t-h2">{t("سجل أدوية الجدول (المخدرات والمؤثرات العقلية) (RX-03)", "Controlled-Drug Register (RX-03)", "BtM-Register (RX-03)")}</h3>
            <span className="t-caption">
              {t("حركة الوارد والمنصرف بالتشغيلة والرصيد التراكمي ورقم الهوية الوطنية وتوقيع الصيدلي — قابل للطباعة بصيغة الجهة الرقابية.", "Immutable in/out ledger per batch, running balance, prescriber, patient national ID & pharmacist — regulator printable.", "Unveränderliches BtM-Register mit laufendem Bestand, Arzt, Patienten-ID und Apotheker.")}
            </span>
          </div>
          <button
            type="button"
            className="btn-soft"
            onClick={() => window.print()}
          >
            <Printer size={14} /> {t("طباعة السجل الرقابي", "Print Regulatory Register", "Register drucken")}
          </button>
        </div>
        {(() => {
          const controlledSales = sales.flatMap((s) =>
            s.lines
              .filter((l) => l.isControlled)
              .map((l) => ({
                id: `${s.offlineClientId}-${l.id}`,
                date: s.createdAt.slice(0, 16).replace("T", " "),
                type: s.isReturn ? "Return In" : "Dispense Out",
                item: lang === "ar" ? l.brandNameAr : l.brandNameEn,
                batch: l.batchNo,
                qty: l.sellingUnit === "pack" ? l.qty * l.unitsPerPack : l.qty,
                patient: s.customerName,
                pharmacist: s.approvedByPinUser || s.cashier,
                ref: s.serverInvoice || s.offlineClientId,
              }))
          );
          if (controlledSales.length === 0) {
            return <span className="t-caption">{t("لا توجد حركات صرف لأدوية جدول في هذه الفترة.", "No controlled-drug movements recorded yet.", "Noch keine BtM-Bewegungen.")}</span>;
          }
          return (
            <div className="stack-sm">
              {controlledSales.map((row) => (
                <div key={row.id} className="row-between card-nested">
                  <div>
                    <strong>{row.item}</strong> · <span className="code-chip">{row.batch}</span> · <span className="badge badge-danger">{row.type}</span>
                    <div className="t-caption">{row.date} · {row.patient} · Pharmacist: {row.pharmacist} · Ref: {row.ref}</div>
                  </div>
                  <strong className="ltr-num">{row.type === "Return In" ? `+${row.qty}` : `-${row.qty}`}</strong>
                </div>
              ))}
            </div>
          );
        })()}
        <div className="card-nested row-between" style={{ flexWrap: "wrap", gap: 8 }}>
          <span className="t-caption">
            <strong>{t("الروشتات الإلكترونية الوطنية (RX-05):", "National e-Prescription Gateway (RX-05):", "Nationales E-Rezept (RX-05):")}</strong>{" "}
            {t("جاهز لاستقبال وصفتي / NPHIES (السعودية) و E-Rezept (ألمانيا) عند تفعيل حزمة الدولة.", "Ready for Saudi Wasfaty/NPHIES and Germany E-Rezept when the respective country pack is enabled.", "Bereit für Wasfaty/NPHIES und E-Rezept.")}
          </span>
        </div>
      </section>

      {askPin && (
        <PinKeypadDialog
          lang={lang}
          title={t("بحث عن وصفة", "Find a prescription", "Rezept suchen")}
          reasonLine={t("بيانات صحية: يلزم رمز صيدلي", "Health data: pharmacist PIN needed", "Gesundheitsdaten: Apotheker-PIN nötig")}
          approvers={pharmacistApprovers}
          onVerify={async (approver, pin) => {
            const res = await verifyApproverPin(approver, pin);
            if (!res.ok) return res;
            setAskPin(false);
            void find(approver, pin);
            return { ok: true };
          }}
          onClose={() => setAskPin(false)}
        />
      )}
    </div>
  );
}
