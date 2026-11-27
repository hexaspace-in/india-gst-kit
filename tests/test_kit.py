import pytest

from india_gst import GSTINError, build_register, check_digit, is_valid, pan_of, split, state_code, state_of, validate

GOOD = "27AAPFU0939F1ZV"  # sample GSTIN from the public GST documentation (Maharashtra)


def test_valid_gstin():
    assert is_valid(GOOD)
    assert validate(" 27aapfu0939f1zv ") == GOOD
    assert state_of(GOOD) == "Maharashtra"
    assert pan_of(GOOD) == "AAPFU0939F"


def test_bad_check_digit():
    bad = GOOD[:14] + ("A" if GOOD[14] != "A" else "B")
    assert not is_valid(bad)
    with pytest.raises(GSTINError):
        validate(bad)


def test_check_digit_roundtrip():
    assert check_digit(GOOD[:14]) == GOOD[14]


def test_state_mismatch():
    with pytest.raises(GSTINError):
        validate(GOOD, state="Gujarat")
    assert validate(GOOD, state="maharashtra") == GOOD


def test_state_code():
    assert state_code("Gujarat") == "24"


def test_split_intra_state_inclusive():
    t = split(1180, 18, "Gujarat", "Gujarat")
    assert (t.taxable, t.cgst, t.sgst, t.igst, t.total) == (1000.0, 90.0, 90.0, 0.0, 1180.0)


def test_split_inter_state_exclusive():
    t = split(1000, 12, "Gujarat", "Maharashtra", inclusive=False)
    assert (t.taxable, t.igst, t.cgst, t.total) == (1000.0, 120.0, 0.0, 1120.0)


def test_register():
    invoices = [
        {"invoice_no": "INV-1", "invoice_date": "2026-11-02", "customer": "Sample Buyer LLP", "gstin": GOOD,
         "place_of_supply": "Maharashtra", "amount_paid": 500,
         "lines": [{"name": "Wardrobe", "hsn": "9403", "qty": 1, "gst_pct": 18, "amount": 1180},
                   {"name": "Fitting", "hsn": "", "qty": 1, "gst_pct": 12, "amount": 112}]},
        {"invoice_no": "INV-2", "invoice_date": "2026-11-03", "customer": "Walk-in",
         "lines": [{"name": "Lamp", "hsn": "9405", "qty": 2, "gst_pct": 18, "amount": 590}]},
    ]
    payments = [{"receipt_no": "R-1", "date": "2026-11-01", "invoice_no": "INV-1", "amount": 500, "advance": True}]
    reg = build_register(invoices, seller_state="Gujarat", payments=payments, period=("2026-11-01", "2026-11-30"))
    s = reg["summary"]
    assert s["invoices"] == 2 and s["b2b"] == 1
    assert s["igst"] == 192.0 and s["cgst"] == 45.0
    assert s["invoice_value"] == 1882.0
    kinds = {c["check"] for c in reg["checks"]}
    assert {"HSN missing", "Invoice not fully paid", "Advance received before tax invoice"} <= kinds
    assert any(h["hsn"] == "MISSING" for h in reg["hsn"])


def test_excel():
    pytest.importorskip("openpyxl")
    from india_gst.excel import to_xlsx
    reg = build_register([{"invoice_no": "A", "lines": [{"name": "x", "hsn": "1", "gst_pct": 5, "amount": 105}]}], "Gujarat")
    data = to_xlsx(reg, seller_name="Example Co")
    assert data[:2] == b"PK"


def test_pan_rules_match_python_stdnum():
    from india_gst import holder_type
    assert holder_type(GOOD) == "Firm / LLP"
    for bad_pan in ("27AAPXU0939F1Z", "27AAPFU0000F1Z"):      # unknown holder type; serial 0000
        g = bad_pan + check_digit(bad_pan)
        assert not is_valid(g)
