"""Pure-Python GS1 DataMatrix parser (POS-01, POS-02).

Parses Application Identifiers:
- (01) GTIN-14 (fixed 14 digits)
- (17) Expiry Date YYMMDD (fixed 6 digits, day 00 -> last day of month)
- (10) Batch / Lot Number (variable length, up to 20 chars, GS-terminated)
- (21) Serial Number (variable length, up to 20 chars, GS-terminated)
"""

from __future__ import annotations

import calendar
import re
from dataclasses import asdict, dataclass
from datetime import date

GS = "\x1d"  # ASCII Group Separator (FNC1)

# Other AIs a pack may carry (production date, count, national number...): read past, not used.
_SKIPPED_FIXED = {"00": 18, "02": 14, "11": 6, "12": 6, "13": 6, "15": 6, "16": 6, "20": 2}
_SKIPPED_VARIABLE = re.compile(r"(22|30|37|240|241|250|251|71\d)")


@dataclass
class GS1ParsedCode:
    raw: str
    is_gs1: bool
    gtin: str | None = None
    expiry_date: str | None = None  # ISO YYYY-MM-DD
    batch_no: str | None = None
    serial_no: str | None = None

    def to_dict(self) -> dict[str, str | bool | None]:
        return asdict(self)


def _parse_gs1_date(yymmdd: str) -> str | None:
    if len(yymmdd) != 6 or not yymmdd.isdigit():
        return None
    yy = int(yymmdd[0:2])
    mm = int(yymmdd[2:4])
    dd = int(yymmdd[4:6])
    if mm < 1 or mm > 12:
        return None
    year = 2000 + yy
    last_day = calendar.monthrange(year, mm)[1]
    day = last_day if dd == 0 else min(dd, last_day)
    return date(year, mm, day).isoformat()


def _strip_symbology_prefix(code: str) -> str:
    """Remove standard scanner AIM symbology prefixes like ]d2, ]C1, ]Q3."""
    for prefix in ("]d2", "]C1", "]Q3", "]e0"):
        if code.startswith(prefix):
            return code[len(prefix) :]
    return code


def parse_gs1_datamatrix(raw_scan: str) -> GS1ParsedCode:
    """Parse either human-readable parenthesized GS1 or raw scanner GS1 DataMatrix."""
    cleaned = _strip_symbology_prefix(raw_scan.strip())
    if not cleaned:
        return GS1ParsedCode(raw=raw_scan, is_gs1=False)

    # Support human-readable format: (01)06221234567890(17)271231(10)B123(21)SER999
    if cleaned.startswith("("):
        tokens = re.findall(r"\((\d{2,4})\)([^()]+)", cleaned)
        if not tokens:
            return GS1ParsedCode(raw=raw_scan, is_gs1=False)
        result = GS1ParsedCode(raw=raw_scan, is_gs1=True)
        for ai, val in tokens:
            if ai == "01":
                result.gtin = val.strip()
            elif ai == "17":
                result.expiry_date = _parse_gs1_date(val.strip())
            elif ai == "10":
                result.batch_no = val.strip()
            elif ai == "21":
                result.serial_no = val.strip()
        return result

    # Plain 1D EAN-8 / EAN-13 / UPC-A
    if cleaned.isdigit() and len(cleaned) in (8, 12, 13):
        return GS1ParsedCode(raw=raw_scan, is_gs1=False, gtin=cleaned)

    # Raw GS1 stream starting with known AIs (usually 01...)
    if not cleaned.startswith(("01", "17", "10", "21")) or len(cleaned) < 16:
        return GS1ParsedCode(raw=raw_scan, is_gs1=False)

    result = GS1ParsedCode(raw=raw_scan, is_gs1=True)
    idx = 0
    length = len(cleaned)

    while idx < length:
        if cleaned[idx] == GS:
            idx += 1
            continue

        ai = cleaned[idx : idx + 2]
        idx += 2

        if ai == "01" and idx + 14 <= length:
            result.gtin = cleaned[idx : idx + 14]
            idx += 14
        elif ai == "17" and idx + 6 <= length:
            result.expiry_date = _parse_gs1_date(cleaned[idx : idx + 6])
            idx += 6
        elif ai in ("10", "21"):
            next_gs = cleaned.find(GS, idx)
            if next_gs == -1:
                value = cleaned[idx:]
                idx = length
            else:
                value = cleaned[idx:next_gs]
                idx = next_gs + 1
            if ai == "10":
                result.batch_no = value
            else:
                result.serial_no = value
        elif ai in _SKIPPED_FIXED:
            idx += _SKIPPED_FIXED[ai]
        elif _SKIPPED_VARIABLE.match(cleaned, idx - 2):
            next_gs = cleaned.find(GS, idx)
            idx = length if next_gs == -1 else next_gs + 1
        else:
            # Unknown AI; stop parsing remaining tail safely
            break

    if not any([result.gtin, result.batch_no, result.serial_no, result.expiry_date]):
        result.is_gs1 = False
    return result
