import { CartLine, PharmacyItem } from "../types/pharmacy";

export interface DrugInteractionWarning {
  ingredients: [string, string];
  severity: "Contraindicated" | "Major" | "Moderate";
  note: string;
}

/** Reference DDI matrix mirroring backend `phase3.REFERENCE_DDI_MATRIX` (CAT-07, non-medical-device aid). */
const REFERENCE_DDI_PAIRS: { a: string; b: string; severity: DrugInteractionWarning["severity"]; note: string }[] = [
  {
    a: "warfarin",
    b: "aspirin",
    severity: "Major",
    note: "Increased bleeding risk. Reference aid only — pharmacist clinical judgment required.",
  },
  {
    a: "warfarin",
    b: "ibuprofen",
    severity: "Major",
    note: "NSAIDs increase anticoagulant bleeding risk. Reference aid only.",
  },
  {
    a: "sildenafil",
    b: "nitroglycerin",
    severity: "Contraindicated",
    note: "Risk of severe hypotension. Reference aid only.",
  },
  {
    a: "ciprofloxacin",
    b: "calcium",
    severity: "Moderate",
    note: "Reduced antibiotic absorption; separate administration times. Reference aid only.",
  },
];

function extractIngredientTokens(item: PharmacyItem): string[] {
  const raw = `${item.genericName || ""} ${item.activeIngredientSignature || ""} ${item.brandNameEn || ""}`.toLowerCase();
  const tokens = raw.split(/[^a-z]+/).filter((t) => t.length >= 4);
  return Array.from(new Set(tokens));
}

export function checkCartInteractions(cart: CartLine[], catalog: PharmacyItem[]): DrugInteractionWarning[] {
  const byCode = new Map(catalog.map((c) => [c.itemCode, c]));
  const present = new Set<string>();
  for (const line of cart) {
    const item = byCode.get(line.itemCode);
    if (!item) continue;
    for (const tok of extractIngredientTokens(item)) present.add(tok);
  }
  const warnings: DrugInteractionWarning[] = [];
  for (const pair of REFERENCE_DDI_PAIRS) {
    if (present.has(pair.a) && present.has(pair.b)) {
      warnings.push({
        ingredients: [pair.a, pair.b],
        severity: pair.severity,
        note: pair.note,
      });
    }
  }
  return warnings;
}
