"""Security, RBAC flags (ROLE-01), second-user PIN approval (ROLE-02), PHI guard (ROLE-03), and masking (DP-08)."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import time
from contextlib import contextmanager
from typing import Any, cast
from urllib.parse import urlparse

PHI_ALLOWED_ROLES = {"System Manager", "Pharmacy Owner", "Branch Manager", "Pharmacist"}
APPROVER_ROLES = {"System Manager", "Pharmacy Owner", "Branch Manager", "Pharmacist"}
# Nobody signs off their own on a till. Looking up a prescription, for one, needs only the pharmacist's own PIN.
SECOND_PERSON_ACTIONS = {"void_after_payment", "return", "price_override", "line_discount", "invoice_discount"}
PIN_TOKEN_TTL_SECONDS = 300
MAX_PIN_FAILURES = 5
DEFAULT_DISCOUNT_LIMIT = 5.0
PIN_LOCK_SECONDS = 600
TILL_ROLES = APPROVER_ROLES | {"Pharmacy Cashier"}
TILL_CALLERS = ("Pharmacy Till Sync", "System Manager")
TILL_ACCOUNT_ROLE = "Pharmacy Till Sync"
TILL_SESSION_HEADER = "X-Till-Session"
TILL_SESSION_SECONDS = 12 * 3600
STAFF_ROLES = ("System Manager", "Pharmacy Owner", "Branch Manager", "Pharmacist", "Pharmacy Cashier")
PHARMACIST_ROLES = ("System Manager", "Pharmacy Owner", "Branch Manager", "Pharmacist")
STOCK_ROLES = ("System Manager", "Pharmacy Owner", "Branch Manager", "Pharmacist", "Pharmacy Inventory Manager")
CLAIM_ROLES = ("System Manager", "Pharmacy Owner", "Branch Manager", "Pharmacist", "Pharmacy Accountant", "Insurance Officer")
MANAGEMENT_ROLES = ("System Manager", "Pharmacy Owner", "Branch Manager")
ACCOUNTING_ROLES = ("System Manager", "Pharmacy Owner", "Branch Manager", "Accounts Manager", "Accounts User", "Pharmacy Accountant")
_DEFAULT_ALLOWED_SERVICE_HOSTS = {"eta-service", "saudi-service", "eu-service", "ai-service", "localhost", "127.0.0.1"}
_FALLBACK_SECRET = secrets.token_hex(32)


def sanitize_csv_cell(value: Any) -> str:
    """Neutralize spreadsheet formula injection characters (=, +, -, @, tab, CR) on CSV/XLSX export."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


def as_bool(value: Any) -> bool:
    """A yes/no from a request, where "false" and "0" arrive as text."""
    return value.strip().lower() in ("1", "true", "yes", "on") if isinstance(value, str) else bool(value)


def service_headers() -> dict[str, str]:
    """Headers for our own services, which refuse anyone without the shared key."""
    key = os.getenv("NEXUS_SERVICE_API_KEY", "").strip()
    return {"Content-Type": "application/json", **({"X-API-Key": key} if key else {})}


def too_many(key: str, limit: int, seconds: int) -> bool:
    """Count one more use of `key`; True once there were more than `limit` within `seconds`."""
    import frappe

    cache = frappe.cache()
    name = cache.make_key(f"throttle:{key}")
    count = int(cast(Any, cache.incr(name)) or 0)
    if count == 1:
        cache.expire(name, seconds)
    return count > limit


def validate_service_url(url: str) -> str:
    """Validate internal compliance/AI microservice URLs against an SSRF host allowlist."""
    raw = (url or "").strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"Invalid service URL: '{url}'")
    host = parsed.hostname.lower()
    extra = {h.strip().lower() for h in os.getenv("NEXUS_ALLOWED_SERVICE_HOSTS", "").split(",") if h.strip()}
    allowed = _DEFAULT_ALLOWED_SERVICE_HOSTS | extra
    if host not in allowed:
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
                raise ValueError(f"Blocked service URL host: '{host}'")
        except ValueError:
            pass
        raise ValueError(f"Service URL host '{host}' is not in the allowed microservice host list.")
    return raw


def _deny(message: str):
    import frappe

    frappe.throw(message, getattr(frappe, "PermissionError", None))


def _is_unscoped(user: str) -> bool:
    import frappe

    return user == "Administrator" or "System Manager" in set(frappe.get_roles(user))


def permitted_values(user: str, doctype: str) -> list[str]:
    """Companies or warehouses this person is limited to; empty means not limited (Frappe's own rule)."""
    import frappe

    return [str(v) for v in frappe.get_all("User Permission", filters={"user": user, "allow": doctype}, pluck="for_value")]


def permitted_companies(user: str) -> list[str] | None:
    """Companies the person may see, or None when nothing limits them. Someone limited to branches is limited to their companies."""
    import frappe

    if _is_unscoped(user):
        return None
    companies = permitted_values(user, "Company")
    if companies:
        return companies
    warehouses = permitted_values(user, "Warehouse")
    if warehouses:
        return sorted({str(c) for c in frappe.get_all("Warehouse", filters={"name": ["in", warehouses]}, pluck="company") if c})
    return None


def _people_behind_request(user: str | None) -> list[str]:
    """The signed-in account and, on a till, the person signed in there. Both have to be allowed."""
    import frappe

    if user:
        return [user]
    return list(dict.fromkeys([frappe.session.user, acting_user() or frappe.session.user]))


def till_device() -> dict[str, Any] | None:
    """The connected till this request comes from (see devices.check_till_device), or None when it isn't from a till."""
    import frappe

    device = getattr(frappe.local, "till_device", None)
    return device if isinstance(device, dict) else None


def assert_company_access(company: str | None, user: str | None = None) -> str:
    """Verify the caller is authorized to access the requested Company."""
    import frappe

    if not company:
        frappe.throw("Company is required.")
        return ""
    device = till_device()
    if device and company != device["company"]:
        _deny(f"This till belongs to {device['company']}, not to '{company}'.")
    for person in _people_behind_request(user):
        allowed = permitted_companies(person)
        if allowed is not None and company not in allowed:
            _deny(f"Access denied: You are not permitted to access company '{company}'.")
    return company


def resolve_company(company: str | None) -> str:
    """The company asked for, or the only one it can be; never "all of them" for someone who is limited."""
    import frappe

    if company:
        return assert_company_access(company)
    for person in _people_behind_request(None):
        allowed = permitted_companies(person)
        if allowed is not None:
            if len(allowed) == 1:
                return assert_company_access(allowed[0])
            frappe.throw("Company is required.")
    default = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company")
    return assert_company_access(str(default) if default else None)


def report_companies(filters: dict | None) -> tuple[str, ...]:
    """Companies a report covers: the one chosen in the filter, or every one its reader may see."""
    import frappe

    chosen = (filters or {}).get("company")
    if chosen:
        return (assert_company_access(chosen),)
    allowed = permitted_companies(frappe.session.user)
    names = allowed if allowed is not None else frappe.get_all("Company", pluck="name")
    return tuple(names) or ("",)


def assert_warehouse_access(warehouse: str | None, company: str | None = None, user: str | None = None) -> str:
    """Verify warehouse belongs to company and caller is permitted to access it."""
    import frappe

    if not warehouse:
        frappe.throw("Warehouse is required.")
        return ""
    wh_company = frappe.db.get_value("Warehouse", warehouse, "company")
    if not wh_company:
        frappe.throw(f"Warehouse '{warehouse}' was not found.")
    if company and wh_company != company:
        frappe.throw(f"Warehouse '{warehouse}' does not belong to company '{company}'.")
    assert_company_access(str(wh_company), user)
    for person in _people_behind_request(user):
        if _is_unscoped(person):
            continue
        permitted = permitted_values(person, "Warehouse")
        if permitted and warehouse not in permitted:
            _deny(f"Access denied: You are not permitted to access warehouse '{warehouse}'.")
    return warehouse


def assert_branch(person: str, company: str, branch: str | None) -> str | None:
    """The branch a screen or report covers; None is the whole company, which someone limited to branches may not see."""
    import frappe

    assert_company_access(company)
    if branch:
        return assert_warehouse_access(branch, company)
    if not _is_unscoped(person) and permitted_values(person, "Warehouse"):
        frappe.throw("Choose one of your branches.")
    return None


def assert_pos_profile(pos_profile: str | None, company: str | None = None) -> str:
    """A POS Profile that exists, belongs to the company, and is one the caller may use. Returns its warehouse."""
    import frappe

    device = till_device()
    if device and pos_profile != device["pos_profile"]:
        _deny(f"This till sells for {device['pos_profile']}, not for '{pos_profile}'.")
    row = frappe.db.get_value("POS Profile", pos_profile, ["company", "warehouse"], as_dict=True) if pos_profile else None
    if not row:
        frappe.throw(f"POS Profile {pos_profile or '(none)'} was not found.")
        return ""
    if company and row["company"] != company:
        frappe.throw(f"POS Profile '{pos_profile}' does not belong to company '{company}'.")
    return assert_warehouse_access(row["warehouse"], row["company"])


def _signing_key() -> bytes:
    """This site's own secret. Never a value written in the code, which anyone could sign with."""
    configured = os.getenv("NEXUS_PIN_TOKEN_SECRET")
    if configured:
        return configured.encode("utf-8")
    try:
        from frappe.utils.password import get_encryption_key

        return get_encryption_key().encode("utf-8")
    except (ImportError, RuntimeError, AttributeError):
        return _FALLBACK_SECRET.encode("utf-8")  # no site, as in unit tests


def pin_problem(pin: str) -> str | None:
    """Why a new PIN can't be used, or None."""
    if not (pin.isascii() and pin.isdigit() and 4 <= len(pin) <= 6):
        return "The till PIN must be 4 to 6 digits."
    steps = {int(b) - int(a) for a, b in zip(pin, pin[1:])}
    if steps in ({0}, {1}, {-1}):
        return "This till PIN is too easy to guess. Avoid repeated digits and runs like 1234."
    return None


def hash_pos_pin(pin: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()


def verify_pin_hash(pin: str, salt: str, expected_hash: str) -> bool:
    computed = hash_pos_pin(pin, salt)
    return hmac.compare_digest(computed, expected_hash)


def mask_sensitive_value(value: str | None, visible_tail: int = 4) -> str:
    """Field-level masking for National IDs and phone numbers (DP-08)."""
    raw = (value or "").strip()
    if not raw:
        return ""
    if len(raw) <= visible_tail:
        return "•" * len(raw)
    return f"{'•' * (len(raw) - visible_tail)}{raw[-visible_tail:]}"


def issue_pin_approval_token(approver_user: str, action: str, ttl_seconds: int = PIN_TOKEN_TTL_SECONDS) -> str:
    """Create an HMAC-signed short-lived approval token binding approver + action (ROLE-02)."""
    exp = int(time.time()) + ttl_seconds
    nonce = secrets.token_hex(8)
    payload = f"{approver_user}|{action}|{exp}|{nonce}"
    sig = hmac.new(_signing_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}|{sig}"


def verify_pin_approval_token(token: str, expected_approver: str, expected_action: str, now_ts: int | None = None) -> bool:
    """Verify an HMAC-signed PIN approval token is valid, unexpired, and bound to approver + action."""
    if not token or not expected_approver:
        return False
    parts = token.split("|")
    if len(parts) != 5:
        return False
    approver, action, exp_str, nonce, provided_sig = parts
    if approver != expected_approver or action != expected_action:
        return False
    try:
        exp = int(exp_str)
    except ValueError:
        return False
    current = int(time.time()) if now_ts is None else now_ts
    if current > exp:
        return False
    payload = f"{approver}|{action}|{exp_str}|{nonce}"
    expected_sig = hmac.new(_signing_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected_sig, provided_sig)


def issue_till_proof(user: str, details: str) -> str:
    """Signature saying this person's PIN approved exactly these details. The till keeps it with the sale until it syncs."""
    return hmac.new(_signing_key(), f"till_approval|{user}|{details}".encode(), hashlib.sha256).hexdigest()


def _pin_stamp(user: str, stored_hash: str) -> str:
    """Changes with the PIN. Keyed, so it can't be used to guess the PIN."""
    return hmac.new(_signing_key(), f"{user}|{stored_hash}".encode(), hashlib.sha256).hexdigest()[:16]


def issue_till_session(user: str, stored_hash: str, now_ts: int | None = None) -> str:
    """Says who signed in on the till. All tills share one ERP account, so this is what tells the server who is asking."""
    exp = (int(time.time()) if now_ts is None else now_ts) + TILL_SESSION_SECONDS
    payload = f"till_session|{user}|{_pin_stamp(user, stored_hash)}|{exp}"
    return f"{payload}|{hmac.new(_signing_key(), payload.encode(), hashlib.sha256).hexdigest()}"


def till_session_user(token: str | None, now_ts: int | None = None) -> str | None:
    """The person a till session belongs to, while they are enabled and their PIN is unchanged."""
    parts = (token or "").split("|")
    if len(parts) != 5 or parts[0] != "till_session" or not parts[3].isdigit():
        return None
    payload = "|".join(parts[:4])
    if not hmac.compare_digest(hmac.new(_signing_key(), payload.encode(), hashlib.sha256).hexdigest().encode(), parts[4].encode()):
        return None
    if (int(time.time()) if now_ts is None else now_ts) > int(parts[3]):
        return None

    import frappe
    from frappe.utils.password import get_decrypted_password

    user = parts[1]
    if not frappe.db.get_value("User", user, "enabled"):
        return None
    stored = get_decrypted_password("User", user, "pos_pin_hash", raise_exception=False)
    return user if stored and hmac.compare_digest(_pin_stamp(user, stored).encode(), parts[2].encode()) else None


def acting_user() -> str | None:
    """The person behind this request: the signed-in user or, for a till's shared account, whoever signed in there with their PIN."""
    import frappe

    user = frappe.session.user
    if user == "Administrator" or TILL_ACCOUNT_ROLE not in set(frappe.get_roles(user)):
        return user
    request = getattr(frappe.local, "request", None)
    return till_session_user(request.headers.get(TILL_SESSION_HEADER)) if request else None


def require_role(roles: tuple[str, ...] | list[str] | set[str]) -> str:
    """Like frappe.only_for, but on a till it is the signed-in person who needs the role, not the shared account."""
    import frappe

    user = acting_user()
    if not user:
        _deny("Sign in on the till again, with internet, to use this.")
        return ""
    if user == "Administrator" or set(frappe.get_roles(user)) & (set(roles) | {"System Manager"}):
        return user
    _deny(f"Not permitted. This needs one of these roles: {', '.join(sorted(roles))}.")
    return ""


def require_till_or(roles: tuple[str, ...]) -> str:
    """For what a till needs before anyone has signed in on it (its settings, its queue); anyone else needs a role."""
    import frappe

    user = frappe.session.user
    return user if TILL_ACCOUNT_ROLE in set(frappe.get_roles(user)) else require_role(roles)


def discount_limit(user: str | None) -> float:
    """The highest discount in percent this person may give on their own."""
    import frappe

    limit = frappe.db.get_value("User", user, "max_cashier_discount_pct") if user else None
    return float(limit) if isinstance(limit, (int, float, str)) and str(limit).strip() else DEFAULT_DISCOUNT_LIMIT


def needs_second_person(details: str | None, requester: str) -> bool:
    """Whether what is being approved on a till is one of SECOND_PERSON_ACTIONS: money back, or more discount than the requester may give."""
    try:
        asked = json.loads(details or "")
        if not isinstance(asked, dict) or asked.get("type") != "sale":
            return False
        lines = [(float(i[2] or 0), float(i[4] or 0)) for i in asked.get("items") or []]
    except (ValueError, TypeError, IndexError, KeyError):
        return False  # it will not match what is recorded, so it proves nothing (see approval_problem)
    limit = discount_limit(requester)
    return any(qty < 0 or discount > limit for qty, discount in lines)


def _plain(value):
    """Numbers from the till and from here compare equal whether written 2, 2.0 or 2.00001."""
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return round(float(value), 3) if isinstance(value, (int, float)) else (value or None)


def approval_problem(user: str | None, approval: dict | None, expected: dict) -> str | None:
    """Why an approval sent by a till isn't proven, or None. `expected` is what is really being recorded."""
    details, proof = (approval or {}).get("details"), (approval or {}).get("proof")
    if not details or not proof:
        return "The PIN was checked on the till without internet, so there is no proof of it."
    if not hmac.compare_digest(issue_till_proof(user or "", str(details)).encode(), str(proof).encode()):
        return "The proof of the PIN check is not genuine."
    try:
        approved = json.loads(details)
    except ValueError:
        return "What was approved can't be read."
    if _plain(approved) != _plain(expected):
        return "What was recorded is not what was approved."
    return None


@contextmanager
def till_approval(user: str | None, approval: dict | None, expected: dict, require_proof: bool = False, requester: str | None = None):
    """While a till's work is recorded. Set require_proof=True for actions that must not bypass online PIN proof."""
    import frappe

    problem = approval_problem(user, approval, expected)
    if require_proof and problem:
        frappe.throw(f"Cryptographically verified PIN approval is required: {problem}")
    state = {"user": user, "problem": problem, "used": False, "requester": requester}
    frappe.flags.till_approval = state
    try:
        yield state
    finally:
        frappe.flags.till_approval = None


def flag_for_review(kind: str, till_id: str, reason: str, reference_doctype: str, reference_name: str, payload: dict):
    """Something from a till that a manager should look at."""
    import frappe
    from nexus_pharmacy.api.notifications import send_role_notification

    exc = frappe.get_doc(
        {
            "doctype": "POS Sync Exception", "offline_client_id": till_id, "exception_type": kind, "reason": reason,
            "reference_doctype": reference_doctype, "reference_name": reference_name, "status": "Open",
            "payload_json": json.dumps(payload, default=str),
        }
    )
    exc.insert(ignore_permissions=True)
    send_role_notification(
        event_type="sync_conflict_alert", subject=f"{kind}: {reference_name}", message=reason,
        reference_doctype="POS Sync Exception", reference_name=exc.name or "", company=payload.get("company"),
    )


def flag_unproven(state: dict, till_id: str, reference_doctype: str, reference_name: str, payload: dict):
    if state["used"] and state["problem"]:
        flag_for_review("Approval Not Proven", till_id, f"Approved by {state['user']}. {state['problem']}", reference_doctype, reference_name, payload)


def hash_user_pin_before_save(doc, method=None):
    """User.before_save hook: ensure raw PINs entered in Desk are PBKDF2-hashed before storage (ROLE-02)."""
    raw_pin = doc.get("pos_pin_hash")
    if not raw_pin or not isinstance(raw_pin, str):
        return
    # Already a 64-char hex PBKDF2 digest or masked placeholder
    if raw_pin.startswith("*") or (len(raw_pin) == 64 and all(c in "0123456789abcdef" for c in raw_pin.lower())):
        return
    problem = pin_problem(raw_pin.strip())
    if problem:
        import frappe

        frappe.throw(problem)
    user_key = doc.name or doc.get("email") or "user"
    doc.pos_pin_hash = hash_pos_pin(raw_pin.strip(), str(user_key))


PHARMACY_PERMISSION_CATALOG: list[str] = [
    "sale.discount.above_limit",
    "sale.price.override",
    "sale.void.post_payment",
    "rx.controlled.dispense",
    "stock.adjustment.approve",
    "stock.quarantine.release",
    "customer.phi.view",
    "cost.view",
    "tax.settings.manage",
    "ai.analytics.view",
]


def parse_flag_set(raw_val: Any) -> set[str]:
    if isinstance(raw_val, (list, set, tuple)):
        return {str(f).strip() for f in raw_val if str(f).strip()}
    raw = raw_val if isinstance(raw_val, str) and raw_val else "[]"
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return {str(f).strip() for f in parsed if str(f).strip()}
    except json.JSONDecodeError:
        pass
    return {f.strip() for f in raw.split(",") if f.strip()}


def has_permission_flag(user: str, flag: str) -> bool:
    """Check named permission flag across user's Roles and per-User overrides (ROLE-01)."""
    import frappe

    roles = set(frappe.get_roles(user))
    if "System Manager" in roles or "Pharmacy Owner" in roles:
        return True

    user_flags = parse_flag_set(frappe.db.get_value("User", user, "pharmacy_permission_flags"))
    if flag in user_flags:
        return True

    if roles:
        for role_name in roles:
            r_flags = parse_flag_set(frappe.db.get_value("Role", role_name, "pharmacy_permission_flags"))
            if flag in r_flags:
                return True
    return False


def clone_pharmacy_role(source_role: str, new_role_name: str, permission_flags: str | list[str]) -> dict:
    """Clone an existing pharmacy Role with a custom set of named permission flags (ROLE-01)."""
    import frappe

    frappe.only_for(["System Manager", "Pharmacy Owner"])
    flags = sorted(parse_flag_set(permission_flags))
    unknown = set(flags) - set(PHARMACY_PERMISSION_CATALOG)
    if unknown:
        frappe.throw(f"Unknown permissions: {', '.join(sorted(unknown))}.")
    if not frappe.db.exists("Role", source_role):
        frappe.throw(f"Source role '{source_role}' does not exist.")
    if frappe.db.exists("Role", new_role_name):
        frappe.throw(f"Role '{new_role_name}' already exists.")
    doc = frappe.get_doc(
        {
            "doctype": "Role",
            "role_name": new_role_name,
            "desk_access": 1,
            "pharmacy_permission_flags": json.dumps(flags),
        }
    )
    doc.insert(ignore_permissions=True)
    log_audit_event(
        action="role_cloned",
        reference_doctype="Role",
        reference_name=doc.name or new_role_name,
        after_data={"source_role": source_role, "flags": flags},
    )
    return {"role": doc.name or new_role_name, "flags": flags}


def assert_phi_access(user: str | None = None):
    """Enforce ROLE-03: Patient health data visible only to Pharmacist, Branch Manager, Owner."""
    import frappe

    target_user = user or acting_user()
    roles = set(frappe.get_roles(target_user)) if target_user else set()
    if target_user != "Administrator" and not roles.intersection(PHI_ALLOWED_ROLES):
        _deny("Access denied: Patient health data is restricted to Pharmacist, Branch Manager, and Owner roles.")


def _try_pin(user: str, pin: str) -> int | None:
    """None when the PIN is right, otherwise the tries left; -1 when locked."""
    import frappe
    from frappe.utils.password import get_decrypted_password

    # PINs are short, so guessing has to be slow. Counted before checking, so parallel guesses can't slip through.
    cache = frappe.cache()
    key = cache.make_key(f"pin_failures:{user}")
    tries = int(cast(Any, cache.incr(key)) or 0)
    if tries <= MAX_PIN_FAILURES:
        cache.expire(key, PIN_LOCK_SECONDS)
    else:
        return -1
    stored = get_decrypted_password("User", user, "pos_pin_hash", raise_exception=False)
    if stored and verify_pin_hash(pin, user, stored):
        cache.delete(key)
        return None
    return MAX_PIN_FAILURES - tries


def get_till_staff() -> dict:
    """People who may use the till: enabled, with a till role and a PIN. No PIN or hash is ever sent."""
    import frappe
    from frappe.utils.password import get_decrypted_password

    frappe.only_for(list(TILL_CALLERS))
    roles: dict[str, set[str]] = {}
    for r in cast(list[dict[str, Any]], frappe.get_all("Has Role", {"parenttype": "User", "role": ["in", list(TILL_ROLES)]}, ["parent", "role"])):
        roles.setdefault(str(r["parent"]), set()).add(str(r["role"]))
    staff = []
    for u in cast(list[dict[str, Any]], frappe.get_all("User", {"name": ["in", list(roles) or [""]], "enabled": 1}, ["name", "full_name", "max_cashier_discount_pct"], order_by="full_name")):
        u_name = str(u["name"])
        u_full = str(u.get("full_name") or u_name)
        stored = get_decrypted_password("User", u_name, "pos_pin_hash", raise_exception=False)
        if not stored:
            continue
        mine = roles[u_name]
        approver = bool(mine & APPROVER_ROLES)
        staff.append(
            {
                "user": u_name,
                "full_name": u_full,
                "role": "pharmacist" if "Pharmacist" in mine else "manager" if approver else "cashier",
                "can_approve": approver,
                "can_self_approve": "Pharmacy Owner" in mine,
                "max_discount_pct": DEFAULT_DISCOUNT_LIMIT if u.get("max_cashier_discount_pct") is None else float(u["max_cashier_discount_pct"]),
                "can_view_phi": bool(mine & PHI_ALLOWED_ROLES),
                "can_view_cost": approver or has_permission_flag(u_name, "cost.view"),
                "pin_stamp": _pin_stamp(u_name, stored),  # a till forgets the old PIN when this changes
            }
        )
    return {"staff": staff}


def check_till_pin(user: str, pin: str, purpose: str = "sign_in", details: str | None = None) -> dict:
    """Check a PIN typed on the till. Wrong PINs are an answer, not an error, so the count and audit entry are kept."""
    import frappe
    from frappe.utils.password import get_decrypted_password

    frappe.only_for(list(TILL_CALLERS))
    if purpose not in ("sign_in", "approve"):
        frappe.throw("Unknown purpose.")
    if details and len(details) > 100_000:
        frappe.throw("Too much to approve at once.")
    roles = set(frappe.get_roles(user)) if frappe.db.get_value("User", user, "enabled") else set()
    if not roles & (APPROVER_ROLES if purpose == "approve" else TILL_ROLES):
        return {"ok": False, "reason": "not_allowed"}
    if purpose == "approve" and user == acting_user() and "Pharmacy Owner" not in roles and needs_second_person(details, user):
        return {"ok": False, "reason": "second_person"}
    left = _try_pin(user, pin)
    log_audit_event(action=f"till_{purpose}" if left is None else f"till_{purpose}_failed", reference_doctype="User", reference_name=user,
                    after_data={"details": details} if details else None)
    if left is None:
        if purpose == "approve":
            return {"ok": True, "proof": issue_till_proof(user, details)} if details else {"ok": True}
        stored = get_decrypted_password("User", user, "pos_pin_hash", raise_exception=False)
        return {"ok": True, "session": issue_till_session(user, str(stored or ""))}
    return {"ok": False, "reason": "locked" if left <= 0 else "wrong", "attempts_left": max(0, left)}


def verify_second_user_pin(
    approver_user: str,
    pin: str,
    action: str,
    reference_doctype: str = "",
    reference_name: str = "",
) -> dict:
    """Whitelisted API verifying a second user's PIN and returning a signed approval token (ROLE-02)."""
    import frappe

    if not approver_user or not pin:
        frappe.throw("Approver user and PIN are required.")

    # On a till the signed-in person is not the account that sends the request, so they are checked too.
    requester = acting_user()
    itself = approver_user == frappe.session.user or (approver_user == requester and action in SECOND_PERSON_ACTIONS)
    if itself and "Pharmacy Owner" not in frappe.get_roles(approver_user):
        frappe.throw("A second authorized user must approve this sensitive action.")

    approver_roles = set(frappe.get_roles(approver_user))
    if not approver_roles.intersection(APPROVER_ROLES):
        frappe.throw("Selected user does not have approval privileges.")

    left = _try_pin(approver_user, pin)
    if left == -1:
        frappe.throw("Too many wrong PINs. Try again in 10 minutes.")
    if left is not None:
        log_audit_event(
            action=f"pin_approval_failed:{action}",
            reference_doctype=reference_doctype,
            reference_name=reference_name,
            after_data={"approver": approver_user, "requested_by": frappe.session.user},
        )
        frappe.db.commit()  # the error below rolls back, which would lose this audit entry
        frappe.throw("Invalid approval PIN.")

    approval_token = issue_pin_approval_token(approver_user, action)
    frappe.cache().set_value(f"pin_approval:{approver_user}:{action}:{frappe.session.user}", approval_token, expires_in_sec=PIN_TOKEN_TTL_SECONDS)

    log_audit_event(
        action=f"pin_approved:{action}",
        reference_doctype=reference_doctype,
        reference_name=reference_name,
        after_data={"approver": approver_user, "requested_by": frappe.session.user},
    )
    return {"approved": True, "approver": approver_user, "action": action, "approval_token": approval_token}


def _consume_approval(token: str):
    """Each PIN approval works once. The counter is atomic, so two requests at the same moment can't both use it."""
    import frappe

    cache = frappe.cache()
    key = cache.make_key(f"pin_approval_used:{token.split('|')[3]}")
    uses = int(cast(Any, cache.incr(key)) or 0)
    cache.expire(key, PIN_TOKEN_TTL_SECONDS * 2)
    if uses != 1:
        frappe.throw("PIN approval token has already been used.")


def assert_valid_pin_approval(approver_user: str | None, action: str, approval_token: str | None = None, consume: bool = True):
    """The approver must hold the role, and be shown to have approved: by the till's check, by being signed in here, or by a recent single-use PIN.

    consume=False only checks the approval, for a draft that is not final yet.
    """
    import frappe

    if not approver_user:
        frappe.throw(f"Second-user Pharmacist/Manager PIN approval is required for {action}.")
        return
    roles = set(frappe.get_roles(approver_user))
    if not roles.intersection(APPROVER_ROLES):
        frappe.throw(f"User {approver_user} does not hold approval privileges for {action}.")
    if approval_token:
        if not verify_pin_approval_token(approval_token, approver_user, action):
            frappe.throw("Invalid or expired PIN approval token.")
        _consume_approval(approval_token)
        return
    till = frappe.flags.get("till_approval")
    if till and till["user"] == approver_user:
        till["used"] = True
        # The goods or money have already changed hands, so it is recorded, and a manager is told.
        if action in SECOND_PERSON_ACTIONS and till.get("requester") == approver_user and "Pharmacy Owner" not in roles:
            till["problem"] = "They approved their own work; someone else should have."
        return
    if approver_user == frappe.session.user and roles.intersection({"System Manager", "Pharmacy Owner"}):
        return
    # One document can need the same approval on several lines: ask for it once per request.
    seen = frappe.flags.get("pin_approvals")
    seen = seen if isinstance(seen, set) else set()
    if (approver_user, action) in seen:
        return
    cache_key = f"pin_approval:{approver_user}:{action}:{frappe.session.user}"
    cached = frappe.cache().get_value(cache_key)
    if not cached or not verify_pin_approval_token(str(cached), approver_user, action):
        frappe.throw(f"{approver_user} has not approved this with their PIN. They can also sign in and do it themselves.")
    if not consume:
        return
    _consume_approval(str(cached))
    frappe.cache().delete_value(cache_key)
    frappe.flags.pin_approvals = seen | {(approver_user, action)}


def log_audit_event(
    action: str,
    reference_doctype: str = "",
    reference_name: str = "",
    before_data: dict | None = None,
    after_data: dict | None = None,
    device_id: str = "",
):
    """Append an immutable entry to Pharmacy Audit Log (NFR-09)."""
    import frappe

    ip_address = getattr(frappe.local, "request_ip", "") or ""
    doc = frappe.get_doc(
        {
            "doctype": "Pharmacy Audit Log",
            "user": acting_user() or frappe.session.user,
            "action": action,
            "reference_doctype": reference_doctype,
            "reference_name": reference_name,
            "before_json": json.dumps(before_data or {}, default=str),
            "after_json": json.dumps(after_data or {}, default=str),
            "device_id": device_id,
            "ip_address": ip_address,
        }
    )
    doc.insert(ignore_permissions=True)


def assign_user_branch_scope(user: str, warehouses: str | list[str]) -> dict:
    """Assign branch-scoped Warehouse User Permissions for a user (ROLE-01)."""
    import frappe

    frappe.only_for(["System Manager", "Pharmacy Owner"])
    wh_list = json.loads(warehouses) if isinstance(warehouses, str) else list(warehouses or [])
    created = []
    for wh in wh_list:
        if not wh:
            continue
        if not frappe.db.exists("User Permission", {"user": user, "allow": "Warehouse", "for_value": wh}):
            frappe.get_doc(
                {"doctype": "User Permission", "user": user, "allow": "Warehouse", "for_value": wh}
            ).insert(ignore_permissions=True)
            created.append(wh)
    log_audit_event(
        action="user_branch_scope_updated",
        reference_doctype="User",
        reference_name=user,
        after_data={"warehouses": wh_list, "created": created},
    )
    return {"user": user, "warehouses": wh_list, "created": created}


TWO_FACTOR_ROLES = ("System Manager", "Pharmacy Owner", "Branch Manager")


def require_two_factor() -> dict[str, list[str]]:
    """Owners, managers and administrators sign in with a code from their phone as well (NFR-08). Emails must work: the QR code is mailed."""
    import frappe

    frappe.only_for(["System Manager", "Pharmacy Owner"])
    if not frappe.db.exists("Email Account", {"enable_outgoing": 1, "default_outgoing": 1}):
        frappe.throw("Set up outgoing email first. Without it nobody gets the QR code, and everyone would be locked out.")
    settings = frappe.get_single("System Settings")
    settings.update({"enable_two_factor_auth": 1, "two_factor_method": "OTP App"})
    settings.save(ignore_permissions=True)
    frappe.db.set_value("Role", "All", "two_factor_auth", 0)  # Frappe switches it on for everybody, cashiers included
    for role in TWO_FACTOR_ROLES:
        frappe.db.set_value("Role", role, "two_factor_auth", 1)
    log_audit_event(action="two_factor_required", reference_doctype="System Settings", reference_name="System Settings", after_data={"roles": TWO_FACTOR_ROLES})
    return {"roles": list(TWO_FACTOR_ROLES)}


def configure_sso_provider(provider: str, client_id: str, client_secret: str) -> dict:
    """Whitelisted SSO setup wrapper for Google / Microsoft OAuth2 (ROLE-05)."""
    import frappe
    from nexus_pharmacy.setup.install import configure_enterprise_sso

    frappe.only_for(["System Manager", "Pharmacy Owner"])
    result = configure_enterprise_sso(provider=provider, client_id=client_id, client_secret=client_secret)
    log_audit_event(
        action="sso_provider_configured",
        reference_doctype="Social Login Key",
        reference_name=result.get("name") or provider,
        after_data={"provider": result.get("provider"), "enabled": True},
    )
    return result


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        verify_second_user_pin = frappe.whitelist(methods=["POST"])(verify_second_user_pin)
        get_till_staff = frappe.whitelist(methods=["POST"])(get_till_staff)
        check_till_pin = frappe.whitelist(methods=["POST"])(check_till_pin)
        clone_pharmacy_role = frappe.whitelist(methods=["POST"])(clone_pharmacy_role)
        assign_user_branch_scope = frappe.whitelist(methods=["POST"])(assign_user_branch_scope)
        require_two_factor = frappe.whitelist(methods=["POST"])(require_two_factor)
        configure_sso_provider = frappe.whitelist(methods=["POST"])(configure_sso_provider)
except ImportError:
    pass
