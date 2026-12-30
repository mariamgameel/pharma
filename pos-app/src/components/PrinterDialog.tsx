import React, { useEffect, useState } from "react";
import { Printer } from "lucide-react";
import { PaperWidth } from "../lib/escpos";
import { tr } from "../lib/i18n";
import { choosePrinter, isConnected, isSupported, PrinterSettings } from "../lib/printer";
import { Language } from "../types/pharmacy";

interface Props {
  lang: Language;
  settings: PrinterSettings;
  /** Shown when the pharmacy's tax number is missing in the back office. */
  taxNumberMissing: boolean;
  onChange: (next: PrinterSettings) => void;
  /** Resolves to why it failed, or null. */
  onTest: () => Promise<string | null>;
  onClose: () => void;
}

export function PrinterDialog({ lang, settings, taxNumberMissing, onChange, onTest, onClose }: Props) {
  const t = (ar: string, en: string, de: string) => tr(lang, ar, en, de);
  const [connected, setConnected] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const direct = settings.mode !== "browser";

  useEffect(() => {
    let current = true;
    void isConnected(settings.mode, settings.lanIp).then((c) => current && setConnected(c));
    return () => {
      current = false;
    };
  }, [settings.mode, settings.lanIp]);

  async function connect() {
    if (settings.mode === "browser" || settings.mode === "lan") return;
    setMessage(null);
    try {
      if (await choosePrinter(settings.mode)) setConnected(true);
    } catch {
      setMessage({ ok: false, text: t("تعذر توصيل الطابعة.", "Couldn't connect the printer.", "Drucker konnte nicht verbunden werden.") });
    }
  }

  async function test() {
    setMessage(null);
    const problem = await onTest();
    setMessage(problem ? { ok: false, text: problem } : direct ? { ok: true, text: t("أُرسل إيصال التجربة إلى الطابعة.", "Test receipt sent to the printer.", "Testbeleg gesendet.") } : null);
  }

  const check = (id: string, label: string, value: boolean, set: (v: boolean) => void) => (
    <label htmlFor={id} className="row-inline t-label" style={{ cursor: "pointer" }}>
      <input id={id} type="checkbox" checked={value} onChange={(e) => set(e.target.checked)} />
      {label}
    </label>
  );

  return (
    <div className="overlay-backdrop" role="dialog" aria-modal="true" aria-label={t("طابعة الإيصالات", "Receipt printer", "Belegdrucker")} onKeyDown={(e) => e.key === "Escape" && onClose()}>
      <div className="dialog-card stack-md">
        <h3 className="t-h2">{t("طابعة الإيصالات", "Receipt printer", "Belegdrucker")}</h3>

        {taxNumberMissing && (
          <div className="banner banner-warning" role="status">
            {t("الرقم الضريبي للصيدلية غير مسجل. أضفه في بيانات الشركة في النظام الخلفي.", "Your pharmacy's tax number is missing. Add it to the Company in the back office.", "Die Steuernummer fehlt. Im Backoffice bei der Firma eintragen.")}
          </div>
        )}

        <div className="stack-sm">
          <label className="field-label" htmlFor="printer-mode">{t("طريقة الطباعة", "Print using", "Drucken über")}</label>
          <select id="printer-mode" value={settings.mode} onChange={(e) => { setMessage(null); setConnected(false); onChange({ ...settings, mode: e.target.value as PrinterSettings["mode"] }); }}>
            <option value="browser">{t("طابعة الكمبيوتر", "This computer's printer", "Drucker dieses Computers")}</option>
            <option value="usb" disabled={!isSupported("usb")}>{t("طابعة USB مباشرة", "USB printer, directly", "USB-Drucker direkt")}</option>
            <option value="serial" disabled={!isSupported("serial")}>{t("منفذ COM أو بلوتوث مباشرة", "COM port or Bluetooth, directly", "COM-Port oder Bluetooth direkt")}</option>
            <option value="lan" disabled={!isSupported("lan")}>{t("طابعة شبكة LAN (تطبيق سطح المكتب)", "LAN thermal printer (TCP 9100, desktop app)", "LAN-Bondrucker (TCP 9100, Desktop-App)")}</option>
          </select>
          {!direct && (
            <span className="t-caption">
              {t("تظهر نافذة الطباعة مع كل إيصال، إلا إذا شُغّل المتصفح بالخيار --kiosk-printing.", "The print window opens for every receipt, unless the browser is started with --kiosk-printing.", "Das Druckfenster öffnet sich jedes Mal, außer der Browser läuft mit --kiosk-printing.")}
            </span>
          )}
        </div>

        <div className="stack-sm">
          <label className="field-label" htmlFor="printer-paper">{t("عرض الورق", "Paper width", "Papierbreite")}</label>
          <select id="printer-paper" value={settings.paper} onChange={(e) => onChange({ ...settings, paper: Number(e.target.value) as PaperWidth })}>
            <option value={80}>80 mm</option>
            <option value={58}>58 mm</option>
          </select>
        </div>

        {settings.mode === "serial" && (
          <div className="stack-sm">
            <label className="field-label" htmlFor="printer-baud">{t("سرعة المنفذ", "Port speed", "Baudrate")}</label>
            <select id="printer-baud" value={settings.baudRate} onChange={(e) => onChange({ ...settings, baudRate: Number(e.target.value) })}>
              {[9600, 19200, 38400, 115200].map((b) => <option key={b} value={b}>{b}</option>)}
            </select>
          </div>
        )}

        {settings.mode === "lan" && (
          <div className="row-inline" style={{ gap: 8 }}>
            <div className="stack-sm" style={{ flex: 2 }}>
              <label className="field-label" htmlFor="printer-lan-ip">{t("عنوان IP للطابعة", "Printer IP address", "Drucker-IP")}</label>
              <input
                id="printer-lan-ip"
                type="text"
                placeholder="192.168.1.50"
                value={settings.lanIp || ""}
                onChange={(e) => onChange({ ...settings, lanIp: e.target.value })}
              />
            </div>
            <div className="stack-sm" style={{ flex: 1 }}>
              <label className="field-label" htmlFor="printer-lan-port">{t("المنفذ", "Port", "Port")}</label>
              <input
                id="printer-lan-port"
                type="number"
                value={settings.lanPort ?? 9100}
                onChange={(e) => onChange({ ...settings, lanPort: Number(e.target.value) || 9100 })}
              />
            </div>
          </div>
        )}

        {check("printer-auto", t("اطبع تلقائياً بعد كل بيع", "Print after every sale", "Nach jedem Verkauf drucken"), settings.autoPrint, (v) => onChange({ ...settings, autoPrint: v }))}
        {direct && check("printer-drawer", t("افتح درج النقود مع الدفع النقدي", "Open the cash drawer for cash sales", "Kassenlade bei Barzahlung öffnen"), settings.openDrawer, (v) => onChange({ ...settings, openDrawer: v }))}

        {direct && settings.mode !== "lan" && (
          <div className="row-inline">
            <button type="button" className="btn-sm" onClick={() => void connect()}>
              <Printer size={15} />{connected ? t("اختيار طابعة أخرى", "Choose another printer", "Anderen Drucker wählen") : t("توصيل الطابعة", "Connect printer", "Drucker verbinden")}
            </button>
            <span className={`badge ${connected ? "badge-success" : "badge-neutral"}`}>{connected ? t("متصلة", "Connected", "Verbunden") : t("غير متصلة", "Not connected", "Nicht verbunden")}</span>
          </div>
        )}

        {message && <div className={`banner banner-${message.ok ? "success" : "danger"}`} role="status">{message.text}</div>}

        <div className="row-inline">
          <button type="button" className="btn-surface" onClick={() => void test()}>{t("طباعة تجربة", "Print a test", "Testdruck")}</button>
          <button type="button" className="btn-primary" onClick={onClose}>{t("تم", "Done", "Fertig")}</button>
        </div>
      </div>
    </div>
  );
}
