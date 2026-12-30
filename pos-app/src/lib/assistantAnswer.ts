import { CUR } from "./currency";
import { OfflineSaleRecord, PharmacyItem } from "../types/pharmacy";
import { evaluateExpiry } from "./expiry";
import { localDateIso } from "./localTime";

export type AssistantIntent = "expiry" | "top_items" | "daily_sales";
export interface AnswerRow {
  label: string;
  value: string;
}

const ANTIBIOTIC = /cillin|cef|mycin|micin|floxacin|cycline|sulfameth/i;
const asksAntibiotics = (q: string) => /antibiotic|antibiotik|\u0645\u0636\u0627\u062f/i.test(q);

export function detectIntent(question: string): AssistantIntent {
  if (/expir|\u0635\u0644\u0627\u062d\u064a\u0629|\u062a\u0646\u062a\u0647\u064a|verfall|ablauf/i.test(question)) return "expiry";
  if (asksAntibiotics(question) || /top|best.?selling|\u0623\u0643\u062b\u0631|\u0627\u0644\u0623\u0639\u0644\u0649|meistverkauft/i.test(question)) return "top_items";
  return "daily_sales";
}

/** Answer a business question from this device's own sales and stock (AI-ASK-01). */
export function answerFromLocalData(
  question: string,
  sales: OfflineSaleRecord[],
  catalog: PharmacyItem[],
  arabic: boolean,
  now = new Date()
): AnswerRow[] {
  const intent = detectIntent(question);
  if (intent === "expiry") {
    return catalog
      .flatMap((i) =>
        i.batches.map((b) => ({ i, b, exp: evaluateExpiry(b.expiryDate, 60, localDateIso(now)) }))
      )
      .filter(({ b, exp }) => b.qtyInSmallestUnit > 0 && exp.daysLeft <= 60)
      .sort((x, y) => x.b.expiryDate.localeCompare(y.b.expiryDate))
      .map(({ i, b }) => ({
        label: `${arabic ? i.brandNameAr : i.brandNameEn} (${b.batchNo}, ${b.expiryDate})`,
        value: `${(b.qtyInSmallestUnit * b.costPerSmallestUnit).toFixed(2)} ${CUR}`,
      }));
  }

  const days = intent === "top_items" ? 30 : 7;
  const since = new Date(now.getFullYear(), now.getMonth(), now.getDate() - days + 1).getTime();
  const recent = sales.filter((s) => Date.parse(s.createdAt) >= since);

  if (intent === "daily_sales") {
    const byDay = new Map<string, number>();
    for (const s of recent) {
      const day = localDateIso(s.createdAt);
      byDay.set(day, (byDay.get(day) || 0) + s.subtotal);
    }
    return [...byDay].sort((a, b) => b[0].localeCompare(a[0])).map(([label, v]) => ({ label, value: `${v.toFixed(2)} ${CUR}` }));
  }

  const generic = new Map(catalog.map((i) => [i.itemCode, i.genericName]));
  const byItem = new Map<string, number>();
  for (const l of recent.flatMap((s) => s.lines)) {
    if (asksAntibiotics(question) && !ANTIBIOTIC.test(generic.get(l.itemCode) || "")) continue;
    const name = arabic ? l.brandNameAr : l.brandNameEn;
    byItem.set(name, (byItem.get(name) || 0) + l.qty * l.unitPrice * (1 - l.discountPct / 100));
  }
  return [...byItem]
    .filter(([, v]) => v > 0)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 10)
    .map(([label, v]) => ({ label, value: `${v.toFixed(2)} ${CUR}` }));
}
