"""Build a GSTR-1 style sales register, HSN summary and CA checks from plain invoice data.

Input is plain dicts, so it works with any database or framework.

Invoice dict::

    {
      "invoice_no": "INV-001", "invoice_date": "2026-11-02",
      "customer": "Asha Traders", "gstin": "27AAAAA0000A1Z2",   # gstin optional (B2C if empty)
      "place_of_supply": "Maharashtra",                        # state name; defaults to seller state
      "amount_paid": 1180.0, "status": "paid",                 # optional
      "lines": [{"name": "Wardrobe", "hsn": "9403", "qty": 1, "gst_pct": 18, "amount": 1180.0}],
    }

Payment dict (optional)::

    {"receipt_no": "R-1", "date": "2026-11-01", "invoice_no": "INV-001", "customer": "Asha Traders",
     "method": "upi", "reference": "UTR123", "amount": 500.0, "advance": True}
"""
from typing import Iterable, Optional

from .gstin import GSTINError, validate
from .states import STATE_CODES
from .tax import split


def _r(x) -> float:
    return round(float(x or 0) + 0.0, 2)


def build_register(invoices: Iterable[dict], seller_state: str, payments: Optional[Iterable[dict]] = None,
                   refunds: Optional[Iterable[dict]] = None, inclusive: bool = True,
                   period: Optional[tuple] = None) -> dict:
    """Return {"summary", "invoices", "lines", "hsn", "payments", "refunds", "checks"}.

    ``invoices`` rows in the result are one per invoice per GST rate (the GSTR-1 shape).
    ``inclusive`` says whether line amounts include GST.
    """
    rows, lines, hsn, checks = [], [], {}, []
    for inv in invoices:
        no = inv["invoice_no"]
        gstin = (inv.get("gstin") or "").strip()
        pos = inv.get("place_of_supply") or seller_state
        if gstin:
            try:
                gstin = validate(gstin)
                gst_state = STATE_CODES[gstin[:2]]
                if gst_state.lower() != pos.lower():
                    checks.append(("GSTIN state differs from place of supply", no,
                                   f"GSTIN {gstin} is in {gst_state}, place of supply is {pos}"))
            except GSTINError as e:
                checks.append(("Invalid customer GSTIN", no, str(e)))
        b2b = bool(gstin)
        by_rate = {}
        for ln in inv.get("lines", []):
            t = split(ln["amount"], ln["gst_pct"], seller_state, pos, inclusive=inclusive).as_dict()
            r = by_rate.setdefault(ln["gst_pct"], {"taxable": 0, "cgst": 0, "sgst": 0, "igst": 0, "total": 0})
            for k in r:
                r[k] += t[k]
            lines.append({"invoice_no": no, "invoice_date": inv.get("invoice_date", ""), "item": ln.get("name", ""),
                          "hsn": ln.get("hsn") or "", "qty": ln.get("qty", 1), "gst_pct": ln["gst_pct"], **t})
            key = (ln.get("hsn") or "MISSING", ln["gst_pct"])
            h = hsn.setdefault(key, {"hsn": key[0], "gst_pct": key[1], "lines": 0, "qty": 0,
                                     "taxable": 0, "cgst": 0, "sgst": 0, "igst": 0, "total": 0})
            h["lines"] += 1
            h["qty"] += float(ln.get("qty", 1) or 0)
            for k in ("taxable", "cgst", "sgst", "igst", "total"):
                h[k] += t[k]
            if not ln.get("hsn"):
                checks.append(("HSN missing", no, f"'{ln.get('name', '')}' has no HSN/SAC code"))
        line_sum = sum(r["total"] for r in by_rate.values())
        value = _r(inv.get("invoice_value", line_sum))
        round_off = _r(value - line_sum)
        top = max(by_rate) if by_rate else None
        for rate, r in sorted(by_rate.items()):
            rows.append({"invoice_no": no, "invoice_date": inv.get("invoice_date", ""), "type": "B2B" if b2b else "B2C",
                         "customer": inv.get("customer", ""), "gstin": gstin, "place_of_supply": pos, "gst_pct": rate,
                         **{k: _r(v) for k, v in r.items()}, "round_off": round_off if rate == top else 0.0,
                         "invoice_value": value, "paid_so_far": _r(inv.get("amount_paid", 0)),
                         "status": inv.get("status", "")})
        if "amount_paid" in inv and _r(inv["amount_paid"]) < value - 1:
            checks.append(("Invoice not fully paid", no, f"Paid {round(inv['amount_paid'])} of {round(value)}"))

    pays = [dict(p) for p in (payments or [])]
    for p in pays:
        p["amount"] = _r(p.get("amount"))
        if p.get("advance"):
            checks.append(("Advance received before tax invoice", p.get("invoice_no") or p.get("receipt_no", ""),
                           f"Rs {round(p['amount'])} on {p.get('date', '')}: check GST on advances"))
    refs = [dict(r) for r in (refunds or [])]
    for r in refs:
        if r.get("invoice_no"):
            checks.append(("Cancelled after tax invoice", r["invoice_no"], "A credit note may be needed"))

    def tot(items, k):
        return _r(sum(i.get(k, 0) for i in items))

    summary = {
        "from": period[0] if period else "", "to": period[1] if period else "",
        "invoices": len({i["invoice_no"] for i in rows}),
        "b2b": len({i["invoice_no"] for i in rows if i["type"] == "B2B"}),
        "taxable": tot(rows, "taxable"), "cgst": tot(rows, "cgst"), "sgst": tot(rows, "sgst"), "igst": tot(rows, "igst"),
        "invoice_value": _r(sum({i["invoice_no"]: i["invoice_value"] for i in rows}.values())),
        "payments": len(pays), "received": tot(pays, "amount"),
        "advances": _r(sum(p["amount"] for p in pays if p.get("advance"))),
        "refunds": len(refs), "checks": len(checks),
    }
    hsn_rows = [{**v, **{k: _r(v[k]) for k in ("taxable", "cgst", "sgst", "igst", "total")}}
                for v in sorted(hsn.values(), key=lambda x: (x["hsn"], x["gst_pct"]))]
    return {"summary": summary, "invoices": rows, "lines": lines, "hsn": hsn_rows, "payments": pays,
            "refunds": refs, "checks": [{"check": c[0], "document": c[1], "detail": c[2]} for c in checks]}
