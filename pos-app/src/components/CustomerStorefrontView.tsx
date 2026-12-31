import { CUR } from "../lib/currency";
import React, { useEffect, useState } from "react";
import { DEMO_CATALOG } from "../data/demoCatalog";
import { downloadText } from "../lib/download";
import { readScan } from "../lib/prescriptions";
import { callErp, SyncConfig } from "../lib/sync";

interface StorefrontItem {
  item_code: string;
  brand_name_ar: string;
  brand_name_en: string;
  generic_name: string;
  category: string;
  price: number;
}

// The back office knows whose shop this is (SHOP_COMPANY in .env), so no name is built in here.
const DEFAULT_CFG: SyncConfig = {
  erpBaseUrl: import.meta.env.VITE_ERP_URL || "http://localhost:8080",
  company: "",
  posProfile: "",
};

const MAX_RX_FILE_BYTES = 5 * 1024 * 1024;
const ALLOWED_RX_MIME_TYPES = new Set(["image/jpeg", "image/png", "image/webp", "application/pdf"]);

/** APP-01 / APP-02 / APP-03 White-Label Customer Web Ordering & Self-Service Portal (?shop=1). */
export function CustomerStorefrontView() {
  const [tab, setTab] = useState<"shop" | "account">("shop");
  const [search, setSearch] = useState("");
  const [items, setItems] = useState<StorefrontItem[]>(() =>
    !import.meta.env.DEV ? [] : DEMO_CATALOG.filter((i) => !i.isRxOnly && i.controlledSchedule === "None").map((i) => ({
      item_code: i.itemCode,
      brand_name_ar: i.brandNameAr,
      brand_name_en: i.brandNameEn,
      generic_name: i.genericName,
      category: i.dosageForm,
      price: i.packPrice,
    }))
  );
  const [cart, setCart] = useState<Record<string, number>>({});
  const [customerName, setCustomerName] = useState("");
  const [phone, setPhone] = useState("");
  const [address, setAddress] = useState("");
  const [fulfillment, setFulfillment] = useState<"delivery" | "pickup">("delivery");
  const [paymentMode, setPaymentMode] = useState<"cod" | "online">("cod");
  const [catalogMsg, setCatalogMsg] = useState<string | null>("Loading products…");
  const [sending, setSending] = useState(false);
  const [rxFileName, setRxFileName] = useState("");
  const [rxScan, setRxScan] = useState("");
  const [rxFileError, setRxFileError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const [portalPhone, setPortalPhone] = useState("");
  const [portalOtp, setPortalOtp] = useState("");
  const [portalOtpSent, setPortalOtpSent] = useState(false);
  const [portalToken, setPortalToken] = useState("");
  const [portalStatusMsg, setPortalStatusMsg] = useState<string | null>(null);
  const [portalData, setPortalData] = useState<any | null>(null);

  useEffect(() => {
    let active = true;
    void callErp(DEFAULT_CFG, "storefront.get_storefront_catalog", { company: DEFAULT_CFG.company }, 15_000).then(({ data }) => {
      if (!active) return;
      const loaded = Array.isArray(data);
      if (loaded) setItems(data);
      setCatalogMsg(!loaded ? "The products couldn't be loaded. Please try again later." : data.length === 0 ? "No products are available right now." : null);
    });
    return () => {
      active = false;
    };
  }, []);

  const filtered = items.filter((i) => {
    const q = search.trim().toLowerCase();
    return !q || i.brand_name_en.toLowerCase().includes(q) || i.brand_name_ar.includes(q) || i.generic_name.toLowerCase().includes(q);
  });

  const cartLines = Object.entries(cart)
    .filter(([, qty]) => qty > 0)
    .map(([code, qty]) => {
      const it = items.find((i) => i.item_code === code);
      return it ? { item_code: code, name: it.brand_name_en, qty, rate: it.price } : null;
    })
    .filter(Boolean) as { item_code: string; name: string; qty: number; rate: number }[];

  const total = cartLines.reduce((s, l) => s + l.qty * l.rate, 0);

  const [payLink, setPayLink] = useState("");
  async function submitOrder(e: React.FormEvent) {
    e.preventDefault();
    setStatusMsg(null);
    if (sending) return;
    if (!phone.trim()) {
      setStatusMsg("Please enter your phone number.");
      return;
    }
    if (cartLines.length === 0 && !rxScan) {
      setStatusMsg("Add at least one OTC item or attach a prescription photo.");
      return;
    }
    setSending(true);
    const { data, reason } = await callErp(DEFAULT_CFG, "storefront.submit_storefront_order", {
      payload_json: {
        company: DEFAULT_CFG.company,
        customer_name: customerName.trim() || phone.trim(),
        phone: phone.trim(),
        address: fulfillment === "delivery" ? address.trim() : "Branch Pickup",
        fulfillment_mode: fulfillment,
        payment_mode: paymentMode,
        rx_scan_data_url: rxScan || undefined,
        items: cartLines.map((l) => ({ item_code: l.item_code, qty: l.qty })),
      },
    });
    setSending(false);
    if (data?.order_id) {
      const payUrl = paymentMode === "online" ? String(data.payment_intent?.payment_url || "") : "";
      setPayLink(/^https:\/\//.test(payUrl) ? payUrl : "");
      setStatusMsg(
        `Order ${data.order_id} received.` +
          (data.grand_total ? ` Total with delivery: ${Number(data.grand_total).toFixed(2)} ${CUR}.` : "") +
          (paymentMode === "online" ? (payUrl ? " Pay now with the button below." : " Online payment isn't available right now; the pharmacy will contact you.") : "") +
          (data.requires_rx_review ? " A pharmacist will review your prescription before confirmation." : "")
      );
      setCart({});
      setRxFileName("");
      setRxScan("");
    } else {
      setStatusMsg(`Your order was not sent. ${reason || "The pharmacy can't be reached right now; please try again."}`);
    }
  }

  async function handleRxFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    setRxFileError(null);
    setRxScan("");
    const file = e.target.files?.[0];
    if (!file) {
      setRxFileName("");
      return;
    }
    if (!ALLOWED_RX_MIME_TYPES.has(file.type)) {
      setRxFileName("");
      setRxFileError("Unsupported file type. Please upload a JPEG, PNG, WebP image, or PDF.");
      e.target.value = "";
      return;
    }
    if (file.size > MAX_RX_FILE_BYTES) {
      setRxFileName("");
      setRxFileError("Prescription file exceeds the 5 MB size limit.");
      e.target.value = "";
      return;
    }
    const input = e.target;
    try {
      setRxScan(await readScan(file));
      setRxFileName(file.name);
    } catch {
      setRxFileName("");
      setRxFileError("This file couldn't be read. Try another photo or PDF.");
      input.value = "";
    }
  }

  async function requestPortalOtp(e: React.FormEvent) {
    e.preventDefault();
    setPortalStatusMsg(null);
    const cleanPhone = portalPhone.trim();
    if (!cleanPhone) return;
    const { data, reason } = await callErp(DEFAULT_CFG, "storefront.request_portal_otp", {
      phone: cleanPhone,
      company: DEFAULT_CFG.company,
    });
    if (!data) {
      setPortalStatusMsg(reason || "Unable to send verification code. Please try again.");
      return;
    }
    setPortalOtpSent(true);
    setPortalOtp("");
    setPortalToken("");
    setPortalData(null);
    setPortalStatusMsg("If this number has an account here, a 6-digit code is on its way to it.");
  }

  async function verifyPortalOtp(e: React.FormEvent) {
    e.preventDefault();
    setPortalStatusMsg(null);
    const cleanPhone = portalPhone.trim();
    const cleanOtp = portalOtp.trim();
    if (!cleanPhone || !/^\d{6}$/.test(cleanOtp)) {
      setPortalStatusMsg("Please enter a valid 6-digit verification code.");
      return;
    }
    const { data: verifyRes, reason } = await callErp(DEFAULT_CFG, "storefront.verify_portal_otp", {
      phone: cleanPhone,
      otp: cleanOtp,
      company: DEFAULT_CFG.company,
    });
    const token = verifyRes?.portal_token;
    if (!token) {
      setPortalStatusMsg(reason || "Invalid or expired verification code.");
      return;
    }
    setPortalToken(token);
    const { data: summary } = await callErp(DEFAULT_CFG, "storefront.get_customer_portal_summary", {
      phone: cleanPhone,
      company: DEFAULT_CFG.company,
      portal_token: token,
    });
    setPortalData(summary || { found: false });
  }

  return (
    <div style={{ maxWidth: 1080, margin: "0 auto", padding: 24, fontFamily: "system-ui, sans-serif" }}>
      <header style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 20 }}>
        <div>
          <h1 style={{ margin: 0, fontSize: 26 }}>Nexus Pharmacy · Online Storefront</h1>
          <p style={{ margin: "4px 0 0", opacity: 0.7 }}>Order OTC items, upload your prescription, track orders & manage privacy</p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button type="button" className={tab === "shop" ? "btn-primary" : "btn-surface"} onClick={() => setTab("shop")}>
            Order OTC / Rx
          </button>
          <button type="button" className={tab === "account" ? "btn-primary" : "btn-surface"} onClick={() => setTab("account")}>
            My Orders & Privacy
          </button>
        </div>
      </header>

      {tab === "shop" ? (
        <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr", gap: 20 }}>
          <section className="card stack-md">
            <input
              placeholder="Search OTC medicines & cosmetics (AR / EN)..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            {catalogMsg && <span className="t-caption" role="status">{catalogMsg}</span>}
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(210px, 1fr))", gap: 12 }}>
              {filtered.map((item) => (
                <div key={item.item_code} className="card-nested stack-sm">
                  <strong>{item.brand_name_en}</strong>
                  <span className="t-caption">{item.brand_name_ar}</span>
                  <div className="row-between">
                    <strong className="ltr-num">{item.price.toFixed(2)} {CUR}</strong>
                    <button
                      type="button"
                      className="btn-soft btn-sm"
                      onClick={() => setCart((p) => ({ ...p, [item.item_code]: (p[item.item_code] || 0) + 1 }))}
                    >
                      + Add ({cart[item.item_code] || 0})
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </section>

          <form className="card stack-md" onSubmit={submitOrder}>
            <h2 className="t-h2" style={{ margin: 0 }}>Checkout</h2>
            <label className="stack-sm">
              <span className="field-label">Upload Prescription Photo / PDF (optional, max 5 MB)</span>
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp,application/pdf"
                onChange={(e) => void handleRxFileChange(e)}
              />
              {rxFileName && <span className="badge badge-clinical">Rx attached: {rxFileName} (Pharmacist review required)</span>}
              {rxFileError && <div className="banner banner-danger" role="alert">{rxFileError}</div>}
            </label>
            <input placeholder="Your name" value={customerName} onChange={(e) => setCustomerName(e.target.value)} />
            <input placeholder="Mobile number (required)" value={phone} onChange={(e) => setPhone(e.target.value)} required />
            <div className="row-inline" style={{ gap: 8 }}>
              <button type="button" className={fulfillment === "delivery" ? "btn-primary btn-sm" : "btn-surface btn-sm"} onClick={() => setFulfillment("delivery")}>
                Home Delivery
              </button>
              <button type="button" className={fulfillment === "pickup" ? "btn-primary btn-sm" : "btn-surface btn-sm"} onClick={() => setFulfillment("pickup")}>
                Branch Pickup (Free)
              </button>
            </div>
            {fulfillment === "delivery" && (
              <input placeholder="Delivery address" value={address} onChange={(e) => setAddress(e.target.value)} required />
            )}
            <div className="row-inline" style={{ gap: 8 }}>
              <button type="button" className={paymentMode === "cod" ? "btn-primary btn-sm" : "btn-surface btn-sm"} onClick={() => setPaymentMode("cod")}>
                Cash on Delivery
              </button>
              <button type="button" className={paymentMode === "online" ? "btn-primary btn-sm" : "btn-surface btn-sm"} onClick={() => setPaymentMode("online")}>
                Pay Online
              </button>
            </div>
            <div className="row-between">
              <span>{fulfillment === "delivery" ? "Total before delivery" : "Estimated Total"}</span>
              <strong className="ltr-num">{total.toFixed(2)} {CUR}</strong>
            </div>
            <span className="t-caption">The pharmacy confirms the final prices and the delivery fee.</span>
            <button type="submit" className="btn-primary" disabled={sending}>{sending ? "Sending…" : "Place Order"}</button>
            {statusMsg && <div className="banner banner-info">{statusMsg}</div>}
            {payLink && <a className="btn btn-primary" href={payLink} rel="noreferrer">Pay now</a>}
          </form>
        </div>
      ) : (
        <section className="card stack-md">
          {!portalOtpSent ? (
            <form className="row-inline" onSubmit={requestPortalOtp} style={{ gap: 8 }}>
              <input
                placeholder="Enter your mobile number to receive a 6-digit OTP..."
                value={portalPhone}
                onChange={(e) => setPortalPhone(e.target.value)}
                style={{ flex: 1 }}
              />
              <button type="submit" className="btn-primary">Send OTP</button>
            </form>
          ) : (
            <form className="row-inline" onSubmit={verifyPortalOtp} style={{ gap: 8, flexWrap: "wrap" }}>
              <input
                placeholder="Enter 6-digit OTP"
                value={portalOtp}
                onChange={(e) => setPortalOtp(e.target.value.replace(/\D/g, "").slice(0, 6))}
                maxLength={6}
                inputMode="numeric"
                style={{ flex: 1 }}
              />
              <button type="submit" className="btn-primary">Verify &amp; Load Account</button>
              <button
                type="button"
                className="btn-surface"
                onClick={() => {
                  setPortalOtpSent(false);
                  setPortalOtp("");
                  setPortalToken("");
                  setPortalData(null);
                  setPortalStatusMsg(null);
                }}
              >
                Change Phone
              </button>
            </form>
          )}
          {portalStatusMsg && <div className="banner banner-info">{portalStatusMsg}</div>}
          {portalData && !portalData.found && <p className="t-caption">No account found for this phone number.</p>}
          {portalData?.found && (
            <div className="stack-md">
              <div className="row-between">
                <strong>{portalData.customer_name}</strong>
                <span className="badge badge-success">{portalData.loyalty_points} pts ({portalData.cashback_value} {CUR})</span>
              </div>
              <div>
                <h3 className="t-h3">Privacy Consents (DP-01)</h3>
                <div className="row-inline" style={{ flexWrap: "wrap", gap: 12 }}>
                  {Object.entries(portalData.consents || {}).map(([key, val]) => (
                    <label key={key} className="row-inline" style={{ gap: 6 }}>
                      <input
                        type="checkbox"
                        checked={Boolean(val)}
                        onChange={async (e) => {
                          const next = { ...portalData.consents, [key]: e.target.checked };
                          const before = portalData;
                          setPortalData({ ...portalData, consents: next });
                          const { data, reason } = await callErp(DEFAULT_CFG, "storefront.update_customer_portal_consents", {
                            phone: portalPhone.trim(),
                            portal_token: portalToken,
                            consents_json: next,
                          });
                          if (!data) setPortalData(before);
                          setPortalStatusMsg(data ? "Your choice is saved." : `Your choice was not saved. ${reason || "Please try again."}`);
                        }}
                      />
                      <span>{key}</span>
                    </label>
                  ))}
                </div>
              </div>
              <div>
                <h3 className="t-h3">Recent Orders ({(portalData.orders || []).length})</h3>
                {(portalData.orders || []).map((o: any) => (
                  <div key={o.name} className="card-nested row-between" style={{ marginBottom: 6 }}>
                    <span>{o.name} · {o.channel}</span>
                    <span className="badge badge-neutral">{o.status}</span>
                  </div>
                ))}
              </div>
              <div className="row-inline" style={{ gap: 8 }}>
                <button
                  type="button"
                  className="btn-soft btn-sm"
                  onClick={async () => {
                    const { data, reason } = await callErp(DEFAULT_CFG, "storefront.request_customer_self_export", {
                      phone: portalPhone.trim(),
                      portal_token: portalToken,
                    });
                    if (!data) return setPortalStatusMsg(`Your data couldn't be exported. ${reason || "Please try again."}`);
                    downloadText("my-pharmacy-data.json", JSON.stringify(data, null, 2), "application/json");
                  }}
                >
                  Export My Data (DP-05 JSON)
                </button>
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
