import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeftRight,
  BarChart3,
  BookOpen,
  CalendarClock,
  CalendarX,
  CheckCircle2,
  ClipboardList,
  Cloud,
  CloudOff,
  FileText,
  Home,
  Layers,
  Lock,
  Moon,
  Package,
  PanelLeftClose,
  PanelLeftOpen,
  Printer,
  Clock,
  Settings,
  Receipt,
  RefreshCw,
  Search,
  Shield,
  ShieldAlert,
  ShieldCheck,
  ShoppingBag,
  ShoppingCart,
  Sparkles,
  Sun,
  Tag,
  Truck,
  Umbrella,
  Users,
  X,
} from "lucide-react";
import { DEMO_CATALOG } from "./data/demoCatalog";
import { AccountingReportsPanel } from "./components/AccountingReportsPanel";
import { AiInsightsPanel } from "./components/AiInsightsPanel";
import { CatalogPanel } from "./components/CatalogPanel";
import { CompliancePrivacyPanel } from "./components/CompliancePrivacyPanel";
import { CustomersPanel } from "./components/CustomersPanel";
import { InsurancePanel } from "./components/InsurancePanel";
import { PurchasingPanel } from "./components/PurchasingPanel";
import { SettingsAdminPanel } from "./components/SettingsAdminPanel";
import { StockOverviewPanel } from "./components/StockOverviewPanel";
import { localDateIso } from "./lib/localTime";
import { Approval, deliveryDetails, saleDetails, stockDetails } from "./lib/approval";
import { checkPin, fetchStaff, PinPurpose, SIGNED_OUT, StaffMember } from "./lib/staff";
import { createInsightDraft, fetchInsights, InsightsAnswer, visibleInsights } from "./lib/insights";
import { DeliveryQueuePanel } from "./components/DeliveryQueuePanel";
import { OtcKioskPanel } from "./components/OtcKioskPanel";
import { OwnerDashboard } from "./components/OwnerDashboard";
import { ApproverOption, PinKeypadDialog } from "./components/PinKeypadDialog";
import { PrescriptionsPanel } from "./components/PrescriptionsPanel";
import { PriceImportPanel } from "./components/PriceImportPanel";
import { QuarantinePanel } from "./components/QuarantinePanel";
import { StockCountPanel } from "./components/StockCountPanel";
import { TransfersPanel } from "./components/TransfersPanel";
import { PrinterDialog } from "./components/PrinterDialog";
import { receiptBytes } from "./lib/escpos";
import { DEFAULT_PRINTER, printHtml, PrinterError, PrinterSettings, sendToPrinter } from "./lib/printer";
import { AlternativeSort, evaluateExpiry, findAlternatives, pickFefoBatch } from "./lib/expiry";
import {
  findUnsellableLine,
  gtinMatches,
  isSerialSold,
  maxQtyForLine,
  withCartReservations,
} from "./lib/cartRules";
import { parseGs1DataMatrix } from "./lib/gs1";
import { MAX_ROWS } from "./lib/serverCatalog";
import {
  deliverySale,
  deliverySaleId,
  DeliverySettings,
  heldSales,
  holdForDelivery,
  lockItems,
  mergeOrders,
  orderLines,
  orderTotal,
} from "./lib/delivery";
import { localDateTime } from "./lib/localTime";
import { tr } from "./lib/i18n";
import {
  deleteHeldCart,
  getOldestQueueAgeHours,
  listHeldCarts,
  listOfflineSales,
  listPrescriptions,
  loadKvState,
  saveHeldCart,
  saveKvState,
  saveOfflineSale,
  savePrescription, protectStoredData } from "./lib/offlineDb";
import { PriceDiffPreviewRow } from "./lib/phase1Helpers";
import { escapeHtml, receiptHtml, receiptRows } from "./lib/receipt";
import { createQuarantineReturnSale, getReturnedQtyByLine } from "./lib/returns";
import { cartFromPrescription, checkPrescription, doseText, findPrescription, makeLine, rxItemFor } from "./lib/prescriptions";
import { applyLocalChanges, releaseLines, ServerCatalog, StockChange } from "./lib/serverCatalog";
import { fetchCatalog, fetchCustomerLoyaltyBalance, fetchInsuranceContracts, fetchPrescription, fetchTillCustomers, fetchUserNotifications, markNotificationReadApi, sendPrices, sendReceiptApi, setTillSession, syncAll, syncCustomerConsents, syncDeliveryOrders, syncFridgeReadings, syncReceiptDetails, syncStockChanges, voidPosInvoiceApi } from "./lib/sync";
import { ERP_CONFIG } from "./lib/tillIdentity";
import { publishCfdState } from "./lib/cfd";
import { arabicDigitsInHtml, showArabicDigits } from "./lib/arabicDigits";
import { CUR, denominations, setCurrency } from "./lib/currency";
import { CameraScan, canScanWithCamera } from "./components/CameraScan";
import { computeInsuranceSplit, DEFAULT_INSURANCE_CONTRACTS } from "./lib/insurance";
import { checkCartInteractions } from "./lib/interactions";
import {
  CartLine,
  ConsentPurpose,
  CustomerConsentMap,
  CustomerProfile,
  DeliveryOrderItem,
  FridgeReadingRecord,
  HeldCart,
  InsuranceContract,
  Language,
  OfflineSaleRecord,
  PaymentSplit,
  PendingStockCount,
  PharmacyInfo,
  PharmacyItem,
  PrescriptionRecord,
  PriceHistoryEntry,
  QuarantineDecision,
  QueuedConsent,
  SellingUnit,
  ShiftCloseReport,
} from "./types/pharmacy";

/** For someone whose own limit the back office has not sent yet. */
const DEFAULT_MAX_DISCOUNT = 5;
const newId = (prefix: string) => `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;

/** Money value of one loyalty point; the back office uses the same (api/pos.py POINT_VALUE). */
const POINT_VALUE = 0.05;

/** Samples for `npm run dev`. A real till starts empty and gets its customers from the back office. */
const INITIAL_CUSTOMERS: CustomerProfile[] = !import.meta.env.DEV ? [] : [
  {
    phone: "01012345678",
    name: "Mona Hassan",
    loyaltyPoints: 420,
    chronicMeds: ["Glucophage 1000mg", "Concor 5mg"],
    insurer: "MetLife Egypt",
    copayPct: 20,
  },
  {
    phone: "01198765432",
    name: "Karim Adel",
    loyaltyPoints: 185,
    chronicMeds: ["Lipitor 20mg"],
    insurer: "Bupa KSA",
    copayPct: 15,
  },
];

const PAYMENT_METHODS: PaymentSplit["method"][] = [
  "Cash",
  "Card",
  "Vodafone Cash",
  "InstaPay",
  "mada",
  "Apple Pay",
  "STC Pay",
  "Customer Credit",
];

/** Screens that show cost, margin or change stock and prices (SRS §3): not for the cashier role. */
const MANAGER_TABS: ReadonlySet<string> = new Set([
  "dashboard",
  "stock_count",
  "price_import",
  "ai",
  "purchasing",
  "accounting",
  "compliance",
  "settings",
]);
/** Health data (ROLE-03): pharmacist only. */
const PHI_TABS: ReadonlySet<string> = new Set(["prescriptions"]);
/** Branch transfers (BR-02): Pharmacist or Manager via RBAC. */
const TRANSFER_TABS: ReadonlySet<string> = new Set(["transfers"]);
const KIOSK_LOCK_KEY = "nexus_kiosk_locked";

function getInitialKioskLock(): boolean {
  try {
    return localStorage.getItem(KIOSK_LOCK_KEY) === "1";
  } catch {
    return false;
  }
}

type TabKey =
  | "pos"
  | "prescriptions"
  | "dashboard"
  | "catalog"
  | "stock_overview"
  | "quarantine"
  | "stock_count"
  | "transfers"
  | "price_import"
  | "delivery"
  | "insurance"
  | "purchasing"
  | "customers"
  | "accounting"
  | "compliance"
  | "settings"
  | "ai"
  | "kiosk";

function getInitialLang(): Language {
  try {
    const saved = localStorage.getItem("nexus_pos_lang");
    if (saved === "ar" || saved === "en" || saved === "de") return saved;
  } catch {
    // ignore
  }
  return "ar";
}

function getInitialTheme(): "light" | "dark" {
  try {
    const saved = localStorage.getItem("nexus_pos_theme");
    if (saved === "dark" || saved === "light") return saved;
  } catch {
    // ignore
  }
  return "light";
}

export default function App() {
  const [activeTab, setActiveTab] = useState<TabKey>(() => (getInitialKioskLock() ? "kiosk" : "pos"));
  const [railCollapsed, setRailCollapsed] = useState(false);
  const [theme, setTheme] = useState<"light" | "dark">(getInitialTheme);
  const [kioskLocked, setKioskLocked] = useState(getInitialKioskLock);

  /** Null until the list has been loaded once. */
  const [staff, setStaff] = useState<StaffMember[] | null>(null);
  const [staffChecked, setStaffChecked] = useState(false);
  const [activeCashier, setActiveCashier] = useState<StaffMember>(SIGNED_OUT);
  const signedIn = activeCashier.user !== "";
  /** For code that runs after a wait, which would otherwise see who was signed in before it. */
  const signedInRef = useRef(false);
  signedInRef.current = signedIn;
  const [pendingSwitchCashier, setPendingSwitchCashier] = useState<StaffMember | null>(null);
  const [voidTarget, setVoidTarget] = useState<OfflineSaleRecord | null>(null);
  const [voidReason, setVoidReason] = useState("");
  const [showVoidPinPad, setShowVoidPinPad] = useState(false);
  const [loyaltyPointsToRedeem, setLoyaltyPointsToRedeem] = useState(0);
  const [notifications, setNotifications] = useState<{ name: string; subject: string; email_content?: string; read: number; creation: string }[]>([]);
  const [showNotifications, setShowNotifications] = useState(false);

  // NOT-01: Fetch in-app role notifications for signed-in user
  useEffect(() => {
    if (!signedIn) return;
    let active = true;
    void fetchUserNotifications(ERP_CONFIG).then((rows) => {
      if (active && rows) setNotifications(rows);
    });
    return () => {
      active = false;
    };
  }, [signedIn]);

  // POS-13: Sync live customer directory + PHI-gated chronic profiles from ERPNext on sign-in
  // and purge sensitive in-memory state on sign-out.
  const wasSignedInRef = useRef(false);
  useEffect(() => {
    if (!signedIn) {
      setTillSession(undefined);
      if (wasSignedInRef.current) {
        wasSignedInRef.current = false;
        setCustomers([]);
        setPrescriptions([]);
        setCart([]);
        setCustomerPhone("");
        setPrescriptionRef("");
        setLoyaltyPointsToRedeem(0);
        setUseInsuranceSplit(false);
        setLastSaleRecord(null);
        setNotifications([]);
        setShowPayment(false);
        setReturnTarget(null);
        setExchange(null);
        setVoidTarget(null);
      }
      return;
    }
    wasSignedInRef.current = true;
    let active = true;
    void listPrescriptions().then((rows) => {
      if (active) setPrescriptions(rows);
    }).catch(() => {});
    void loadKvState<CustomerProfile[]>("customers").then((stored) => {
      if (active && stored && stored.length > 0) setCustomers(stored);
    }).catch(() => {});
    void fetchTillCustomers(ERP_CONFIG).then((rows) => {
      if (!active || !rows || rows.length === 0) return;
      setCustomers((prev) => {
        const byPhone = new Map(prev.map((c) => [c.phone, c]));
        for (const r of rows) {
          const existing = byPhone.get(r.phone);
          byPhone.set(r.phone, {
            insurer: existing?.insurer || "",
            copayPct: existing?.copayPct ?? 0,
            ...existing,
            name: r.name,
            phone: r.phone,
            loyaltyPoints: r.loyaltyPoints,
            chronicMeds: r.chronicMeds,
            serverId: r.id,
            consents: r.consents as CustomerConsentMap | undefined,
          });
        }
        return Array.from(byPhone.values());
      });
    });
    return () => {
      active = false;
    };
  }, [signedIn, activeCashier.user]);

  // NFR-08: POS inactivity auto-lock after 15 minutes without losing active shift or cart
  useEffect(() => {
    if (!signedIn || kioskLocked) return;
    const IDLE_LOCK_MS = 15 * 60_000;
    let timer = window.setTimeout(() => {
      setActiveCashier(SIGNED_OUT);
    }, IDLE_LOCK_MS);
    const reset = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        setActiveCashier(SIGNED_OUT);
      }, IDLE_LOCK_MS);
    };
    const events: (keyof WindowEventMap)[] = ["pointerdown", "keydown", "touchstart"];
    events.forEach((ev) => window.addEventListener(ev, reset, { passive: true }));
    return () => {
      window.clearTimeout(timer);
      events.forEach((ev) => window.removeEventListener(ev, reset));
    };
  }, [signedIn, kioskLocked]);

  const [customers, setCustomers] = useState<CustomerProfile[]>(INITIAL_CUSTOMERS);
  const [customerPhone, setCustomerPhone] = useState("");
  const [useInsuranceSplit, setUseInsuranceSplit] = useState(false);
  const [insuranceContracts, setInsuranceContracts] = useState<InsuranceContract[]>(DEFAULT_INSURANCE_CONTRACTS);
  const [selectedContractCode, setSelectedContractCode] = useState("");
  const [memberCardNo, setMemberCardNo] = useState("");
  const [insuranceApprovalNo, setInsuranceApprovalNo] = useState("");
  const [newCustomerConsents, setNewCustomerConsents] = useState<CustomerConsentMap>({
    transactional: true,
    refill_reminders: false,
    marketing: false,
    ai_health_segments: false,
  });

  /** Used only until the back office has been reached once. */
  const [localCatalog, setLocalCatalog] = useState<PharmacyItem[]>(import.meta.env.DEV ? DEMO_CATALOG : []);
  const [serverCatalog, setServerCatalog] = useState<ServerCatalog | null>(null);
  const [stockChanges, setStockChanges] = useState<StockChange[]>([]);
  const [quarantineDecisions, setQuarantineDecisions] = useState<QuarantineDecision[]>([]);
  const [fridgeReadings, setFridgeReadings] = useState<FridgeReadingRecord[]>([]);
  const [stockCountMap, setStockCountMap] = useState<Record<string, number>>({});
  const [pendingStockCount, setPendingStockCount] = useState<PendingStockCount | null>(null);
  const [priceHistory, setPriceHistory] = useState<PriceHistoryEntry[]>([]);
  const [newCustomerName, setNewCustomerName] = useState("");
  const [deliveryOrders, setDeliveryOrders] = useState<DeliveryOrderItem[]>([]);
  const [deliverySettings, setDeliverySettings] = useState<DeliverySettings>({ drivers: [], fee: 0, fee_vat_rate: 0 });
  const [insights, setInsights] = useState<InsightsAnswer | null>(null);
  const [insightsStale, setInsightsStale] = useState(false);
  const [dismissedInsights, setDismissedInsights] = useState<Record<string, string>>({});
  const [closedShifts, setClosedShifts] = useState<ShiftCloseReport[]>([]);
  const [currentShiftOpenedAt, setCurrentShiftOpenedAt] = useState<string>(() => new Date().toISOString());
  const [shiftOpen, setShiftOpen] = useState(false);

  const [lang, setLang] = useState<Language>(getInitialLang);
  const [search, setSearch] = useState("");
  const [cart, setCart] = useState<CartLine[]>([]);
  const [heldCarts, setHeldCarts] = useState<HeldCart[]>([]);
  const [salesQueue, setSalesQueue] = useState<OfflineSaleRecord[]>([]);
  const catalog = useMemo(
    () =>
      holdForDelivery(
        serverCatalog ? applyLocalChanges(serverCatalog, salesQueue, stockChanges) : localCatalog,
        deliveryOrders
      ),
    [serverCatalog, salesQueue, stockChanges, localCatalog, deliveryOrders]
  );
  const [alternativesFor, setAlternativesFor] = useState<PharmacyItem | null>(null);
  const [altSort, setAltSort] = useState<AlternativeSort>("stock");
  const [bannerMsg, setBannerMsg] = useState<{
    tone: "info" | "success" | "warning" | "near-expiry" | "danger" | "hard-block" | "clinical";
    text: string;
  } | null>(null);

  // Payment & PIN modal state
  const [showPayment, setShowPayment] = useState(false);
  const [showCheckoutPinPad, setShowCheckoutPinPad] = useState(false);
  const [checkoutApproval, setCheckoutApproval] = useState<Approval | null>(null);
  /** Chosen when payment opens, so an approval can name the sale it is for. */
  const saleIdRef = useRef("");
  const [paymentModalError, setPaymentModalError] = useState<string | null>(null);
  const [payments, setPayments] = useState<PaymentSplit[]>([{ method: "Cash", amount: 0 }]);
  const [prescriptionRef, setPrescriptionRef] = useState("");
  const [prescriptions, setPrescriptions] = useState<PrescriptionRecord[]>([]);
  const [cashTendered, setCashTendered] = useState("");
  const [pharmacyInfo, setPharmacyInfo] = useState<PharmacyInfo | null>(null);
  setCurrency(pharmacyInfo?.currency); // before anything below shows an amount
  const arabicDigits = lang === "ar" && Boolean(pharmacyInfo?.arabic_digits);
  useEffect(() => (arabicDigits ? showArabicDigits(document.body) : undefined), [arabicDigits]);
  const digits = (html: string) => (arabicDigits ? arabicDigitsInHtml(html) : html);
  const erpConfig = useMemo(() => ({ ...ERP_CONFIG, warehouse: pharmacyInfo?.warehouse }), [pharmacyInfo?.warehouse]);
  const [printer, setPrinter] = useState<PrinterSettings>(DEFAULT_PRINTER);
  const [showPrinter, setShowPrinter] = useState(false);
  const [lastSaleRecord, setLastSaleRecord] = useState<OfflineSaleRecord | null>(null);

  // Returns & Queue modal state
  const [showQueueModal, setShowQueueModal] = useState(false);
  const [receiptLookup, setReceiptLookup] = useState("");
  const [returnTarget, setReturnTarget] = useState<OfflineSaleRecord | null>(null);
  const [returnLineSelection, setReturnLineSelection] = useState<Record<string, { selected: boolean; qty: number }>>({});
  const [returnReason, setReturnReason] = useState("Customer Return");
  const [cameraOpen, setCameraOpen] = useState(false);
  /** Money given back on an exchange, waiting for the sale of the new goods (POS-09). */
  const [exchange, setExchange] = useState<{ ref: string; credit: number } | null>(null);
  const [exchanging, setExchanging] = useState(false);
  const [returnRefundMethod, setReturnRefundMethod] = useState<PaymentSplit["method"]>("Cash");
  const [returnModalError, setReturnModalError] = useState<string | null>(null);
  /** A return waiting for a supervisor. The approval is for exactly this one, so it is made first. */
  const [pendingReturn, setPendingReturn] = useState<OfflineSaleRecord | null>(null);

  // Shift close modal
  const [showShiftModal, setShowShiftModal] = useState(false);
  const [openingFloat, setOpeningFloat] = useState(1000);
  const [denoms, setDenoms] = useState<Record<number, number>>({});
  const [nowTick, setNowTick] = useState(() => Date.now());

  // Guards against a double-click or repeated Enter posting the same sale, return or shift twice.
  const savingRef = useRef(false);
  const syncingRef = useRef(false);
  const syncAgainRef = useRef<"quiet" | "loud" | null>(null);
  const scanInputRef = useRef<HTMLInputElement | null>(null);
  const t = (ar: string, en: string, de: string) => tr(lang, ar, en, de);

  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    try {
      localStorage.setItem("nexus_pos_lang", lang);
    } catch {
      // ignore
    }
  }, [lang]);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      localStorage.setItem("nexus_pos_theme", theme);
    } catch {
      // ignore
    }
  }, [theme]);

  useEffect(() => {
    const id = window.setInterval(() => setNowTick(Date.now()), 60_000);
    return () => window.clearInterval(id);
  }, []);

  // §12.2 POS keyboard shortcuts (F2 Search, F8 Hold, F10 Pay, Esc Close)
  useEffect(() => {
    const anyDialogOpen =
      !signedIn || showPrinter || showCheckoutPinPad || pendingSwitchCashier || showPayment || alternativesFor || showShiftModal || showQueueModal;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        if (showPrinter) setShowPrinter(false);
        else if (showCheckoutPinPad) setShowCheckoutPinPad(false);
        else if (pendingSwitchCashier) setPendingSwitchCashier(null);
        else if (showPayment) setShowPayment(false);
        else if (alternativesFor) setAlternativesFor(null);
        else if (showShiftModal) setShowShiftModal(false);
        else if (showQueueModal) {
          setReturnTarget(null);
          setShowQueueModal(false);
        }
      } else if (anyDialogOpen) {
        // Shortcuts act on the cart, never behind an open dialog.
        if (["F2", "F8", "F10"].includes(e.key)) e.preventDefault();
      } else if (activeTab === "pos" && e.key === "F2") {
        e.preventDefault();
        scanInputRef.current?.focus();
      } else if (activeTab === "pos" && e.key === "F8" && cart.length > 0) {
        e.preventDefault();
        void holdCurrentCart();
      } else if (activeTab === "pos" && e.key === "F10" && cart.length > 0) {
        e.preventDefault();
        openCheckout("Cash");
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }); // re-bound every render so F8/F10 always see the current customer, insurance and totals

  // Hydrate persistent offline state from IndexedDB
  useEffect(() => {
    void protectStoredData().catch((e) => console.error("Stored data could not be cleaned up", e)).finally(hydrate);
  }, []);

  /** Customers and prescriptions are not loaded here but at sign-in. */
  function hydrate() {
    const unreadable = () =>
      setBannerMsg({
        tone: "danger",
        text: t(
          "تعذرت قراءة المبيعات المحفوظة على هذا الجهاز. لا تمسح بيانات المتصفح، واطلب الدعم.",
          "The sales saved on this till couldn't be read. Don't clear the browser's data; ask for support.",
          "Gespeicherte Verkäufe nicht lesbar. Browserdaten nicht löschen; bitte Support kontaktieren."
        ),
      });
    void listOfflineSales().then(setSalesQueue).catch(unreadable);
    void listHeldCarts().then(setHeldCarts).catch(() => {});
    void loadKvState<PharmacyItem[]>("catalog").then((v) => v && v.length > 0 && setLocalCatalog(v)).catch(() => {});
    // Sales, changes and the back-office copy belong together: sync only once all are loaded.
    void Promise.all([loadKvState<ServerCatalog>("server_catalog"), loadKvState<StockChange[]>("stock_changes")])
      .then(([base, changes]) => {
        if (changes) setStockChanges(changes);
        if (base) setServerCatalog(base);
      })
      .catch(() => {})
      .finally(() => void triggerSync(true));
    void loadKvState<InsuranceContract[]>("insurance_contracts").then((v) => v && setInsuranceContracts(v)).catch(() => {});
    void loadKvState<QuarantineDecision[]>("quarantine_decisions").then((v) => v && setQuarantineDecisions(v)).catch(() => {});
    void loadKvState<{ countedMap: Record<string, number>; pending?: PendingStockCount | null }>("stock_count_state")
      .then((v) => {
        if (v) {
          setStockCountMap(v.countedMap || {});
          setPendingStockCount(v.pending || null);
        }
      })
      .catch(() => {});
    void loadKvState<DeliveryOrderItem[]>("delivery_orders")
      // Orders saved by earlier versions were samples without items.
      .then((v) => v && setDeliveryOrders(v.filter((o) => Array.isArray(o.items))))
      .catch(() => {});
    void loadKvState<StaffMember[]>("till_staff").then((v) => v && setStaff((now) => now || v)).catch(() => {}).finally(() => void refreshStaff());
    void loadKvState<PharmacyInfo>("pharmacy_info").then((v) => v && setPharmacyInfo(v)).catch(() => {});
    void loadKvState<PrinterSettings>("printer_settings").then((v) => v && setPrinter({ ...DEFAULT_PRINTER, ...v })).catch(() => {});
    void loadKvState<DeliverySettings>("delivery_settings").then((v) => v && setDeliverySettings(v)).catch(() => {});
    void loadKvState<PriceHistoryEntry[]>("price_history").then((v) => v && setPriceHistory(v)).catch(() => {});
    void loadKvState<InsightsAnswer>("insights").then((v) => v && setInsights((now) => now || v)).catch(() => {});
    void loadKvState<Record<string, string>>("insights_dismissed").then((v) => v && setDismissedInsights(v)).catch(() => {});
    void loadKvState<{ shifts: ShiftCloseReport[]; currentShiftOpenedAt: string; openingFloat?: number; shiftOpen?: boolean }>("shifts_state")
      .then((v) => {
        if (v) {
          setClosedShifts(v.shifts || []);
          if (v.currentShiftOpenedAt) setCurrentShiftOpenedAt(v.currentShiftOpenedAt);
          if (v.openingFloat !== undefined) setOpeningFloat(v.openingFloat);
          setShiftOpen(Boolean(v.shiftOpen));
        }
      })
      .catch(() => {});
  }

  // Keep items, prices and stock fresh without interrupting the cashier.
  useEffect(() => {
    const id = window.setInterval(() => {
      void triggerSync(true);
      void refreshStaff();
    }, 5 * 60_000);
    return () => window.clearInterval(id);
  });

  // Send the queue as soon as the connection is back (POS-11).
  useEffect(() => {
    const onOnline = () => {
      void triggerSync();
      void refreshStaff();
    };
    window.addEventListener("online", onOnline);
    return () => window.removeEventListener("online", onOnline);
  });

  useEffect(() => {
    if (!activeCashier.can_view_cost && MANAGER_TABS.has(activeTab)) setActiveTab("pos");
    if (!activeCashier.can_view_phi && PHI_TABS.has(activeTab)) setActiveTab("pos");
    if (activeCashier.role === "cashier" && TRANSFER_TABS.has(activeTab)) setActiveTab("pos");
  }, [activeCashier, activeTab]);

  // A prescription belongs to one cart; never carry it over to the next customer.
  useEffect(() => {
    if (cart.length === 0) {
      setPrescriptionRef("");
      setLoyaltyPointsToRedeem(0);
    }
  }, [cart.length]);

  const selectedCustomer = useMemo(() => {
    const clean = customerPhone.trim();
    if (!clean) return null;
    return customers.find((c) => c.phone === clean) || null;
  }, [customerPhone, customers]);

  useEffect(() => {
    if (!selectedCustomer) return;
    let cancelled = false;
    void fetchCustomerLoyaltyBalance(ERP_CONFIG, selectedCustomer.phone).then((bal) => {
      if (cancelled || !bal) return;
      setCustomers((prev) =>
        prev.map((c) => (c.phone === selectedCustomer.phone ? { ...c, loyaltyPoints: Math.round(bal.loyaltyPoints) } : c))
      );
    });
    return () => {
      cancelled = true;
    };
  }, [selectedCustomer?.phone]);

  const releasedReturnIds = useMemo(
    () => new Set(quarantineDecisions.map((d) => d.returnId)),
    [quarantineDecisions]
  );

  const quarantinePendingCount = useMemo(
    () => salesQueue.filter((s) => s.isReturn && !releasedReturnIds.has(s.offlineClientId)).length,
    [salesQueue, releasedReturnIds]
  );

  const filteredCatalog = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return catalog;
    return catalog.filter(
      (i) =>
        i.brandNameAr.toLowerCase().includes(q) ||
        i.brandNameEn.toLowerCase().includes(q) ||
        i.genericName.toLowerCase().includes(q) ||
        i.gtin.includes(q) ||
        i.itemCode.toLowerCase().includes(q)
    );
  }, [search, catalog]);

  const shortcutItems = useMemo(
    () => catalog.filter((i) => !i.isRxOnly && i.controlledSchedule === "None").slice(0, 4),
    [catalog]
  );

  const totals = useMemo(() => {
    let grossBeforeDiscount = 0;
    let subtotal = 0;
    let taxTotal = 0;
    for (const line of cart) {
      const gross = line.qty * line.unitPrice;
      const lineNet = gross * (1 - line.discountPct / 100);
      grossBeforeDiscount += gross;
      subtotal += lineNet;
      taxTotal += lineNet * line.vatRate;
    }
    const discountTotal = Number((grossBeforeDiscount - subtotal).toFixed(2));
    const grandTotal = Number((subtotal + taxTotal).toFixed(2));
    const activeContract = insuranceContracts.find((c) => c.name === selectedContractCode || c.contractCode === selectedContractCode);
    const split =
      useInsuranceSplit && (activeContract || selectedCustomer?.insurer)
        ? computeInsuranceSplit(
            cart,
            activeContract ? activeContract.copayPct : selectedCustomer?.copayPct ?? 100,
            activeContract ? activeContract.maxCopayCap : 0,
            activeContract?.formulary
          )
        : null;
    const insurerShare = split ? split.insurerShare : 0;
    const patientShare = split ? split.patientShare : grandTotal;
    return {
      subtotal: Number(subtotal.toFixed(2)),
      discountTotal,
      taxTotal: Number(taxTotal.toFixed(2)),
      grandTotal,
      insurerShare,
      patientShare,
      needsInsurerApproval: Boolean(split?.needsApproval),
    };
  }, [cart, selectedCustomer, useInsuranceSplit, insuranceContracts, selectedContractCode]);

  // Never more points than the customer has now, or than this sale costs them.
  const redeemedPoints = selectedCustomer
    ? Math.max(0, Math.min(loyaltyPointsToRedeem, Math.floor(selectedCustomer.loyaltyPoints), Math.floor(totals.patientShare / POINT_VALUE + 1e-6)))
    : 0;
  const loyaltyDiscount = Number((redeemedPoints * POINT_VALUE).toFixed(2));
  const patientDue = Math.max(0, Number((totals.patientShare - loyaltyDiscount).toFixed(2)));

  const needsPrescription = useMemo(() => cart.some((l) => l.isRxOnly || l.isControlled), [cart]);
  const hasControlled = useMemo(() => cart.some((l) => l.isControlled), [cart]);
  const cartInteractions = useMemo(() => checkCartInteractions(cart, catalog), [cart, catalog]);
  const [ddiAcknowledged, setDdiAcknowledged] = useState(false);
  // The review is one person's, of these exact interactions.
  const interactionKey = cartInteractions.map((w) => w.ingredients.join("+")).join(",");
  useEffect(() => {
    setDdiAcknowledged(false);
  }, [interactionKey, activeCashier.user]);
  const needsInteractionReview = cartInteractions.length > 0 && !(ddiAcknowledged && activeCashier.can_approve);
  const discountLimit = activeCashier.max_discount_pct ?? DEFAULT_MAX_DISCOUNT;
  const overDiscountLimit = cart.some((l) => l.discountPct > discountLimit);
  const needsPinApproval = needsInteractionReview || overDiscountLimit || hasControlled;
  const oldestQueueHours = useMemo(() => getOldestQueueAgeHours(salesQueue, nowTick), [salesQueue, nowTick]);
  const queuedCount = salesQueue.filter((s) => s.syncStatus === "queued").length;

  const roleNames: Record<StaffMember["role"], string> = {
    cashier: t("كاشير", "Cashier", "Kasse"),
    pharmacist: t("صيدلي", "Pharmacist", "Apotheker"),
    manager: t("مدير", "Manager", "Leitung"),
  };
  const staffLabel = (user: string) => {
    const member = staff?.find((m) => m.user === user);
    return member ? `${member.full_name} (${roleNames[member.role]})` : user;
  };
  const staffOption = (m: StaffMember): ApproverOption => ({ name: m.user, label: staffLabel(m.user) });
  const allStaffApprovers = (staff || []).map(staffOption);
  const pharmacistApprovers = (staff || []).filter((m) => m.can_approve).map(staffOption);
  /** For discounts and returns: nobody signs off their own, except an owner. The back office checks this too. */
  const otherApprovers = pharmacistApprovers.filter((a) => a.name !== activeCashier.user || activeCashier.can_self_approve);

  async function refreshStaff() {
    const fresh = await fetchStaff(ERP_CONFIG);
    setStaffChecked(true);
    if (!fresh) return;
    setStaff(fresh);
    await saveKvState("till_staff", fresh).catch(() => {});
    // Someone removed in the back office is signed out; changed rights apply at once.
    setActiveCashier((now) => fresh.find((m) => m.user === now.user && m.pin_stamp === now.pin_stamp) || SIGNED_OUT);
  }

  async function verifyApproverPin(
    approverName: string,
    pin: string,
    purpose: PinPurpose = "approve",
    details?: string
  ): Promise<{ ok: boolean; label?: string; approval?: Approval; error?: string }> {
    const member = staff?.find((m) => m.user === approverName);
    if (!member) return { ok: false, error: t("المستخدم غير موجود.", "User not found.", "Benutzer nicht gefunden.") };
    const res = await checkPin(ERP_CONFIG, member, pin.trim(), purpose, details);
    // Signed in without a connection there is no session: selling works, the back-office screens ask to sign in again.
    if (res.ok && purpose === "sign_in") setTillSession(res.session);
    if (res.ok)
      return { ok: true, label: staffLabel(member.user), approval: details ? { user: member.user, details, proof: res.proof } : undefined };
    switch (res.reason) {
      case "wrong":
        return {
          ok: false,
          error: t(`رمز PIN غير صحيح. المحاولات المتبقية: ${res.left}`, `Incorrect PIN. Attempts left: ${res.left}`, `Falsche PIN. Verbleibende Versuche: ${res.left}`),
        };
      case "locked":
        return {
          ok: false,
          error: t(
            "تم إيقاف الرمز مؤقتاً بعد محاولات خاطئة. حاول بعد 10 دقائق.",
            "Too many wrong PINs. Try again in 10 minutes.",
            "Zu viele falsche PINs. Bitte in 10 Minuten erneut versuchen."
          ),
        };
      case "not_allowed":
        return {
          ok: false,
          error: t("هذا المستخدم غير مسموح له بهذا الإجراء.", "This person isn't allowed to do this.", "Diese Person darf das nicht."),
        };
      case "second_person":
        return {
          ok: false,
          error: t("يلزم اعتماد شخص آخر، وليس من قام بالعملية.", "Someone else has to approve this, not the person doing it.", "Eine andere Person muss dies freigeben."),
        };
      case "refused":
        return { ok: false, error: res.message };
      default:
        return {
          ok: false,
          error: t(
            "لا يوجد اتصال بالنظام الخلفي. يعمل الرمز بدون اتصال فقط إذا استُخدم على هذا الجهاز خلال آخر 7 أيام.",
            "Can't reach the back office. Offline, a PIN works only if it was used on this till in the last 7 days.",
            "Backoffice nicht erreichbar. Offline gilt eine PIN nur, wenn sie in den letzten 7 Tagen an dieser Kasse benutzt wurde."
          ),
        };
    }
  }

  /** Why the catalog can't be changed on this screen, or null. */
  function persistCatalog(next: PharmacyItem[]) {
    setLocalCatalog(next);
    void saveKvState("catalog", next).catch(() => {});
  }

  function adjustLocalBatchStock(lines: CartLine[], direction: "deduct" | "restore") {
    // With back-office stock, the sale itself lowers the shown stock (see applyLocalChanges).
    if (serverCatalog) return;
    const next = catalog.map((item) => {
      const matching = lines.filter((l) => l.itemCode === item.itemCode);
      if (matching.length === 0) return item;
      return {
        ...item,
        batches: item.batches.map((b) => {
          const batchLines = matching.filter((l) => l.batchNo === b.batchNo);
          if (batchLines.length === 0) return b;
          const delta = batchLines.reduce((sum, l) => {
            const units = Math.abs(l.qty) * (l.sellingUnit === "pack" ? l.unitsPerPack : 1);
            return sum + (direction === "deduct" ? -units : units);
          }, 0);
          return { ...b, qtyInSmallestUnit: Math.max(0, b.qtyInSmallestUnit + delta) };
        }),
      };
    });
    persistCatalog(next);
  }

  function addItemToCart(
    item: PharmacyItem,
    scannedBatchNo?: string,
    scannedSerial?: string,
    scannedExpiryDate?: string
  ) {
    setBannerMsg(null);

    // §12.2 Duplicate serial check in active cart
    if (scannedSerial && cart.some((l) => l.itemCode === item.itemCode && l.gs1SerialNo === scannedSerial)) {
      setBannerMsg({
        tone: "warning",
        text: t("هذه العبوة المسلسلة مضافة بالفعل في السلة.", "Already in this cart.", "Diese Seriennummer ist bereits im Warenkorb."),
      });
      return;
    }

    if (scannedSerial && isSerialSold(salesQueue, item.itemCode, scannedSerial)) {
      setBannerMsg({
        tone: "hard-block",
        text: t(
          "هذه العبوة المسلسلة بيعت من قبل. لا تصرفها وراجع الصيدلي.",
          "This pack's serial number was already sold. Don't dispense it; ask the pharmacist.",
          "Diese Seriennummer wurde bereits verkauft. Nicht abgeben; Apotheker fragen."
        ),
      });
      return;
    }

    if (scannedExpiryDate && evaluateExpiry(scannedExpiryDate, 60).isExpired) {
      setAlternativesFor(item);
      setBannerMsg({
        tone: "hard-block",
        text: t(
          "انتهت صلاحية هذه التشغيلة. اختر تشغيلة أخرى أو اعرض البدائل.",
          "This batch has expired. Choose another batch or see alternatives.",
          "Diese Charge ist abgelaufen. Wählen Sie eine andere Charge oder Alternativen."
        ),
      });
      return;
    }

    // Stock left after what is already in the cart.
    const freeBatches = withCartReservations(item, cart).batches;
    const batch = scannedBatchNo
      ? freeBatches.find((b) => b.batchNo === scannedBatchNo)
      : pickFefoBatch(freeBatches, item.unitsPerPack) || pickFefoBatch(freeBatches, 1);

    // POS-02: sell the exact batch on the pack. Recording another batch would break traceability.
    if (scannedBatchNo && (!batch || batch.qtyInSmallestUnit <= 0)) {
      setBannerMsg({
        tone: "warning",
        text: t(
          `التشغيلة ${scannedBatchNo} من "${item.brandNameAr}" لا رصيد لها هنا. سجّل استلامها أو امسح عبوة أخرى.`,
          `Batch ${scannedBatchNo} of "${item.brandNameEn}" has no stock left here. Receive it first or scan another pack.`,
          `Charge ${scannedBatchNo} von "${item.brandNameEn}" hat hier keinen Bestand. Erst einbuchen oder andere Packung scannen.`
        ),
      });
      return;
    }

    if (!batch) {
      setAlternativesFor(item);
      setBannerMsg({
        tone: "warning",
        text: t(
          `الصنف "${item.brandNameAr}" غير متوفر أو منتهي الصلاحية. تم فتح قائمة البدائل.`,
          `"${item.brandNameEn}" is out of stock or expired. Showing alternatives.`,
          `"${item.brandNameEn}" nicht vorrätig oder abgelaufen. Alternativen geöffnet.`
        ),
      });
      return;
    }

    const exp = evaluateExpiry(batch.expiryDate, 60);
    if (exp.isExpired) {
      setAlternativesFor(item);
      setBannerMsg({
        tone: "hard-block",
        text: t(
          "انتهت صلاحية هذه التشغيلة. اختر تشغيلة أخرى أو اعرض البدائل.",
          "This batch has expired. Choose another batch or see alternatives.",
          "Diese Charge ist abgelaufen. Wählen Sie eine andere Charge oder Alternativen."
        ),
      });
      return;
    }

    if (exp.isNearExpiry) {
      setBannerMsg({
        tone: "near-expiry",
        text: t(
          `تنتهي الصلاحية خلال ${exp.daysLeft} يومًا (${batch.expiryDate}). أخبر المريض أو اختر تشغيلة أحدث.`,
          `Expires in ${exp.daysLeft} days (${batch.expiryDate}). Tell the patient or choose a later batch.`,
          `Läuft in ${exp.daysLeft} Tagen ab (${batch.expiryDate}). Patienten informieren oder neuere Charge wählen.`
        ),
      });
    }

    const canSellPack = batch.qtyInSmallestUnit >= item.unitsPerPack;
    const defaultUnit: SellingUnit = canSellPack ? "pack" : "unit";
    const defaultPrice =
      defaultUnit === "pack"
        ? item.packPrice
        : Number((item.packPrice / Math.max(1, item.unitsPerPack)).toFixed(2));

    // Same item, batch and unit again: raise the quantity instead of adding a second line.
    const sameLine = !scannedSerial
      ? cart.find(
          (l) =>
            l.itemCode === item.itemCode &&
            l.batchNo === batch.batchNo &&
            l.sellingUnit === defaultUnit &&
            !l.gs1SerialNo &&
            l.discountPct === 0
        )
      : undefined;
    if (sameLine) {
      setCart((prev) => prev.map((l) => (l.id === sameLine.id ? { ...l, qty: l.qty + 1 } : l)));
      return;
    }

    // §12.2 New scanned line appears at top of cart
    setCart((prev) => [
      {
        id: `${item.itemCode}-${Date.now()}-${Math.random().toString(16).slice(2, 6)}`,
        itemCode: item.itemCode,
        brandNameAr: item.brandNameAr,
        brandNameEn: item.brandNameEn,
        batchNo: batch.batchNo,
        expiryDate: batch.expiryDate,
        gs1SerialNo: scannedSerial,
        sellingUnit: defaultUnit,
        unitsPerPack: item.unitsPerPack,
        qty: 1,
        unitPrice: defaultPrice,
        discountPct: 0,
        vatRate: item.vatRate,
        isControlled: item.controlledSchedule !== "None",
        isRxOnly: item.isRxOnly,
      },
      ...prev,
    ]);
  }

  function handleScanSubmit(e: React.FormEvent) {
    e.preventDefault();
    addScanned(search);
  }

  function addScanned(code: string) {
    if (!code.trim()) return;
    const parsed = parseGs1DataMatrix(code);
    const targetGtin = parsed.gtin || code.trim();
    const matched = catalog.find((i) => gtinMatches(i.gtin, targetGtin));
    if (matched) {
      addItemToCart(matched, parsed.batchNo, parsed.serialNo, parsed.expiryDate);
      setSearch("");
    } else if (code !== search) {
      // Read by the camera and not one of our barcodes: show it, so it can be searched.
      setSearch(code);
    } else if (filteredCatalog.length === 1) {
      addItemToCart(filteredCatalog[0]);
      setSearch("");
    } else if (filteredCatalog.length > 1) {
      setBannerMsg({
        tone: "info",
        text: t(
          `${filteredCatalog.length} أصناف تطابق "${search.trim()}". اختر الصنف من القائمة.`,
          `${filteredCatalog.length} items match "${search.trim()}". Choose one from the list.`,
          `${filteredCatalog.length} Artikel passen zu "${search.trim()}". Bitte aus der Liste wählen.`
        ),
      });
    } else {
      setBannerMsg({
        tone: "warning",
        text: t(
          `لا توجد أصناف تطابق "${search.trim()}". راجع الكتابة أو امسح الباركود.`,
          `No items match "${search.trim()}". Check the spelling or scan the barcode.`,
          `Keine Artikel für "${search.trim()}". Schreibweise prüfen oder Barcode scannen.`
        ),
      });
    }
  }

  function toggleSellingUnit(lineId: string, unit: SellingUnit) {
    const line = cart.find((l) => l.id === lineId);
    const item = catalog.find((i) => i.itemCode === line?.itemCode);
    if (!line || !item || line.sellingUnit === unit) return;
    const next: CartLine = {
      ...line,
      sellingUnit: unit,
      unitPrice: unit === "pack" ? item.packPrice : Number((item.packPrice / Math.max(1, item.unitsPerPack)).toFixed(2)),
    };
    const maxQty = maxQtyForLine(next, cart, catalog);
    if (maxQty < 1) {
      setBannerMsg({
        tone: "warning",
        text: t(
          "لا تكفي الكمية المتبقية في هذه التشغيلة لعلبة كاملة.",
          "This batch doesn't have a full pack left.",
          "Diese Charge enthält keine volle Packung mehr."
        ),
      });
      return;
    }
    next.qty = Math.min(next.qty, maxQty);
    setCart((prev) => prev.map((l) => (l.id === lineId ? next : l)));
  }

  async function holdCurrentCart() {
    if (cart.length === 0) return;
    const held: HeldCart = {
      id: `HOLD-${Date.now()}`,
      label: `${t("سلة معلقة", "Held", "Geparkt")} #${heldCarts.length + 1}`,
      createdAt: new Date().toISOString(),
      lines: cart,
      customerPhone: customerPhone.trim() || undefined, prescriptionRef: prescriptionRef.trim() || undefined,
      useInsuranceSplit,
    };
    await saveHeldCart(held);
    setHeldCarts((prev) => [...prev, held]);
    setCart([]);
    setCustomerPhone("");
    setUseInsuranceSplit(false);
    setSelectedContractCode("");
    setMemberCardNo("");
    setInsuranceApprovalNo("");
  }

  async function recallCart(held: HeldCart) {
    if (cart.length > 0) {
      const autoHeld: HeldCart = {
        id: `HOLD-${Date.now()}-AUTO`,
        label: `${t("محفوظة تلقائياً", "Auto-held", "Auto-geparkt")} #${heldCarts.length + 1}`,
        createdAt: new Date().toISOString(),
        lines: cart,
        customerPhone: customerPhone.trim() || undefined, prescriptionRef: prescriptionRef.trim() || undefined,
        useInsuranceSplit,
      };
      await saveHeldCart(autoHeld);
      setHeldCarts((prev) => [...prev.filter((c) => c.id !== held.id), autoHeld]);
      setBannerMsg({
        tone: "info",
        text: t(
          "تم تعليق السلة الحالية تلقائياً قبل استرجاع السلة المعلقة.",
          "Your current active cart was auto-held before recalling so no items were lost.",
          "Ihr aktiver Warenkorb wurde automatisch geparkt, damit keine Artikel verloren gehen."
        ),
      });
    } else {
      setHeldCarts((prev) => prev.filter((c) => c.id !== held.id));
    }

    setCart(held.lines);
    setCustomerPhone(held.customerPhone || "");
    setUseInsuranceSplit(Boolean(held.useInsuranceSplit));
    setPrescriptionRef(held.prescriptionRef || "");
    await deleteHeldCart(held.id);
  }

  function openCheckout(defaultMethod: PaymentSplit["method"] = "Cash") {
    if (cart.length === 0) return;
    if (!shiftOpen) {
      setShowShiftModal(true);
      return;
    }
    setCashTendered("");
    setPaymentModalError(null);
    setCheckoutApproval(null);
    saleIdRef.current = newId("POS-EG1");
    setPayments([{ method: defaultMethod, amount: patientDue }]);
    setShowPayment(true);
  }

  async function completeSale(justApproved?: Approval) {
    if (savingRef.current || cart.length === 0) return;
    setPaymentModalError(null);

    if (totals.needsInsurerApproval && !insuranceApprovalNo.trim()) {
      setPaymentModalError(
        t(
          "شركة التأمين تطلب رقم موافقة لأحد هذه الأصناف. أدخله أو أزل التأمين.",
          "The insurer asks for an approval number for one of these items. Enter it, or sell without insurance.",
          "Die Versicherung verlangt für einen Artikel eine Genehmigungsnummer. Bitte eingeben oder ohne Versicherung verkaufen."
        )
      );
      return;
    }

    const unsellable = findUnsellableLine(cart, catalog);
    if (unsellable) {
      const name = lang === "ar" ? unsellable.line.brandNameAr : unsellable.line.brandNameEn;
      setPaymentModalError(
        unsellable.reason === "expired"
          ? t(
              `انتهت صلاحية "${name}" (تشغيلة ${unsellable.line.batchNo}). احذفه من السلة.`,
              `"${name}" (batch ${unsellable.line.batchNo}) has expired. Remove it from the cart.`,
              `"${name}" (Charge ${unsellable.line.batchNo}) ist abgelaufen. Bitte entfernen.`
            )
          : t(
              `الرصيد لا يكفي لـ "${name}" (تشغيلة ${unsellable.line.batchNo}). قلل الكمية.`,
              `Not enough stock for "${name}" (batch ${unsellable.line.batchNo}). Lower the quantity.`,
              `Nicht genug Bestand für "${name}" (Charge ${unsellable.line.batchNo}). Menge verringern.`
            )
      );
      return;
    }

    if (payments.some((p) => !(p.amount > 0)) && patientDue > 0) {
      setPaymentModalError(
        t("يجب أن يكون كل مبلغ أكبر من صفر.", "Each payment amount must be above zero.", "Jeder Betrag muss größer als null sein.")
      );
      return;
    }
    if (payments.some((p) => p.method === "Customer Credit") && !selectedCustomer) {
      setPaymentModalError(
        t(
          "البيع الآجل يحتاج عميلاً مسجلاً. أضف هاتف العميل أولاً.",
          "Credit sales need a registered customer. Enter the customer's phone first.",
          "Kauf auf Rechnung nur mit registriertem Kunden. Bitte zuerst Telefonnummer eingeben."
        )
      );
      return;
    }
    if (cashReceived !== null && cashReceived < cashDue - 0.001) {
      setPaymentModalError(
        t(
          `المبلغ المستلم أقل من المطلوب نقداً (${cashDue.toFixed(2)} ${CUR}).`,
          `Cash received is less than the ${cashDue.toFixed(2)} ${CUR} due.`,
          `Erhaltener Betrag ist kleiner als ${cashDue.toFixed(2)} ${CUR}.`
        )
      );
      return;
    }

    if (needsPrescription && !prescriptionRef.trim()) {
      setPaymentModalError(
        t("أضف وصفة طبية لبيع هذا الصنف.", "Add a prescription to sell this item.", "Fügen Sie ein Rezept für diesen Artikel hinzu.")
      );
      return;
    }
    const rxProblem = needsPrescription ? prescriptionProblem() : null;
    if (rxProblem) {
      setPaymentModalError(rxProblem);
      return;
    }
    const typedRx = findPrescription(prescriptionRef, prescriptions);
    const linkedRx = typedRx && (needsPrescription || cart.some((l) => rxItemFor(typedRx, l.itemCode, catalog))) ? typedRx : undefined;

    const paidTotal = payments.reduce((sum, p) => sum + Number(p.amount || 0), 0);
    if (Math.abs(paidTotal - patientDue) > 0.01) {
      setPaymentModalError(
        t(
          `المتبقي ${(patientDue - paidTotal).toFixed(2)} ${CUR}. يجب أن يساوي المدفوع المطلوب من المريض.`,
          `Remaining ${(patientDue - paidTotal).toFixed(2)} ${CUR}. Paid amount must equal patient due.`,
          `Restbetrag ${(patientDue - paidTotal).toFixed(2)} ${CUR} muss 0 sein.`
        )
      );
      return;
    }

    const approval = justApproved || checkoutApproval;
    // An approval is for these exact lines; anything changed since needs a new one.
    if (needsPinApproval && approval?.details !== saleDetails(saleIdRef.current, cart)) {
      setShowCheckoutPinPad(true);
      return;
    }

    const activeContract = insuranceContracts.find((c) => c.name === selectedContractCode || c.contractCode === selectedContractCode);
    const finalPayments: PaymentSplit[] = [...payments];
    if (totals.insurerShare > 0) {
      finalPayments.push({
        method: "Insurance Share",
        amount: totals.insurerShare,
        reference: activeContract?.insurerName || selectedCustomer?.insurer,
      });
    }

    const record: OfflineSaleRecord = {
      offlineClientId: saleIdRef.current,
      createdAt: new Date().toISOString(),
      posDevice: ERP_CONFIG.deviceCode,
      cashier: activeCashier.user,
      customerName: selectedCustomer?.name ?? linkedRx?.patientName ?? "Walk-in Customer",
      customerPhone: selectedCustomer?.phone ?? (linkedRx?.patientPhone || undefined),
      isReturn: false,
      prescriptionRef: linkedRx?.id,
      approvedByPinUser: needsPinApproval ? approval?.user : undefined,
      approval: needsPinApproval ? approval || undefined : undefined,
      insuranceCompany: useInsuranceSplit ? activeContract?.insurerName || selectedCustomer?.insurer || undefined : undefined,
      insuranceContract: useInsuranceSplit && activeContract ? activeContract.name : undefined,
      memberCardNo: useInsuranceSplit && memberCardNo.trim() ? memberCardNo.trim() : undefined,
      insuranceApprovalNo: useInsuranceSplit && insuranceApprovalNo.trim() ? insuranceApprovalNo.trim() : undefined,
      insurerShare: totals.insurerShare,
      patientShare: patientDue,
      loyaltyPointsRedeemed: redeemedPoints || undefined,
      loyaltyDiscount: loyaltyDiscount || undefined,
      lines: linkedRx
        ? cart.map((l) => {
            const item = rxItemFor(linkedRx, l.itemCode, catalog);
            return { ...l, doseInstructions: l.doseInstructions?.trim() || doseText(item) || undefined, labelWarnings: item?.warnings || undefined };
          })
        : cart,
      payments: finalPayments,
      cashTendered: cashReceived ?? undefined,
      changeDue: cashReceived !== null ? changeDue : undefined,
      subtotal: totals.subtotal,
      taxTotal: totals.taxTotal,
      grandTotal: totals.grandTotal,
      syncStatus: "queued",
    };

    savingRef.current = true;
    try {
      await saveOfflineSale(record);
    } catch {
      setPaymentModalError(saveFailedMsg());
      return;
    } finally {
      savingRef.current = false;
    }
    adjustLocalBatchStock(cart, "deduct");

    spendLoyaltyPoints(selectedCustomer?.phone, redeemedPoints);

    setSalesQueue((prev) => [...prev, record]);
    setLastSaleRecord(record);
    void triggerSync(true);
    void autoPrint(record);
    setCart([]);
    setCustomerPhone("");
    setLoyaltyPointsToRedeem(0);
    setUseInsuranceSplit(false);
    setSelectedContractCode("");
    setMemberCardNo("");
    setInsuranceApprovalNo("");
    setPrescriptionRef("");
    setCheckoutApproval(null);
    setShowPayment(false);
    setExchange(null);
    setBannerMsg({
      tone: "success",
      text: t(
        "تم حفظ البيع محلياً وسيُرسل إلى ETA عند المزامنة.",
        "Sale complete. Saved locally and queued for ETA sync.",
        "Verkauf abgeschlossen. Lokal gespeichert und für ETA-Sync eingereiht."
      ),
    });
  }

  /** Taken off at once, so they can't be used twice. New points are worked out by the back office and arrive from there. */
  function spendLoyaltyPoints(phone: string | undefined, points: number) {
    if (!phone || points <= 0) return;
    const next = customers.map((c) => (c.phone === phone ? { ...c, loyaltyPoints: Math.max(0, c.loyaltyPoints - points) } : c));
    setCustomers(next);
    void saveKvState("customers", next).catch(() => {});
  }

  function saveFailedMsg() {
    return t(
      "تعذر الحفظ على هذا الجهاز. لم يتم تسجيل العملية. تحقق من مساحة التخزين وحاول مرة أخرى.",
      "Couldn't save on this device, so nothing was recorded. Check storage space and try again.",
      "Speichern auf diesem Gerät fehlgeschlagen; nichts wurde gebucht. Speicherplatz prüfen und erneut versuchen."
    );
  }

  async function queueCustomerConsent(name: string, phone: string, consents: CustomerConsentMap) {
    const entry: QueuedConsent = {
      id: newId("CON"),
      customerName: name,
      customerPhone: phone,
      consents,
      language: lang,
      createdAt: new Date().toISOString(),
    };
    const existing = (await loadKvState<QueuedConsent[]>("queued_consents")) || [];
    await saveKvState("queued_consents", [...existing, entry]);
    void triggerSync(true);
  }

  function addCustomer() {
    const phone = customerPhone.trim();
    const name = newCustomerName.trim();
    if (!name || !phone || customers.some((c) => c.phone === phone)) return;
    const consents = { ...newCustomerConsents };
    const next = [...customers, { phone, name, loyaltyPoints: 0, chronicMeds: [], insurer: "", copayPct: 100, consents }];
    setCustomers(next);
    setNewCustomerName("");
    setNewCustomerConsents({ transactional: true, refill_reminders: false, marketing: false, ai_health_segments: false });
    void saveKvState("customers", next).catch(() => {});
    void queueCustomerConsent(name, phone, consents).catch(() => {});
  }

  function toggleCustomerConsent(customer: CustomerProfile, purpose: ConsentPurpose) {
    // Never assume a consent nobody recorded.
    const current: CustomerConsentMap = customer.consents || {
      transactional: false,
      refill_reminders: false,
      marketing: false,
      ai_health_segments: false,
    };
    const updated: CustomerConsentMap = { ...current, [purpose]: !current[purpose] };
    const next = customers.map((c) => (c.phone === customer.phone ? { ...c, consents: updated } : c));
    setCustomers(next);
    void saveKvState("customers", next).catch(() => {});
    void queueCustomerConsent(customer.name, customer.phone, updated).catch(() => {});
  }

  async function completeKioskSale(lines: CartLine[], method: PaymentSplit["method"]): Promise<string> {
    const subtotal = Number(lines.reduce((s, l) => s + l.qty * l.unitPrice, 0).toFixed(2));
    const taxTotal = Number(lines.reduce((s, l) => s + l.qty * l.unitPrice * l.vatRate, 0).toFixed(2));
    const grandTotal = Number((subtotal + taxTotal).toFixed(2));

    const record: OfflineSaleRecord = {
      offlineClientId: newId("KIOSK-EG1"),
      createdAt: new Date().toISOString(),
      posDevice: ERP_CONFIG.deviceCode,
      cashier: "self.checkout@pharmacy.eg",
      customerName: "Kiosk Shopper",
      isReturn: false,
      lines,
      payments: [{ method, amount: grandTotal }],
      subtotal,
      taxTotal,
      grandTotal,
      syncStatus: "queued",
    };

    await saveOfflineSale(record);
    adjustLocalBatchStock(lines, "deduct");
    setSalesQueue((prev) => [...prev, record]);
    void triggerSync(true);
    return digits(receiptHtml(receiptRows(record, pharmacyInfo)));
  }

  /** Quiet: no message unless something was refused. */
  async function triggerSync(quiet = false) {
    if (syncingRef.current) {
      // Something new was queued meanwhile. A message was asked for if any of the callers wanted one.
      syncAgainRef.current = syncAgainRef.current === "loud" || !quiet ? "loud" : "quiet";
      return;
    }
    syncingRef.current = true;
    try {
      await runSync(quiet);
    } finally {
      syncingRef.current = false;
    }
    if (syncAgainRef.current) {
      const again = syncAgainRef.current;
      syncAgainRef.current = null;
      await triggerSync(again === "quiet");
    }
  }

  async function addStockChange(change: StockChange) {
    const next = [...((await loadKvState<StockChange[]>("stock_changes")) || []), change];
    await saveKvState("stock_changes", next);
    setStockChanges(next);
    void triggerSync(true);
  }

  async function discardStockChange(id: string) {
    const next = ((await loadKvState<StockChange[]>("stock_changes")) || []).filter((c) => c.id !== id);
    await saveKvState("stock_changes", next);
    setStockChanges(next);
  }

  /** Stock changes first, so the copy that comes back already includes them. False when it couldn't be refreshed. */
  async function refreshCatalog(): Promise<boolean> {
    const before = (await loadKvState<StockChange[]>("stock_changes")) || [];
    const sent = new Map((await syncStockChanges(ERP_CONFIG, before)).map((c) => [c.id, c]));
    // Re-read: one may have been added or discarded while sending.
    const changes = ((await loadKvState<StockChange[]>("stock_changes")) || []).map((c) => sent.get(c.id) || c);
    if (before.length > 0) await saveKvState("stock_changes", changes);
    const storedOrders = async () =>
      ((await loadKvState<DeliveryOrderItem[]>("delivery_orders")) || []).filter((o) => Array.isArray(o.items));
    const sentOrders = await storedOrders();
    const answer = await syncDeliveryOrders(ERP_CONFIG, sentOrders);
    if (answer) {
      await saveKvState("delivery_settings", answer.settings);
      setDeliverySettings(answer.settings);
    }
    const current = (await loadKvState<ServerCatalog>("server_catalog")) || null;
    const fresh = await fetchCatalog(ERP_CONFIG, current, changes);
    if (fresh) await saveKvState("server_catalog", fresh);
    if (answer) {
      const orders = mergeOrders(await storedOrders(), sentOrders, answer);
      await saveKvState("delivery_orders", orders);
      setDeliveryOrders(orders);
    }
    const sales = await listOfflineSales();
    // Together, so stock never shows a sale twice or not at all.
    setStockChanges(changes);
    if (fresh) setServerCatalog(fresh);
    setSalesQueue(sales);
    return Boolean(fresh);
  }

  async function runSync(quiet: boolean) {
    // Read from storage: this can run from the "back online" event, which holds older state.
    const stored = await loadKvState<{ shifts: ShiftCloseReport[] }>("shifts_state");
    const res = await syncAll(
      ERP_CONFIG,
      stored?.shifts || []
    );
    if (res.syncedShiftIds.length > 0) {
      const markSent = (list: ShiftCloseReport[]) =>
        list.map((s) => (res.syncedShiftIds.includes(s.shiftId) ? { ...s, syncStatus: "synced" as const } : s));
      setClosedShifts(markSent);
      const latest = await loadKvState<{ shifts: ShiftCloseReport[] }>("shifts_state");
      if (latest) await saveKvState("shifts_state", { ...latest, shifts: markSent(latest.shifts || []) });
    }
    const info = await syncReceiptDetails(ERP_CONFIG);
    if (info) {
      setPharmacyInfo(info);
      await saveKvState("pharmacy_info", info);
    }
    const contracts = await fetchInsuranceContracts(ERP_CONFIG);
    if (contracts) {
      setInsuranceContracts(contracts);
      await saveKvState("insurance_contracts", contracts);
    }
    const pendingConsents = (await loadKvState<QueuedConsent[]>("queued_consents")) || [];
    if (pendingConsents.length > 0) {
      const sentIds = await syncCustomerConsents(ERP_CONFIG, pendingConsents);
      if (sentIds.length > 0) {
        const remaining = pendingConsents.filter((c) => !sentIds.includes(c.id));
        await saveKvState("queued_consents", remaining);
      }
    }
    const storedFridge = (await loadKvState<FridgeReadingRecord[]>("fridge_readings")) || [];
    if (storedFridge.some((r) => r.syncStatus === "queued")) {
      const syncedIds = await syncFridgeReadings(ERP_CONFIG, storedFridge);
      if (syncedIds.length > 0) {
        const updated = storedFridge.map((r) => (syncedIds.includes(r.id) ? { ...r, syncStatus: "synced" as const } : r));
        setFridgeReadings(updated);
        await saveKvState("fridge_readings", updated);
      }
    }
    await refreshCatalog();
    const storedRx = await listPrescriptions();
    if (signedInRef.current) setPrescriptions(storedRx);
    if (quiet && !res.rejectedReason && res.conflicts === 0) return;
    setBannerMsg({
      tone: res.failed > 0 || res.conflicts > 0 || res.prescriptionsFailed > 0 || res.shiftsFailed > 0 ? "warning" : "success",
      text:
        res.failed > 0 && res.rejectedReason
          ? t(
              `رفض الخادم ${res.failed} فاتورة وما زالت محفوظة هنا. السبب: ${res.rejectedReason}`,
              `The back office refused ${res.failed} receipts. They are still saved here. Reason: ${res.rejectedReason}`,
              `Der Server hat ${res.failed} Belege abgelehnt. Sie bleiben hier gespeichert. Grund: ${res.rejectedReason}`
            )
        : res.failed > 0
          ? t(
              `تعذر الوصول إلى الخادم. المبيعات محفوظة هنا وبانتظار الإرسال (${res.failed}).`,
              `Couldn't send to the server. Sales are saved here and still waiting (${res.failed}).`,
              `Server nicht erreichbar. Verkäufe sind hier gespeichert und warten (${res.failed}).`
            )
          : res.conflicts > 0
            ? t(
                `${res.conflicts} فاتورة بها تعارض وتحتاج مراجعة. تمت مزامنة ${res.synced}.`,
                `${res.conflicts} receipts conflict and need review. ${res.synced} synced.`,
                `${res.conflicts} Belege mit Konflikt zu prüfen. ${res.synced} synchronisiert.`
              )
          : res.shiftsFailed > 0
            ? t(
                `لم يتم إرسال إغلاق الوردية وسيُعاد المحاولة عند المزامنة. ${res.rejectedReason || ""}`,
                `The shift close wasn't sent. It will be sent at the next sync. ${res.rejectedReason || ""}`,
                `Schichtabschluss nicht gesendet. Neuer Versuch bei der nächsten Synchronisierung. ${res.rejectedReason || ""}`
              )
          : res.syncedShiftIds.length > 0
            ? t(
                `تم إغلاق الوردية في النظام الخلفي وتحديث المخزون. تمت مزامنة ${res.synced} فاتورة.`,
                `Shift closed in the back office and stock updated. ${res.synced} receipts synced.`,
                `Schicht im Backoffice geschlossen, Bestand aktualisiert. ${res.synced} Belege synchronisiert.`
              )
          : res.prescriptionsFailed > 0
            ? t(
                `الوصفة محفوظة هنا ولم تُرسل بعد. ${res.rejectedReason || "تعذر الوصول إلى الخادم."}`,
                `The prescription is saved here but not sent yet. ${res.rejectedReason || "Couldn't reach the server."}`,
                `Rezept hier gespeichert, noch nicht gesendet. ${res.rejectedReason || "Server nicht erreichbar."}`
              )
          : res.prescriptionsSent > 0
            ? t(
                `تمت المزامنة: ${res.prescriptionsSent} وصفة و${res.synced} فاتورة.`,
                `Synced ${res.prescriptionsSent} prescriptions and ${res.synced} receipts.`,
                `${res.prescriptionsSent} Rezepte und ${res.synced} Belege synchronisiert.`
              )
          : t(`تمت المزامنة: ${res.synced} فاتورة.`, `Synced ${res.synced} receipts.`, `${res.synced} Belege synchronisiert.`),
    });
  }

  async function handleSavePrescription(rx: PrescriptionRecord): Promise<boolean> {
    try {
      await savePrescription(rx);
    } catch {
      return false;
    }
    setPrescriptions((prev) => [rx, ...prev.filter((r) => r.id !== rx.id)]);
    void triggerSync();
    return true;
  }

  async function handleFindPrescription(reference: string, approver: string, pin: string): Promise<string | null> {
    const local = findPrescription(reference, prescriptions);
    if (local?.syncStatus === "queued") {
      return t("هذه الوصفة سُجلت هنا ولم تُرسل بعد.", "This prescription was recorded here and isn't sent yet.", "Dieses Rezept wurde hier erfasst und noch nicht gesendet.");
    }
    const waiting = (await listOfflineSales()).filter((s) => s.syncStatus !== "synced").map((s) => s.offlineClientId);
    const res = await fetchPrescription(ERP_CONFIG, reference, approver, pin);
    if (res.offline) return t("تعذر الوصول إلى النظام الخلفي.", "Couldn't reach the back office.", "Backoffice nicht erreichbar.");
    if (res.error) return res.error;
    if (!res.rx) return t("لا توجد وصفة بهذا الرقم. اكتب الرقم كاملاً.", "No prescription has that number. Type the full number.", "Kein Rezept mit dieser Nummer. Bitte vollständig eingeben.");
    const old = prescriptions.find((r) => r.id === res.rx!.id);
    const rx: PrescriptionRecord = {
      ...res.rx,
      pendingSaleIds: waiting,
      scan: old?.scan,
      patientNationalId: old?.patientNationalId,
      createdAt: old?.createdAt ?? res.rx.createdAt,
    };
    try {
      await savePrescription(rx);
    } catch {
      return saveFailedMsg();
    }
    setPrescriptions((prev) => [rx, ...prev.filter((r) => r.id !== rx.id)]);
    return null;
  }

  async function dispensePrescription(rx: PrescriptionRecord) {
    const { lines, missing } = cartFromPrescription(rx, [...salesQueue, ...heldSales(deliveryOrders, catalog)], catalog);
    const missingNames = missing.map((i) => (lang === "ar" ? i.brandNameAr : i.brandNameEn)).join(", ");
    if (lines.length === 0) {
      setBannerMsg({
        tone: "warning",
        text: t(`لا يوجد رصيد كافٍ: ${missingNames}`, `Not in stock: ${missingNames}`, `Nicht vorrätig: ${missingNames}`),
      });
      return;
    }
    if (cart.length > 0) await holdCurrentCart();
    setCart(
      lines.map((l) => {
        const item = rxItemFor(rx, l.itemCode, catalog);
        return { ...l, doseInstructions: doseText(item), labelWarnings: item?.warnings || undefined };
      })
    );
    setCustomerPhone(rx.patientPhone);
    setUseInsuranceSplit(false);
    setPrescriptionRef(rx.id);
    setActiveTab("pos");
    setBannerMsg(
      missing.length > 0
        ? {
            tone: "warning",
            text: t(`الرصيد لا يكفي لكل الكمية: ${missingNames}. يبقى الباقي مستحقاً على الوصفة.`, `Not enough stock for all of: ${missingNames}. The rest stays owed on the prescription.`, `Bestand reicht nicht für: ${missingNames}. Der Rest bleibt auf dem Rezept offen.`),
          }
        : { tone: "info", text: t(`أُضيفت الوصفة ${rx.id} إلى السلة.`, `Prescription ${rx.id} added to the cart.`, `Rezept ${rx.id} im Warenkorb.`) }
    );
  }

  /** Why the reference typed at checkout can't be used, or null. Shows no health data to cashiers. */
  function prescriptionProblem(
    reference = prescriptionRef,
    lines = cart,
    phone = selectedCustomer?.phone,
    orderId?: string
  ): string | null {
    const dispensed = [...salesQueue, ...heldSales(deliveryOrders, catalog, orderId)];
    const res = checkPrescription(reference, prescriptions, lines, dispensed, catalog, phone, pharmacyInfo?.rx_valid_days);
    if ("rx" in res) return null;
    const p = res.problem;
    const name = "line" in p ? (lang === "ar" ? p.line.brandNameAr : p.line.brandNameEn) : "";
    if (p.kind === "not_found")
      return t("لا توجد وصفة بهذا الرقم على هذا الجهاز. يسجلها الصيدلي أو يبحث عنها في شاشة الوصفات.", "No prescription with this number on this till. A pharmacist can record or find it under Prescriptions.", "Kein Rezept mit dieser Nummer auf dieser Kasse. Ein Apotheker kann es unter Rezepte erfassen oder suchen.");
    if (p.kind === "other_patient")
      return t("هذه الوصفة لمريض آخر غير العميل المختار.", "This prescription is for a different patient than the chosen customer.", "Dieses Rezept gehört zu einem anderen Patienten.");
    if (p.kind === "too_old")
      return t(`انتهت صلاحية هذه الوصفة (أقدم من ${p.days} يوماً). يلزم وصفة جديدة.`, `This prescription is older than ${p.days} days. A new one is needed.`, `Dieses Rezept ist älter als ${p.days} Tage. Ein neues ist nötig.`);
    if (p.kind === "future_date")
      return t("تاريخ هذه الوصفة في المستقبل. راجع التاريخ.", "This prescription is dated in the future. Check the date.", "Das Rezeptdatum liegt in der Zukunft. Bitte prüfen.");
    if (p.kind === "not_covered")
      return t(`"${name}" غير موجود في هذه الوصفة.`, `"${name}" isn't on this prescription.`, `"${name}" steht nicht auf diesem Rezept.`);
    return t(`كمية "${name}" أكبر من المتبقي في الوصفة.`, `The quantity of "${name}" is more than is left on the prescription.`, `Die Menge von "${name}" übersteigt den Rest auf dem Rezept.`);
  }

  function openReturnForSale(sale: OfflineSaleRecord) {
    if (sale.voided || sale.status === "voided") {
      setBannerMsg({
        tone: "warning",
        text: t("لا يمكن إرجاع فاتورة ملغاة.", "Voided invoices cannot be returned.", "Stornierte Belege können nicht retourniert werden."),
      });
      return;
    }
    if (!shiftOpen) {
      setShowQueueModal(false);
      setShowShiftModal(true);
      return;
    }
    setReturnRefundMethod(sale.payments.find((p) => p.method !== "Insurance Share")?.method || "Cash");
    const alreadyReturned = getReturnedQtyByLine(sale, salesQueue);
    const initSelection: Record<string, { selected: boolean; qty: number }> = {};
    for (const line of sale.lines.filter((l) => l.batchNo)) {
      const remaining = Math.max(0, Math.abs(line.qty) - (alreadyReturned[line.id] || 0));
      initSelection[line.id] = { selected: remaining > 0, qty: remaining };
    }
    setReturnLineSelection(initSelection);
    setReturnModalError(null);
    setExchanging(false);
    setReturnTarget(sale);
  }

  async function processQuarantineReturn() {
    if (!returnTarget || savingRef.current) return;
    setReturnModalError(null);

    if (returnTarget.voided || returnTarget.status === "voided") {
      setReturnModalError(t("لا يمكن إرجاع فاتورة ملغاة.", "Voided invoices cannot be returned.", "Stornierte Belege können nicht retourniert werden."));
      return;
    }

    const alreadyReturned = getReturnedQtyByLine(returnTarget, salesQueue);
    const selectedIds: string[] = [];
    const qtyMap: Record<string, number> = {};

    // A delivery fee has no batch: it is not goods and is not refunded.
    for (const line of returnTarget.lines.filter((l) => l.batchNo)) {
      const sel = returnLineSelection[line.id];
      const maxRemaining = Math.max(0, Math.abs(line.qty) - (alreadyReturned[line.id] || 0));
      if (sel?.selected && sel.qty > 0) {
        if (sel.qty > maxRemaining) {
          setReturnModalError(t("الكمية تتجاوز المتاح للإرجاع.", "Return qty exceeds remaining qty.", "Menge überschreitet Restmenge."));
          return;
        }
        selectedIds.push(line.id);
        qtyMap[line.id] = sel.qty;
      }
    }

    if (selectedIds.length === 0) {
      setReturnModalError(t("اختر صنفاً واحداً على الأقل.", "Select at least one line to return.", "Mindestens eine Position wählen."));
      return;
    }


    const refundMethod = exchanging ? "Cash" : returnRefundMethod;
    // The refund leaves this till, even when the item was bought at the kiosk.
    const ret = createQuarantineReturnSale(
      { ...returnTarget, posDevice: ERP_CONFIG.deviceCode },
      selectedIds,
      returnReason,
      refundMethod,
      activeCashier.user,
      qtyMap
    );
    setPendingReturn(ret); // the back office takes no return without someone's approval
  }

  async function saveReturn(ret: OfflineSaleRecord) {
    if (savingRef.current) return;
    savingRef.current = true;
    try {
      await saveOfflineSale(ret);
    } catch {
      setReturnModalError(saveFailedMsg());
      return;
    } finally {
      savingRef.current = false;
    }
    setSalesQueue((prev) => [...prev, ret]);
    setLastSaleRecord(ret);
    void triggerSync(true);
    void autoPrint(ret);
    setReturnTarget(null);
    setShowQueueModal(false);
    if (exchanging) {
      // Two honest records, one refund and one sale, both in cash: only the difference changes hands.
      setExchanging(false);
      setExchange({ ref: ret.offlineClientId, credit: Math.abs(ret.patientShare ?? ret.grandTotal) });
      setActiveTab("pos");
      setBannerMsg({ tone: "info", text: t("أضف الصنف البديل. سيظهر الفرق المطلوب.", "Now add the new goods. The difference to collect is shown.", "Jetzt neue Artikel hinzufügen. Die Differenz wird angezeigt.") });
      return;
    }
    setBannerMsg({
      tone: "warning",
      text: t("تم الإرجاع. نُقلت الأصناف إلى الحجر.", "Return complete. Items moved to quarantine.", "Retoure abgeschlossen. Artikel in Quarantäne verschoben."),
    });
  }

  /** Print one receipt. Returns why it failed, or null. */
  async function printReceipt(sale: OfflineSaleRecord, openDrawer = false): Promise<string | null> {
    const rows = receiptRows(sale, pharmacyInfo);
    if (printer.mode === "browser") {
      printHtml(sale.serverInvoice || sale.offlineClientId, digits(receiptHtml(rows)), printer.paper);
      return null;
    }
    try {
      await sendToPrinter(printer, receiptBytes(rows, printer.paper, openDrawer));
      return null;
    } catch (e) {
      const reason = e instanceof PrinterError ? e.reason : "failed";
      if (reason === "not_connected")
        return t("الطابعة غير متصلة. افتح إعدادات الطابعة وصّلها.", "The printer isn't connected. Open the printer settings to connect it.", "Drucker nicht verbunden. Bitte in den Druckereinstellungen verbinden.");
      if (reason === "blocked")
        return t("برنامج آخر أو تعريف ويندوز يستخدم الطابعة. جرّب \"طابعة الكمبيوتر\" في إعدادات الطابعة.", "Windows or another program is using the printer. Try \"This computer's printer\" in the printer settings.", "Windows oder ein anderes Programm nutzt den Drucker. Bitte \"Drucker dieses Computers\" wählen.");
      return t("لم تكتمل الطباعة. تحقق من الورق والتشغيل ثم أعد الطباعة.", "The receipt didn't finish printing. Check the paper and power, then print again.", "Druck unvollständig. Papier und Strom prüfen, dann erneut drucken.");
    }
  }

  async function printAndReport(sale: OfflineSaleRecord, openDrawer = false) {
    const problem = await printReceipt(sale, openDrawer);
    if (problem) setBannerMsg({ tone: "warning", text: problem });
  }

  /** After a sale: wait a moment for the tax number, so it is on the customer's copy, but never hold up the queue. */
  async function autoPrint(sale: OfflineSaleRecord) {
    if (!printer.autoPrint) return;
    let latest = sale;
    for (let waited = 0; navigator.onLine && !latest.etaUuid && waited < 5000; waited += 250) {
      await new Promise((r) => setTimeout(r, 250));
      latest = (await listOfflineSales()).find((s) => s.offlineClientId === sale.offlineClientId) || latest;
    }
    const cash = sale.payments.some((p) => p.method === "Cash" && p.amount !== 0);
    await printAndReport(latest, printer.openDrawer && cash);
  }

  function changePrinter(next: PrinterSettings) {
    setPrinter(next);
    void saveKvState("printer_settings", next).catch(() => {});
  }

  function printTestReceipt() {
    const item = catalog[0];
    return printReceipt({
      offlineClientId: "TEST",
      createdAt: new Date().toISOString(),
      posDevice: ERP_CONFIG.deviceCode,
      cashier: activeCashier.user,
      customerName: "تجربة طباعة / Print test",
      isReturn: false,
      lines: item ? [{ ...makeLine(item, { batchNo: "TEST", expiryDate: "-" }, 1, "test", 0) }] : [],
      payments: [],
      subtotal: 0,
      taxTotal: 0,
      grandTotal: 0,
      syncStatus: "queued",
    });
  }

  function printCurrentReceipt() {
    if (shownSale) void printAndReport(shownSale);
  }

  function printRxLabelForLastSale() {
    if (!lastSaleRecord || lastSaleRecord.lines.length === 0) return;
    const rxLines = lastSaleRecord.lines.filter((l) => l.isRxOnly || l.isControlled);
    const labelLines = rxLines.length > 0 ? rxLines : lastSaleRecord.lines;

    const labelsHtml = labelLines
      .map(
        (line) =>
          `<div dir="rtl" style="font-family:Tahoma,sans-serif;border:1px solid #000;padding:10px;margin-bottom:10px;background:#fff;color:#000;page-break-inside:avoid;">
            <strong style="font-size:14px;">${escapeHtml([pharmacyInfo?.name_ar, pharmacyInfo?.name_en].filter(Boolean).join(" / "))}</strong><hr/>
            <div style="font-size:15px;font-weight:bold;">${escapeHtml(lastSaleRecord.customerName)}</div>
            ${lastSaleRecord.prescriptionRef ? `<div>Rx: ${escapeHtml(lastSaleRecord.prescriptionRef)}</div>` : ""}
            <div style="margin:6px 0;font-weight:bold;">${escapeHtml(line.brandNameAr)}<br/><span dir="ltr">${escapeHtml(line.brandNameEn)}</span></div>
            <div style="font-size:14px;font-weight:bold;">الجرعة / Dose: ${escapeHtml(line.doseInstructions?.trim() || "حسب إرشادات الطبيب / As directed")}</div>
            <div style="border:1px solid #000;padding:4px;margin-top:6px;font-size:11px;">
              ${line.isControlled ? "دواء جدول — يُحفظ بعيداً عن متناول الأطفال / Controlled medication" : "يُحفظ في درجة حرارة الغرفة / Store below 25°C"}
            </div>
            ${line.labelWarnings ? `<div style="border:1px solid #000;padding:4px;margin-top:6px;font-weight:bold;">تحذير / Warning: ${escapeHtml(line.labelWarnings)}</div>` : ""}
            <div style="font-size:10px;margin-top:6px;" dir="ltr">B# ${escapeHtml(line.batchNo)} · Exp ${escapeHtml(line.expiryDate)} · Qty ${Math.abs(line.qty)} ${escapeHtml(line.sellingUnit)}</div>
          </div>`
      )
      .join("");

    printHtml("Rx Labels", labelsHtml, printer.paper);
  }

  const prepareQuarantineDecision = (ret: OfflineSaleRecord, action: "release" | "dispose"): StockChange => ({
    id: newId("QUAR"),
    kind: action,
    createdAt: new Date().toISOString(),
    approvedBy: "",
    returnId: ret.offlineClientId,
    lines: releaseLines(ret.lines),
    syncStatus: "queued",
  });

  function handleResolveQuarantine(ret: OfflineSaleRecord, change: StockChange, approval: Approval) {
    const action = change.kind === "release" ? "release" : "dispose";
    const decision: QuarantineDecision = {
      returnId: ret.offlineClientId,
      action,
      resolvedBy: staffLabel(approval.user),
      resolvedAt: change.createdAt,
    };
    const nextDecisions = [...quarantineDecisions, decision];
    setQuarantineDecisions(nextDecisions);
    void saveKvState("quarantine_decisions", nextDecisions).catch(() => {});
    if (serverCatalog) {
      void addStockChange({ ...change, approvedBy: approval.user, approval });
    } else if (action === "release") {
      adjustLocalBatchStock(ret.lines, "restore");
    }
  }

  function recordPriceHistory(diffs: PriceDiffPreviewRow[], changedBy: string) {
    const changedAt = new Date().toISOString();
    const nextHistory = [
      ...priceHistory,
      ...diffs.map((d) => ({
        itemCode: d.itemCode,
        brandNameEn: d.brandNameEn,
        oldPrice: d.oldPrice,
        newPrice: d.newPrice,
        changedAt,
        changedBy,
      })),
    ];
    setPriceHistory(nextHistory);
    void saveKvState("price_history", nextHistory).catch(() => {});
  }

  /** Prices belong to the back office, so they change there and come back with the next refresh. */
  async function handleSendPrices(diffs: PriceDiffPreviewRow[], approver: string, pin: string): Promise<string | null> {
    const res = await sendPrices(
      ERP_CONFIG,
      diffs.map((d) => ({ item_code: d.itemCode, name: d.brandNameEn, price: d.newPrice, gtin: d.gtin, is_rx_only: d.isRxOnly })),
      approver,
      pin
    );
    if (!res.ok)
      return (
        res.reason ||
        t("تعذر الوصول إلى النظام الخلفي. لم تتغير الأسعار.", "Couldn't reach the back office. No prices were changed.", "Backoffice nicht erreichbar. Keine Preise geändert.")
      );
    recordPriceHistory(diffs, staffLabel(approver));
    await triggerSync(true);
    return null;
  }

  function handleApplyPriceDiffs(diffs: PriceDiffPreviewRow[]) {
    const updateMap = new Map(
      diffs.filter((d) => d.action === "price_update").map((d) => [d.itemCode, d.newPrice])
    );
    const updatedExisting = catalog.map((item) =>
      updateMap.has(item.itemCode) ? { ...item, packPrice: updateMap.get(item.itemCode)! } : item
    );

    const newItems: PharmacyItem[] = diffs
      .filter((d) => d.action === "new_item")
      .map((d) => ({
        itemCode: d.itemCode,
        brandNameAr: d.brandNameEn,
        brandNameEn: d.brandNameEn,
        genericName: d.brandNameEn,
        activeIngredientSignature: `${d.itemCode.toLowerCase()}:tablet`,
        dosageForm: "Tablet",
        gtin: d.gtin || "",
        egsCode: "",
        packPrice: d.newPrice,
        unitsPerPack: 1,
        unitLabelAr: "عبوة",
        unitLabelEn: "Pack",
        costPerPack: 0,
        vatRate: 0,
        isRxOnly: d.isRxOnly !== false,
        controlledSchedule: "None",
        batches: [], // a price list never creates stock; batches come from goods receipt
      }));

    recordPriceHistory(diffs, staffLabel(activeCashier.user));
    persistCatalog([...updatedExisting, ...newItems]);
  }

  function saveStockCountState(countedMap: Record<string, number>, pending: PendingStockCount | null) {
    setStockCountMap(countedMap);
    setPendingStockCount(pending);
    void saveKvState("stock_count_state", { countedMap, pending }).catch(() => {});
  }

  function handleUpdateStockCount(batchKey: string, qty: number) {
    saveStockCountState({ ...stockCountMap, [batchKey]: qty }, null);
  }

  function handleSubmitStockCount(deltas: Record<string, number>, value: number) {
    saveStockCountState(stockCountMap, {
      id: newId("COUNT"),
      deltas,
      value,
      submittedBy: staffLabel(activeCashier.user),
      submittedAt: new Date().toISOString(),
    });
  }

  /** Its ID was chosen when it was submitted, so the approval and the record name the same count. */
  const countChange = (count: PendingStockCount): StockChange => ({
    id: count.id || `COUNT-${Date.parse(count.submittedAt)}`,
    kind: "count",
    createdAt: new Date().toISOString(),
    approvedBy: "",
    lines: Object.entries(count.deltas).map(([key, delta]) => {
      const cut = key.indexOf(":");
      return { itemCode: key.slice(0, cut), batchNo: key.slice(cut + 1), delta };
    }),
    syncStatus: "queued",
  });

  /** Apply the approved differences, so sales made after the count are not overwritten (STK-05, NFR-02). */
  function handleResolveStockCount(approval: Approval | null) {
    if (approval && pendingStockCount && serverCatalog) {
      void addStockChange({ ...countChange(pendingStockCount), approvedBy: approval.user, approval });
    } else if (approval && pendingStockCount) {
      const { deltas } = pendingStockCount;
      persistCatalog(
        catalog.map((item) => ({
          ...item,
          batches: item.batches.map((b) => ({
            ...b,
            qtyInSmallestUnit: Math.max(0, b.qtyInSmallestUnit + (deltas[`${item.itemCode}:${b.batchNo}`] || 0)),
          })),
        }))
      );
    }
    saveStockCountState(approval ? {} : stockCountMap, null);
  }

  /** Save one order's change and send it. False when this device could not store it. */
  async function saveDeliveryOrder(order: DeliveryOrderItem): Promise<boolean> {
    const next: DeliveryOrderItem = {
      ...order,
      syncStatus: "queued",
      syncNote: undefined,
      changedElsewhere: undefined,
      editedAt: new Date().toISOString(),
    };
    const stored = ((await loadKvState<DeliveryOrderItem[]>("delivery_orders")) || []).filter((o) => Array.isArray(o.items));
    const list = stored.some((o) => o.id === next.id) ? stored.map((o) => (o.id === next.id ? next : o)) : [...stored, next];
    try {
      await saveKvState("delivery_orders", list);
    } catch {
      return false;
    }
    setDeliveryOrders(list);
    return true;
  }

  /** Each returns why it could not be done, or null. */
  async function changeDeliveryOrder(order: DeliveryOrderItem): Promise<string | null> {
    if (!(await saveDeliveryOrder(order))) return saveFailedMsg();
    void triggerSync(true);
    return null;
  }

  async function approveOrderPrescription(order: DeliveryOrderItem, reference: string, approval: Approval): Promise<string | null> {
    const { lines, missing } = orderLines(order, catalog);
    if (missing.length > 0) return shortStockMsg(missing);
    const problem = prescriptionProblem(reference, lines, order.phone, order.id);
    if (problem) return problem;
    return changeDeliveryOrder({
      ...order,
      status: "Confirmed",
      rxVerifiedBy: approval.user,
      rxApproval: approval,
      prescriptionRef: findPrescription(reference, prescriptions)?.id,
    });
  }

  function shortStockMsg(codes: string[]) {
    const names = codes
      .map((c) => catalog.find((i) => i.itemCode === c))
      .map((i, n) => (i ? (lang === "ar" ? i.brandNameAr : i.brandNameEn) : codes[n]))
      .join(", ");
    return t(`لا يوجد رصيد كافٍ: ${names}`, `Not enough stock: ${names}`, `Nicht genug Bestand: ${names}`);
  }

  async function dispatchDeliveryOrder(order: DeliveryOrderItem, driver: string): Promise<string | null> {
    const { lines, missing } = orderLines(order, catalog);
    if (missing.length > 0) return shortStockMsg(missing);
    if (lines.some((l) => l.isControlled))
      return t("أدوية الجدول تُسلم داخل الصيدلية فقط.", "Controlled drugs must be handed over in the pharmacy.", "BTM werden nur in der Apotheke abgegeben.");
    if (lines.some((l) => l.isRxOnly)) {
      const problem = order.rxVerifiedBy
        ? prescriptionProblem(order.prescriptionRef || "", lines, order.phone, order.id)
        : t("يلزم اعتماد الصيدلي أولاً.", "A pharmacist must approve the prescription first.", "Zuerst muss ein Apotheker das Rezept freigeben.");
      if (problem) return problem;
    }
    const out: DeliveryOrderItem = {
      ...order,
      items: lockItems(lines),
      driver,
      dispatchedAt: new Date().toISOString(),
      status: "Out for Delivery",
    };
    return changeDeliveryOrder({ ...out, codAmount: order.paidOnline ? 0 : orderTotal(out, catalog, deliverySettings.fee_vat_rate) });
  }

  /** The driver came back with the goods: they return to the shelf and can go out again. */
  async function returnDeliveryOrder(order: DeliveryOrderItem): Promise<string | null> {
    const units = new Map<string, number>();
    for (const i of order.items) units.set(i.itemCode, (units.get(i.itemCode) || 0) + i.units);
    return changeDeliveryOrder({
      ...order,
      items: [...units].map(([itemCode, n]) => ({ itemCode, units: n })),
      driver: undefined,
      dispatchedAt: undefined,
      codAmount: undefined,
      status: "Confirmed",
    });
  }

  async function completeDelivery(
    order: DeliveryOrderItem,
    chosenMethod: PaymentSplit["method"],
    receivedBy: string
  ): Promise<string | null> {
    if (!shiftOpen) {
      setShowShiftModal(true);
      return t("افتح الوردية أولاً لتسجيل المبلغ.", "Open a shift first, so the payment is recorded in it.", "Zuerst eine Schicht öffnen, damit die Zahlung erfasst wird.");
    }
    if (savingRef.current) return null;
    savingRef.current = true;
    const method = order.paidOnline ? "Card" : chosenMethod;
    try {
      const existing = (await listOfflineSales()).find((s) => s.offlineClientId === deliverySaleId(order));
      const sale = existing || deliverySale(order, catalog, deliverySettings.fee_vat_rate, method, activeCashier.user, ERP_CONFIG.deviceCode);
      if (sale.lines.filter((l) => l.batchNo).length !== order.items.length)
        return t("صنف في هذا الطلب لم يعد متاحاً. حدّث الأصناف ثم أعد المحاولة.", "An item on this order is no longer in the catalog. Refresh the items and try again.", "Ein Artikel ist nicht mehr im Katalog. Bitte aktualisieren.");
      if (!existing) {
        await saveOfflineSale(sale);
        adjustLocalBatchStock(sale.lines, "deduct");

        setSalesQueue((prev) => [...prev, sale]);
        setLastSaleRecord(sale);
        void autoPrint(sale);
      }
      const saved = await saveDeliveryOrder({
        ...order,
        status: "Delivered",
        codAmount: order.paidOnline ? 0 : sale.grandTotal,
        deliveredAt: sale.createdAt,
        receivedBy: receivedBy.trim() || undefined,
      });
      if (!saved) return saveFailedMsg();
    } catch {
      return saveFailedMsg();
    } finally {
      savingRef.current = false;
    }
    void triggerSync();
    return null;
  }

  function printDeliverySlip(order: DeliveryOrderItem) {
    const name = (code: string) => catalog.find((i) => i.itemCode === code);
    const total = order.paidOnline ? 0 : order.codAmount ?? orderTotal(order, catalog, deliverySettings.fee_vat_rate);
    printHtml(
      order.id,
      `<pre style="background:#fff;color:#000;">${escapeHtml(
        [
          "DELIVERY / توصيل",
          order.id,
          `${order.customerName} | ${order.phone}`,
          order.address,
          order.note || "",
          "--------------------------------",
          ...order.items.map((i) => `${i.units} ${name(i.itemCode)?.unitLabelEn || ""} ${name(i.itemCode)?.brandNameEn || i.itemCode}${i.batchNo ? ` [B:${i.batchNo}]` : ""}`),
          `Delivery fee / رسوم التوصيل: ${order.deliveryFee.toFixed(2)} ${CUR}`,
          `TO COLLECT / المطلوب: ${total.toFixed(2)} ${CUR}`,
        ]
          .filter(Boolean)
          .join("\n")
      )}</pre>`,
      printer.paper
    );
  }

  async function refreshInsights() {
    const fresh = await fetchInsights(ERP_CONFIG);
    setInsightsStale(!fresh);
    if (!fresh) return;
    setInsights(fresh);
    await saveKvState("insights", fresh).catch(() => {});
  }

  useEffect(() => {
    if (activeTab === "ai" || activeTab === "dashboard") void refreshInsights();
  }, [activeTab]);

  async function handleCreateInsightDraft(id: string) {
    const res = await createInsightDraft(ERP_CONFIG, id);
    setBannerMsg(
      res.draft
        ? {
            tone: "success",
            text: t(
              `المسودة ${res.draft} محفوظة في النظام الخلفي. لن يُطلب أو يُنقل شيء قبل مراجعتها هناك.`,
              `Draft ${res.draft} is saved in the back office. Nothing is ordered or moved until someone reviews it there.`,
              `Entwurf ${res.draft} im Backoffice gespeichert. Ohne Prüfung dort wird nichts bestellt oder umgelagert.`
            ),
          }
        : res.status === "not_needed"
          ? {
              tone: "warning",
              text: t("تغيّر المخزون ولم يعد هذا مطلوباً.", "Stock has changed and this is no longer needed.", "Der Bestand hat sich geändert, nicht mehr nötig."),
            }
          : {
              tone: "warning",
              text: t(
                `لم يتم إنشاء المسودة. ${res.reason || "تعذر الوصول إلى النظام الخلفي."}`,
                `The draft wasn't created. ${res.reason || "Couldn't reach the back office."}`,
                `Entwurf nicht angelegt. ${res.reason || "Backoffice nicht erreichbar."}`
              ),
            }
    );
    await refreshInsights();
  }

  function handleDismissInsight(id: string) {
    const today = localDateIso();
    // Older entries no longer hide anything, so drop them.
    const next = { ...Object.fromEntries(Object.entries(dismissedInsights).filter(([, day]) => day === today)), [id]: today };
    setDismissedInsights(next);
    void saveKvState("insights_dismissed", next).catch(() => {});
  }

  const insightCards = visibleInsights(insights, dismissedInsights, localDateIso());

  const countedCash = denominations().reduce((sum, d) => sum + d * (denoms[d] || 0), 0);
  const currentShiftSales = salesQueue.filter(
    (s) => s.createdAt >= currentShiftOpenedAt && !s.offlineClientId.startsWith("KIOSK")
  );
  const cashSalesCurrentShift = currentShiftSales.reduce(
    (sum, s) => sum + s.payments.filter((p) => p.method === "Cash").reduce((ps, p) => ps + p.amount, 0),
    0
  );
  const expectedCash = Number((openingFloat + cashSalesCurrentShift).toFixed(2));
  const overShort = Number((countedCash - expectedCash).toFixed(2));

  const shiftTenders = currentShiftSales
    .flatMap((s) => s.payments)
    .reduce<Record<string, number>>((acc, p) => ({ ...acc, [p.method]: (acc[p.method] || 0) + p.amount }), {});

  async function openShift() {
    const openedAt = new Date().toISOString();
    setCurrentShiftOpenedAt(openedAt);
    setShiftOpen(true);
    setShowShiftModal(false);
    await saveKvState("shifts_state", { shifts: closedShifts, currentShiftOpenedAt: openedAt, openingFloat, shiftOpen: true });
  }

  async function confirmCloseShiftAndPrintZReport() {
    const report: ShiftCloseReport = {
      shiftId: `SHIFT-${Date.now()}`,
      openedAt: currentShiftOpenedAt,
      closedAt: new Date().toISOString(),
      cashier: activeCashier.user,
      openingFloat,
      expectedCash,
      countedCash,
      overShort,
      totalSales: Number(currentShiftSales.reduce((s, r) => s + r.grandTotal, 0).toFixed(2)),
      salesCount: currentShiftSales.filter((r) => !r.isReturn).length,
      denominations: { ...denoms },
      syncStatus: "queued",
    };
    const nextShifts = [...closedShifts, report];
    const nextOpenedAt = new Date().toISOString();
    setClosedShifts(nextShifts);
    setCurrentShiftOpenedAt(nextOpenedAt);
    setDenoms({});
    setShiftOpen(false);
    await saveKvState("shifts_state", { shifts: nextShifts, currentShiftOpenedAt: nextOpenedAt, openingFloat, shiftOpen: false });

    const diffLabel = overShort < 0 ? `Short ${Math.abs(overShort).toFixed(2)}` : `Over ${overShort.toFixed(2)}`;
    setShowShiftModal(false);
    setBannerMsg({
      tone: "success",
      text: t(`تم إغلاق الوردية (${report.shiftId}) وحفظ تقرير Z-Report.`, `Shift closed (${report.shiftId}) and Z-Report saved.`, `Schicht geschlossen (${report.shiftId}) und Z-Bericht gespeichert.`),
    });
    printHtml(
      "Z-Report",
      `<pre style="background:#fff;color:#000;">${escapeHtml(
        [
          "NEXUS PHARMAOS — Z-REPORT",
          `Shift: ${report.shiftId}`,
          `Cashier: ${report.cashier}`,
          `Opened: ${localDateTime(report.openedAt)}`,
          `Closed: ${localDateTime(report.closedAt)}`,
          "--------------------------------",
          `Invoices: ${report.salesCount}`,
          `Shift Sales:   ${report.totalSales.toFixed(2)} ${CUR}`,
          ...Object.entries(shiftTenders).map(([m, a]) => `  ${m}: ${a.toFixed(2)} ${CUR}`),
          `Opening Float: ${report.openingFloat.toFixed(2)} ${CUR}`,
          `Expected Cash: ${report.expectedCash.toFixed(2)} ${CUR}`,
          `Counted Cash:  ${report.countedCash.toFixed(2)} ${CUR}`,
          `[ DIFFERENCE:  ${diffLabel} ${CUR} ]`,
        ].join("\n")
      )}</pre>`,
      printer.paper
    );
    void triggerSync();
  }

  const effectiveAltSort: AlternativeSort = !activeCashier.can_view_cost && altSort === "margin" ? "stock" : altSort;
  const alternatives = alternativesFor ? findAlternatives(alternativesFor, catalog, effectiveAltSort) : [];

  const allNavItems: { id: TabKey; group: string; icon: React.ReactNode; label: string; count?: number }[] = [
    { id: "dashboard", group: "daily", icon: <Home size={20} strokeWidth={1.75} className="nav-icon" />, label: t("الرئيسية", "Home", "Übersicht") },
    { id: "pos", group: "daily", icon: <ShoppingCart size={20} strokeWidth={1.75} className="nav-icon" />, label: t("البيع (POS)", "Sell (POS)", "Kasse (POS)") },
    { id: "prescriptions", group: "daily", icon: <FileText size={20} strokeWidth={1.75} className="nav-icon" />, label: t("الوصفات والجدول", "Prescriptions & Rx", "Rezepte & BtM") },
    { id: "delivery", group: "daily", icon: <Truck size={20} strokeWidth={1.75} className="nav-icon" />, label: t("الطلبات والتوصيل", "Orders & Drivers", "Bestellungen") },
    { id: "customers", group: "daily", icon: <Users size={20} strokeWidth={1.75} className="nav-icon" />, label: t("العملاء والولاء", "Customers", "Kunden") },
    { id: "insurance", group: "daily", icon: <ShieldCheck size={20} strokeWidth={1.75} className="nav-icon" />, label: t("التأمين والمطالبات", "Insurance", "Versicherung") },
    { id: "catalog", group: "stock", icon: <BookOpen size={20} strokeWidth={1.75} className="nav-icon" />, label: t("الكتالوج", "Catalog", "Katalog") },
    { id: "stock_overview", group: "stock", icon: <Layers size={20} strokeWidth={1.75} className="nav-icon" />, label: t("المخزون والتبريد", "Stock & Expiry", "Bestand & Verfall") },
    { id: "purchasing", group: "stock", icon: <Package size={20} strokeWidth={1.75} className="nav-icon" />, label: t("المشتريات", "Purchasing", "Einkauf") },
    { id: "quarantine", group: "stock", icon: <ShieldAlert size={20} strokeWidth={1.75} className="nav-icon" />, label: t("الحجر", "Quarantine", "Quarantäne"), count: quarantinePendingCount || undefined },
    { id: "stock_count", group: "stock", icon: <ClipboardList size={20} strokeWidth={1.75} className="nav-icon" />, label: t("الجرد", "Stock count", "Inventur") },
    { id: "transfers", group: "stock", icon: <ArrowLeftRight size={20} strokeWidth={1.75} className="nav-icon" />, label: t("التحويلات", "Transfers", "Transfers") },
    { id: "price_import", group: "stock", icon: <Tag size={20} strokeWidth={1.75} className="nav-icon" />, label: t("تحديث الأسعار", "Price import", "Preisimport") },
    { id: "accounting", group: "control", icon: <BarChart3 size={20} strokeWidth={1.75} className="nav-icon" />, label: t("المحاسبة والتقارير", "Accounting & Reports", "Finanzen & Berichte") },
    { id: "compliance", group: "control", icon: <Shield size={20} strokeWidth={1.75} className="nav-icon" />, label: t("الامتثال والخصوصية", "Compliance & Privacy", "Compliance & Datenschutz") },
    { id: "ai", group: "control", icon: <Sparkles size={20} strokeWidth={1.75} className="nav-icon" />, label: t("تحليلات AI", "AI analytics", "KI-Analysen") },
    { id: "settings", group: "control", icon: <Settings size={20} strokeWidth={1.75} className="nav-icon" />, label: t("الإعدادات والتدقيق", "Settings & Audit", "Einstellungen") },
    { id: "kiosk", group: "control", icon: <ShoppingBag size={20} strokeWidth={1.75} className="nav-icon" />, label: t("كشك OTC", "OTC kiosk", "OTC-Kiosk") },
  ];

  const navItems = allNavItems.filter(
    (n) =>
      (activeCashier.can_view_cost || !MANAGER_TABS.has(n.id)) &&
      (activeCashier.can_view_phi || !PHI_TABS.has(n.id)) &&
      (activeCashier.role !== "cashier" || !TRANSFER_TABS.has(n.id))
  );

  const pageMeta: Record<TabKey, { title: string; sub: string }> = {
    pos: { title: t("شاشة البيع", "Point of sale", "Kasse"), sub: shiftOpen
        ? t("الوردية مفتوحة · امسح الباركود أو ابحث عن الصنف", "Active shift · Scan barcode or search item", "Aktive Schicht · Barcode scannen oder suchen")
        : t("لا توجد وردية مفتوحة · افتح وردية قبل البيع", "No open shift · Open one before selling", "Keine offene Schicht · Vor dem Verkauf öffnen") },
    dashboard: { title: t("لوحة المالك", "Owner dashboard", "Inhaber-Dashboard"), sub: t("ملخص مباشر للمبيعات والامتثال والصلاحية", "Live overview of sales, compliance and expiry", "Live-Übersicht zu Umsatz, Compliance und Verfall") },
    catalog: { title: t("كتالوج الأدوية", "Drug catalog", "Arzneimittelkatalog"), sub: t("الأصناف، البدائل، الأسعار الرسمية وبطاقة الصنف", "Master list, alternatives, regulated prices & item cards", "Stammdaten, Alternativen & Artikelkarten") },
    stock_overview: { title: t("المخزون والصلاحية والتبريد", "Stock, expiry & cold chain", "Bestand, Verfall & Kühlkette"), sub: t("التشغيلات، التسويات، إجراءات قرب الصلاحية وسلسلة التبريد", "Batches, adjustments, near-expiry actions & fridge log", "Chargen, Korrekturen & Kühlkette") },
    quarantine: { title: t("الحجر الصحي", "Quarantine queue", "Quarantäne"), sub: t("فحص المرتجعات قبل الإفراج للرف", "Inspect returned stock before release", "Retouren vor der Freigabe prüfen") },
    stock_count: { title: t("جرد المخزون", "Stock count", "Inventur"), sub: t("جرد دوري بالتشغيلة وأصغر وحدة", "Cycle count by batch in smallest units", "Zykluszählung nach Charge in kleinster Einheit") },
    transfers: { title: t("تحويلات الفروع", "Branch transfers", "Filialtransfers"), sub: t("إرسال واستلام مخزون الفروع بالتشغيلة", "Dispatch and receive batch-tracked stock between branches", "Chargenverfolgte Transfers zwischen Filialen") },
    price_import: { title: t("تحديث الأسعار", "Price updates", "Preisupdates"), sub: t("استيراد التسعيرة الرسمية ومعاينة الفروق", "Import regulated prices and preview changes", "Regulierte Preise importieren und prüfen") },
    prescriptions: { title: t("الوصفات الطبية وسجل الجدول", "Prescriptions & controlled register", "Rezepte & BtM-Register"), sub: t("تسجيل الوصفات، الصرف الجزئي، سجل المخدرات والروشتات الإلكترونية", "Record Rx, partial fills, controlled register & e-Rx", "Rezepte, Teilabgaben & BtM-Register") },
    delivery: { title: t("الطلبات والتوصيل والسائقون", "Orders, delivery & drivers", "Bestellungen & Fahrer"), sub: t("مراجعة الروشتات، تعيين السائقين وتسوية التحصيل النقدي", "Rx review, driver dispatch & COD settlement", "Rezeptprüfung, Fahrer & Nachnahme") },
    insurance: { title: t("التأمين الطبي والمطالبات", "Insurance & claims", "Versicherung & Abrechnung"), sub: t("العقود، أهلية NPHIES، دفعات مصر وإعادة التقديم", "Contracts, NPHIES eligibility, TPA exports & rejections", "Verträge, NPHIES & Forderungen") },
    purchasing: { title: t("الموردون والمشتريات", "Suppliers & purchasing", "Lieferanten & Einkauf"), sub: t("مقارنة الأسعار، أوامر الشراء، استلام البونص والمرتجعات", "Supplier comparison, POs, GRN with bonus & returns", "Lieferanten, Bestellungen & Wareneingang") },
    customers: { title: t("العملاء والولاء والعائلات", "Customers, loyalty & family", "Kunden, Treue & Familie"), sub: t("ملف العميل، النقاط، العائلة، الموافقات وتصدير البيانات", "Profiles, loyalty, family accounts, consents & DSAR", "Profile, Treuepunkte, Familie & DSGVO") },
    accounting: { title: t("المحاسبة والضرائب والتقارير", "Accounting, VAT & reports", "Buchhaltung, USt & Berichte"), sub: t("ضريبة القيمة المضافة، المصروفات، الأرباح وتصدير القيود", "EG/SA/DE VAT, expenses, P&L, GL exports & report centre", "USt, Ausgaben, GuV & Berichte") },
    compliance: { title: t("الامتثال والتتبع وحماية البيانات", "Compliance, T&T & privacy", "Compliance, T&T & Datenschutz"), sub: t("سجل الضرائب، التتبع الدوائي، إشعارات النقص وحوادث 72 ساعة", "Tax logs, RSD/FMD/EPTTS, shortage notices & 72h breach log", "Steuer-Log, FMD/RSD & Datenschutz") },
    settings: { title: t("الإعدادات والصلاحيات والتدقيق", "Settings, RBAC & audit log", "Einstellungen, Rollen & Audit"), sub: t("الشركة وحزم الدول، الأدوار و SSO، الأجهزة وسجل التدقيق", "Company/country pack, roles/SSO, devices & audit log", "Mandant, Rollen, SSO & Audit-Log") },
    ai: { title: t("تحليلات الذكاء الاصطناعي", "AI analytics", "KI-Analysen"), sub: t("تقديرات مدعومة بالإشراف البشري ومساعد البيانات", "Human-approved estimates and data assistant", "Schätzungen mit Freigabe und Datenassistent") },
    kiosk: { title: t("الخدمة الذاتية", "OTC self-checkout", "OTC-Selbstbedienung"), sub: t("أصناف بدون روشتة وتجميل فقط", "OTC and cosmetics only", "Nur OTC und Kosmetik") },
  };

  const hoursLeft = Math.max(0, 24 - oldestQueueHours);
  const syncTone =
    queuedCount === 0
      ? "badge-success"
      : oldestQueueHours >= 22
        ? "badge-danger"
        : oldestQueueHours >= 18
          ? "badge-warning"
          : "badge-neutral";

  const paymentPaidSum = payments.reduce((sum, p) => sum + Number(p.amount || 0), 0);
  const cashDue = payments.filter((p) => p.method === "Cash").reduce((sum, p) => sum + Number(p.amount || 0), 0);
  const cashReceived = cashDue > 0 && cashTendered.trim() !== "" ? Number(cashTendered) : null;
  const changeDue = cashReceived !== null ? Math.max(0, Number((cashReceived - cashDue).toFixed(2))) : 0;
  const invoiceDiscount = cart.length > 0 && cart.every((l) => l.discountPct === cart[0].discountPct) ? cart[0].discountPct : "";
  // Read from the queue so the receipt shows the ETA number once the sale has synced.
  const shownSale = lastSaleRecord
    ? salesQueue.find((s) => s.offlineClientId === lastSaleRecord.offlineClientId) || lastSaleRecord
    : null;
  const lastReceipt = shownSale ? digits(receiptHtml(receiptRows(shownSale, pharmacyInfo))) : null;
  const lookup = receiptLookup.trim().toLowerCase();
  const visibleReceipts = [...salesQueue]
    .reverse()
    .filter(
      (s) =>
        !lookup ||
        [s.offlineClientId, s.serverInvoice, s.etaUuid, s.etaQrUrl, s.customerPhone, s.customerName].some((v) =>
          v?.toLowerCase().includes(lookup)
        )
    );
  const paymentRemaining = Number((patientDue - paymentPaidSum).toFixed(2));

  // POS-14: Broadcast live cart & totals to Customer-Facing Display window
  useEffect(() => {
    publishCfdState({
      pharmacyName: pharmacyInfo?.name_ar || pharmacyInfo?.name_en || ERP_CONFIG.company,
      currency: pharmacyInfo?.currency || "EGP",
      lines: cart.map((l) => ({
        nameAr: l.brandNameAr,
        nameEn: l.brandNameEn,
        qty: l.qty,
        unitPrice: l.unitPrice,
        discountPct: l.discountPct,
        lineTotal: Number((l.qty * l.unitPrice * (1 - l.discountPct / 100)).toFixed(2)),
      })),
      subtotal: totals.subtotal,
      taxTotal: totals.taxTotal,
      grandTotal: totals.grandTotal,
      insurerShare: totals.insurerShare,
      loyaltyDiscount,
      patientDue: Math.max(0, Number((totals.patientShare - loyaltyDiscount).toFixed(2))),
      updatedAt: new Date().toISOString(),
    });
  }, [cart, totals, loyaltyDiscount, pharmacyInfo]);

  if (!signedIn && !(kioskLocked && activeTab === "kiosk")) {
    return staff && staff.length > 0 ? (
      <PinKeypadDialog
        lang={lang}
        title={t("تسجيل الدخول", "Sign in", "Anmelden")}
        reasonLine={t("اختر اسمك وأدخل رمز PIN", "Choose your name and enter your PIN", "Name wählen und PIN eingeben")}
        approverLabel={t("المستخدم", "Staff member", "Mitarbeiter")}
        approvers={allStaffApprovers}
        onVerify={async (user, pin) => {
          const res = await verifyApproverPin(user, pin, "sign_in");
          if (res.ok) setActiveCashier(staff.find((m) => m.user === user) || SIGNED_OUT);
          return res;
        }}
      />
    ) : (
      <div className="overlay-backdrop">
        <div className="dialog-card" role="status">
          <h1 className="t-h2">{t("تسجيل الدخول", "Sign in", "Anmelden")}</h1>
          <span>
            {!staffChecked
              ? t("جارٍ تحميل قائمة الموظفين…", "Loading the staff list…", "Mitarbeiterliste wird geladen…")
              : staff
                ? t(
                    "لا يوجد موظفون بعد. أضف رمز Till PIN ودوراً مناسباً للمستخدم في النظام الخلفي.",
                    "No staff yet. In the back office, give a user a Till PIN and a pharmacy role.",
                    "Noch keine Mitarbeiter. Im Backoffice einem Benutzer eine Till PIN und eine Apothekenrolle geben."
                  )
                : t(
                    "تعذر تحميل قائمة الموظفين. يلزم الاتصال بالنظام الخلفي في أول استخدام.",
                    "Couldn't load the staff list. The till must reach the back office the first time.",
                    "Mitarbeiterliste nicht geladen. Beim ersten Mal muss die Kasse das Backoffice erreichen."
                  )}
          </span>
          {staffChecked && (
            <button type="button" className="btn-primary btn-block" onClick={() => void refreshStaff()}>
              {t("إعادة المحاولة", "Try again", "Erneut versuchen")}
            </button>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="app-frame">
      {/* §7.2 Floating White Capsule Navigation Rail */}
      {!(kioskLocked && activeTab === "kiosk") && (
        <aside className={`nav-rail ${railCollapsed ? "collapsed" : ""}`} aria-label="Main navigation">
          <div className="brand-row">
            <div className="brand-mark">
              <div className="brand-logo" aria-hidden="true">
                <span style={{ fontWeight: 700, fontSize: 18 }}>+</span>
                <span className="brand-dot" />
              </div>
              {!railCollapsed && (
                <div className="brand-wordmark">
                  <strong style={{ fontSize: 15 }}>Nexus PharmaOS</strong>
                  <span className="t-caption">Egypt Pack</span>
                </div>
              )}
            </div>
            <button
              type="button"
              className="btn-icon btn-ghost nav-collapse-btn"
              aria-label={railCollapsed ? "Expand navigation" : "Collapse navigation"}
              onClick={() => setRailCollapsed((c) => !c)}
            >
              {railCollapsed ? <PanelLeftOpen size={18} strokeWidth={1.75} /> : <PanelLeftClose size={18} strokeWidth={1.75} />}
            </button>
          </div>

          {!railCollapsed && <div className="nav-group-title">{t("العمل اليومي", "Daily work", "Tagesgeschäft")}</div>}
          {navItems.filter((n) => n.group === "daily").map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-item ${activeTab === item.id ? "active" : ""}`}
              title={item.label}
              aria-label={item.label}
              aria-current={activeTab === item.id ? "page" : undefined}
              onClick={() => setActiveTab(item.id)}
            >
              {item.icon}
              {!railCollapsed && <span className="nav-label">{item.label}</span>}
            </button>
          ))}

          {!railCollapsed && <div className="nav-group-title">{t("المخزون", "Stock", "Bestand")}</div>}
          {navItems.filter((n) => n.group === "stock").map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-item ${activeTab === item.id ? "active" : ""}`}
              title={item.label}
              aria-label={item.label}
              aria-current={activeTab === item.id ? "page" : undefined}
              onClick={() => setActiveTab(item.id)}
            >
              {item.icon}
              {!railCollapsed && <span className="nav-label">{item.label}</span>}
              {!railCollapsed && item.count ? <span className="nav-badge-count ltr-num">{item.count}</span> : null}
            </button>
          ))}

          {!railCollapsed && <div className="nav-group-title">{t("التحكم", "Control", "Steuerung")}</div>}
          {navItems.filter((n) => n.group === "control").map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-item ${activeTab === item.id ? "active" : ""}`}
              title={item.label}
              aria-label={item.label}
              aria-current={activeTab === item.id ? "page" : undefined}
              onClick={() => setActiveTab(item.id)}
            >
              {item.icon}
              {!railCollapsed && <span className="nav-label">{item.label}</span>}
            </button>
          ))}
        </aside>
      )}

      {/* Main Workspace Column */}
      <div className="workspace-main">
        {!(kioskLocked && activeTab === "kiosk") && (
          <header className="top-bar">
            <div className="top-bar-title">
              <h1 className="t-h1">{pageMeta[activeTab].title}</h1>
              <span className="t-caption">{pageMeta[activeTab].sub}</span>
            </div>

            <div className="top-bar-controls">
              {/* §9.8 Sync indicator & 24h legal deadline */}
              <button type="button" className="btn-surface btn-sm" onClick={() => void triggerSync()} title={t("مزامنة طابور ETA", "Sync ETA queue", "ETA synchronisieren")}>
                <span className={`badge ${syncTone}`} style={{ padding: "0 6px" }}>
                  {queuedCount === 0 ? <Cloud size={13} /> : <CloudOff size={13} />}
                  {queuedCount === 0
                    ? t("متزامن", "Synced", "Synchronisiert")
                    : t(`${queuedCount} بالانتظار · ${Math.ceil(hoursLeft)}س`, `${queuedCount} waiting · ${Math.ceil(hoursLeft)}h left`, `${queuedCount} wartend · ${Math.ceil(hoursLeft)}h`)}
                </span>
              </button>

              <button type="button" className="btn-surface btn-sm" onClick={() => setShowQueueModal(true)}>
                <Receipt size={15} strokeWidth={1.75} />
                {t("المرتجعات", "Returns", "Retouren")} ({salesQueue.length})
              </button>

              <button type="button" className="btn-surface btn-sm" onClick={() => setShowShiftModal(true)}>
                <Clock size={15} strokeWidth={1.75} />
                {shiftOpen ? t("إغلاق الوردية", "Close shift", "Schichtabschluss") : t("فتح وردية", "Open shift", "Schicht öffnen")}
              </button>

              <button
                type="button"
                className="btn-icon btn-sm"
                aria-label={t("التنبيهات", "Notifications", "Benachrichtigungen")}
                title={t("مركز التنبيهات (NOT-01)", "Notifications (NOT-01)", "Benachrichtigungen (NOT-01)")}
                onClick={() => setShowNotifications((v) => !v)}
              >
                <span style={{ fontSize: 11, fontWeight: 700 }}>
                  🔔{notifications.filter((n) => !n.read).length > 0 ? ` ${notifications.filter((n) => !n.read).length}` : ""}
                </span>
              </button>

              <button
                type="button"
                className="btn-icon btn-sm"
                aria-label={t("شاشة العميل", "Customer display", "Kundenanzeige")}
                title={t("فتح شاشة العميل (CFD)", "Open Customer-Facing Display", "Kundenanzeige öffnen")}
                onClick={() => window.open(`${window.location.pathname}?cfd=1`, "nexus_cfd", "width=1024,height=640")}
              >
                <span style={{ fontSize: 11, fontWeight: 700 }}>CFD</span>
              </button>

              <button
                type="button"
                className="btn-icon btn-sm"
                aria-label={t("إعدادات الطابعة", "Printer settings", "Druckereinstellungen")}
                title={t("إعدادات الطابعة", "Printer settings", "Druckereinstellungen")}
                onClick={() => setShowPrinter(true)}
              >
                <Settings size={16} strokeWidth={1.75} />
              </button>

              {/* §3.4 Light / Dark theme toggle */}
              <button
                type="button"
                className="btn-icon btn-sm"
                aria-label={theme === "light" ? "Switch to dark theme" : "Switch to light theme"}
                title={theme === "light" ? t("الوضع الداكن", "Dark theme", "Dunkles Design") : t("الوضع الفاتح", "Light theme", "Helles Design")}
                onClick={() => setTheme((prev) => (prev === "light" ? "dark" : "light"))}
              >
                {theme === "light" ? <Moon size={16} strokeWidth={1.75} /> : <Sun size={16} strokeWidth={1.75} />}
              </button>

              {/* Language switcher (§14) */}
              <select
                id="lang-switch"
                name="langSwitch"
                aria-label="Language"
                style={{ minHeight: 36, borderRadius: 999 }}
                value={lang}
                onChange={(e) => setLang(e.target.value as Language)}
              >
                <option value="ar">العربية (AR)</option>
                <option value="en">English (EN)</option>
                <option value="de">Deutsch (DE)</option>
              </select>

              {/* PIN-protected Staff Switcher (§9.4, ROLE-04) */}
              <select
                id="cashier-switch"
                name="cashierSwitch"
                aria-label="Active staff"
                style={{ minHeight: 36, borderRadius: 999 }}
                value={activeCashier.user}
                onChange={(e) => {
                  const target = staff?.find((m) => m.user === e.target.value);
                  if (target && target.user !== activeCashier.user) {
                    setPendingSwitchCashier(target);
                  }
                }}
              >
                {!signedIn && <option value="" />}
                {allStaffApprovers.map((m) => (
                  <option key={m.name} value={m.name}>{m.label}</option>
                ))}
              </select>
            </div>
          </header>
        )}

        {/* Legal deadline warning banner (§9.8) */}
        {oldestQueueHours >= 18 && (
          <div className={`banner ${oldestQueueHours >= 22 ? "banner-hard-block" : "banner-warning"}`} role="alert">
            <span className="banner-content">
              <AlertTriangle size={18} />
              {oldestQueueHours >= 22
                ? t("موعد الإرسال الضريبي خلال أقل من ساعتين. اتصل بالإنترنت الآن.", "Tax deadline in under 2h. Connect now.", "Steuerfrist in unter 2 Std. Jetzt verbinden.")
                : t("موعد الإرسال الضريبي يقترب (أقل من 6 ساعات). اتصل قريباً.", "Tax deadline approaching (< 6h left). Connect soon.", "Steuerfrist naht (< 6 Std.). Bald verbinden.")}
            </span>
            <button type="button" className="btn-surface btn-sm" onClick={() => void triggerSync()}>
              <RefreshCw size={14} />
              {t("مزامنة", "Sync now", "Synchronisieren")}
            </button>
          </div>
        )}

        {/* Live status / safety banner (§9.5) */}
        {bannerMsg && (
          <div
            className={`banner banner-${bannerMsg.tone}`}
            role={bannerMsg.tone === "hard-block" || bannerMsg.tone === "danger" ? "alert" : "status"}
          >
            <span className="banner-content">
              {bannerMsg.tone === "hard-block" || bannerMsg.tone === "danger" ? (
                <CalendarX size={18} />
              ) : bannerMsg.tone === "near-expiry" ? (
                <CalendarClock size={18} />
              ) : bannerMsg.tone === "success" ? (
                <CheckCircle2 size={18} />
              ) : (
                <AlertTriangle size={18} />
              )}
              <span>{bannerMsg.text}</span>
            </span>
            <button type="button" className="btn-ghost btn-sm" aria-label="Dismiss" onClick={() => setBannerMsg(null)}>
              <X size={16} />
            </button>
          </div>
        )}

        {/* Active View */}
        {activeTab === "dashboard" && (
          <OwnerDashboard
            lang={lang}
            sales={salesQueue}
            catalog={catalog}
            releasedReturnIds={releasedReturnIds}
            deliveryOrders={deliveryOrders}
            aiPendingCount={insights && insightCards.filter((c) => !c.draft).length}
            fridgeReadings={fridgeReadings}
            currency={CUR}
            erpConfig={erpConfig}
            onLogFridgeReading={(fridgeWarehouse, temperatureC) => {
              const outOfRange = temperatureC < 2 || temperatureC > 8;
              const severity = temperatureC < 2 ? "Freeze Risk" : temperatureC > 8 ? "Heat Excursion" : "Normal";
              const rec: FridgeReadingRecord = {
                id: newId("FRG"),
                fridgeWarehouse,
                temperatureC,
                source: "Manual",
                outOfRange,
                severity,
                recordedAt: new Date().toISOString(),
                syncStatus: "queued",
              };
              const next = [rec, ...fridgeReadings].slice(0, 50);
              setFridgeReadings(next);
              void saveKvState("fridge_readings", next).catch(() => {});
              void triggerSync(true);
            }}
            onSyncNow={triggerSync}
            onNavigateTab={(tab) => setActiveTab(tab)}
          />
        )}

        {activeTab === "transfers" && activeCashier.role !== "cashier" && (
          <TransfersPanel
            lang={lang}
            config={ERP_CONFIG}
            catalog={catalog}
            approvers={pharmacistApprovers}
            verifyApproverPin={(name, pin) => verifyApproverPin(name, pin)}
            onRefreshCatalog={() => void refreshCatalog()}
          />
        )}

        {activeTab === "quarantine" && (
          <QuarantinePanel
            lang={lang}
            sales={salesQueue}
            quarantineDecisions={quarantineDecisions}
            pharmacistApprovers={pharmacistApprovers}
            prepareDecision={prepareQuarantineDecision}
            verifyApproverPin={(name, pin, change) => verifyApproverPin(name, pin, "approve", stockDetails(change))}
            onResolveQuarantine={handleResolveQuarantine}
            unsent={stockChanges.filter((c) => c.kind !== "count" && c.syncStatus === "queued")}
          />
        )}

        {activeTab === "prescriptions" && activeCashier.can_view_phi && (
          <PrescriptionsPanel
            lang={lang}
            catalog={catalog}
            customers={customers}
            sales={salesQueue}
            prescriptions={prescriptions}
            pharmacyInfo={pharmacyInfo}
            recordedBy={activeCashier.user}
            pharmacistApprovers={pharmacistApprovers}
            verifyApproverPin={(name, pin) => verifyApproverPin(name, pin)}
            onSave={handleSavePrescription}
            onFindInBackOffice={handleFindPrescription}
            onDispense={(rx) => void dispensePrescription(rx)}
          />
        )}

        {activeTab === "stock_count" && (
          <StockCountPanel
            lang={lang}
            catalog={catalog}
            countedMap={stockCountMap}
            pending={pendingStockCount}
            onUpdateCount={handleUpdateStockCount}
            onSubmitCount={handleSubmitStockCount}
            approvers={pharmacistApprovers}
            verifyApproverPin={(name, pin) => verifyApproverPin(name, pin, "approve", pendingStockCount ? stockDetails(countChange(pendingStockCount)) : undefined)}
            onResolveCount={handleResolveStockCount}
            unsent={stockChanges.filter((c) => c.kind === "count" && c.syncStatus === "queued")}
            onDiscard={(id) => void discardStockChange(id)}
          />
        )}

        {activeTab === "price_import" && (
          <PriceImportPanel
            lang={lang}
            catalog={catalog}
            history={priceHistory}
            onApplyPriceDiffs={handleApplyPriceDiffs}
            onSendPrices={serverCatalog ? handleSendPrices : undefined}
            skipped={serverCatalog?.skipped || []}
            approvers={pharmacistApprovers}
            verifyApproverPin={(name, pin) => verifyApproverPin(name, pin)}
            erpConfig={erpConfig}
            onImported={() => void triggerSync(true)}
          />
        )}

        {activeTab === "delivery" && (
          <DeliveryQueuePanel
            lang={lang}
            orders={deliveryOrders}
            catalog={catalog}
            customers={customers}
            settings={deliverySettings}
            currency={CUR}
            erpConfig={erpConfig}
            canManage={activeCashier.can_view_cost}
            onRefreshCatalog={() => void triggerSync(true)}
            staffLabel={staffLabel}
            activeUser={activeCashier.user}
            activeRoleIsPharmacist={activeCashier.can_approve}
            pharmacistApprovers={pharmacistApprovers}
            verifyApproverPin={(name, pin, order, reference) =>
              verifyApproverPin(name, pin, "approve", deliveryDetails({ ...order, prescriptionRef: findPrescription(reference, prescriptions)?.id }))
            }
            onSave={changeDeliveryOrder}
            onApproveRx={approveOrderPrescription}
            onDispatch={dispatchDeliveryOrder}
            onCameBack={returnDeliveryOrder}
            onDelivered={completeDelivery}
            onPrint={printDeliverySlip}
          />
        )}

        {activeTab === "ai" && (
          <AiInsightsPanel lang={lang} sales={salesQueue} catalog={catalog} answer={insights} cards={insightCards} stale={insightsStale} syncConfig={ERP_CONFIG} onCreateDraft={handleCreateInsightDraft} onDismiss={handleDismissInsight} />
        )}

        {activeTab === "catalog" && (
          <CatalogPanel
            lang={lang}
            catalog={catalog}
            priceHistory={priceHistory}
            currency={CUR}
            canViewCost={activeCashier.can_view_cost}
            erpConfig={erpConfig}
            canEdit={activeCashier.role === "manager"}
            approvers={pharmacistApprovers}
            verifyApproverPin={(name, pin) => verifyApproverPin(name, pin)}
            onRefreshCatalog={() => void triggerSync(true)}
            onBulkAdjustPrice={async (codes, pct, approver, pin) => {
              const diffs = catalog
                .filter((i) => codes.includes(i.itemCode))
                .map((i): PriceDiffPreviewRow => ({ itemCode: i.itemCode, brandNameEn: i.brandNameEn, oldPrice: i.packPrice, newPrice: Math.max(0.01, Number((i.packPrice * (1 + pct / 100)).toFixed(2))), changePct: pct, action: "price_update", gtin: i.gtin, isRxOnly: i.isRxOnly }));
              if (serverCatalog) return handleSendPrices(diffs, approver, pin);
              handleApplyPriceDiffs(diffs);
              return null;
            }}
          />
        )}

        {activeTab === "stock_overview" && (
          <StockOverviewPanel
            lang={lang}
            catalog={catalog}
            currency={CUR}
            canViewCost={activeCashier.can_view_cost}
            erpConfig={erpConfig}
            fridgeReadings={fridgeReadings}
            onLogFridgeReading={(fridgeWarehouse, temperatureC) => {
              const outOfRange = temperatureC < 2 || temperatureC > 8;
              const severity = temperatureC < 2 ? "Freeze Risk" : temperatureC > 8 ? "Heat Excursion" : "Normal";
              const rec: FridgeReadingRecord = {
                id: newId("FRG"),
                fridgeWarehouse,
                temperatureC,
                source: "Manual",
                outOfRange,
                severity,
                recordedAt: new Date().toISOString(),
                syncStatus: "queued",
              };
              const next = [rec, ...fridgeReadings].slice(0, 50);
              setFridgeReadings(next);
              void saveKvState("fridge_readings", next).catch(() => {});
              void triggerSync(true);
            }}
            approvers={pharmacistApprovers}
            onRefreshCatalog={() => void triggerSync(true)}
            onJumpToTransfers={() => setActiveTab("transfers")}
          />
        )}

        {activeTab === "insurance" && (
          <InsurancePanel
            lang={lang}
            currency={CUR}
            countryPack={pharmacyInfo?.country_pack}
            contracts={insuranceContracts}
            erpConfig={ERP_CONFIG}
          />
        )}

        {activeTab === "purchasing" && (
          <PurchasingPanel
            lang={lang}
            catalog={catalog}
            currency={CUR}
            erpConfig={erpConfig}
          />
        )}

        {activeTab === "customers" && (
          <CustomersPanel
            lang={lang}
            currency={CUR}
            customers={customers}
            contracts={insuranceContracts}
            canManage={activeCashier.role === "manager"}
            canViewPhi={activeCashier.can_view_phi}
            erpConfig={ERP_CONFIG}
            onUpdateCustomerConsent={(phone, purpose, granted) => {
              const customer = customers.find((c) => c.phone === phone);
              if (customer && Boolean(customer.consents?.[purpose]) !== granted) toggleCustomerConsent(customer, purpose);
            }}
          />
        )}

        {activeTab === "accounting" && (
          <AccountingReportsPanel
            lang={lang}
            currency={CUR}
            erpConfig={ERP_CONFIG}
          />
        )}

        {activeTab === "compliance" && (
          <CompliancePrivacyPanel lang={lang} erpConfig={ERP_CONFIG} />
        )}

        {activeTab === "settings" && (
          <SettingsAdminPanel
            lang={lang}
            erpConfig={ERP_CONFIG}
            onSaved={() => void triggerSync(true)}
            onOpenPrinterDialog={() => setShowPrinter(true)}
          />
        )}

        {activeTab === "kiosk" && (
          <OtcKioskPanel
            lang={lang}
            catalog={catalog}
            locked={kioskLocked}
            onToggleLock={(lock) => {
              setKioskLocked(lock);
              // Customers use it from here on, so nobody stays signed in behind it.
              if (lock) setActiveCashier(SIGNED_OUT);
              try {
                localStorage.setItem(KIOSK_LOCK_KEY, lock ? "1" : "0");
              } catch {
                // ignore
              }
            }}
            staffApprovers={allStaffApprovers}
            verifyStaffPin={async (name, pin) => {
              const res = await verifyApproverPin(name, pin, "sign_in");
              // Whoever unlocks the kiosk is the one now at the till.
              if (res.ok) setActiveCashier(staff?.find((m) => m.user === name) || SIGNED_OUT);
              return res;
            }}
            onCompleteKioskSale={completeKioskSale}
          />
        )}

        {/* §12.2 POS Screen (65% Cart & Catalog / 35% Sticky Payment Summary) */}
        {activeTab === "pos" && (
          <main className="pos-layout" data-density="pos">
            {/* 65% Start Column: Scan + Cart + Catalog */}
            <div className="stack-lg">
              {/* Scan & Customer Strip */}
              <section className="card">
                <form onSubmit={handleScanSubmit} className="row-inline">
                  <div className="search-pill">
                    <Search size={18} strokeWidth={1.75} color="var(--ink-3)" />
                    <input
                      ref={scanInputRef}
                      id="pos-scan-input"
                      name="posScanInput"
                      aria-label={t("بحث أو مسح باركود", "Scan barcode or search drug", "Barcode scannen oder suchen")}
                      value={search}
                      onChange={(e) => setSearch(e.target.value)}
                      placeholder={t(
                        "امسح 1D/GS1 DataMatrix أو ابحث بالاسم التجاري أو العلمي... (F2)",
                        "Scan 1D/GS1 DataMatrix or search brand or ingredient… (F2)",
                        "1D/GS1 DataMatrix scannen oder Handels-/Wirkstoffnamen suchen… (F2)"
                      )}
                      autoFocus
                    />
                  </div>
                  <button type="submit" className="btn-soft">
                    {t("إضافة", "Scan", "Scannen")}
                  </button>
                  {canScanWithCamera() && (
                    <button type="button" className="btn-soft" onClick={() => setCameraOpen(true)}>
                      {t("الكاميرا", "Camera", "Kamera")}
                    </button>
                  )}
                </form>

                {/* Quick Items strip (§12.2) */}
                <div className="quick-strip">
                  <span className="t-caption">{t("أصناف سريعة:", "Quick items:", "Schnellwahl:")}</span>
                  {shortcutItems.map((item) => (
                    <button key={`sc-${item.itemCode}`} type="button" className="btn-sm" onClick={() => addItemToCart(item)}>
                      + {lang === "ar" ? item.brandNameAr : item.brandNameEn}
                    </button>
                  ))}
                </div>

                {/* Customer Phone Lookup (§13.3: Chronic meds hidden from Cashier without customer.phi.view) */}
                <div className="row-inline">
                  <input
                    id="customer-phone-input"
                    name="customerPhone"
                    type="tel"
                    dir="ltr"
                    aria-label={t("هاتف العميل", "Customer phone", "Kundentelefon")}
                    value={customerPhone}
                    onChange={(e) => {
                      setCustomerPhone(e.target.value);
                      setLoyaltyPointsToRedeem(0);
                      setUseInsuranceSplit(false); // never carry one customer's insurance to the next
                    }}
                    placeholder={t("هاتف العميل (مثال: 01012345678)", "Customer phone (e.g. 01012345678)", "Kundentelefon (z. B. 01012345678)")}
                    style={{ flex: 1, minWidth: 200 }}
                  />
                  <label htmlFor="ins-split-toggle" className="row-inline t-label" style={{ cursor: "pointer" }}>
                    <input
                      id="ins-split-toggle"
                      name="insSplitToggle"
                      type="checkbox"
                      checked={useInsuranceSplit}
                      onChange={(e) => {
                        const checked = e.target.checked;
                        setUseInsuranceSplit(checked);
                        if (checked && !selectedContractCode && insuranceContracts.length > 0) {
                          const matched = selectedCustomer?.insurer
                            ? insuranceContracts.find((c) => c.insurerName.toLowerCase().includes(selectedCustomer.insurer.toLowerCase()))
                            : undefined;
                          setSelectedContractCode(matched?.name || insuranceContracts[0].name);
                        }
                      }}
                    />
                    <span className="badge badge-info">
                      <Umbrella size={12} />
                      {t("تأمين طبي", "Insurance", "Versicherung")}
                    </span>
                  </label>
                </div>

                {useInsuranceSplit && (
                  <div className="card-nested stack-sm" style={{ marginTop: 6 }}>
                    <div className="row-inline" style={{ flexWrap: "wrap", gap: 6 }}>
                      <select
                        aria-label={t("عقد التأمين", "Insurance contract", "Versicherungsvertrag")}
                        value={selectedContractCode}
                        onChange={(e) => setSelectedContractCode(e.target.value)}
                        style={{ flex: 1, minWidth: 160 }}
                      >
                        <option value="">{t("اختر عقد التأمين...", "Select insurance contract...", "Vertrag wählen...")}</option>
                        {insuranceContracts.map((c) => (
                          <option key={c.name} value={c.name}>
                            {c.insurerName} ({c.policyClass || c.contractCode}) — {c.copayPct}%
                            {c.maxCopayCap > 0 ? ` / cap ${c.maxCopayCap}` : ""}
                          </option>
                        ))}
                      </select>
                      <input
                        aria-label={t("رقم بطاقة التأمين", "Member card no", "Versichertennummer")}
                        value={memberCardNo}
                        onChange={(e) => setMemberCardNo(e.target.value)}
                        placeholder={t("رقم البطاقة", "Member card #", "Karten-Nr.")}
                        style={{ width: 130 }}
                      />
                      <input
                        aria-label={t("رقم الموافقة", "Approval no", "Genehmigungs-Nr.")}
                        value={insuranceApprovalNo}
                        onChange={(e) => setInsuranceApprovalNo(e.target.value)}
                        placeholder={t("رقم الموافقة", "Approval #", "Genehmigung #")}
                        style={{ width: 130 }}
                      />
                    </div>
                    {totals.insurerShare > 0 && (
                      <div className="row-between t-caption">
                        <span>{t("حصة المريض", "Patient share", "Eigenanteil")}: <strong className="ltr-num">{totals.patientShare.toFixed(2)}</strong></span>
                        <span>{t("حصة شركة التأمين", "Insurer share", "Kassenanteil")}: <strong className="ltr-num">{totals.insurerShare.toFixed(2)}</strong></span>
                      </div>
                    )}
                  </div>
                )}

                {customerPhone.trim().length >= 8 && !selectedCustomer && (
                  <div className="banner banner-warning stack-sm">
                    <span>{t("لا يوجد عميل مسجل بهذا الرقم. أضفه أو أكمل البيع كعميل نقدي.", "No customer has this phone. Add them, or continue as a walk-in.", "Kein Kunde mit dieser Nummer. Anlegen oder als Laufkunde fortfahren.")}</span>
                    <span className="row-inline">
                      <input
                        aria-label={t("اسم العميل الجديد", "New customer name", "Name des neuen Kunden")}
                        value={newCustomerName}
                        onChange={(e) => setNewCustomerName(e.target.value)}
                        placeholder={t("اسم العميل", "Customer name", "Kundenname")}
                      />
                      <button type="button" className="btn-surface btn-sm" disabled={!newCustomerName.trim()} onClick={addCustomer}>
                        {t("إضافة عميل", "Add customer", "Kunde anlegen")}
                      </button>
                    </span>
                    <div className="row-inline t-caption" style={{ flexWrap: "wrap", gap: 8 }}>
                      {(
                        [
                          ["transactional", t("فواتير ومعاملات", "Transactional", "Transaktionen")],
                          ["refill_reminders", t("تذكير إعادة الصرف", "Refill reminders", "Nachfüll-Erinnerung")],
                          ["marketing", t("عروض تسويقية", "Marketing", "Marketing")],
                          ["ai_health_segments", t("تحليلات صحية", "Health segments", "Gesundheitssegmente")],
                        ] as const
                      ).map(([key, label]) => (
                        <label key={key} className="row-inline" style={{ cursor: "pointer", gap: 4 }}>
                          <input
                            type="checkbox"
                            checked={newCustomerConsents[key]}
                            onChange={(e) => setNewCustomerConsents((prev) => ({ ...prev, [key]: e.target.checked }))}
                          />
                          <span>{label}</span>
                        </label>
                      ))}
                    </div>
                  </div>
                )}

                {selectedCustomer && (
                  <div className="card-nested">
                    <div className="row-between">
                      <strong className="t-h3">{selectedCustomer.name}</strong>
                      <div className="row-inline">
                        <span className="badge badge-success ltr-num">{selectedCustomer.loyaltyPoints} pts</span>
                        {selectedCustomer.loyaltyPoints >= 20 && (
                          <button
                            type="button"
                            className="btn-soft btn-sm"
                            onClick={() => {
                              const pts = loyaltyPointsToRedeem > 0 ? 0 : Math.min(selectedCustomer.loyaltyPoints, Math.floor(totals.patientShare / POINT_VALUE + 1e-6));
                              setLoyaltyPointsToRedeem(pts);
                              if (pts > 0) {
                                const discountVal = Number((pts * 0.05).toFixed(2));
                                setBannerMsg({
                                  tone: "success",
                                  text: t(
                                    `سيتم استبدال ${pts} نقطة بقيمة خصم ${discountVal} ${pharmacyInfo?.currency || "EGP"}.`,
                                    `Redeeming ${pts} loyalty pts (-${discountVal} ${pharmacyInfo?.currency || "EGP"}).`,
                                    `${pts} Treuepunkte einlösen (-${discountVal} ${pharmacyInfo?.currency || "EGP"}).`
                                  ),
                                });
                              }
                            }}
                          >
                            {loyaltyPointsToRedeem > 0
                              ? t(`إلغاء الاستبدال (-${loyaltyDiscount.toFixed(2)})`, `Cancel redeem (-${loyaltyDiscount.toFixed(2)})`, `Einlösung abbrechen`)
                              : t("استبدال النقاط", "Redeem pts", "Punkte einlösen")}
                          </button>
                        )}
                        {selectedCustomer.insurer && (
                          <span className="badge badge-info">
                            <Umbrella size={12} />
                            {selectedCustomer.insurer}
                          </span>
                        )}
                      </div>
                    </div>
                    {activeCashier.can_view_phi ? (
                      <div className="t-caption">
                        <span className="badge badge-clinical" style={{ marginInlineEnd: 6 }}>
                          <FileText size={11} />
                          {t("أدوية مزمنة", "Chronic", "Dauermedikation")}
                        </span>
                        {selectedCustomer.chronicMeds.join(", ") || t("لا يوجد", "None recorded", "Keine erfasst")}
                      </div>
                    ) : (
                      <div className="t-caption">
                        {t("السجل الدوائي المزمن متاح للصيدلي فقط (ROLE-03).", "Chronic medicine list visible to Pharmacist role only (ROLE-03).", "Dauermedikation nur für Apotheker sichtbar (ROLE-03).")}
                      </div>
                    )}
                    <div className="row-inline t-caption" style={{ flexWrap: "wrap", gap: 8, marginTop: 4 }}>
                      <span className="badge badge-neutral">{t("موافقات الخصوصية", "PDPL Consents", "Einwilligungen")}</span>
                      {(
                        [
                          ["transactional", t("معاملات", "Transactional", "Transaktionen")],
                          ["refill_reminders", t("تذكير", "Refills", "Nachfüllen")],
                          ["marketing", t("تسويق", "Marketing", "Marketing")],
                          ["ai_health_segments", t("صحي", "Health", "Gesundheit")],
                        ] as const
                      ).map(([key, label]) => (
                        <label key={key} className="row-inline" style={{ cursor: "pointer", gap: 4 }}>
                          <input
                            type="checkbox"
                            checked={Boolean(selectedCustomer.consents?.[key])}
                            onChange={() => toggleCustomerConsent(selectedCustomer, key)}
                          />
                          <span>{label}</span>
                        </label>
                      ))}
                    </div>
                  </div>
                )}
              </section>

              {/* Active Cart Card */}
              <section className="card">
                <div className="card-head">
                  <div className="row-inline">
                    <h2 className="t-h2">{t("السلة", "Cart", "Warenkorb")}</h2>
                    <span className="badge badge-neutral ltr-num">{cart.length}</span>
                  </div>
                  <div className="row-inline">
                    <button type="button" className="btn-sm" onClick={holdCurrentCart} disabled={cart.length === 0}>
                      {t("تعليق السلة (F8)", "Hold cart (F8)", "Parken (F8)")}
                    </button>
                    {heldCarts.map((h) => (
                      <button key={h.id} type="button" className="btn-soft btn-sm" onClick={() => recallCart(h)}>
                        {h.label} ({h.lines.length})
                      </button>
                    ))}
                  </div>
                </div>

                {cart.length === 0 ? (
                  <div className="card-nested" style={{ textAlign: "center", padding: "24px" }}>
                    <span className="t-caption">
                      {t("السلة فارغة — امسح باركود أو اختر صنفاً من القائمة أدناه.", "Cart is empty. Scan a barcode or select an item below.", "Warenkorb ist leer. Barcode scannen oder Artikel auswählen.")}
                    </span>
                  </div>
                ) : (
                  <div className="stack-sm">
                    {cart.map((line) => {
                      const maxQty = Math.max(1, maxQtyForLine(line, cart, catalog));
                      const exp = evaluateExpiry(line.expiryDate, 60);
                      const lineTotal = line.qty * line.unitPrice * (1 - line.discountPct / 100);
                      return (
                        <div key={line.id} className={`drug-row ${line.isControlled || line.isRxOnly ? "clinical-edge" : ""}`}>
                          <div className="drug-row-main">
                            <div className="drug-title-line">
                              <strong className="t-h3">{lang === "ar" ? line.brandNameAr : line.brandNameEn}</strong>
                              {line.isControlled ? (
                                <span className="badge badge-clinical-solid">
                                  <Lock size={11} />
                                  Schedule II
                                </span>
                              ) : line.isRxOnly ? (
                                <span className="badge badge-clinical">
                                  <FileText size={11} />
                                  Rx
                                </span>
                              ) : null}
                              {exp.isNearExpiry && (
                                <span className={`badge ${exp.daysLeft <= 30 ? "badge-danger" : "badge-near-expiry"}`}>
                                  <CalendarClock size={11} />
                                  {t(`ينتهي خلال ${exp.daysLeft} يوم`, `Expires in ${exp.daysLeft}d`, `Läuft in ${exp.daysLeft}T ab`)}
                                </span>
                              )}
                            </div>
                            <div className="row-inline" style={{ flexWrap: "wrap", gap: 6 }}>
                              <span className="code-chip">
                                B# {line.batchNo} · {line.expiryDate}
                                {line.gs1SerialNo ? ` · SN ${line.gs1SerialNo}` : ""}
                              </span>
                              {(() => {
                                const catItem = catalog.find((i) => i.itemCode === line.itemCode);
                                const validBatches = (catItem?.batches || []).filter(
                                  (b) => b.qtyInSmallestUnit > 0 && !evaluateExpiry(b.expiryDate, 60).isExpired
                                );
                                if (validBatches.length <= 1 || line.gs1SerialNo) return null;
                                const fefoBatch = validBatches[0]?.batchNo;
                                return (
                                  <select
                                    aria-label={`Batch for ${line.brandNameEn}`}
                                    value={line.batchNo}
                                    style={{ fontSize: 12, padding: "2px 6px" }}
                                    onChange={(e) => {
                                      const chosen = validBatches.find((b) => b.batchNo === e.target.value);
                                      if (!chosen) return;
                                      let reason = "";
                                      if (chosen.batchNo !== fefoBatch) {
                                        const entered = window.prompt(
                                          t(
                                            "سبب تجاوز قاعدة FEFO (مطلوب):",
                                            "FEFO override reason (required when skipping earliest expiry):",
                                            "FEFO-Abweichungsgrund (erforderlich):"
                                          ) || ""
                                        );
                                        if (!entered || !entered.trim()) return;
                                        reason = entered.trim();
                                      }
                                      setCart((prev) =>
                                        prev.map((l) =>
                                          l.id === line.id
                                            ? { ...l, batchNo: chosen.batchNo, expiryDate: chosen.expiryDate, fefoOverrideReason: reason || undefined }
                                            : l
                                        )
                                      );
                                    }}
                                  >
                                    {validBatches.map((b) => (
                                      <option key={b.batchNo} value={b.batchNo}>
                                        {b.batchNo} ({b.expiryDate}){b.batchNo === fefoBatch ? " ★FEFO" : ""}
                                      </option>
                                    ))}
                                  </select>
                                );
                              })()}
                              {line.fefoOverrideReason && (
                                <span className="badge badge-warning">
                                  FEFO: {line.fefoOverrideReason}
                                </span>
                              )}
                            </div>
                          </div>

                          <div className="drug-actions">
                            {/* §9.3 Pack | Strip segmented ink toggle */}
                            <div className="segmented" role="group" aria-label={`Unit for ${line.brandNameEn}`}>
                              <button
                                type="button"
                                className={line.sellingUnit === "pack" ? "active" : ""}
                                onClick={() => toggleSellingUnit(line.id, "pack")}
                              >
                                {t("علبة", "Pack", "Packung")}
                              </button>
                              {line.unitsPerPack > 1 && (
                                <button
                                  type="button"
                                  className={line.sellingUnit === "unit" ? "active" : ""}
                                  onClick={() => toggleSellingUnit(line.id, "unit")}
                                >
                                  {t("شريط", "Strip", "Streifen")}
                                </button>
                              )}
                            </div>

                            <input
                              aria-label={`Quantity for ${line.brandNameEn}`}
                              type="number"
                              min={1}
                              max={maxQty}
                              value={line.qty}
                              onChange={(e) =>
                                setCart((prev) =>
                                  prev.map((c) =>
                                    c.id === line.id
                                      ? { ...c, qty: Math.min(maxQty, Math.max(1, Number(e.target.value) || 1)) }
                                      : c
                                  )
                                )
                              }
                              className="qty-box ltr-num"
                            />

                            <input
                              aria-label={`Discount percent for ${line.brandNameEn}`}
                              type="number"
                              min={0}
                              max={50}
                              value={line.discountPct}
                              onChange={(e) =>
                                setCart((prev) =>
                                  prev.map((c) =>
                                    c.id === line.id
                                      ? { ...c, discountPct: Math.min(50, Math.max(0, Number(e.target.value) || 0)) }
                                      : c
                                  )
                                )
                              }
                              title={t("خصم %", "Discount %", "Rabatt %")}
                              className="qty-box ltr-num"
                            />

                            <strong className="t-h3 ltr-num" style={{ minWidth: 88, textAlign: "end" }}>
                              {lineTotal.toFixed(2)} <span className="currency-unit">{CUR}</span>
                            </strong>

                            <button
                              type="button"
                              className="btn-icon btn-ghost btn-sm"
                              aria-label={`Remove ${line.brandNameEn}`}
                              onClick={() => setCart((prev) => prev.filter((c) => c.id !== line.id))}
                            >
                              <X size={16} />
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>

              {/* Drug Catalog List (§9.1 Drug Row) */}
              <section className="card">
                <div className="card-head">
                  <h2 className="t-h2">{t("كتالوج الأدوية", "Catalog", "Katalog")}</h2>
                  <div className="row-inline">
                    <span className="t-caption">
                      {filteredCatalog.length} {t("صنف", "items", "Artikel")} ·{" "}
                      {serverCatalog
                        ? t(`محدّث من النظام الخلفي ${localDateTime(serverCatalog.fetchedAt)}`, `Updated from the back office ${localDateTime(serverCatalog.fetchedAt)}`, `Aus dem Backoffice aktualisiert ${localDateTime(serverCatalog.fetchedAt)}`)
                        : t("بيانات تجريبية: لم يتم الاتصال بالنظام الخلفي بعد", "Demo data: not connected to the back office yet", "Demodaten: noch nicht mit dem Backoffice verbunden")}
                    </span>
                    <button type="button" className="btn-ghost btn-sm" onClick={() => void triggerSync(true)}>
                      <RefreshCw size={14} />
                      {t("تحديث", "Refresh", "Aktualisieren")}
                    </button>
                  </div>
                </div>
                <div className="stack-sm">
                  {filteredCatalog.length > MAX_ROWS && (
                    <span className="t-caption">
                      {t(`يظهر أول ${MAX_ROWS} صنف. ابحث للوصول إلى الباقي.`, `Showing the first ${MAX_ROWS}. Search to find the rest.`, `Die ersten ${MAX_ROWS}. Für weitere bitte suchen.`)}
                    </span>
                  )}
                  {filteredCatalog.slice(0, MAX_ROWS).map((item) => {
                    const fefo = pickFefoBatch(item.batches, 1);
                    const fefoExp = fefo ? evaluateExpiry(fefo.expiryDate, 60) : null;
                    return (
                      <div key={item.itemCode} className={`drug-row ${item.controlledSchedule !== "None" ? "clinical-edge" : ""}`}>
                        <div className="drug-row-main">
                          <div className="drug-title-line">
                            <strong className="t-h3">{lang === "ar" ? item.brandNameAr : item.brandNameEn}</strong>
                            <span className="t-caption">{lang === "ar" ? item.brandNameEn : item.brandNameAr}</span>
                            {item.controlledSchedule !== "None" ? (
                              <span className="badge badge-clinical-solid">
                                <Lock size={11} />
                                Schedule II
                              </span>
                            ) : item.isRxOnly ? (
                              <span className="badge badge-clinical">
                                <FileText size={11} />
                                Rx
                              </span>
                            ) : null}
                            {item.vatRate > 0 && <span className="badge badge-neutral">VAT 14%</span>}
                          </div>
                          <div className="t-caption">{item.genericName} · {item.dosageForm}</div>
                          <div className="row-inline">
                            {fefo ? (
                              <>
                                <span className="code-chip">
                                  FEFO · B# {fefo.batchNo} · {fefo.expiryDate} · {fefo.qtyInSmallestUnit} {lang === "ar" ? item.unitLabelAr : item.unitLabelEn}
                                </span>
                                {fefoExp?.isNearExpiry && (
                                  <span className={`badge ${fefoExp.daysLeft <= 30 ? "badge-danger" : "badge-near-expiry"}`}>
                                    <CalendarClock size={11} />
                                    {fefoExp.daysLeft}d
                                  </span>
                                )}
                              </>
                            ) : (
                              <span className="badge badge-danger">
                                <CalendarX size={11} />
                                {t("نفد المخزون", "Out of stock", "Nicht vorrätig")}
                              </span>
                            )}
                          </div>
                        </div>

                        <div className="drug-actions">
                          <div style={{ textAlign: "end", marginInlineEnd: 4 }}>
                            <strong className="t-h3 ltr-num">
                              {item.packPrice.toFixed(2)} <span className="currency-unit">{CUR}</span>
                            </strong>
                            <div className="t-caption">{t("للعلبة", "per pack", "pro Pck.")}</div>
                          </div>
                          {fefo ? (
                            <>
                              <button type="button" className="btn-soft btn-sm" onClick={() => addItemToCart(item)}>
                                {t("+ إضافة", "+ Add", "+ Hinzufügen")}
                              </button>
                              <button type="button" className="btn-ghost btn-sm" onClick={() => setAlternativesFor(item)}>
                                {t("بدائل", "Alt", "Alt.")}
                              </button>
                            </>
                          ) : (
                            <button type="button" className="btn-soft btn-sm" onClick={() => setAlternativesFor(item)}>
                              {t("البدائل", "Alternatives", "Alternativen")}
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>
            </div>

            {/* 35% Sticky End Column: Payment Summary & ONE Primary Charge Button (§12.2, §2.4) */}
            <aside className="card pos-pay-sticky">
              <h2 className="t-h2">{t("ملخص الدفع", "Payment summary", "Zahlungsübersicht")}</h2>

              <div className="summary-list">
                <div className="summary-row">
                  <span className="t-secondary">{t("المجموع قبل الضريبة", "Subtotal", "Zwischensumme")}</span>
                  <span className="ltr-num">{totals.subtotal.toFixed(2)} {CUR}</span>
                </div>
                {totals.discountTotal > 0 && (
                  <div className="summary-row">
                    <span className="t-secondary">{t("الخصم", "Discount", "Rabatt")}</span>
                    <span className="ltr-num">− {totals.discountTotal.toFixed(2)} {CUR}</span>
                  </div>
                )}
                <div className="summary-row">
                  <label htmlFor="invoice-discount" className="t-secondary">
                    {t("خصم على الفاتورة %", "Invoice discount %", "Rechnungsrabatt %")}
                  </label>
                  <input
                    id="invoice-discount"
                    type="number"
                    min={0}
                    max={50}
                    disabled={cart.length === 0}
                    value={invoiceDiscount}
                    onChange={(e) => {
                      const pct = Math.min(50, Math.max(0, Number(e.target.value) || 0));
                      setCart((prev) => prev.map((l) => ({ ...l, discountPct: pct })));
                    }}
                    className="qty-box ltr-num"
                  />
                </div>
                <div className="summary-row">
                  <span className="t-secondary">{t("ضريبة القيمة المضافة", "VAT", "MwSt.")}</span>
                  <span className="ltr-num">{totals.taxTotal.toFixed(2)} {CUR}</span>
                </div>
              </div>

              {/* §9.10 Two-part Insurance Split Bar */}
              {totals.insurerShare > 0 && selectedCustomer && (
                <div className="card-nested">
                  <div className="row-between">
                    <span className="badge badge-info">
                      <Umbrella size={12} />
                      {selectedCustomer.insurer}
                    </span>
                    <span className="t-caption ltr-num">{selectedCustomer.copayPct}% co-pay</span>
                  </div>
                  <div className="ins-bar" aria-label="Patient and insurer share split">
                    <div className="ins-bar-patient" style={{ width: `${selectedCustomer.copayPct}%` }} />
                    <div className="ins-bar-insurer" style={{ width: `${100 - selectedCustomer.copayPct}%` }} />
                  </div>
                  <div className="row-between t-caption ltr-num">
                    <span>{t("المريض:", "Patient:", "Patient:")} <strong>{totals.patientShare.toFixed(2)} {CUR}</strong></span>
                    <span>{t("التأمين:", "Insurer:", "Vers.:")} <strong>{totals.insurerShare.toFixed(2)} {CUR}</strong></span>
                  </div>
                </div>
              )}

              <div className="summary-total-box">
                <span className="t-label t-secondary">
                  {totals.insurerShare > 0 ? t("المطلوب من المريض", "Patient share", "Patientenanteil") : t("الإجمالي", "Total", "Gesamt")}
                </span>
                <span className="t-display ltr-num">
                  {patientDue.toFixed(2)}
                  <span className="currency-unit">{CUR}</span>
                </span>
              </div>

              {exchange && (
                <div className="banner banner-info">
                  <span className="banner-content">
                    {patientDue >= exchange.credit
                      ? t("استبدال: حصّل من العميل", "Exchange: collect from the customer", "Umtausch: vom Kunden kassieren")
                      : t("استبدال: ادفع للعميل", "Exchange: give the customer", "Umtausch: dem Kunden auszahlen")}{" "}
                    <strong className="ltr-num">{Math.abs(patientDue - exchange.credit).toFixed(2)} {CUR}</strong>
                  </span>
                  <button type="button" className="btn-ghost btn-sm" onClick={() => setExchange(null)}>{t("إنهاء", "Done", "Fertig")}</button>
                </div>
              )}

              {cartInteractions.length > 0 && (
                <div className="banner banner-warning stack-sm">
                  <span className="banner-content">
                    <AlertTriangle size={16} />
                    <strong>
                      {t(
                        `تنبيه تداخل دوائي مرجعي (${cartInteractions.length}) — للمساعدة الصيدلانية فقط`,
                        `Reference drug interaction aid (${cartInteractions.length}) — pharmacist review`,
                        `Wechselwirkungshinweis (${cartInteractions.length}) — Apothekerprüfung`
                      )}
                    </strong>
                  </span>
                  {cartInteractions.map((w) => (
                    <div key={w.ingredients.join("-")} className="t-caption">
                      <span className="badge badge-danger" style={{ marginInlineEnd: 6 }}>{w.severity}</span>
                      <strong>{w.ingredients.join(" + ")}</strong>: {w.note}
                    </div>
                  ))}
                  {activeCashier.can_approve ? (
                    <label className="row-inline t-caption" style={{ cursor: "pointer", gap: 6 }}>
                      <input type="checkbox" checked={ddiAcknowledged} onChange={(e) => setDdiAcknowledged(e.target.checked)} />
                      <span>{t("راجعت هذا التداخل", "I have reviewed this interaction", "Ich habe die Wechselwirkung geprüft")}</span>
                    </label>
                  ) : (
                    <span className="t-caption">{t("يلزم رمز PIN لصيدلي عند الدفع.", "A pharmacist's PIN is needed at payment.", "Beim Kassieren ist die PIN eines Apothekers nötig.")}</span>
                  )}
                </div>
              )}

              {needsPinApproval && (hasControlled || overDiscountLimit) && (
                <div className="banner banner-clinical">
                  <span className="banner-content">
                    <Lock size={16} />
                    <span>
                      {hasControlled
                        ? t("يلزم رقم روشتة وموافقة صيدلي بالـ PIN.", "Prescription ref and pharmacist PIN required.", "Rezeptnummer und Apotheker-PIN erforderlich.")
                        : t(`الخصم يتجاوز حد الكاشير (${discountLimit}%). يلزم PIN المدير.`, `Discount exceeds ${discountLimit}% limit. Manager PIN required.`, `Rabatt über ${discountLimit}% Limit. Manager-PIN erforderlich.`)}
                    </span>
                  </span>
                </div>
              )}

              {/* Quick tender shortcuts (§12.2) */}
              <div className="row-inline">
                <button type="button" className="btn-sm" disabled={cart.length === 0} onClick={() => openCheckout("Cash")}>
                  {t("نقدي", "Cash", "Bar")}
                </button>
                <button type="button" className="btn-sm" disabled={cart.length === 0} onClick={() => openCheckout("Card")}>
                  {t("بطاقة", "Card", "Karte")}
                </button>
                <button type="button" className="btn-sm" disabled={cart.length === 0} onClick={() => openCheckout("Vodafone Cash")}>
                  {t("محفظة", "Wallet", "Wallet")}
                </button>
                <button type="button" className="btn-sm" disabled={cart.length === 0} onClick={() => openCheckout("InstaPay")}>
                  InstaPay
                </button>
              </div>

              {/* Single Primary Sage Action Button (§2.4) */}
              <button
                type="button"
                className="btn-primary btn-block"
                disabled={cart.length === 0}
                onClick={() => openCheckout("Cash")}
              >
                {t("تحصيل", "Charge", "Kassieren")}{" "}
                <span className="ltr-num">{patientDue.toFixed(2)} {CUR}</span>
              </button>

              {/* Pure White Thermal Receipt Preview (§3.4, §18) */}
              {lastReceipt && (
                <div className="stack-sm">
                  {/* Built by receiptHtml, which escapes every value. */}
                  <div className="receipt-paper" dangerouslySetInnerHTML={{ __html: lastReceipt }} />
                  <div className="row-inline" style={{ flexWrap: "wrap", gap: 6 }}>
                    <button type="button" className="btn-soft btn-sm" onClick={printCurrentReceipt}>
                      <Printer size={14} />
                      {t("طباعة الإيصال", "Print receipt", "Beleg drucken")}
                    </button>
                    <button type="button" className="btn-sm" onClick={printRxLabelForLastSale}>
                      <FileText size={14} />
                      {t("طباعة ملصق الجرعة", "Print Rx label", "Rezeptetikett")}
                    </button>
                    {shownSale &&
                      (["WhatsApp", "SMS"] as const).map((channel) => (
                        <button
                          key={channel}
                          type="button"
                          className="btn-sm"
                          disabled={!shownSale.serverInvoice}
                          title={shownSale.serverInvoice ? undefined : t("بعد إرسال الفاتورة", "After the sale has been sent", "Nach der Synchronisierung")}
                          onClick={async () => {
                            const phone = shownSale.customerPhone || window.prompt(t("رقم هاتف العميل:", "Customer's phone number:", "Telefonnummer des Kunden:")) || "";
                            if (!phone.trim()) return;
                            const res = await sendReceiptApi(ERP_CONFIG, phone.trim(), shownSale.serverInvoice!, channel);
                            setBannerMsg({
                              tone: res.ok ? "success" : "danger",
                              text: res.ok
                                ? t(`أُرسل الإيصال عبر ${channel}.`, `Receipt sent by ${channel}.`, `Beleg per ${channel} gesendet.`)
                                : t(`لم يُرسل الإيصال. ${res.error || ""}`, `The receipt wasn't sent. ${res.error || ""}`, `Beleg nicht gesendet. ${res.error || ""}`),
                            });
                          }}
                        >
                          {t("إرسال", "Send by", "Senden per")} {channel}
                        </button>
                      ))}
                  </div>
                </div>
              )}
            </aside>
          </main>
        )}
      </div>

      {/* §9.4 PIN Keypad Dialog for Quick Cashier Switch (ROLE-04) */}
      {cameraOpen && (
        <CameraScan
          lang={lang}
          onClose={() => setCameraOpen(false)}
          onCode={(code) => {
            setCameraOpen(false);
            addScanned(code);
          }}
        />
      )}
      {pendingSwitchCashier && (
        <PinKeypadDialog
          lang={lang}
          title={t("تبديل المستخدم", "Switch shift user", "Benutzer wechseln")}
          reasonLine={t(`أدخل رمز PIN الخاص بـ ${staffLabel(pendingSwitchCashier.user)}`, `Enter PIN for ${staffLabel(pendingSwitchCashier.user)}`, `PIN für ${staffLabel(pendingSwitchCashier.user)} eingeben`)}
          approverLabel={t("المستخدم", "Staff member", "Mitarbeiter")}
          approvers={[staffOption(pendingSwitchCashier)]}
          defaultApprover={pendingSwitchCashier.user}
          onVerify={async (approverName, pin) => {
            const res = await verifyApproverPin(approverName, pin, "sign_in");
            if (!res.ok) return { ok: false, error: res.error };
            setActiveCashier(pendingSwitchCashier);
            setPendingSwitchCashier(null);
            setBannerMsg({
              tone: "success",
              text: t(`تم تبديل المستخدم إلى ${staffLabel(pendingSwitchCashier.user)}.`, `Switched active user to ${staffLabel(pendingSwitchCashier.user)}.`, `Gewechselt zu ${staffLabel(pendingSwitchCashier.user)}.`),
            });
            return { ok: true };
          }}
          onClose={() => setPendingSwitchCashier(null)}
        />
      )}

      {/* §9.7 Alternatives Side Drawer (480px; Margin hidden without cost.view per §13.3) */}
      {alternativesFor && (
        <div className="drawer-backdrop" role="dialog" aria-modal="true" aria-label="Drug alternatives">
          <div className="drawer-panel">
            <div className="drawer-head">
              <div style={{ minWidth: 0 }}>
                <h2 className="t-h2">{t("نفس المادة الفعالة والتركيز والشكل", "Same ingredients, strength and form", "Gleicher Wirkstoff, Stärke & Form")}</h2>
                <span className="t-caption">
                  {lang === "ar" ? alternativesFor.brandNameAr : alternativesFor.brandNameEn} · {alternativesFor.genericName}
                </span>
              </div>
              <button type="button" className="btn-icon btn-ghost" aria-label="Close" onClick={() => setAlternativesFor(null)}>
                <X size={18} />
              </button>
            </div>

            <div className="segmented on-surface">
              <button type="button" className={effectiveAltSort === "stock" ? "active" : ""} onClick={() => setAltSort("stock")}>
                {t("الأكثر رصيداً", "Stock", "Bestand")}
              </button>
              <button type="button" className={effectiveAltSort === "price" ? "active" : ""} onClick={() => setAltSort("price")}>
                {t("الأرخص", "Lowest price", "Preis")}
              </button>
              {activeCashier.can_view_cost && (
                <button type="button" className={effectiveAltSort === "margin" ? "active" : ""} onClick={() => setAltSort("margin")}>
                  {t("أعلى هامش", "Highest margin", "Marge")}
                </button>
              )}
            </div>

            <div className="stack-sm">
              {alternatives.map((alt) => (
                <div key={alt.itemCode} className="card-nested">
                  <div className="row-between">
                    <strong className="t-h3">{lang === "ar" ? alt.brandNameAr : alt.brandNameEn}</strong>
                    <strong className="t-h3 ltr-num">{alt.packPrice.toFixed(2)} {CUR}</strong>
                  </div>
                  <div className="row-between">
                    <span className="t-caption ltr-num">
                      {t("الرصيد:", "Stock:", "Bestand:")} {alt.totalStock}
                      {activeCashier.can_view_cost ? ` · ${t("الهامش:", "Margin:", "Marge:")} ${alt.margin.toFixed(2)} ${CUR}` : ""}
                    </span>
                    <button
                      type="button"
                      className="btn-primary btn-sm"
                      onClick={() => {
                        addItemToCart(alt);
                        setAlternativesFor(null);
                      }}
                    >
                      {t("استبدال", "Swap item", "Übernehmen")}
                    </button>
                  </div>
                </div>
              ))}
              {alternatives.length === 0 && (
                <p className="t-caption">{t("لا توجد بدائل مطابقة في المخزون.", "No matching alternatives in stock.", "Keine passenden Alternativen vorrätig.")}</p>
              )}
            </div>
          </div>
        </div>
      )}

      {/* §9.9 Split Payment Dialog (with §9.4 PIN overlay when required) */}
      {showPayment && (
        <div className="overlay-backdrop" role="dialog" aria-modal="true" aria-label="Complete payment">
          <div className="dialog-card dialog-wide">
            <div className="row-between">
              <h3 className="t-h2">
                {t("إتمام الدفع", "Complete payment", "Zahlung abschließen")}
              </h3>
              <button type="button" className="btn-icon btn-ghost" aria-label="Close" onClick={() => setShowPayment(false)}>
                <X size={18} />
              </button>
            </div>

            {totals.insurerShare > 0 && selectedCustomer && (
              <div className="card-nested">
                <div className="row-between">
                  <span className="badge badge-info">
                    <Umbrella size={12} />
                    {selectedCustomer.insurer} ({t("صف مؤمن مقفل", "Locked insurer share", "Gesperrter Versicherungsanteil")})
                  </span>
                  <strong className="t-label ltr-num">{totals.insurerShare.toFixed(2)} {CUR}</strong>
                </div>
              </div>
            )}

            {paymentModalError && (
              <div className="banner banner-danger" role="alert">
                <span>{paymentModalError}</span>
              </div>
            )}

            <div className="stack-sm">
              {payments.map((p, idx) => (
                <div key={idx} className="row-inline">
                  <select
                    aria-label={`Payment method ${idx + 1}`}
                    value={p.method}
                    onChange={(e) =>
                      setPayments((prev) =>
                        prev.map((row, i) =>
                          i === idx ? { ...row, method: e.target.value as PaymentSplit["method"] } : row
                        )
                      )
                    }
                  >
                    {PAYMENT_METHODS.map((m) => (
                      <option key={m} value={m}>{m}</option>
                    ))}
                  </select>
                  <input
                    aria-label={`Payment amount ${idx + 1}`}
                    type="number"
                    step="0.01"
                    value={p.amount}
                    onChange={(e) =>
                      setPayments((prev) =>
                        prev.map((row, i) => (i === idx ? { ...row, amount: Number(e.target.value) } : row))
                      )
                    }
                    className="ltr-num"
                    style={{ width: 130 }}
                  />
                  {p.method !== "Cash" && (
                    <input
                      aria-label={`Payment reference ${idx + 1}`}
                      value={p.reference || ""}
                      onChange={(e) =>
                        setPayments((prev) =>
                          prev.map((row, i) => (i === idx ? { ...row, reference: e.target.value } : row))
                        )
                      }
                      placeholder={t("رقم مرجعي", "Reference #", "Referenz-Nr.")}
                      style={{ flex: 1 }}
                    />
                  )}
                  {payments.length > 1 && (
                    <button
                      type="button"
                      className="btn-icon btn-ghost btn-sm"
                      aria-label={`Remove split row ${idx + 1}`}
                      onClick={() => setPayments((prev) => prev.filter((_, i) => i !== idx))}
                    >
                      <X size={16} />
                    </button>
                  )}
                </div>
              ))}
            </div>

            <div>
              <button
                type="button"
                className="btn-soft btn-sm"
                onClick={() => {
                  const rem = Math.max(0, Number((patientDue - paymentPaidSum).toFixed(2)));
                  setPayments((prev) => [...prev, { method: "Vodafone Cash", amount: rem }]);
                }}
              >
                {t("+ إضافة وسيلة دفع", "+ Add split method", "+ Zahlungsart hinzufügen")}
              </button>
            </div>

            {/* §9.9 Paid & Remaining bar */}
            <div className="card-nested">
              <div className="row-between">
                <span className="t-label">
                  {t("المدفوع:", "Paid:", "Bezahlt:")} <strong className="ltr-num">{paymentPaidSum.toFixed(2)} {CUR}</strong>
                </span>
                <span className={`badge ${Math.abs(paymentRemaining) <= 0.01 ? "badge-success" : "badge-warning"} ltr-num`}>
                  {t("المتبقي:", "Remaining:", "Rest:")} {paymentRemaining.toFixed(2)} {CUR}
                </span>
              </div>
            </div>

            {cashDue > 0 && (
              <div className="row-between">
                <label htmlFor="cash-tendered" className="t-label">
                  {t("المبلغ المستلم نقداً", "Cash received", "Bar erhalten")}
                </label>
                <span className="row-inline">
                  <input
                    id="cash-tendered"
                    type="number"
                    min={0}
                    step="0.01"
                    value={cashTendered}
                    onChange={(e) => setCashTendered(e.target.value)}
                    placeholder={cashDue.toFixed(2)}
                    className="ltr-num"
                    style={{ width: 130 }}
                  />
                  <strong className="t-label ltr-num">
                    {t("الباقي:", "Change:", "Rückgeld:")} {changeDue.toFixed(2)} {CUR}
                  </strong>
                </span>
              </div>
            )}

            {needsPrescription && (
              <div>
                <label htmlFor="rx-ref-input" className="field-label">
                  {t("رقم الوصفة الطبية (إلزامي)", "Prescription reference (required)", "Rezeptnummer (Pflicht)")}
                </label>
                <input
                  id="rx-ref-input"
                  type="text"
                  name="rxRefInput"
                  style={{ width: "100%" }}
                  value={prescriptionRef}
                  onChange={(e) => setPrescriptionRef(e.target.value)}
                  placeholder="RX-T261229-7K3FA"
                />
                {prescriptionRef.trim() && (
                  <div className="t-caption" role="status" style={{ marginTop: 6 }}>
                    {prescriptionProblem() ?? t("الوصفة صالحة لهذه السلة.", "The prescription covers this cart.", "Das Rezept deckt diesen Warenkorb ab.")}
                  </div>
                )}
                {cart
                  .filter((l) => l.isRxOnly || l.isControlled)
                  .map((l) => (
                    <div key={l.id} style={{ marginTop: 8 }}>
                      <label htmlFor={`dose-${l.id}`} className="field-label">
                        {t("تعليمات الجرعة للملصق:", "Dose for the label:", "Dosierung für das Etikett:")}{" "}
                        {lang === "ar" ? l.brandNameAr : l.brandNameEn}
                      </label>
                      <input
                        id={`dose-${l.id}`}
                        type="text"
                        style={{ width: "100%" }}
                        value={l.doseInstructions || ""}
                        onChange={(e) =>
                          setCart((prev) => prev.map((c) => (c.id === l.id ? { ...c, doseInstructions: e.target.value } : c)))
                        }
                        placeholder={t("كما كتبها الطبيب", "As written by the prescriber", "Wie vom Arzt verordnet")}
                      />
                    </div>
                  ))}
              </div>
            )}

            {needsPinApproval && checkoutApproval && (
              <div className="banner banner-success">
                <span className="banner-content">
                  <CheckCircle2 size={16} />
                  {t(`تم الاعتماد بواسطة ${staffLabel(checkoutApproval.user)}`, `Approved by ${staffLabel(checkoutApproval.user)}`, `Freigegeben durch ${staffLabel(checkoutApproval.user)}`)}
                </span>
              </div>
            )}

            <div className="row-inline">
              <button
                type="button"
                className="btn-primary"
                style={{ flex: 1 }}
                disabled={Math.abs(paymentRemaining) > 0.01}
                onClick={() => void completeSale()}
              >
                {needsPinApproval && !checkoutApproval
                  ? t("اعتماد بالـ PIN وإتمام البيع", "Approve with PIN & charge", "Mit PIN freigeben & kassieren")
                  : t("تحصيل وإصدار الإيصال", "Charge & issue receipt", "Kassieren & Beleg erstellen")}
              </button>
              <button type="button" onClick={() => setShowPayment(false)}>
                {t("إلغاء", "Cancel", "Abbrechen")}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* §9.4 Second-user PIN Keypad on top of Checkout (the ONE permitted stacked dialog per §7.4) */}
      {showCheckoutPinPad && (
        <PinKeypadDialog
          lang={lang}
          title={t("يلزم اعتماد صيدلي / مدير", "Approval needed", "Freigabe erforderlich")}
          reasonLine={
            hasControlled
              ? t("صرف دواء جدول يتطلب موافقة صيدلي", "Dispensing controlled drug requires pharmacist approval", "Abgabe von BTM erfordert Apotheker-Freigabe")
              : needsInteractionReview
              ? t("راجع التداخل الدوائي في هذه السلة", "Review the drug interaction in this cart", "Wechselwirkung in diesem Warenkorb prüfen")
              : t(`خصم أعلى من حد الكاشير (${discountLimit}%)`, `Discount above your ${discountLimit}% limit`, `Rabatt über Ihrem ${discountLimit}% Limit`)
          }
          approvers={overDiscountLimit ? otherApprovers : pharmacistApprovers}
          onVerify={async (approverName, pin) => {
            const res = await verifyApproverPin(approverName, pin, "approve", saleDetails(saleIdRef.current, cart));
            if (!res.ok || !res.approval) return { ok: false, error: res.error };
            setCheckoutApproval(res.approval);
            setShowCheckoutPinPad(false);
            void completeSale(res.approval);
            return { ok: true };
          }}
          onClose={() => setShowCheckoutPinPad(false)}
        />
      )}

      {showNotifications && (
        <div className="overlay-backdrop" role="dialog" aria-modal="true" aria-label="Notifications" onClick={() => setShowNotifications(false)}>
          <div className="dialog-card stack-md" onClick={(e) => e.stopPropagation()}>
            <div className="row-between">
              <h3 className="t-h2">{t("مركز التنبيهات", "Notification Centre (NOT-01)", "Benachrichtigungen")}</h3>
              <button type="button" className="btn-ghost btn-sm" onClick={() => setShowNotifications(false)}>
                {t("إغلاق", "Close", "Schließen")}
              </button>
            </div>
            {notifications.length === 0 ? (
              <p className="t-caption">{t("لا توجد تنبيهات حالياً.", "No notifications right now.", "Keine Benachrichtigungen.")}</p>
            ) : (
              <div className="stack-sm">
                {notifications.map((n) => (
                  <div key={n.name} className="card-nested row-between" style={{ opacity: n.read ? 0.65 : 1 }}>
                    <div>
                      <strong className="t-label">{n.subject}</strong>
                      {n.email_content && <div className="t-caption">{n.email_content}</div>}
                    </div>
                    {!n.read && (
                      <button
                        type="button"
                        className="btn-soft btn-sm"
                        onClick={async () => {
                          await markNotificationReadApi(ERP_CONFIG, n.name);
                          setNotifications((prev) => prev.map((x) => (x.name === n.name ? { ...x, read: 1 } : x)));
                        }}
                      >
                        {t("تمت القراءة", "Mark read", "Gelesen")}
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* §12.4 Shift Close / Z-Report Dialog */}
      {showPrinter && (
        <PrinterDialog
          lang={lang}
          settings={printer}
          taxNumberMissing={Boolean(pharmacyInfo && !pharmacyInfo.tax_no)}
          onChange={changePrinter}
          onTest={printTestReceipt}
          onClose={() => setShowPrinter(false)}
        />
      )}

      {showShiftModal && (
        <div className="overlay-backdrop" role="dialog" aria-modal="true" aria-label="Shift close Z-Report">
          <div className="dialog-card dialog-wide">
            <div className="row-between">
              <h3 className="t-h2">{shiftOpen
                  ? t("إغلاق الوردية (Z-Report)", "Close shift & cash count", "Schichtabschluss (Z-Bericht)")
                  : t("فتح وردية جديدة", "Open a shift", "Schicht öffnen")}</h3>
              <button type="button" className="btn-icon btn-ghost" aria-label="Close" onClick={() => setShowShiftModal(false)}>
                <X size={18} />
              </button>
            </div>

            <div>
              <label htmlFor="opening-float-input" className="field-label">
                {t("العهدة الافتتاحية", "Opening float", "Anfangsbestand")} ({CUR})
              </label>
              <input
                id="opening-float-input"
                name="openingFloat"
                type="number"
                min={0}
                disabled={shiftOpen}
                value={openingFloat}
                onChange={(e) => setOpeningFloat(Math.max(0, Number(e.target.value)))}
                className="ltr-num"
              />
            </div>

            {shiftOpen && <div className="denom-grid">
              {denominations().map((d) => (
                <label key={d} htmlFor={`denom-${d}`} className="card-nested">
                  <span className="t-caption ltr-num">{d} {CUR}</span>
                  <input
                    id={`denom-${d}`}
                    name={`denom-${d}`}
                    type="number"
                    min={0}
                    value={denoms[d] ?? ""}
                    placeholder="0"
                    onChange={(e) => setDenoms((prev) => ({ ...prev, [d]: Math.max(0, Number(e.target.value)) }))}
                    className="ltr-num"
                  />
                </label>
              ))}
            </div>}

            {shiftOpen && <div className="summary-list">
              <div className="summary-row">
                <span className="t-secondary">{t("النقدية المتوقعة", "Expected cash", "Soll-Bestand")}</span>
                <span className="ltr-num">{expectedCash.toFixed(2)} {CUR}</span>
              </div>
              <div className="summary-row">
                <span className="t-secondary">{t("النقدية المعدودة", "Counted cash", "Ist-Bestand")}</span>
                <span className="ltr-num">{countedCash.toFixed(2)} {CUR}</span>
              </div>
              <div className="summary-total-box">
                <span className="t-label">{t("الفرق", "Difference", "Differenz")}</span>
                <strong className="t-h2 ltr-num">
                  {overShort < 0
                    ? `${t("عجز", "Short", "Fehlbetrag")} ${Math.abs(overShort).toFixed(2)} ${CUR}`
                    : `${t("زيادة", "Over", "Überschuss")} ${overShort.toFixed(2)} ${CUR}`}
                </strong>
              </div>
            </div>}

            <div className="row-inline">
              {shiftOpen ? (
                <button
                  type="button"
                  className="btn-primary"
                  style={{ flex: 1 }}
                  // An uncounted drawer must not be recorded as a shortage; enter 0 if it is really empty.
                  disabled={Object.keys(denoms).length === 0}
                  onClick={confirmCloseShiftAndPrintZReport}
                >
                  <Printer size={16} />
                  {t("إغلاق الوردية وطباعة Z-Report", "Close shift & print Z-Report", "Schicht schließen & Z-Bericht drucken")}
                </button>
              ) : (
                <button type="button" className="btn-primary" style={{ flex: 1 }} onClick={() => void openShift()}>
                  {t("فتح الوردية", "Start shift", "Schicht starten")}
                </button>
              )}
              <button type="button" onClick={() => setShowShiftModal(false)}>
                {t("إلغاء", "Cancel", "Abbrechen")}
              </button>
            </div>

            {closedShifts.length > 0 && (
              <div className="stack-sm">
                <strong className="t-label">{t("الورديات المحفوظة:", "Saved Z-Reports:", "Gespeicherte Z-Berichte:")}</strong>
                {closedShifts.slice(-3).reverse().map((sh) => (
                  <div key={sh.shiftId} className="t-caption ltr-num">
                    {sh.shiftId} · {localDateTime(sh.closedAt)} · Counted {sh.countedCash.toFixed(2)} {CUR} (Var {sh.overShort.toFixed(2)})
                    {sh.syncStatus === "queued" && ` · ${t("لم تُرسل بعد", "Not sent yet", "Noch nicht gesendet")}`}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* §12.3 Past Receipts, Partial Returns & ETA Queue Dialog */}
      {showQueueModal && (
        <div className="overlay-backdrop" role="dialog" aria-modal="true" aria-label="Receipts and returns">
          <div className="dialog-card dialog-wide">
            <div className="row-between">
              <h3 className="t-h2">{t("الفواتير والمرتجعات وطابور ETA", "Receipts, returns & ETA queue", "Belege, Retouren & ETA-Warteschlange")}</h3>
              <button type="button" className="btn-icon btn-ghost" aria-label="Close" onClick={() => { setReturnTarget(null); setShowQueueModal(false); }}>
                <X size={18} />
              </button>
            </div>

            {salesQueue.length === 0 && (
              <p className="t-caption">{t("لا توجد فواتير مسجلة بعد.", "No receipts recorded yet.", "Noch keine Belege erfasst.")}</p>
            )}

            <div className="stack-sm">
              {salesQueue.length > 0 && (
                <input
                  type="search"
                  aria-label={t("بحث في الفواتير", "Find a receipt", "Beleg suchen")}
                  value={receiptLookup}
                  onChange={(e) => setReceiptLookup(e.target.value)}
                  placeholder={t("رقم الفاتورة أو QR أو هاتف العميل", "Receipt number, QR or customer phone", "Belegnummer, QR oder Telefon")}
                />
              )}
              {salesQueue.length > 0 && visibleReceipts.length === 0 && (
                <p className="t-caption">{t("لا توجد فاتورة مطابقة.", "No receipt matches.", "Kein passender Beleg.")}</p>
              )}
              {visibleReceipts.map((sale) => {
                const isVoided = Boolean(sale.voided || sale.status === "voided");
                const returnedByLine = !sale.isReturn && !isVoided ? getReturnedQtyByLine(sale, salesQueue) : {};
                const hasReturnableQty =
                  !sale.isReturn && !isVoided && sale.lines.some((l) => l.batchNo && Math.abs(l.qty) - (returnedByLine[l.id] || 0) > 0);
                return (
                  <div key={sale.offlineClientId} className="card-nested">
                    <div className="row-between">
                      <div className="row-inline">
                        <span className="code-chip">{sale.serverInvoice || sale.offlineClientId}</span>
                        <span className={`badge ${isVoided ? "badge-danger" : sale.isReturn ? "badge-warning" : sale.syncStatus === "synced" ? "badge-success" : "badge-neutral"}`}>
                          {isVoided
                            ? t("ملغاة", "Voided", "Storniert")
                            : sale.isReturn
                              ? t("مرتجع · حجر", "Returned · Quarantine", "Retoure · Quarantäne")
                              : sale.syncStatus}
                        </span>
                      </div>
                      <strong className="t-label ltr-num">{sale.grandTotal.toFixed(2)} {CUR}</strong>
                    </div>
                    <div className="row-between">
                      <span className="t-caption ltr-num">{localDateTime(sale.createdAt)} · {sale.customerName}</span>
                      <div className="row-inline">
                        <button
                          type="button"
                          className="btn-surface btn-sm"
                          onClick={() => {
                            setLastSaleRecord(sale);
                            setShowQueueModal(false);
                          }}
                        >
                          {t("عرض الإيصال", "View receipt", "Beleg anzeigen")}
                        </button>
                        {!sale.isReturn && !isVoided && (
                          <button
                            type="button"
                            className="btn-soft btn-sm"
                            disabled={!hasReturnableQty}
                            onClick={() => openReturnForSale(sale)}
                          >
                            {hasReturnableQty
                              ? t("إرجاع أصناف", "Return items", "Retournieren")
                              : t("مرتجع بالكامل", "Fully returned", "Vollständig retourniert")}
                          </button>
                        )}
                        {!sale.isReturn && !isVoided && sale.serverInvoice && !sale.etaUuid && (
                          <button
                            type="button"
                            className="btn-ghost btn-sm"
                            onClick={() => {
                              setVoidTarget(sale);
                              setVoidReason("");
                            }}
                          >
                            {t("إلغاء فاتورة (PIN)", "Void sale (PIN)", "Storno (PIN)")}
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>

            {voidTarget && (
              <div className="card-nested stack-sm" style={{ border: "1px solid var(--danger-solid)" }}>
                <strong className="t-label">
                  {t("إلغاء فاتورة مدفوعة (يتطلب PIN مشرف):", "Void paid sale (requires 2nd-user PIN):", "Bezahlten Beleg stornieren (2. Benutzer-PIN):")}{" "}
                  <span className="code-chip">{voidTarget.serverInvoice}</span>
                </strong>
                <div className="row-inline" style={{ gap: 8 }}>
                  <input
                    aria-label={t("سبب الإلغاء", "Void reason", "Stornogrund")}
                    placeholder={t("أدخل سبب الإلغاء...", "Enter void reason...", "Stornogrund eingeben...")}
                    value={voidReason}
                    onChange={(e) => setVoidReason(e.target.value)}
                    style={{ flex: 1 }}
                  />
                  <button
                    type="button"
                    className="btn-primary btn-sm"
                    disabled={!voidReason.trim()}
                    onClick={() => setShowVoidPinPad(true)}
                  >
                    {t("تأكيد بـ PIN", "Confirm with PIN", "Mit PIN bestätigen")}
                  </button>
                  <button type="button" className="btn-ghost btn-sm" onClick={() => setVoidTarget(null)}>
                    {t("تراجع", "Cancel", "Abbrechen")}
                  </button>
                </div>
              </div>
            )}

            {showVoidPinPad && voidTarget?.serverInvoice && (
              <PinKeypadDialog
                lang={lang}
                title={t("اعتماد إلغاء فاتورة (ROLE-02)", "Approve Sale Void (ROLE-02)", "Storno freigeben (ROLE-02)")}
                reasonLine={t(
                  `إلغاء ${voidTarget.serverInvoice} — السبب: ${voidReason}`,
                  `Void ${voidTarget.serverInvoice} — Reason: ${voidReason}`,
                  `Storno ${voidTarget.serverInvoice} — Grund: ${voidReason}`
                )}
                approvers={pharmacistApprovers.filter((a) => a.name !== activeCashier.user)}
                onClose={() => setShowVoidPinPad(false)}
                onVerify={async (approver, pin) => {
                  const res = await voidPosInvoiceApi(ERP_CONFIG, voidTarget.serverInvoice!, approver, pin, voidReason);
                  if (!res.ok) return { ok: false, error: res.error || "Void failed" };
                  const voidedRecord: OfflineSaleRecord = { ...voidTarget, voided: true, status: "voided" };
                  await saveOfflineSale(voidedRecord).catch(() => {});
                  setSalesQueue((prev) =>
                    prev.map((s) => (s.offlineClientId === voidTarget.offlineClientId ? voidedRecord : s))
                  );
                  setShowVoidPinPad(false);
                  setVoidTarget(null);
                  setVoidReason("");
                  setBannerMsg({
                    tone: "warning",
                    text: t(
                      `تم إلغاء الفاتورة ${voidTarget.serverInvoice} باعتماد ${approver}.`,
                      `Voided invoice ${voidTarget.serverInvoice} (approved by ${approver}).`,
                      `Beleg ${voidTarget.serverInvoice} storniert (freigegeben von ${approver}).`
                    ),
                  });
                  return { ok: true };
                }}
              />
            )}

            {pendingReturn && returnTarget && (
              <PinKeypadDialog
                lang={lang}
                title={t("اعتماد مرتجع (PIN مشرف)", "Approve Return (Supervisor PIN)", "Retoure freigeben (Supervisor-PIN)")}
                reasonLine={t(
                  `مرتجع للفاتورة ${returnTarget.serverInvoice || returnTarget.offlineClientId} (${returnRefundMethod})`,
                  `Return for ${returnTarget.serverInvoice || returnTarget.offlineClientId} (${returnRefundMethod})`,
                  `Retoure für ${returnTarget.serverInvoice || returnTarget.offlineClientId} (${returnRefundMethod})`
                )}
                approvers={otherApprovers}
                onClose={() => setPendingReturn(null)}
                onVerify={async (approver, pin) => {
                  const res = await verifyApproverPin(approver, pin, "approve", saleDetails(pendingReturn.offlineClientId, pendingReturn.lines));
                  if (!res.ok || !res.approval) return { ok: false, error: res.error };
                  setPendingReturn(null);
                  void saveReturn({ ...pendingReturn, approvedByPinUser: res.approval.user, approval: res.approval });
                  return { ok: true };
                }}
              />
            )}

            {returnTarget && (
              <div className="card-nested" style={{ border: "1px solid var(--line-control)" }}>
                <strong className="t-label">
                  {t("اختر الأصناف والكميات للإرجاع إلى الحجر:", "Choose lines and quantity to return to quarantine:", "Positionen & Mengen für Retoure wählen:")}{" "}
                  <span className="code-chip">{returnTarget.offlineClientId}</span>
                </strong>

                {returnModalError && (
                  <div className="banner banner-danger" role="alert">
                    <span>{returnModalError}</span>
                  </div>
                )}

                {returnTarget.lines.filter((line) => line.batchNo).map((line) => {
                  const returnedMap = getReturnedQtyByLine(returnTarget, salesQueue);
                  const remaining = Math.max(0, Math.abs(line.qty) - (returnedMap[line.id] || 0));
                  const sel = returnLineSelection[line.id] || { selected: false, qty: 0 };
                  return (
                    <div key={line.id} className="row-between">
                      <label htmlFor={`ret-chk-${line.id}`} className="row-inline t-label" style={{ cursor: "pointer" }}>
                        <input
                          id={`ret-chk-${line.id}`}
                          type="checkbox"
                          disabled={remaining === 0}
                          checked={sel.selected && remaining > 0}
                          onChange={(e) =>
                            setReturnLineSelection((prev) => ({
                              ...prev,
                              [line.id]: { selected: e.target.checked, qty: sel.qty || remaining },
                            }))
                          }
                        />
                        <span>{lang === "ar" ? line.brandNameAr : line.brandNameEn} ({line.sellingUnit}, max {remaining})</span>
                      </label>
                      <input
                        aria-label={`Return qty for ${line.brandNameEn}`}
                        type="number"
                        min={1}
                        max={Math.max(1, remaining)}
                        disabled={!sel.selected || remaining === 0}
                        value={sel.qty}
                        onChange={(e) =>
                          setReturnLineSelection((prev) => ({
                            ...prev,
                            [line.id]: {
                              ...sel,
                              qty: Math.min(remaining, Math.max(1, Number(e.target.value) || 1)),
                            },
                          }))
                        }
                        className="qty-box ltr-num"
                      />
                    </div>
                  );
                })}

                <div className="row-inline">
                  <input
                    id="return-reason-input"
                    name="returnReason"
                    aria-label="Return reason"
                    style={{ flex: 1 }}
                    value={returnReason}
                    onChange={(e) => setReturnReason(e.target.value)}
                    placeholder={t("سبب الإرجاع", "Return reason", "Retourengrund")}
                  />
                  <select
                    id="return-refund-method"
                    name="returnRefundMethod"
                    aria-label="Refund method"
                    disabled={exchanging}
                    value={returnRefundMethod}
                    onChange={(e) => setReturnRefundMethod(e.target.value as PaymentSplit["method"])}
                  >
                    <option value="Cash">Cash</option>
                    <option value="Card">Card</option>
                    <option value="Vodafone Cash">Vodafone Cash</option>
                    <option value="InstaPay">InstaPay</option>
                    {returnTarget.payments
                      .map((p) => p.method)
                      .filter((m) => !["Cash", "Card", "Vodafone Cash", "InstaPay", "Insurance Share"].includes(m))
                      .map((m) => (
                        <option key={m} value={m}>{m}</option>
                      ))}
                  </select>
                </div>

                <label className="row-inline t-label">
                  <input type="checkbox" checked={exchanging} onChange={(e) => setExchanging(e.target.checked)} />
                  {t("استبدال بصنف آخر: يُدفع الفرق فقط نقداً", "Exchange for other goods: only the difference is paid, in cash", "Umtausch: nur die Differenz wird bar bezahlt")}
                </label>

                <div className="row-inline">
                  <button type="button" className="btn-primary btn-sm" onClick={() => void processQuarantineReturn()}>
                    {t("تأكيد الإرجاع للحجر", "Move to quarantine", "In Quarantäne buchen")}
                  </button>
                  <button type="button" className="btn-sm" onClick={() => setReturnTarget(null)}>
                    {t("تراجع", "Back", "Zurück")}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
