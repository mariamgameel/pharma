import { OfflineSaleRecord, PaymentSplit } from "../types/pharmacy";

/**
 * Create an offline Return / Exchange receipt linked to the original sale (POS-07).
 * Supports partial line selection & partial quantities; returned items route to Quarantine.
 */
export function createQuarantineReturnSale(
  original: OfflineSaleRecord,
  selectedLineIds: string[],
  reason: string,
  refundMethod: PaymentSplit["method"] = "Cash",
  cashier = "cashier@pharmacy.eg",
  lineQuantities?: Record<string, number>
): OfflineSaleRecord {
  const matchedLines = original.lines
    .filter((l) => selectedLineIds.includes(l.id))
    .map((l) => {
      const requested = lineQuantities?.[l.id];
      const returnQty =
        requested !== undefined ? Math.min(Math.abs(l.qty), Math.max(0, requested)) : Math.abs(l.qty);
      return { ...l, qty: -returnQty };
    })
    .filter((l) => l.qty < 0);

  if (matchedLines.length === 0) {
    throw new Error("Select at least one item line with quantity > 0 to return.");
  }

  let subtotal = 0;
  let taxTotal = 0;
  for (const line of matchedLines) {
    const net = line.qty * line.unitPrice * (1 - line.discountPct / 100);
    subtotal += net;
    taxTotal += net * line.vatRate;
  }

  const grandTotal = Number((subtotal + taxTotal).toFixed(2));
  // The patient only gets back what they paid; the insurer's part reverses the claim.
  const insurerRatio =
    original.grandTotal > 0 ? Math.min(1, Math.max(0, (original.insurerShare || 0) / original.grandTotal)) : 0;
  const insurerShare = Number((grandTotal * insurerRatio).toFixed(2));
  // What was paid with loyalty points is not money, so it is not refunded as money. The back office gives the points back.
  const pointsRatio = original.grandTotal > 0 ? Math.min(1, (original.loyaltyDiscount || 0) / original.grandTotal) : 0;
  const loyaltyDiscount = Number((Math.abs(grandTotal) * pointsRatio).toFixed(2));
  const patientShare = Number(Math.min(0, grandTotal - insurerShare + loyaltyDiscount).toFixed(2));
  const payments: PaymentSplit[] = [{ method: refundMethod, amount: patientShare }];
  if (insurerShare !== 0) {
    payments.push({ method: "Insurance Share", amount: insurerShare, reference: original.insuranceCompany });
  }
  return {
    offlineClientId: `RET-EG1-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    createdAt: new Date().toISOString(),
    posDevice: original.posDevice,
    cashier,
    customerName: original.customerName,
    customerPhone: original.customerPhone,
    isReturn: true,
    returnAgainst: original.serverInvoice || original.offlineClientId,
    returnReason: `${reason.trim() || "Customer Return"} [QUARANTINE]`,
    lines: matchedLines,
    prescriptionRef: original.prescriptionRef,
    insuranceCompany: insurerShare !== 0 ? original.insuranceCompany : undefined,
    insurerShare,
    patientShare,
    loyaltyDiscount: loyaltyDiscount || undefined,
    payments,
    subtotal: Number(subtotal.toFixed(2)),
    taxTotal: Number(taxTotal.toFixed(2)),
    grandTotal,
    syncStatus: "queued",
  };
}

/** Calculate already-returned quantities per line ID for an original receipt to prevent duplicate returns. */
export function getReturnedQtyByLine(
  original: OfflineSaleRecord,
  allSales: OfflineSaleRecord[]
): Record<string, number> {
  const targetId = original.serverInvoice || original.offlineClientId;
  const returnedMap: Record<string, number> = {};
  for (const s of allSales) {
    if (!s.isReturn) continue;
    if (s.returnAgainst !== targetId && s.returnAgainst !== original.offlineClientId) continue;
    for (const l of s.lines) {
      returnedMap[l.id] = (returnedMap[l.id] || 0) + Math.abs(l.qty);
    }
  }
  return returnedMap;
}
