import React, { useEffect, useState } from "react";
import { CfdSnapshot, subscribeCfdState } from "../lib/cfd";

/** POS-14 Customer-Facing Display: high-contrast secondary monitor showing live cart & total. */
export function CustomerDisplayView() {
  const [snap, setSnap] = useState<CfdSnapshot | null>(null);

  useEffect(() => {
    return subscribeCfdState(setSnap);
  }, []);

  if (!snap || snap.lines.length === 0) {
    return (
      <div
        style={{
          minHeight: "100vh",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          background: "#0f2922",
          color: "#f4f7f5",
          fontFamily: "system-ui, sans-serif",
          textAlign: "center",
          padding: 32,
        }}
      >
        <h1 style={{ fontSize: 44, margin: 0 }}>{snap?.pharmacyName || "Nexus PharmaOS"}</h1>
        <p style={{ fontSize: 24, opacity: 0.85, marginTop: 16 }}>
          مرحباً بكم · Welcome — Ready for next customer
        </p>
      </div>
    );
  }

  return (
    <div
      style={{
        minHeight: "100vh",
        display: "grid",
        gridTemplateColumns: "2fr 1fr",
        gap: 24,
        padding: 32,
        background: "#f4f7f5",
        color: "#0f2922",
        fontFamily: "system-ui, sans-serif",
      }}
    >
      <section style={{ background: "#fff", borderRadius: 16, padding: 24, boxShadow: "0 4px 20px rgba(0,0,0,0.06)" }}>
        <h2 style={{ marginTop: 0, fontSize: 28 }}>{snap.pharmacyName}</h2>
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          {snap.lines.map((l, idx) => (
            <div
              key={`${l.nameEn}-${idx}`}
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                padding: "12px 16px",
                borderRadius: 12,
                background: "#f8faf9",
                fontSize: 20,
              }}
            >
              <div>
                <strong>{l.nameAr || l.nameEn}</strong>
                {l.nameEn && l.nameEn !== l.nameAr && <div style={{ fontSize: 15, opacity: 0.7 }}>{l.nameEn}</div>}
              </div>
              <div dir="ltr" style={{ fontWeight: 700 }}>
                {l.qty} × {l.unitPrice.toFixed(2)} = {l.lineTotal.toFixed(2)} {snap.currency}
              </div>
            </div>
          ))}
        </div>
      </section>

      <aside
        style={{
          background: "#0f2922",
          color: "#fff",
          borderRadius: 16,
          padding: 28,
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
        }}
      >
        <div style={{ display: "flex", flexDirection: "column", gap: 14, fontSize: 20 }}>
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <span>Subtotal</span>
            <span dir="ltr">{snap.subtotal.toFixed(2)} {snap.currency}</span>
          </div>
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <span>VAT</span>
            <span dir="ltr">{snap.taxTotal.toFixed(2)} {snap.currency}</span>
          </div>
          {snap.insurerShare > 0 && (
            <div style={{ display: "flex", justifyContent: "space-between", color: "#93e5c7" }}>
              <span>Insurance Share</span>
              <span dir="ltr">-{snap.insurerShare.toFixed(2)} {snap.currency}</span>
            </div>
          )}
          {snap.loyaltyDiscount > 0 && (
            <div style={{ display: "flex", justifyContent: "space-between", color: "#fde68a" }}>
              <span>Loyalty Redeemed</span>
              <span dir="ltr">-{snap.loyaltyDiscount.toFixed(2)} {snap.currency}</span>
            </div>
          )}
        </div>

        <div style={{ borderTop: "1px solid rgba(255,255,255,0.2)", paddingTop: 20 }}>
          <div style={{ fontSize: 18, opacity: 0.85 }}>المطلوب للدفع / Total Due</div>
          <div dir="ltr" style={{ fontSize: 52, fontWeight: 800, marginTop: 8 }}>
            {snap.patientDue.toFixed(2)} <span style={{ fontSize: 24 }}>{snap.currency}</span>
          </div>
        </div>
      </aside>
    </div>
  );
}
