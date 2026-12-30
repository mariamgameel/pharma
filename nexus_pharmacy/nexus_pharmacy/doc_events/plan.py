"""What each plan includes (SRS section 13). Only something new is refused: what a pharmacy already has keeps working."""

from __future__ import annotations

# Shops, tills per shop, people. None: no limit.
LIMITS: dict[str, tuple[int | None, int | None, int | None]] = {"Basic": (1, 2, 3), "Pro": (None, 4, None), "Enterprise": (None, None, None)}


def over_limit(plan: str | None, what: int, already: int) -> int | None:
    """The plan's limit when one more would pass it, else None. `what` is the position in LIMITS."""
    limit = LIMITS.get(str(plan or ""), (None, None, None))[what]
    return limit if limit is not None and already >= limit else None


def _refuse(company: str, what: int, already: int, things: str) -> None:
    import frappe

    plan = frappe.db.get_value("Company", company, "subscription_plan")
    limit = over_limit(plan, what, already)
    if limit is not None:
        frappe.throw(f"The {plan} plan includes {limit} {things}. Change the plan on the company to add more.")


def check_till(doc, method=None) -> None:
    """POS Profile validate: a new till, in this shop or as the first one of another shop."""
    import frappe

    if doc.get("disabled") or not doc.get("company") or not doc.get("warehouse"):
        return
    before = doc.get_doc_before_save()
    if before and not before.get("disabled") and before.get("warehouse") == doc.warehouse:
        return
    others = frappe.get_all("POS Profile", filters={"company": doc.company, "disabled": 0, "name": ["!=", doc.name or ""]}, pluck="warehouse")
    _refuse(doc.company, 1, others.count(doc.warehouse), "tills in each shop")
    if doc.warehouse not in others:
        _refuse(doc.company, 0, len(set(others)), "shop")


def check_person(doc, method=None) -> None:
    """User Permission before_insert: one more person for a company."""
    import frappe

    if doc.get("allow") != "Company":
        return
    people = set(frappe.get_all("User Permission", filters={"allow": "Company", "for_value": doc.for_value}, pluck="user")) - {doc.user}
    _refuse(doc.for_value, 2, len(people), "people")
