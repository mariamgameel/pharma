import { CartLine, InsuranceContract } from "../types/pharmacy";

/** Samples for `npm run dev`. A real till only offers the contracts kept in the back office. */
export const DEFAULT_INSURANCE_CONTRACTS: InsuranceContract[] = !import.meta.env.DEV ? [] : [
  { name: "AXA-EG-VIP", contractCode: "AXA-EG-VIP", insurerName: "AXA Egypt", policyClass: "VIP", copayPct: 10, maxCopayCap: 150 },
  { name: "BUPA-EG-A", contractCode: "BUPA-EG-A", insurerName: "Bupa Global Egypt", policyClass: "Class A", copayPct: 20, maxCopayCap: 250 },
  { name: "NEXTCARE-EG-B", contractCode: "NEXTCARE-EG-B", insurerName: "NextCare Egypt", policyClass: "Class B", copayPct: 25, maxCopayCap: 0 },
];

export interface LineInsuranceSplit {
  lineId: string;
  itemCode: string;
  lineTotal: number;
  patientShare: number;
  insurerShare: number;
}

const money = (n: number) => Number(n.toFixed(2));

/** The same split as the back office's `contract_split` (INS-02): item rules first, then one co-pay limit for the visit. */
export function computeInsuranceSplit(
  lines: CartLine[],
  copayPct: number,
  maxCopayCap = 0,
  formulary: InsuranceContract["formulary"] = []
): { patientShare: number; insurerShare: number; lines: LineInsuranceSplit[]; needsApproval: boolean } {
  const out: LineInsuranceSplit[] = [];
  const covered: LineInsuranceSplit[] = [];
  let needsApproval = false;

  for (const line of lines) {
    const gross = line.qty * line.unitPrice;
    const net = gross * (1 - line.discountPct / 100);
    const lineTotal = Math.max(0, money(net * (1 + line.vatRate)));
    const rule = formulary.find((f) => f.itemCode === line.itemCode);
    const isCovered = rule ? rule.covered : true;
    const pct = isCovered ? Math.max(0, Math.min(100, rule?.copayPct ?? copayPct)) : 100;
    const patientShare = money(lineTotal * (pct / 100));
    const row = { lineId: line.id, itemCode: line.itemCode, lineTotal, patientShare, insurerShare: money(lineTotal - patientShare) };
    out.push(row);
    if (isCovered && lineTotal > 0) covered.push(row);
    needsApproval ||= Boolean(rule?.needsApproval);
  }

  const total = money(covered.reduce((s, r) => s + r.patientShare, 0));
  if (maxCopayCap > 0 && total > maxCopayCap) {
    let left = maxCopayCap;
    covered.forEach((r, i) => {
      // The last line takes what the rounding left over.
      r.patientShare = i < covered.length - 1 ? money((r.patientShare * maxCopayCap) / total) : Math.max(0, money(left));
      left -= r.patientShare;
      r.insurerShare = money(r.lineTotal - r.patientShare);
    });
  }

  return {
    patientShare: money(out.reduce((s, r) => s + r.patientShare, 0)),
    insurerShare: money(out.reduce((s, r) => s + r.insurerShare, 0)),
    lines: out,
    needsApproval,
  };
}
