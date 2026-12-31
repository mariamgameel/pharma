import { HeldCart, OfflineSaleRecord, PrescriptionRecord, QuarantineDecision } from "../types/pharmacy";
import { newDataKey, openValue, removable, Sealed, sealValue } from "./protect";

const DB_NAME = "nexus_pharma_pos_v1";
const DB_VERSION = 3;
const STORE_SALES = "offline_sales";
const STORE_HELD = "held_carts";
const STORE_KV = "kv_state";
const STORE_RX = "prescriptions";

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_SALES)) {
        db.createObjectStore(STORE_SALES, { keyPath: "offlineClientId" });
      }
      if (!db.objectStoreNames.contains(STORE_HELD)) {
        db.createObjectStore(STORE_HELD, { keyPath: "id" });
      }
      if (!db.objectStoreNames.contains(STORE_KV)) {
        db.createObjectStore(STORE_KV, { keyPath: "key" });
      }
      if (!db.objectStoreNames.contains(STORE_RX)) {
        db.createObjectStore(STORE_RX, { keyPath: "id" });
      }
    };
    req.onsuccess = () => {
      // Let a newer version of the till, open in another tab, upgrade the database.
      req.result.onversionchange = () => req.result.close();
      resolve(req.result);
    };
    req.onerror = () => reject(req.error);
  });
}

const idField = { [STORE_SALES]: "offlineClientId", [STORE_HELD]: "id", [STORE_RX]: "id", [STORE_KV]: "key" } as const;
type Store = keyof typeof idField;
/** Small lists that name customers or patients, and this till's key. The other entries of this store hold nothing private. */
const PRIVATE_KEYS: ReadonlySet<string> = new Set(["customers", "delivery_orders", "queued_consents", "till_identity"]);
const DATA_KEY = "data_key";

type Row = Record<string, any> & { sealed?: Sealed };

/** Run one transaction. IndexedDB closes it at the first unrelated await, so `work` must not do any. */
async function transact<T>(store: Store, mode: IDBTransactionMode, work: (s: IDBObjectStore) => IDBRequest<T> | void): Promise<T> {
  const db = await openDb();
  try {
    return await new Promise<T>((resolve, reject) => {
      const tx = db.transaction(store, mode);
      const req = work(tx.objectStore(store));
      tx.oncomplete = () => resolve(req ? req.result : (undefined as T));
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}

let keyPromise: Promise<CryptoKey | null> | null = null;

/** The key for personal data: this browser will use it but not reveal it, so a copied database is unreadable. */
function dataKey(): Promise<CryptoKey | null> {
  keyPromise ??= (async () => {
    // Browsers offer encryption only on https or on this computer. Elsewhere sales must still be saved.
    if (!globalThis.crypto?.subtle) return null;
    const known = await transact<Row | undefined>(STORE_KV, "readonly", (s) => s.get(DATA_KEY));
    if (known) return known.value as CryptoKey;
    const made = await newDataKey();
    // `add` fails if another tab made one meanwhile; then that one counts.
    await transact(STORE_KV, "readwrite", (s) => s.add({ key: DATA_KEY, value: made })).catch(() => {});
    return (await transact<Row>(STORE_KV, "readonly", (s) => s.get(DATA_KEY))).value as CryptoKey;
  })().catch((e) => {
    keyPromise = null;
    throw e;
  });
  return keyPromise;
}

const label = (store: Store, id: string) => `${store}/${id}`;

async function toRow(store: Store, id: string, value: unknown): Promise<Row> {
  const key = await dataKey();
  const name = idField[store];
  if (key) return { [name]: id, sealed: await sealValue(key, label(store, id), value) };
  return store === STORE_KV ? { key: id, value } : (value as Row);
}

async function fromRow<T>(store: Store, row: Row): Promise<T> {
  if (!row.sealed) return (store === STORE_KV ? row.value : row) as T;
  const key = await dataKey();
  if (!key) throw new Error("This page can't read the till's stored data. Open the till at the address it was set up with.");
  return openValue<T>(key, label(store, row[idField[store]]), row.sealed);
}

async function put(store: Store, id: string, value: unknown): Promise<void> {
  const row = await toRow(store, id, value);
  await transact(store, "readwrite", (s) => s.put(row));
}

async function list<T>(store: Store): Promise<T[]> {
  const rows = await transact<Row[]>(store, "readonly", (s) => s.getAll());
  return Promise.all(rows.map((r) => fromRow<T>(store, r)));
}

export const savePrescription = (rx: PrescriptionRecord) => put(STORE_RX, rx.id, rx);

export async function listPrescriptions(): Promise<PrescriptionRecord[]> {
  return (await list<PrescriptionRecord>(STORE_RX)).sort((a, b) => b.createdAt.localeCompare(a.createdAt));
}

export async function saveKvState<T>(key: string, value: T): Promise<void> {
  if (PRIVATE_KEYS.has(key)) return put(STORE_KV, key, value);
  await transact(STORE_KV, "readwrite", (s) => s.put({ key, value, updatedAt: new Date().toISOString() }));
}

export async function loadKvState<T>(key: string): Promise<T | null> {
  const row = await transact<Row | undefined>(STORE_KV, "readonly", (s) => s.get(key));
  return row ? fromRow<T>(STORE_KV, row) : null;
}

export const saveOfflineSale = (sale: OfflineSaleRecord) => put(STORE_SALES, sale.offlineClientId, sale);

export async function listOfflineSales(): Promise<OfflineSaleRecord[]> {
  return (await list<OfflineSaleRecord>(STORE_SALES)).sort((a, b) => a.createdAt.localeCompare(b.createdAt));
}

export const saveHeldCart = (cart: HeldCart) => put(STORE_HELD, cart.id, cart);

export async function deleteHeldCart(id: string): Promise<void> {
  await transact(STORE_HELD, "readwrite", (s) => s.delete(id));
}

export const listHeldCarts = () => list<HeldCart>(STORE_HELD);

/** Run once at start: encrypt what earlier versions stored readable, and remove what is old and already sent. */
export async function protectStoredData(): Promise<void> {
  const old = removable(await listOfflineSales(), await listPrescriptions(), (await loadKvState<QuarantineDecision[]>("quarantine_decisions")) || []);
  await transact(STORE_SALES, "readwrite", (s) => old.sales.forEach((id) => s.delete(id)));
  await transact(STORE_RX, "readwrite", (s) => old.prescriptions.forEach((id) => s.delete(id)));
  if (!(await dataKey())) return;
  for (const store of [STORE_SALES, STORE_HELD, STORE_RX, STORE_KV] as Store[]) {
    const rows = await transact<Row[]>(store, "readonly", (s) => s.getAll());
    for (const row of rows) {
      const id = row[idField[store]] as string;
      if (row.sealed || (store === STORE_KV && !PRIVATE_KEYS.has(id))) continue;
      const sealed = await toRow(store, id, store === STORE_KV ? row.value : row);
      await transact(store, "readwrite", (s) => {
        const now = s.get(id);
        // Leave it if another tab changed it meanwhile.
        now.onsuccess = () => {
          if (JSON.stringify(now.result) === JSON.stringify(row)) s.put(sealed);
        };
      });
    }
  }
}

/** Check if oldest unsynced sale is nearing the 24-hour Egypt ETA submission deadline (NFR-01). */
export function getOldestQueueAgeHours(sales: OfflineSaleRecord[], nowMs = Date.now()): number {
  const queued = sales.filter((s) => s.syncStatus === "queued");
  if (queued.length === 0) return 0;
  const oldestMs = Date.parse(queued[0].createdAt);
  return Math.max(0, (nowMs - oldestMs) / 3_600_000);
}
