import { DeliveryOrderItem, FridgeReadingRecord, InsuranceContract, InTransitTransfer, OfflineSaleRecord, PharmacyInfo, PrescriptionRecord, QueuedConsent, ShiftCloseReport } from "../types/pharmacy";
import { DeliverySettings, deliverySaleId, isOpenOrder } from "./delivery";
import { approvalPayload, saleItems } from "./approval";
import { ServerCatalog, StockChange, toPharmacyItem } from "./serverCatalog";
import { listOfflineSales, listPrescriptions, saveOfflineSale, savePrescription } from "./offlineDb";

export interface SyncConfig {
  erpBaseUrl: string;
  /** This till's stock location, once the back office has told us. */
  warehouse?: string;
  apiToken?: string;
  /** Shows the back office which till this is. */
  deviceKey?: string;
  company: string;
  posProfile: string;
}

/** Who is signed in, as the back office confirmed it. Kept in memory only, so closing the page or signing out ends it. */
let tillSession = "";
export function setTillSession(session: string | undefined) {
  tillSession = session || "";
}

function requestHeaders(config: SyncConfig): Record<string, string> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (config.apiToken) headers["Authorization"] = `token ${config.apiToken}`;
  if (config.deviceKey) headers["X-Till-Device"] = config.deviceKey;
  if (tillSession) headers["X-Till-Session"] = tillSession;
  return headers;
}

/** Sent to the window when the back office no longer accepts this till's key. */
export const TILL_DISCONNECTED = "till-disconnected";

/** Why the back office refused a sale, or undefined when it simply was not reachable. */
async function readRejection(resp: Response): Promise<string | undefined> {
  if (resp.status >= 502) return undefined;
  const body = await resp.json().catch(() => null);
  let message: string | undefined;
  try {
    message = JSON.parse(JSON.parse(body._server_messages).at(-1)).message;
  } catch {
    // No readable message; fall back to the error type.
  }
  const raw = String(message || body?.exception || body?.exc_type || `HTTP ${resp.status}`);
  if (resp.status === 403 && raw.includes("This till is not connected")) globalThis.dispatchEvent?.(new Event(TILL_DISCONNECTED));
  return raw.replace(/<[^>]+>/g, "").replace(/^[\w.]+(Error|Exception):\s*/, "").slice(0, 200);
}

/** Push queued offline sales oldest-first (FIFO), optionally only those made up to a given time. */
export async function syncQueuedSales(config: SyncConfig, madeUntil?: string): Promise<{ synced: number; conflicts: number; failed: number; rejectedReason?: string }> {
  const all = await listOfflineSales();
  const queued = all.filter((s) => s.syncStatus === "queued" && (!madeUntil || s.createdAt <= madeUntil));
  let synced = 0;
  let conflicts = 0;
  let failed = 0;
  let rejectedReason: string | undefined;

  // Server names of sales already sent, so a return queued offline points at its real invoice.
  const serverNames = new Map(all.filter((s) => s.serverInvoice).map((s) => [s.offlineClientId, s.serverInvoice!]));

  for (const sale of queued) {
    try {
      const resp = await fetch(
        `${config.erpBaseUrl.replace(/\/$/, "")}/api/method/nexus_pharmacy.api.pos.sync_offline_sale`,
        {
          method: "POST",
          headers: requestHeaders(config),
          body: JSON.stringify({
            payload_json: {
              offline_client_id: sale.offlineClientId,
              created_at: sale.createdAt,
              company: config.company,
              pos_profile: config.posProfile,
              pos_device: sale.posDevice,
              cashier: sale.cashier,
              customer: sale.customerName,
              customer_phone: sale.customerPhone,
              is_return: sale.isReturn ? 1 : 0,
              return_against: sale.returnAgainst && (serverNames.get(sale.returnAgainst) || sale.returnAgainst),
              return_reason: sale.returnReason,
              prescription: sale.prescriptionRef,
              approved_by_pin_user: sale.approvedByPinUser,
              approval: approvalPayload(sale.approval),
              insurance_company: sale.insuranceCompany,
              insurance_contract: sale.insuranceContract,
              member_card_no: sale.memberCardNo,
              insurance_approval_no: sale.insuranceApprovalNo,
              insurer_share: sale.insurerShare || 0,
              patient_share: sale.patientShare || 0,
              loyalty_points_redeemed: sale.loyaltyPointsRedeemed || 0,
              loyalty_discount: sale.loyaltyDiscount || 0,
              items: saleItems(sale.lines),
              payments: sale.payments.map((p) => ({
                mode_of_payment: p.method,
                amount: p.amount,
                reference_no: p.reference,
              })),
            },
          }),
        }
      );

      if (!resp.ok) {
        failed += 1;
        rejectedReason ??= await readRejection(resp);
        continue;
      }

      const data = await resp.json();
      const msg = data.message || {};
      const updated: OfflineSaleRecord = {
        ...sale,
        syncStatus: msg.status === "conflict_logged" ? "conflict" : "synced",
        serverInvoice: msg.pos_invoice,
        etaUuid: msg.tax_authority_uuid,
        etaQrUrl: msg.tax_qr_payload,
      };
      await saveOfflineSale(updated);
      if (updated.serverInvoice) serverNames.set(sale.offlineClientId, updated.serverInvoice);
      if (updated.syncStatus === "conflict") conflicts += 1;
      else synced += 1;
    } catch {
      failed += 1;
    }
  }

  return { synced, conflicts, failed, rejectedReason };
}

export async function callErp(config: SyncConfig, method: string, body: unknown, timeoutMs?: number): Promise<{ data?: any; reason?: string }> {
  try {
    const resp = await fetch(`${config.erpBaseUrl.replace(/\/$/, "")}/api/method/nexus_pharmacy.api.${method}`, {
      method: "POST",
      headers: requestHeaders(config),
      body: JSON.stringify(body),
      signal: timeoutMs ? AbortSignal.timeout(timeoutMs) : undefined,
    });
    return resp.ok ? { data: (await resp.json()).message || {} } : { reason: await readRejection(resp) };
  } catch {
    return {};
  }
}

/** Prescriptions go before sales: the back office refuses a prescription sale it has no record for. */
async function syncPrescriptions(config: SyncConfig): Promise<{ sent: number; failed: number; reason?: string }> {
  const out = { sent: 0, failed: 0, reason: undefined as string | undefined };
  const queued = (await listPrescriptions()).filter((r) => r.syncStatus === "queued").reverse();
  for (const rx of queued) {
    const { data, reason } = await callErp(config, "prescriptions.sync_prescription", {
      payload_json: {
        till_prescription_id: rx.id,
        company: config.company,
        patient_name: rx.patientName,
        patient_phone: rx.patientPhone,
        patient_national_id: rx.patientNationalId,
        prescriber_name: rx.prescriberName,
        prescriber_license_no: rx.prescriberLicenseNo,
        prescription_date: rx.date,
        recorded_by: rx.recordedBy,
        scan: rx.scan,
        items: rx.items.map((i) => ({
          item_code: i.itemCode,
          qty: i.qty,
          dosage_instructions_ar: i.doseAr,
          dosage_instructions_en: i.doseEn,
          warnings: i.warnings,
        })),
      },
    });
    if (!data) {
      out.failed += 1;
      out.reason ??= reason;
      if (!reason) break; // unreachable
      continue;
    }
    await savePrescription({ ...rx, syncStatus: "synced", serverName: data.prescription });
    out.sent += 1;
  }
  return out;
}

/** Look up one prescription by number in the back office, which checks the pharmacist's PIN itself. */
export async function fetchPrescription(
  config: SyncConfig,
  reference: string,
  approver: string,
  pin: string
): Promise<{ rx?: PrescriptionRecord; found: boolean; error?: string; offline?: boolean }> {
  const { data, reason } = await callErp(config, "prescriptions.find_prescription", {
    reference,
    approver_user: approver,
    pin,
  });
  if (!data) return { found: false, error: reason, offline: !reason };
  if (!data.found) return { found: false };
  const p = data.prescription;
  const now = new Date().toISOString();
  return {
    found: true,
    rx: {
      id: p.till_prescription_id || p.name,
      serverName: p.name,
      patientName: p.patient_name,
      patientPhone: p.patient_phone,
      prescriberName: p.prescriber_name,
      prescriberLicenseNo: p.prescriber_license_no,
      date: p.prescription_date,
      items: p.items.map((i: any) => ({
        itemCode: i.item_code,
        qty: i.qty,
        dispensedBefore: i.dispensed_qty,
        doseAr: i.dosage_instructions_ar,
        doseEn: i.dosage_instructions_en,
        warnings: i.warnings,
      })),
      recordedBy: approver,
      createdAt: now,
      importedAt: now,
      syncStatus: "synced",
    },
  };
}

/** Send stock counts and quarantine decisions. Returns the updated list; a refused one stays queued with the reason. */
export async function syncStockChanges(config: SyncConfig, changes: StockChange[]): Promise<StockChange[]> {
  const out: StockChange[] = [];
  let unreachable = false;
  for (const c of changes) {
    if (c.syncStatus === "synced" || unreachable) {
      out.push(c);
      continue;
    }
    const { data, reason } = await callErp(config, "till_catalog.sync_stock_change", {
      payload_json: {
        change_id: c.id,
        kind: c.kind,
        approved_by: c.approvedBy,
        approval: approvalPayload(c.approval),
        return_id: c.returnId,
        company: config.company,
        pos_profile: config.posProfile,
        lines: c.lines.map((l) => ({ item_code: l.itemCode, batch_no: l.batchNo, delta: l.delta })),
      },
    });
    unreachable = !data && !reason;
    if (!data) out.push(reason ? { ...c, note: reason } : c);
    else if (data.status === "waiting") out.push({ ...c, note: undefined });
    else out.push({ ...c, note: undefined, syncStatus: "synced" });
  }
  return out;
}

/** Send order changes and get the branch's open orders, or null when the back office can't be reached. */
export async function syncDeliveryOrders(
  config: SyncConfig,
  orders: DeliveryOrderItem[]
): Promise<{ results: { id: string; result: string; reason?: string }[]; orders: any[]; settings: DeliverySettings } | null> {
  const { data } = await callErp(config, "delivery.sync_delivery_orders", {
    payload_json: {
      company: config.company,
      pos_profile: config.posProfile,
      known: orders.filter((o) => o.syncStatus === "synced" && isOpenOrder(o)).map((o) => o.id),
      orders: orders
        .filter((o) => o.syncStatus === "queued")
        .map((o) => ({
          id: o.id,
          version: o.version,
          channel: o.channel,
          customer: o.customerName,
          phone: o.phone,
          address: o.address,
          note: o.note,
          status: o.status,
          prescription: o.prescriptionRef,
          rx_verified_by: o.rxVerifiedBy,
          approval: approvalPayload(o.rxApproval),
          driver: o.driver,
          delivery_fee: o.deliveryFee,
          cod_amount: o.codAmount,
          dispatched_at: o.dispatchedAt,
          delivered_at: o.deliveredAt,
          received_by: o.receivedBy,
          cancel_reason: o.cancelReason,
          sale_id: o.status === "Delivered" ? deliverySaleId(o) : undefined,
          items: o.items.map((i) => ({ item_code: i.itemCode, qty: i.units, batch_no: i.batchNo, rate: i.rate })),
        })),
    },
  });
  return Array.isArray(data?.orders) ? data : null;
}

/** Get the pharmacy's receipt details, and the tax numbers of sales that don't have theirs yet. Null when unreachable. */
export async function syncReceiptDetails(config: SyncConfig): Promise<PharmacyInfo | null> {
  // Older ones are past the tax authority's 24 hours; two days leaves room for a late answer.
  const since = new Date(Date.now() - 48 * 3_600_000).toISOString();
  const waiting = (await listOfflineSales())
    .filter((s) => s.syncStatus === "synced" && !s.etaUuid && s.createdAt > since)
    .slice(-20);
  const { data } = await callErp(config, "pos.get_receipt_details", {
    pos_profile: config.posProfile,
    sale_ids: waiting.map((s) => s.offlineClientId),
  });
  if (!data?.pharmacy) return null;
  for (const r of data.tax || []) {
    const sale = waiting.find((s) => s.offlineClientId === r.id);
    if (sale) await saveOfflineSale({ ...sale, etaUuid: r.uuid, etaQrUrl: r.qr || undefined });
  }
  return data.pharmacy;
}

/** Latest items, prices and stock, or null when the back office can't be reached or refuses. */
export async function fetchCatalog(
  config: SyncConfig,
  current: ServerCatalog | null,
  changes: StockChange[]
): Promise<ServerCatalog | null> {
  // Noted before asking: a sale made while the answer is on its way is not in it.
  const fetchedAt = new Date().toISOString();
  const pendingSaleIds = (await listOfflineSales()).filter((s) => s.syncStatus !== "synced").map((s) => s.offlineClientId);
  const pendingChangeIds = changes.filter((c) => c.syncStatus === "queued").map((c) => c.id);
  const { data } = await callErp(config, "till_catalog.get_till_catalog", {
    pos_profile: config.posProfile,
    known_version: current?.version,
  });
  if (!data) return null;
  const marks = { fetchedAt, pendingSaleIds, pendingChangeIds };
  if (data.unchanged && current) return { ...current, ...marks };
  if (!Array.isArray(data.items)) return null;
  return { version: data.version, items: data.items.map(toPharmacyItem), skipped: data.skipped || [], ...marks };
}

/** Send approved prices; the back office checks the PIN. Returns an error message or null. */
export async function sendPrices(
  config: SyncConfig,
  rows: { item_code: string; name: string; price: number; gtin?: string; is_rx_only?: boolean }[],
  approver: string,
  pin: string
): Promise<{ ok: boolean; reason?: string }> {
  const { data, reason } = await callErp(config, "till_catalog.apply_till_prices", {
    company: config.company,
    rows,
    approver_user: approver,
    pin,
  });
  return { ok: Boolean(data), reason };
}

/** Close the matching back-office session, which is when the sold stock is deducted there. */
async function sendShiftClose(config: SyncConfig, shift: ShiftCloseReport): Promise<{ ok: boolean; reason?: string }> {
  const { data, reason } = await callErp(config, "pos.sync_shift_close", {
    payload_json: {
      shift_id: shift.shiftId,
      opened_at: shift.openedAt,
      closed_at: shift.closedAt,
      cashier: shift.cashier,
      opening_float: shift.openingFloat,
      expected_cash: shift.expectedCash,
      counted_cash: shift.countedCash,
      company: config.company,
      pos_profile: config.posProfile,
    },
  });
  return { ok: Boolean(data), reason };
}

/**
 * Send everything waiting, in the order it happened: each closed shift goes right after its own sales, so two
 * shifts worked offline stay separate. A refused sale does not hold back its shift; it joins the next one.
 */
export async function syncAll(config: SyncConfig, shifts: ShiftCloseReport[]) {
  const total = { synced: 0, conflicts: 0, failed: 0, rejectedReason: undefined as string | undefined };
  const syncedShiftIds: string[] = [];
  const add = (r: Awaited<ReturnType<typeof syncQueuedSales>>) => {
    total.synced += r.synced;
    total.conflicts += r.conflicts;
    total.rejectedReason ??= r.rejectedReason;
  };

  const prescriptions = await syncPrescriptions(config);
  total.rejectedReason = prescriptions.reason;

  const waiting = shifts
    .filter((s) => s.syncStatus === "queued")
    .sort((a, b) => a.closedAt.localeCompare(b.closedAt));
  for (const shift of waiting) {
    const sales = await syncQueuedSales(config, shift.closedAt);
    add(sales);
    // Server unreachable: closing now would leave this shift's sales out of it.
    const unreachable = sales.failed > 0 && !sales.rejectedReason;
    const result = unreachable ? { ok: false } : await sendShiftClose(config, shift);
    if (!result.ok) {
      total.rejectedReason ??= result.reason;
      break;
    }
    syncedShiftIds.push(shift.shiftId);
  }
  const shiftsFailed = waiting.length - syncedShiftIds.length;

  // Sales are always sent, even behind a stuck shift: tax receipts have a 24-hour limit.
  const rest = await syncQueuedSales(config);
  add(rest);
  total.failed = rest.failed;
  return { ...total, syncedShiftIds, shiftsFailed, prescriptionsSent: prescriptions.sent, prescriptionsFailed: prescriptions.failed };
}

/** Active insurance contracts from ERPNext so the till can compute per-line co-pay splits offline. */
export async function fetchInsuranceContracts(config: SyncConfig): Promise<InsuranceContract[] | null> {
  const { data } = await callErp(config, "insurance.list_active_contracts", { company: config.company }, 10_000);
  if (!Array.isArray(data)) return null;
  return data.map((r: any) => ({
    name: String(r.name || ""),
    contractCode: String(r.contract_code || r.name || ""),
    insurerName: String(r.insurer_name || ""),
    policyClass: String(r.policy_class || ""),
    copayPct: Number(r.copay_pct || 0),
    maxCopayCap: Number(r.max_copay_cap || 0),
    formulary: (r.formulary || []).map((f: any) => ({
      itemCode: String(f.item_code || ""),
      covered: Boolean(f.covered),
      copayPct: f.copay_override_pct ?? null,
      needsApproval: Boolean(f.requires_prior_auth),
    })),
  }));
}

/** Push queued PDPL customer consent choices; returns the IDs that synced. */
export async function syncCustomerConsents(config: SyncConfig, queued: QueuedConsent[]): Promise<string[]> {
  const sent: string[] = [];
  for (const item of queued) {
    const { data, reason } = await callErp(config, "privacy.sync_customer_consents", {
      payload_json: {
        customer_name: item.customerName,
        customer_phone: item.customerPhone,
        consents: item.consents,
        channel: "POS",
        wording_version: "v1.0",
        language: item.language,
      },
    });
    if (!data) {
      if (!reason) break; // unreachable
      continue;
    }
    sent.push(item.id);
  }
  return sent;
}

/** Push queued cold-chain fridge readings; returns IDs synced. */
export async function syncFridgeReadings(config: SyncConfig, readings: FridgeReadingRecord[]): Promise<string[]> {
  const sent: string[] = [];
  for (const r of readings) {
    if (r.syncStatus !== "queued") continue;
    const { data, reason } = await callErp(config, "cold_chain.log_fridge_reading", {
      company: config.company,
      fridge_warehouse: r.fridgeWarehouse,
      temperature_c: r.temperatureC,
      source: r.source,
    });
    if (!data) {
      if (!reason) break;
      continue;
    }
    sent.push(r.id);
  }
  return sent;
}

export async function fetchIncomingTransfers(
  config: SyncConfig
): Promise<{ warehouses: string[]; inTransit: InTransitTransfer[]; error?: string }> {
  const { data, reason } = await callErp(config, "transfers.list_incoming_transfers", { company: config.company }, 10_000);
  if (!data) return { warehouses: [], inTransit: [], error: reason || "Back office unreachable." };
  return {
    warehouses: (data.warehouses || []).map((w: any) => String(w.name || "")),
    inTransit: (data.in_transit || []).map((t: any) => ({
      name: String(t.name || ""),
      postingDate: String(t.posting_date || ""),
      fromWarehouse: String(t.from_warehouse || ""),
      inTransitWarehouse: String(t.in_transit_warehouse || ""),
      items: (t.items || []).map((i: any) => ({
        itemCode: String(i.item_code || ""),
        itemName: String(i.item_name || i.item_code || ""),
        qty: Number(i.qty || 0),
        batchNo: String(i.batch_no || ""),
      })),
    })),
  };
}

export async function dispatchBranchTransfer(
  config: SyncConfig,
  sourceWarehouse: string,
  inTransitWarehouse: string,
  items: { item_code: string; batch_no?: string; qty: number }[]
): Promise<{ stockEntry?: string; error?: string }> {
  const { data, reason } = await callErp(config, "transfers.create_branch_transfer_dispatch", {
    company: config.company,
    source_warehouse: sourceWarehouse,
    in_transit_warehouse: inTransitWarehouse,
    items_json: JSON.stringify(items),
  });
  if (!data) return { error: reason || "Back office unreachable." };
  return { stockEntry: String(data.stock_entry || "") };
}

export async function receiveBranchTransferApi(
  config: SyncConfig,
  outgoingStockEntry: string,
  destinationWarehouse: string,
  receivedQuantities: Record<string, number>
): Promise<{ stockEntry?: string; discrepancies?: any[]; error?: string }> {
  const { data, reason } = await callErp(config, "transfers.receive_branch_transfer", {
    outgoing_stock_entry: outgoingStockEntry,
    destination_warehouse: destinationWarehouse,
    received_quantities_json: JSON.stringify(receivedQuantities),
  });
  if (!data) return { error: reason || "Back office unreachable." };
  return { stockEntry: String(data.stock_entry || ""), discrepancies: data.discrepancies || [] };
}

/** Fetch customer's live ERPNext Loyalty Program balance by phone. */
export async function fetchCustomerLoyaltyBalance(
  config: SyncConfig,
  phone: string
): Promise<{ loyaltyPoints: number; cashbackValue: number; loyaltyProgram?: string } | null> {
  if (!phone.trim()) return null;
  const { data } = await callErp(
    config,
    "loyalty_family.get_customer_loyalty_balance",
    { phone: phone.trim(), company: config.company },
    6_000
  );
  if (!data || !data.customer) return null;
  return {
    loyaltyPoints: Number(data.loyalty_points || 0),
    cashbackValue: Number(data.cashback_value || 0),
    loyaltyProgram: data.loyalty_program || undefined,
  };
}

export interface AiServiceAnalytics {
  available: boolean;
  cashier_anomalies: { cashier: string; reason: string; z_score?: number; metric?: string }[];
  segment_counts: Record<string, number>;
  customers_analyzed: number;
  addon?: boolean;
  partial?: boolean;
  winback: { customer: string; name: string; risk: number; offer: string }[];
  sales_anomalies: { date: string; branch: string; revenue: number; baseline_mean: number; direction: string }[];
  price_alerts: { item_code: string; supplier: string; last_purchase_price: number; current_supplier_price: number; change_pct: number }[];
  cohorts: { cohort_month: string; cohort_size: number; retention_pct: Record<string, number> }[];
  accuracy: { mape_pct: number; items: number; days: number } | null;
  benchmark: string;
}

/** Sync customer directory with loyalty balances and PHI-gated chronic profiles (POS-13). */
export async function fetchTillCustomers(
  config: SyncConfig
): Promise<{ id: string; name: string; phone: string; loyaltyPoints: number; chronicMeds: string[]; consents?: Record<string, boolean> }[] | null> {
  const { data } = await callErp(
    config,
    "loyalty_family.get_till_customers",
    { company: config.company },
    8_000
  );
  return Array.isArray(data) ? data : null;
}

/** Send a digital e-receipt to a customer via WhatsApp Business Cloud API (POS-10). */
export async function sendReceiptApi(
  config: SyncConfig,
  phone: string,
  invoiceName: string,
  channel: "WhatsApp" | "SMS" = "WhatsApp"
): Promise<{ ok: boolean; status?: string; error?: string }> {
  const { data, reason } = await callErp(
    config,
    "messaging.send_receipt_to_customer",
    { phone, invoice_name: invoiceName, channel },
    8_000
  );
  if (!data) return { ok: false, error: reason || "Back office unreachable." };
  return { ok: data.status === "sent", status: data.status, error: data.error || data.reason };
}

/** Void a paid POS Invoice on the back office with second-user PIN verification (ROLE-02). */
export async function voidPosInvoiceApi(
  config: SyncConfig,
  invoiceName: string,
  approverUser: string,
  pin: string,
  reason: string
): Promise<{ ok: boolean; error?: string }> {
  const { data, reason: err } = await callErp(
    config,
    "pos.void_pos_invoice",
    {
      invoice_name: invoiceName,
      approver_user: approverUser,
      pin,
      reason,
    },
    10_000
  );
  return data ? { ok: true } : { ok: false, error: err || "Back office unreachable." };
}

/** Execute live read-only tenant-scoped SQL for AI Data Assistant (AI-ASK-01). */
export async function executeAssistantQueryApi(
  config: SyncConfig,
  question: string
): Promise<{ allowed: boolean; answer: string; sql_query?: string; rows?: { label: string; value: string }[]; source?: string } | null> {
  const { data } = await callErp(
    config,
    "insights.execute_assistant_query",
    { company: config.company, question, branch: config.posProfile },
    8_000
  );
  return data && typeof data.allowed === "boolean" ? data : null;
}

/** Fetch in-app role notifications for the POS top bar bell (NOT-01). */
export async function fetchUserNotifications(
  config: SyncConfig
): Promise<{ name: string; subject: string; email_content?: string; read: number; creation: string }[] | null> {
  const { data } = await callErp(config, "notifications.get_user_notifications", { limit: 15 }, 6_000);
  return Array.isArray(data) ? data : null;
}

export async function markNotificationReadApi(config: SyncConfig, name: string): Promise<boolean> {
  const { data } = await callErp(config, "notifications.mark_notification_read", { name }, 5_000);
  return Boolean(data?.read);
}

/** Fetch cashier anomalies and pseudonymized customer segment counts from ai-service via ERPNext. */
export async function fetchAiServiceAnalytics(
  config: SyncConfig,
  branchWarehouse?: string | null
): Promise<AiServiceAnalytics | null> {
  const { data } = await callErp(
    config,
    "insights.get_ai_service_analytics",
    { company: config.company, branch_warehouse: branchWarehouse || null },
    60_000
  );
  return data ? (data as AiServiceAnalytics) : null;
}
