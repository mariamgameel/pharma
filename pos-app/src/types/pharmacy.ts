import type { Approval } from "../lib/approval";
export type Language = "ar" | "en" | "de";

export interface DrugBatch {
  batchNo: string;
  expiryDate: string; // YYYY-MM-DD
  qtyInSmallestUnit: number;
  costPerSmallestUnit: number;
}

export interface PharmacyItem {
  itemCode: string;
  brandNameAr: string;
  brandNameEn: string;
  genericName: string;
  activeIngredientSignature: string; // normalized INN+strength+form for CAT-03 alternatives
  dosageForm: string;
  shelf?: string;
  gtin: string;
  egsCode: string;
  packPrice: number;
  unitsPerPack: number; // e.g., 3 strips per box
  unitLabelAr: string;
  unitLabelEn: string;
  costPerPack: number;
  vatRate: number; // 0 for exempt Rx/registered meds, 0.14 for cosmetics/OTC in Egypt
  isRxOnly: boolean;
  controlledSchedule: "None" | "Schedule 1 (Narcotic)" | "Schedule 2 (Psychotropic)";
  minStock?: number;
  batches: DrugBatch[];
}

export type SellingUnit = "pack" | "unit";

export interface CartLine {
  id: string;
  itemCode: string;
  brandNameAr: string;
  brandNameEn: string;
  batchNo: string;
  expiryDate: string;
  gs1SerialNo?: string;
  sellingUnit: SellingUnit;
  unitsPerPack: number;
  qty: number;
  unitPrice: number;
  discountPct: number;
  vatRate: number;
  isControlled: boolean;
  isRxOnly?: boolean;
  fefoOverrideReason?: string;
  doseInstructions?: string;
  labelWarnings?: string;
}

export interface PrescriptionItem {
  itemCode: string;
  /** Prescribed quantity in the smallest sellable unit (strips). */
  qty: number;
  /** Already dispensed when this copy came from the back office; 0 for one recorded here. */
  dispensedBefore: number;
  doseAr: string;
  doseEn: string;
  warnings: string;
}

export interface PrescriptionRecord {
  /** Number given at the till, or the back-office number for one recorded there. */
  id: string;
  serverName?: string;
  patientName: string;
  patientPhone: string;
  /** Needed by the controlled-drug register (RX-03). */
  patientNationalId?: string;
  prescriberName: string;
  prescriberLicenseNo: string;
  date: string; // YYYY-MM-DD
  items: PrescriptionItem[];
  /** Photo or PDF as a data URL. */
  scan?: string;
  recordedBy: string;
  createdAt: string;
  /** When fetched from the back office; sales here before this are already in dispensedBefore. */
  importedAt?: string;
  /** Sales made here that the back office did not have yet when this copy was fetched. */
  pendingSaleIds?: string[];
  syncStatus: "queued" | "synced";
}

export interface PaymentSplit {
  method:
    | "Cash"
    | "Card"
    | "Vodafone Cash"
    | "InstaPay"
    | "mada"
    | "Apple Pay"
    | "STC Pay"
    | "Customer Credit"
    | "Insurance Share";
  amount: number;
  reference?: string;
}

export interface OfflineSaleRecord {
  offlineClientId: string;
  createdAt: string; // ISO timestamp
  posDevice: string;
  cashier: string;
  customerName: string;
  customerPhone?: string;
  isReturn: boolean;
  returnAgainst?: string;
  returnReason?: string;
  prescriptionRef?: string;
  approvedByPinUser?: string;
  approval?: Approval;
  insuranceCompany?: string;
  insuranceContract?: string;
  memberCardNo?: string;
  insuranceApprovalNo?: string;
  insurerShare?: number;
  patientShare?: number;
  loyaltyPointsRedeemed?: number;
  /** Money value of the points: what the customer paid less on a sale, or the part not refunded on a return. Never negative. */
  loyaltyDiscount?: number;
  voided?: boolean;
  status?: "voided";
  lines: CartLine[];
  payments: PaymentSplit[];
  cashTendered?: number;
  changeDue?: number;
  subtotal: number;
  taxTotal: number;
  grandTotal: number;
  syncStatus: "queued" | "synced" | "conflict";
  serverInvoice?: string;
  etaUuid?: string;
  etaQrUrl?: string;
}

export interface HeldCart {
  id: string;
  label: string;
  createdAt: string;
  lines: CartLine[];
  customerPhone?: string;
  useInsuranceSplit?: boolean;
  prescriptionRef?: string;
}

export interface ShiftCloseReport {
  shiftId: string;
  openedAt: string;
  closedAt: string;
  cashier: string;
  openingFloat: number;
  expectedCash: number;
  countedCash: number;
  overShort: number;
  totalSales: number;
  salesCount: number;
  denominations: Record<number, number>;
  /** Missing on shifts closed before shifts were sent to the back office; those are never sent. */
  syncStatus?: "queued" | "synced";
}

export interface PriceHistoryEntry {
  itemCode: string;
  brandNameEn: string;
  oldPrice: number;
  newPrice: number;
  changedAt: string;
  changedBy: string;
}

/** A submitted count waiting for PIN approval: quantity change per "itemCode:batchNo". */
export interface PendingStockCount {
  id?: string;
  deltas: Record<string, number>;
  value: number;
  submittedBy: string;
  submittedAt: string;
}

export type ConsentPurpose = "transactional" | "refill_reminders" | "marketing" | "ai_health_segments";

export interface CustomerConsentMap {
  transactional: boolean;
  refill_reminders: boolean;
  marketing: boolean;
  ai_health_segments: boolean;
}

export interface QueuedConsent {
  id: string;
  customerName: string;
  customerPhone: string;
  consents: CustomerConsentMap;
  language: Language;
  createdAt: string;
}

export interface InsuranceContract {
  name: string;
  contractCode: string;
  insurerName: string;
  policyClass: string;
  copayPct: number;
  /** For the whole visit, not for each line. 0 = no limit. */
  maxCopayCap: number;
  /** Items the insurer treats differently. An item without a rule is covered at the normal co-pay. */
  formulary?: { itemCode: string; covered: boolean; copayPct: number | null; needsApproval: boolean }[];
}

export interface CustomerProfile {
  /** The back office's own ID. Two customers can share a name, so names are never used to look one up there. */
  serverId?: string;
  phone: string;
  name: string;
  loyaltyPoints: number;
  chronicMeds: string[];
  insurer: string;
  copayPct: number;
  consents?: CustomerConsentMap;
}

export interface QuarantineDecision {
  returnId: string;
  action: "release" | "dispose";
  resolvedBy: string;
  resolvedAt: string;
}

export interface DeliveryOrderItem {
  /** Number given at the till, or the back-office number for an order entered there. */
  id: string;
  /** Back-office copy this one is based on; absent until first sent. */
  version?: string;
  channel: "Phone" | "WhatsApp" | "Customer App" | "Web Widget";
  customerName: string;
  phone: string;
  address: string;
  note?: string;
  /** Units are the smallest sellable unit. Batch and price are fixed when the order leaves. */
  items: { itemCode: string; units: number; batchNo?: string; expiryDate?: string; rate?: number }[];
  hasRx: boolean;
  /** The customer's prescription photo is on the order in the back office. */
  hasScan?: boolean;
  prescriptionRef?: string;
  /** Pharmacist's user account. */
  rxVerifiedBy?: string;
  rxApproval?: Approval;
  driver?: string;
  deliveryFee: number;
  codAmount?: number;
  /** The payment service confirmed the payment, so the driver collects nothing. */
  paidOnline?: boolean;
  dispatchedAt?: string;
  deliveredAt?: string;
  receivedBy?: string;
  cancelReason?: string;
  createdAt: string;
  status: "New" | "Rx Review" | "Confirmed" | "Out for Delivery" | "Delivered" | "Cancelled";
  syncStatus: "queued" | "synced";
  editedAt?: string;
  /** Why the back office refused the last change. */
  syncNote?: string;
  /** Someone else changed it first, so the last change made here was dropped. */
  changedElsewhere?: boolean;
}

/** Printed at the top of receipts and labels; kept in the back office. */
export interface PharmacyInfo {
  name_en: string;
  name_ar: string;
  tax_no: string;
  license_no: string;
  address: string;
  phone: string;
  footer: string;
  country_pack?: string;
  currency?: string;
  /** This till's stock location. */
  warehouse?: string;
  /** How old a prescription may be. */
  rx_valid_days?: number;
  arabic_digits?: boolean;
}

export interface FridgeReadingRecord {
  id: string;
  fridgeWarehouse: string;
  temperatureC: number;
  source: "Manual" | "IoT Sensor";
  outOfRange: boolean;
  severity: string;
  recordedAt: string;
  syncStatus: "queued" | "synced";
}

export interface InTransitTransferItem {
  itemCode: string;
  itemName: string;
  qty: number;
  batchNo: string;
}

export interface InTransitTransfer {
  name: string;
  postingDate: string;
  fromWarehouse: string;
  inTransitWarehouse: string;
  items: InTransitTransferItem[];
}
