export const GS = "\x1d";

export interface ParsedGS1 {
  raw: string;
  isGs1: boolean;
  gtin?: string;
  expiryDate?: string; // YYYY-MM-DD
  batchNo?: string;
  serialNo?: string;
}

/** Fixed-length AIs a pharmacy pack may carry besides GTIN and expiry; read past, not used. */
const SKIPPED_FIXED: Record<string, number> = { "00": 18, "02": 14, "11": 6, "12": 6, "13": 6, "15": 6, "16": 6, "20": 2 };
/** Variable-length AIs (GS-terminated) to read past: count, additional IDs, national numbers. */
const SKIPPED_VARIABLE = /^(22|30|37|240|241|250|251|71\d)/;

function parseGs1Date(yymmdd: string): string | undefined {
  if (!/^\d{6}$/.test(yymmdd)) return undefined;
  const yy = Number(yymmdd.slice(0, 2));
  const mm = Number(yymmdd.slice(2, 4));
  const dd = Number(yymmdd.slice(4, 6));
  if (mm < 1 || mm > 12) return undefined;
  const year = 2000 + yy;
  const lastDay = new Date(Date.UTC(year, mm, 0)).getUTCDate();
  const day = dd === 0 ? lastDay : Math.min(dd, lastDay);
  return `${year}-${String(mm).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

function stripSymbologyPrefix(raw: string): string {
  for (const prefix of ["]d2", "]C1", "]Q3", "]e0"]) {
    if (raw.startsWith(prefix)) return raw.slice(prefix.length);
  }
  return raw;
}

export function parseGs1DataMatrix(rawScan: string): ParsedGS1 {
  const cleaned = stripSymbologyPrefix(rawScan.trim());
  if (!cleaned) return { raw: rawScan, isGs1: false };

  if (cleaned.startsWith("(")) {
    const matches = [...cleaned.matchAll(/\((\d{2,4})\)([^()]+)/g)];
    if (matches.length === 0) return { raw: rawScan, isGs1: false };
    const result: ParsedGS1 = { raw: rawScan, isGs1: true };
    for (const [, ai, val] of matches) {
      if (ai === "01") result.gtin = val.trim();
      else if (ai === "17") result.expiryDate = parseGs1Date(val.trim());
      else if (ai === "10") result.batchNo = val.trim();
      else if (ai === "21") result.serialNo = val.trim();
    }
    return result;
  }

  if (/^\d{8}$|^\d{12,13}$/.test(cleaned)) {
    return { raw: rawScan, isGs1: false, gtin: cleaned };
  }

  if (!/^(01|17|10|21)/.test(cleaned) || cleaned.length < 16) {
    return { raw: rawScan, isGs1: false };
  }

  const result: ParsedGS1 = { raw: rawScan, isGs1: true };
  let idx = 0;
  while (idx < cleaned.length) {
    if (cleaned[idx] === GS) {
      idx += 1;
      continue;
    }
    const ai = cleaned.slice(idx, idx + 2);
    idx += 2;
    if (ai === "01" && idx + 14 <= cleaned.length) {
      result.gtin = cleaned.slice(idx, idx + 14);
      idx += 14;
    } else if (ai === "17" && idx + 6 <= cleaned.length) {
      result.expiryDate = parseGs1Date(cleaned.slice(idx, idx + 6));
      idx += 6;
    } else if (ai === "10" || ai === "21") {
      const nextGs = cleaned.indexOf(GS, idx);
      const val = nextGs === -1 ? cleaned.slice(idx) : cleaned.slice(idx, nextGs);
      idx = nextGs === -1 ? cleaned.length : nextGs + 1;
      if (ai === "10") result.batchNo = val;
      else result.serialNo = val;
    } else if (SKIPPED_FIXED[ai]) {
      idx += SKIPPED_FIXED[ai];
    } else if (SKIPPED_VARIABLE.test(cleaned.slice(idx - 2, idx + 1))) {
      const nextGs = cleaned.indexOf(GS, idx);
      idx = nextGs === -1 ? cleaned.length : nextGs + 1;
    } else {
      break;
    }
  }
  return result;
}
