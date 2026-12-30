/**
 * Typed calls to the back office for the till's management screens. Each answers `ok: false` with the reason when it
 * was refused or couldn't be reached; the screen must show that and never report the work as done.
 */
import { callErp, SyncConfig } from "./sync";

type Values = Record<string, any>;

export interface ApiResult<T> {
  ok: boolean;
  data?: T;
  error: string;
}

async function call<T = Record<string, unknown>>(cfg: SyncConfig, method: string, body: Record<string, unknown>): Promise<ApiResult<T>> {
  const { data, reason } = await callErp(cfg, method, body, 60_000);
  return data !== undefined && data !== null ? { ok: true, data: data as T, error: "" } : { ok: false, error: reason || "Couldn't reach the back office. Nothing was changed." };
}

export const backofficeApi = {
  // Catalog & prices (CAT-03, CAT-04, CAT-06)
  getRegulatedPriceMismatches: (cfg: SyncConfig) => call<unknown[]>(cfg, "catalog.get_regulated_price_mismatches", {}),
  fixRegulatedPriceMismatch: (cfg: SyncConfig, item_code: string) => call(cfg, "catalog.fix_regulated_price_mismatch", { item_code }),
  compareSupplierPrices: (cfg: SyncConfig, item_code: string) => call<unknown[]>(cfg, "catalog.compare_supplier_prices", { item_code }),

  // Stock & near expiry (STK-09, BR-02, PUR-02/03/05)
  getSuggestedPos: (cfg: SyncConfig, warehouse: string) => call<unknown[]>(cfg, "transfers.get_suggested_purchase_orders", { warehouse }),
  createSuggestedPo: (cfg: SyncConfig, warehouse: string, supplier: string, items: unknown[]) =>
    call<{ purchase_order: string; lines: number }>(cfg, "transfers.create_purchase_order_from_suggestions", {
      company: cfg.company,
      warehouse,
      supplier,
      items_json: JSON.stringify(items),
    }),
  receivePoScan: (cfg: SyncConfig, po_name: string, warehouse: string, lines: unknown[], create_draft_invoice = true) =>
    call<{ purchase_receipt: string }>(cfg, "transfers.receive_purchase_order_scan", {
      po_name,
      warehouse,
      scanned_lines_json: JSON.stringify(lines),
      create_draft_invoice,
    }),
  createSupplierReturn: (cfg: SyncConfig, warehouse: string, item_code: string, batch_no: string, qty: number, supplier?: string) =>
    call<{ purchase_receipt: string }>(cfg, "transfers.create_near_expiry_supplier_return", {
      company: cfg.company,
      warehouse,
      item_code,
      batch_no,
      qty,
      supplier,
    }),
  createSupplierCreditNote: (cfg: SyncConfig, supplier: string, items: unknown[], reason: string) =>
    call<{ purchase_invoice: string }>(cfg, "transfers.create_supplier_credit_note", {
      company: cfg.company,
      supplier,
      items_json: JSON.stringify(items),
      reason,
    }),
  applyNearExpiryMarkdown: (cfg: SyncConfig, item_code: string, discount_pct: number) =>
    call(cfg, "transfers.apply_near_expiry_markdown", { company: cfg.company, item_code, discount_pct }),
  createTransferRequest: (cfg: SyncConfig, requesting_warehouse: string, source_warehouse: string, items: unknown[]) =>
    call(cfg, "transfers.create_transfer_request", {
      company: cfg.company,
      requesting_warehouse,
      source_warehouse,
      items_json: JSON.stringify(items),
    }),
  sendPoToSupplier: (cfg: SyncConfig, po_name: string, channel: "whatsapp" | "email" | "distributor") =>
    call<{ status: string; reason?: string; error?: string }>(cfg, "messaging.send_po_to_supplier", { po_name, channel }),

  // Controlled-drug register & national e-prescriptions (RX-03, RX-05)
  getControlledRegister: (cfg: SyncConfig, from_date?: string, to_date?: string) =>
    call<{ count: number; entries: unknown[] }>(cfg, "prescriptions.get_controlled_drug_register", { company: cfg.company, from_date, to_date }),
  fetchNationalErx: (cfg: SyncConfig, erx_id: string, national_id: string, country_pack: string) =>
    call(cfg, "prescriptions.fetch_national_erx", { erx_id, national_id, country_pack }),

  // Insurance & NPHIES (INS-01..05)
  checkNphiesEligibility: (cfg: SyncConfig, member_id: string, payer_id: string, patient_name: string) =>
    call(cfg, "insurance.check_nphies_eligibility", { company: cfg.company, member_id, payer_id, patient_name }),
  exportTpaBatch: (cfg: SyncConfig, claim_names: string[], format: "csv" | "xlsx" | "pdf") =>
    call<Record<string, string>>(
      cfg,
      format === "xlsx" ? "insurance.export_tpa_batch_xlsx" : format === "pdf" ? "insurance.export_tpa_batch_pdf" : "insurance.export_tpa_batch",
      { claim_names: JSON.stringify(claim_names) }
    ),
  resubmitClaim: (cfg: SyncConfig, claim_name: string, correction_note: string, corrected_amount?: number) =>
    call(cfg, "insurance.resubmit_claim", { claim_name, correction_note, corrected_amount }),

  // Drivers' cash (DEL-03)
  getDriverSettlement: (cfg: SyncConfig) => call<{ drivers: unknown[] }>(cfg, "delivery.get_driver_cod_settlement", { company: cfg.company }),
  settleDriverCod: (cfg: SyncConfig, driver: string, cash_handed_in: number) =>
    call(cfg, "delivery.settle_driver_cod", { company: cfg.company, driver, cash_handed_in }),

  // Customers, family & privacy (CUS-03, DP-05, DP-07, DP-10)
  listFamilyMembers: (cfg: SyncConfig, customer_or_phone: string) =>
    call<{ name: string; member_name: string; relationship: string; birth_year?: number }[]>(cfg, "loyalty_family.list_family_members", { customer_or_phone }),
  addFamilyMember: (cfg: SyncConfig, customer_or_phone: string, member_name: string, relationship: string, birth_year?: number) =>
    call(cfg, "loyalty_family.add_family_member", { customer_or_phone, member_name, relationship, birth_year }),
  exportCustomerData: (cfg: SyncConfig, customer: string) => call(cfg, "privacy.export_customer_data", { customer }),
  anonymizeCustomer: (cfg: SyncConfig, customer: string, reason: string) => call(cfg, "privacy.anonymize_customer", { customer, reason }),
  generateBreachDraft: (cfg: SyncConfig, incident_name: string, audience: "authority" | "data_subjects", language: string) =>
    call(cfg, "privacy.generate_breach_notification_draft", { incident_name, audience, language: language === "ar" ? "ar" : "en" }),

  // Accounting & compliance (ACC-05)
  exportAccountingJournals: (cfg: SyncConfig, from_date: string, to_date: string, target_system: string) =>
    call<{ filename: string; count: number; csv: string; xlsx_base64: string }>(cfg, "accounting_export.export_gl_journals", {
      company: cfg.company,
      from_date,
      to_date,
      target_system,
    }),
  retryFailedCompliance: (cfg: SyncConfig) =>
    call<{ requeued: number }>(cfg, "dashboard.retry_failed_compliance_messages", { company: cfg.company }),

  // The owner's home screen (SRS 4.13)
  getHomeDashboard: (cfg: SyncConfig, from_date: string, to_date: string, branch_warehouse?: string) =>
    call<Values>(cfg, "dashboard.get_home_dashboard", { company: cfg.company, from_date, to_date, branch_warehouse: branch_warehouse || null }),

  // Reports (REP-01..06)
  listReports: (cfg: SyncConfig) => call<Values[]>(cfg, "reports.list_reports", {}),
  runReport: (cfg: SyncConfig, key: string, from_date: string, to_date: string, branch?: string) =>
    call<ReportData>(cfg, "reports.run_report", { key, company: cfg.company, from_date, to_date, branch: branch || null }),
  exportReport: (cfg: SyncConfig, key: string, file_format: string, from_date: string, to_date: string, language: string, branch?: string) =>
    call<{ filename: string; content_base64: string }>(cfg, "reports.export_report", { key, company: cfg.company, file_format, from_date, to_date, branch: branch || null, language }),
  listReportSchedules: (cfg: SyncConfig) => call<Values[]>(cfg, "reports.list_report_schedules", { company: cfg.company }),
  saveReportSchedule: (cfg: SyncConfig, v: Values) => call(cfg, "reports.save_report_schedule", { company: cfg.company, ...v }),

  // Accounts (ACC-02..05)
  getExpenseOptions: (cfg: SyncConfig) => call<Values>(cfg, "office.get_expense_options", { company: cfg.company }),
  recordExpense: (cfg: SyncConfig, v: Values) => call<{ name: string }>(cfg, "office.record_expense", { company: cfg.company, ...v }),
  receiveCustomerPayment: (cfg: SyncConfig, v: Values) => call<{ name: string; still_owed: number }>(cfg, "office.receive_customer_payment", { company: cfg.company, ...v }),
  getFinancials: (cfg: SyncConfig, from_date: string, to_date: string) => call<Values>(cfg, "office.get_financials", { company: cfg.company, from_date, to_date }),

  // Suppliers and orders (PUR-01..06, BR-04)
  listSuppliers: (cfg: SyncConfig) => call<Values[]>(cfg, "office.list_suppliers", { company: cfg.company }),
  getSupplierLedger: (cfg: SyncConfig, supplier: string) => call<Values[]>(cfg, "office.get_supplier_ledger", { company: cfg.company, supplier }),
  saveSupplier: (cfg: SyncConfig, supplier_name: string, values: Values, supplier?: string) =>
    call(cfg, "office.save_supplier", { company: cfg.company, supplier_name, values_json: JSON.stringify(values), supplier }),
  saveSupplierPrice: (cfg: SyncConfig, supplier: string, item_code: string, rate: string) => call(cfg, "office.save_supplier_price", { supplier, item_code, rate }),
  listPurchaseOrders: (cfg: SyncConfig) => call<Values[]>(cfg, "office.list_purchase_orders", { company: cfg.company, status: "open" }),
  createPurchaseOrder: (cfg: SyncConfig, warehouse: string, supplier: string, items: unknown[]) =>
    call<{ purchase_order: string; grand_total: number }>(cfg, "office.create_purchase_order", { company: cfg.company, warehouse, supplier, items_json: JSON.stringify(items) }),
  approvePurchaseOrder: (cfg: SyncConfig, name: string) => call(cfg, "office.approve_purchase_order", { name }),
  allocateFromCentral: (cfg: SyncConfig, central_warehouse: string, supplier: string) =>
    call<{ purchase_order: string | null; allocations: Values[]; message?: string }>(cfg, "transfers.create_consolidated_po_and_allocations", { company: cfg.company, central_warehouse, supplier }),
  listTransferRequests: (cfg: SyncConfig) => call<Values[]>(cfg, "office.list_transfer_requests", { company: cfg.company }),
  readSupplierInvoice: (cfg: SyncConfig, file_b64: string, filename: string) => call<Values>(cfg, "office.read_supplier_invoice", { company: cfg.company, file_b64, filename }),

  // Claims (INS-03..05)
  listClaims: (cfg: SyncConfig, status?: string) => call<Values[]>(cfg, "office.list_claims", { company: cfg.company, status: status || null }),
  decideClaim: (cfg: SyncConfig, claim_name: string, decision: string, reason: string, insurer_claim_no: string) => call(cfg, "office.decide_claim", { claim_name, decision, reason, insurer_claim_no }),
  matchClaimPayment: (cfg: SyncConfig, payment_reference: string, lines: { claim: string; amount: string }[], mode: string, paid_on: string) =>
    call<{ total: number; claims: number; short: Values[] }>(cfg, "office.match_claim_payment", { company: cfg.company, payment_reference, lines_json: JSON.stringify(lines), mode, paid_on }),
  submitNphiesClaim: (cfg: SyncConfig, claim_name: string, use: string) => call(cfg, "insurance.submit_nphies_claim", { claim_name, use }),
  getNphiesStatus: (cfg: SyncConfig, claim_name: string) => call<Values>(cfg, "office.get_nphies_status", { claim_name }),

  // Items and stock (CAT-02..07, STK-04, STK-06)
  getItemCard: (cfg: SyncConfig, item_code: string) => call<Values>(cfg, "office.get_item_card", { company: cfg.company, item_code }),
  saveItem: (cfg: SyncConfig, item_code: string, values: Values) => call<{ item_code: string; created: boolean }>(cfg, "office.save_item", { company: cfg.company, item_code, values_json: JSON.stringify(values) }),
  adjustStock: (cfg: SyncConfig, v: Values) => call<{ stock_entry: string }>(cfg, "office.adjust_stock", { company: cfg.company, ...v }),
  listImportColumns: (cfg: SyncConfig) => call<string[]>(cfg, "office.list_price_import_columns", {}),
  previewMappedImport: (cfg: SyncConfig, file_b64: string, filename: string, mapping: Values) =>
    call<Values>(cfg, "catalog_import.preview_mapped_catalog_import", { file_b64, filename, column_mapping_json: JSON.stringify(mapping) }),
  commitMappedImport: (cfg: SyncConfig, rows: unknown[], source_label: string) =>
    call<Values>(cfg, "catalog_import.commit_mapped_catalog_import", { company: cfg.company, rows_json: JSON.stringify(rows), source_label }),

  // Customers (CUS-01, CUS-04, AI-CUS-01, RX-06)
  getCustomerProfile: (cfg: SyncConfig, customer: string) => call<Values>(cfg, "office.get_customer_profile", { company: cfg.company, customer }),
  saveCustomerDetails: (cfg: SyncConfig, customer: string, values: Values) => call(cfg, "office.save_customer_details", { company: cfg.company, customer, values_json: JSON.stringify(values) }),
  getCustomer360: (cfg: SyncConfig, customer: string) => call<Values>(cfg, "insights.get_customer_360", { company: cfg.company, customer }),
  sendRefillReminders: (cfg: SyncConfig, days_ahead: number) => call<Values>(cfg, "messaging.send_refill_reminders", { company: cfg.company, days_ahead }),
  listCampaigns: (cfg: SyncConfig) => call<Values[]>(cfg, "alerts.list_campaigns", { company: cfg.company }),
  saveCampaign: (cfg: SyncConfig, v: Values) => call(cfg, "alerts.save_campaign", { company: cfg.company, ...v }),
  approveCampaign: (cfg: SyncConfig, name: string) => call(cfg, "alerts.approve_campaign", { name }),

  // Privacy and authorities (CMP-SA-03, DP-06, DP-07, DP-10)
  getPrivacyRecords: (cfg: SyncConfig) => call<Values>(cfg, "office.get_privacy_records", { company: cfg.company }),
  saveBreach: (cfg: SyncConfig, v: Values) => call<Values>(cfg, "office.save_breach", { company: cfg.company, ...v }),
  saveProcessingActivity: (cfg: SyncConfig, values: Values) => call(cfg, "office.save_processing_activity", { company: cfg.company, values_json: JSON.stringify(values) }),
  listShortageNotices: (cfg: SyncConfig) => call<Values[]>(cfg, "office.list_shortage_notices", { company: cfg.company }),
  fileShortageNotice: (cfg: SyncConfig, v: Values) => call<Values>(cfg, "office.file_shortage_notice", { company: cfg.company, ...v }),

  // Delivery (DEL-04, DEL-05)
  listDeliveryZones: (cfg: SyncConfig) => call<Values[]>(cfg, "office.list_delivery_zones", { company: cfg.company }),
  saveDeliveryZone: (cfg: SyncConfig, branch_warehouse: string, zone_name: string, values: Values, name?: string) =>
    call(cfg, "office.save_delivery_zone", { company: cfg.company, branch_warehouse, zone_name, values_json: JSON.stringify(values), name }),
  sendToCourier: (cfg: SyncConfig, order: string, city: string) => call<Values>(cfg, "integrations.send_to_courier", { order, city }),
  checkCourier: (cfg: SyncConfig, order: string) => call<Values>(cfg, "integrations.check_courier", { order }),
  suggestBranch: (cfg: SyncConfig, order: string) => call<{ branch: string | null; current: string }>(cfg, "integrations.suggest_branch", { order }),
  moveOrder: (cfg: SyncConfig, order: string, branch: string) => call(cfg, "integrations.move_order", { order, branch }),

  // Settings, notifications, audit log (NOT-01..03, NFR-06, NFR-09)
  getSettings: (cfg: SyncConfig) => call<Values>(cfg, "office.get_settings", { company: cfg.company }),
  saveSettings: (cfg: SyncConfig, values: Values) => call(cfg, "office.save_settings", { company: cfg.company, values_json: JSON.stringify(values) }),
  listAuditLog: (cfg: SyncConfig, from_date: string, to_date: string, search: string) => call<Values[]>(cfg, "office.list_audit_log", { company: cfg.company, from_date, to_date, search }),
  getPushKey: (cfg: SyncConfig) => call<{ public_key: string }>(cfg, "alerts.get_push_key", {}),
  savePushSubscription: (cfg: SyncConfig, sub: unknown) => call(cfg, "alerts.save_push_subscription", { subscription_json: JSON.stringify(sub) }),
};

export interface ReportData {
  key: string;
  title: Record<string, string>;
  columns: { field: string; type: "text" | "date" | "int" | "number" | "money" | "percent"; label: Record<string, string> }[];
  rows: Values[];
  totals: Record<string, number>;
  cut_off: boolean;
}

/** A chosen file as the back office takes it. */
export const fileBase64 = (file: File) =>
  new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] || "");
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
