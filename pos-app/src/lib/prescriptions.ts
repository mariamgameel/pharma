import { CartLine, OfflineSaleRecord, PharmacyItem, PrescriptionItem, PrescriptionRecord } from "../types/pharmacy";
import { evaluateExpiry } from "./expiry";
import { lineUnits } from "./cartRules";
import { localDateIso } from "./localTime";

/** Short number a cashier can type, e.g. RX-T261229-7K3F. Letters that look like digits are left out. */
export function newPrescriptionId(existing: PrescriptionRecord[], now = new Date()): string {
  const chars = "ACDEFGHJKMNPQRTUVWXY3479";
  const day = `${now.getFullYear() % 100}${String(now.getMonth() + 1).padStart(2, "0")}${String(now.getDate()).padStart(2, "0")}`;
  for (;;) {
    const random = crypto.getRandomValues(new Uint8Array(5));
    const id = `RX-T${day}-${[...random].map((n) => chars[n % chars.length]).join("")}`;
    if (!existing.some((r) => r.id === id)) return id;
  }
}

export function findPrescription(ref: string, list: PrescriptionRecord[]): PrescriptionRecord | undefined {
  const wanted = ref.trim().toUpperCase();
  if (!wanted) return undefined;
  return list.find((r) => r.id.toUpperCase() === wanted || r.serverName?.toUpperCase() === wanted);
}

export interface RxLineState extends PrescriptionItem {
  dispensed: number;
  remaining: number;
}

/** Spread sold (or returned) units over the prescription: the same item first, then an equal medicine. */
function allocate(lines: RxLineState[], itemCode: string, units: number, catalog: PharmacyItem[]): number {
  const signature = (code: string) => catalog.find((i) => i.itemCode === code)?.activeIngredientSignature;
  const own = signature(itemCode);
  const matches = [
    ...lines.filter((l) => l.itemCode === itemCode),
    ...lines.filter((l) => l.itemCode !== itemCode && own && signature(l.itemCode) === own),
  ];
  let left = units;
  for (const l of matches) {
    const move = left > 0 ? Math.min(left, l.remaining) : Math.max(left, -l.dispensed);
    l.dispensed += move;
    l.remaining -= move;
    left -= move;
    if (left === 0) break;
  }
  return left;
}

/** What is dispensed and still owed on each line, counting sales made on this till (RX-07). */
export function prescriptionLines(
  rx: PrescriptionRecord,
  sales: OfflineSaleRecord[],
  catalog: PharmacyItem[]
): RxLineState[] {
  const lines = rx.items.map((i) => ({
    ...i,
    dispensed: i.dispensedBefore,
    remaining: Math.max(0, i.qty - i.dispensedBefore),
  }));
  for (const sale of sales) {
    if (sale.prescriptionRef !== rx.id && (!rx.serverName || sale.prescriptionRef !== rx.serverName)) continue;
    if (rx.importedAt && sale.createdAt <= rx.importedAt && !rx.pendingSaleIds?.includes(sale.offlineClientId)) continue;
    for (const l of sale.lines) {
      if (l.isRxOnly || l.isControlled || rx.items.some((i) => i.itemCode === l.itemCode)) {
        allocate(lines, l.itemCode, sale.isReturn ? -lineUnits(l) : lineUnits(l), catalog);
      }
    }
  }
  return lines;
}

export type RxProblem =
  | { kind: "not_found" }
  | { kind: "other_patient" }
  | { kind: "too_old"; days: number }
  | { kind: "future_date" }
  | { kind: "not_covered"; line: CartLine }
  | { kind: "too_much"; line: CartLine };

/** Used until the back office has sent the pharmacy's own limit; the same as its default. */
export const DEFAULT_RX_VALID_DAYS = 90;

/** Whether this prescription allows the cart to be sold. Only prescription medicines need to be covered. */
export function checkPrescription(
  ref: string,
  list: PrescriptionRecord[],
  cart: CartLine[],
  sales: OfflineSaleRecord[],
  catalog: PharmacyItem[],
  customerPhone?: string,
  validDays = DEFAULT_RX_VALID_DAYS,
  today = localDateIso()
): { rx: PrescriptionRecord } | { problem: RxProblem } {
  const rx = findPrescription(ref, list);
  if (!rx) return { problem: { kind: "not_found" } };
  if (customerPhone && rx.patientPhone && customerPhone !== rx.patientPhone) return { problem: { kind: "other_patient" } };
  const age = (Date.parse(today) - Date.parse(rx.date)) / 86_400_000;
  if (age < 0) return { problem: { kind: "future_date" } };
  if (!(age <= validDays)) return { problem: { kind: "too_old", days: validDays } };
  const lines = prescriptionLines(rx, sales, catalog);
  for (const l of cart) {
    if (!l.isRxOnly && !l.isControlled) continue;
    const covered = allocate(
      lines.map((x) => ({ ...x, dispensed: 0, remaining: 1 })),
      l.itemCode,
      1,
      catalog
    ) === 0;
    if (!covered) return { problem: { kind: "not_covered", line: l } };
    if (allocate(lines, l.itemCode, lineUnits(l), catalog) > 0) return { problem: { kind: "too_much", line: l } };
  }
  return { rx };
}

/** The prescription line behind a cart line, for its dose and warnings on the label. */
export function rxItemFor(rx: PrescriptionRecord, itemCode: string, catalog: PharmacyItem[]): PrescriptionItem | undefined {
  const signature = catalog.find((i) => i.itemCode === itemCode)?.activeIngredientSignature;
  return (
    rx.items.find((i) => i.itemCode === itemCode) ||
    rx.items.find((i) => signature && catalog.find((c) => c.itemCode === i.itemCode)?.activeIngredientSignature === signature)
  );
}

export function doseText(item: PrescriptionItem | undefined): string {
  return [item?.doseAr, item?.doseEn].map((d) => d?.trim()).filter(Boolean).join(" / ");
}

/** A sale line for this many units of one batch, in packs when they come out even. */
export function makeLine(
  item: PharmacyItem,
  batch: { batchNo: string; expiryDate: string },
  units: number,
  id: string,
  unitRate?: number
): CartLine {
  const perPack = Math.max(1, item.unitsPerPack);
  const asPacks = units % perPack === 0;
  const packPrice = unitRate === undefined ? item.packPrice : unitRate * perPack;
  return {
    id,
    itemCode: item.itemCode,
    brandNameAr: item.brandNameAr,
    brandNameEn: item.brandNameEn,
    batchNo: batch.batchNo,
    expiryDate: batch.expiryDate,
    sellingUnit: asPacks ? "pack" : "unit",
    unitsPerPack: item.unitsPerPack,
    qty: asPacks ? units / perPack : units,
    unitPrice: Number((asPacks ? packPrice : packPrice / perPack).toFixed(2)),
    discountPct: 0,
    vatRate: item.vatRate,
    isControlled: item.controlledSchedule !== "None",
    isRxOnly: item.isRxOnly,
  };
}

/** Take units from the batches that expire first. `taken` carries what earlier lines already took; `left` is the shortfall. */
export function pickLines(
  item: PharmacyItem,
  units: number,
  taken: Map<string, number>,
  idPrefix: string
): { lines: CartLine[]; left: number } {
  const lines: CartLine[] = [];
  let left = units;
  const batches = item.batches
    .filter((b) => b.qtyInSmallestUnit > 0 && !evaluateExpiry(b.expiryDate).isExpired)
    .sort((a, b) => a.expiryDate.localeCompare(b.expiryDate));
  for (const b of batches) {
    if (left <= 0) break;
    const key = `${item.itemCode}|${b.batchNo}`;
    const take = Math.min(left, b.qtyInSmallestUnit - (taken.get(key) || 0));
    if (take <= 0) continue;
    taken.set(key, (taken.get(key) || 0) + take);
    left -= take;
    lines.push(makeLine(item, b, take, `${idPrefix}-${b.batchNo}-${Date.now()}`));
  }
  return { lines, left };
}

/** Cart lines for what is still owed, earliest expiry first; `missing` lists items short of stock. */
export function cartFromPrescription(
  rx: PrescriptionRecord,
  sales: OfflineSaleRecord[],
  catalog: PharmacyItem[]
): { lines: CartLine[]; missing: PharmacyItem[] } {
  const cart: CartLine[] = [];
  const missing: PharmacyItem[] = [];
  const taken = new Map<string, number>();
  for (const owed of prescriptionLines(rx, sales, catalog)) {
    const item = catalog.find((i) => i.itemCode === owed.itemCode);
    if (!item || owed.remaining <= 0) continue;
    const { lines, left } = pickLines(item, owed.remaining, taken, `${item.itemCode}-${cart.length}`);
    cart.push(...lines);
    if (left > 0) missing.push(item);
  }
  return { lines: cart, missing };
}

/** Read a photo or PDF for storage. Photos are shrunk so the till's storage doesn't fill up. */
export async function readScan(file: File): Promise<string> {
  const toDataUrl = (blob: Blob) =>
    new Promise<string>((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(String(r.result));
      r.onerror = () => reject(r.error);
      r.readAsDataURL(blob);
    });
  if (file.type === "application/pdf") {
    if (file.size > 5 * 1024 * 1024) throw new Error("too_large");
    return toDataUrl(file);
  }
  if (!file.type.startsWith("image/")) throw new Error("wrong_type");
  const image = await createImageBitmap(file);
  const scale = Math.min(1, 1800 / Math.max(image.width, image.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(image.width * scale);
  canvas.height = Math.round(image.height * scale);
  const ctx = canvas.getContext("2d")!;
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/jpeg", 0.8);
}
