import { DeliveryOrderItem, OfflineSaleRecord, PharmacyItem } from "../types/pharmacy";
import { evaluateExpiry } from "./expiry";
import { localDateIso } from "./localTime";

export interface PriceDiffPreviewRow {
  itemCode: string;
  brandNameEn: string;
  oldPrice: number;
  newPrice: number;
  changePct: number;
  action: "new_item" | "price_update";
  /** New items only. Unclassified drugs stay Rx-only so they can't reach the kiosk. */
  isRxOnly?: boolean;
  gtin?: string;
}

function sanitizeCsvCell(value: string): string {
  let cleaned = value;
  while (cleaned.length > 0 && /^[=+\-@\t\r]/.test(cleaned)) {
    cleaned = cleaned.slice(1).trimStart();
  }
  return cleaned.trim();
}

function splitCsvRow(row: string): string[] {
  const cols: string[] = [];
  let cur = "";
  let quoted = false;
  for (let i = 0; i < row.length; i++) {
    const ch = row[i];
    if (ch === '"') {
      if (quoted && row[i + 1] === '"') {
        cur += '"';
        i += 1;
      } else quoted = !quoted;
    } else if (ch === "," && !quoted) {
      cols.push(cur.trim());
      cur = "";
    } else cur += ch;
  }
  cols.push(cur.trim());
  return cols;
}

/** Parse EDA-style CSV text (item_code,brand_name_en,regulated_price) and preview diffs (CAT-04). */
export function previewPriceCsv(csvText: string, catalog: PharmacyItem[]): PriceDiffPreviewRow[] {
  return parsePriceCsv(csvText, catalog).diffs;
}

/** As previewPriceCsv, also counting rows skipped for a missing code or a price that is not above zero. */
export function parsePriceCsv(
  csvText: string,
  catalog: PharmacyItem[]
): { diffs: PriceDiffPreviewRow[]; invalidRows: number } {
  const lines = csvText
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);
  if (lines.length < 2) return { diffs: [], invalidRows: 0 };

  const headers = splitCsvRow(lines[0]).map((h) => h.toLowerCase());
  const codeIdx = headers.indexOf("item_code");
  const nameIdx = headers.indexOf("brand_name_en");
  const priceIdx = headers.indexOf("regulated_price");
  const rxIdx = headers.indexOf("is_rx_only");
  const gtinIdx = headers.indexOf("gtin");
  if (codeIdx === -1 || priceIdx === -1) return { diffs: [], invalidRows: lines.length - 1 };

  const existingMap = new Map(catalog.map((i) => [i.itemCode, i]));
  const byCode = new Map<string, PriceDiffPreviewRow>();
  let invalidRows = 0;

  for (const row of lines.slice(1)) {
    const cols = splitCsvRow(row);
    const itemCode = sanitizeCsvCell(cols[codeIdx] || "");
    const newPrice = Number(cols[priceIdx] || 0);
    if (!itemCode || !Number.isFinite(newPrice) || newPrice <= 0) {
      invalidRows += 1;
      continue;
    }

    const existing = existingMap.get(itemCode);
    const brandNameEn = sanitizeCsvCell(cols[nameIdx] || "") || existing?.brandNameEn || itemCode;
    if (!existing) {
      byCode.set(itemCode, {
        itemCode,
        brandNameEn,
        oldPrice: 0,
        newPrice,
        changePct: 0,
        action: "new_item",
        isRxOnly: !/^(0|no|false)$/i.test(cols[rxIdx] || ""),
        gtin: sanitizeCsvCell(cols[gtinIdx] || ""),
      });
    } else if (Math.abs(existing.packPrice - newPrice) > 0.01) {
      const changePct =
        existing.packPrice > 0 ? Number((((newPrice - existing.packPrice) / existing.packPrice) * 100).toFixed(2)) : 100;
      byCode.set(itemCode, { itemCode, brandNameEn, oldPrice: existing.packPrice, newPrice, changePct, action: "price_update" });
    }
  }
  return { diffs: [...byCode.values()], invalidRows };
}

export interface TopItemStat {
  itemCode: string;
  brandNameEn: string;
  brandNameAr: string;
  /** Full packs; strips count as fractions. */
  qty: number;
  revenue: number;
}

export interface DashboardSnapshot {
  revenueToday: number;
  netRevenueToday: number;
  vatToday: number;
  grossProfitToday: number;
  marginPct: number;
  invoiceCount: number;
  avgBasket: number;
  byPaymentMethod: Record<string, number>;
  rxRevenue: number;
  otcRevenue: number;
  cosmeticsRevenue: number;
  /** Revenue on the same weekday last week, for the "today" comparison. */
  revenueLastWeek: number;
  expiredValue: number;
  expiryRisk180d: number;
  expiryRisk30d: number;
  expiryRisk60d: number;
  expiryRisk90d: number;
  outOfStockCount: number;
  lowStockCount: number;
  etaQueuedCount: number;
  quarantinePendingCount: number;
  insuranceReceivable: number;
  onlineOrdersPending: number;
  codCollectedToday: number;
  topItems: TopItemStat[];
}

export function computeOwnerDashboardSnapshot(
  sales: OfflineSaleRecord[],
  catalog: PharmacyItem[],
  releasedReturnIds: Set<string>,
  referenceDateIso = localDateIso(),
  dateScope: "today" | "all" = "today",
  deliveryOrders: DeliveryOrderItem[] = []
): DashboardSnapshot {
  const itemMap = new Map(catalog.map((i) => [i.itemCode, i]));
  const scopedSales =
    dateScope === "today"
      ? sales.filter((s) => localDateIso(s.createdAt) === referenceDateIso)
      : sales;

  let revenueToday = 0;
  let netRevenueToday = 0;
  let vatToday = 0;
  let totalCost = 0;
  let rxRevenue = 0;
  let otcRevenue = 0;
  let cosmeticsRevenue = 0;
  let insuranceReceivable = 0;
  const byPaymentMethod: Record<string, number> = {};
  const topMap = new Map<string, TopItemStat>();

  for (const s of scopedSales) {
    revenueToday += s.grandTotal;
    netRevenueToday += s.subtotal;
    vatToday += s.taxTotal;
    insuranceReceivable += s.insurerShare || 0;

    for (const p of s.payments) {
      byPaymentMethod[p.method] = Number(((byPaymentMethod[p.method] || 0) + p.amount).toFixed(2));
    }
    for (const l of s.lines) {
      const item = itemMap.get(l.itemCode);
      const batch = item?.batches.find((b) => b.batchNo === l.batchNo);
      const net = l.qty * l.unitPrice * (1 - l.discountPct / 100);
      const smallestQty = l.sellingUnit === "pack" ? l.qty * l.unitsPerPack : l.qty;
      const smallestCost = batch
        ? batch.costPerSmallestUnit
        : item
          ? item.costPerPack / Math.max(1, item.unitsPerPack)
          : 0;
      totalCost += smallestQty * smallestCost;

      if (item?.isRxOnly) rxRevenue += net;
      else if ((item?.vatRate || 0) > 0) cosmeticsRevenue += net;
      else otcRevenue += net;

      {
        const cur = topMap.get(l.itemCode) || {
          itemCode: l.itemCode,
          brandNameEn: l.brandNameEn,
          brandNameAr: l.brandNameAr,
          qty: 0,
          revenue: 0,
        };
        cur.qty = Number((cur.qty + smallestQty / Math.max(1, l.unitsPerPack)).toFixed(2));
        cur.revenue = Number((cur.revenue + net).toFixed(2));
        topMap.set(l.itemCode, cur);
      }
    }
  }

  const lastWeek = new Date(`${referenceDateIso}T00:00:00Z`);
  lastWeek.setUTCDate(lastWeek.getUTCDate() - 7);
  const lastWeekIso = lastWeek.toISOString().slice(0, 10);
  const revenueLastWeek = sales
    .filter((s) => localDateIso(s.createdAt) === lastWeekIso)
    .reduce((sum, s) => sum + s.subtotal, 0);

  let expiredValue = 0;
  let expiryRisk180d = 0;
  let expiryRisk30d = 0;
  let expiryRisk60d = 0;
  let expiryRisk90d = 0;
  let outOfStockCount = 0;
  let lowStockCount = 0;

  for (const item of catalog) {
    const validStock = item.batches
      .filter((b) => !evaluateExpiry(b.expiryDate, 60, referenceDateIso).isExpired)
      .reduce((sum, b) => sum + b.qtyInSmallestUnit, 0);
    const minThreshold = item.minStock ?? 10;
    if (validStock <= 0) outOfStockCount += 1;
    else if (validStock <= minThreshold) lowStockCount += 1;

    for (const b of item.batches) {
      const exp = evaluateExpiry(b.expiryDate, 60, referenceDateIso);
      const val = b.qtyInSmallestUnit * b.costPerSmallestUnit;
      if (exp.isExpired) expiredValue += val;
      else if (exp.daysLeft <= 30) expiryRisk30d += val;
      else if (exp.daysLeft > 30 && exp.daysLeft <= 60) expiryRisk60d += val;
      else if (exp.daysLeft > 60 && exp.daysLeft <= 90) expiryRisk90d += val;
      else if (exp.daysLeft > 90 && exp.daysLeft <= 180) expiryRisk180d += val;
    }
  }

  // Gross profit and margin are strictly VAT-exclusive (netRevenueToday - batch cost)
  const grossProfitToday = Number((netRevenueToday - totalCost).toFixed(2));
  const marginPct = netRevenueToday > 0 ? Number(((grossProfitToday / netRevenueToday) * 100).toFixed(2)) : 0;
  const invoiceCount = scopedSales.filter((s) => !s.isReturn).length;
  const onlineOrdersPending = deliveryOrders.filter(
    (o) => o.status !== "Delivered" && o.status !== "Cancelled"
  ).length;
  const codCollectedToday = deliveryOrders
    .filter(
      (o) =>
        o.status === "Delivered" &&
        (dateScope === "all" || (o.deliveredAt && localDateIso(o.deliveredAt) === referenceDateIso))
    )
    .reduce((sum, o) => sum + (o.codAmount || 0), 0);

  const topItems = Array.from(topMap.values())
    .filter((i) => i.qty > 0)
    .sort((a, b) => b.revenue - a.revenue);

  return {
    revenueToday: Number(revenueToday.toFixed(2)),
    netRevenueToday: Number(netRevenueToday.toFixed(2)),
    vatToday: Number(vatToday.toFixed(2)),
    grossProfitToday,
    marginPct,
    invoiceCount,
    avgBasket: invoiceCount > 0 ? Number((netRevenueToday / invoiceCount).toFixed(2)) : 0,
    byPaymentMethod,
    rxRevenue: Number(rxRevenue.toFixed(2)),
    otcRevenue: Number(otcRevenue.toFixed(2)),
    cosmeticsRevenue: Number(cosmeticsRevenue.toFixed(2)),
    revenueLastWeek: Number(revenueLastWeek.toFixed(2)),
    expiredValue: Number(expiredValue.toFixed(2)),
    expiryRisk180d: Number(expiryRisk180d.toFixed(2)),
    expiryRisk30d: Number(expiryRisk30d.toFixed(2)),
    expiryRisk60d: Number(expiryRisk60d.toFixed(2)),
    expiryRisk90d: Number(expiryRisk90d.toFixed(2)),
    outOfStockCount,
    lowStockCount,
    etaQueuedCount: sales.filter((s) => s.syncStatus === "queued").length,
    quarantinePendingCount: sales.filter((s) => s.isReturn && !releasedReturnIds.has(s.offlineClientId)).length,
    insuranceReceivable: Number(insuranceReceivable.toFixed(2)),
    onlineOrdersPending,
    codCollectedToday: Number(codCollectedToday.toFixed(2)),
    topItems,
  };
}
