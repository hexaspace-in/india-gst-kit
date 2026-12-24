import random
from datetime import date
from decimal import Decimal
from xml.etree import ElementTree as ET

import pytest

from india_gst import build_register, check_digit
from india_gst.tally import TallyExportError, to_tally_ledgers_xml, to_tally_xml

GOOD = "27AAPFU0939F1ZV"  # sample GSTIN from the public GST documentation (Maharashtra)
RATED = {"sales": "Sales {rate}%", "cgst": "Output CGST {half}%", "sgst": "Output SGST {half}%", "igst": "Output IGST {rate}%"}


def invoice(no="INV-1", amount=1180, gst_pct=18, **extra):
    return {"invoice_no": no, "invoice_date": "2026-11-02", "customer": "Sample Buyer LLP",
            "lines": [{"name": "Wardrobe", "hsn": "9403", "gst_pct": gst_pct, "amount": amount}], **extra}


def register(*invoices, **kw):
    return build_register(invoices, seller_state="Gujarat", **kw)


def vouchers(xml):
    return list(ET.fromstring(xml).iter("VOUCHER"))


def entries(voucher):
    return {e.findtext("LEDGERNAME"): Decimal(e.findtext("AMOUNT")) for e in voucher.findall("LEDGERENTRIES.LIST")}


def ledgers(xml):
    return {x.get("NAME"): x for x in ET.fromstring(xml).iter("LEDGER")}


def test_same_state_invoice_with_ledger_name_per_rate():
    v, = vouchers(to_tally_xml(register(invoice()), ledgers=RATED))
    assert entries(v) == {"Sample Buyer LLP": -1180, "Sales 18%": 1000, "Output CGST 9%": 90, "Output SGST 9%": 90}
    assert (v.findtext("DATE"), v.findtext("VOUCHERTYPENAME"), v.findtext("VOUCHERNUMBER")) == ("20261102", "Sales", "INV-1")
    assert [e.findtext("ISDEEMEDPOSITIVE") for e in v.findall("LEDGERENTRIES.LIST")] == ["Yes", "No", "No", "No"]
    assert v.findtext(".//BILLALLOCATIONS.LIST/NAME") == "INV-1"


def test_other_state_invoice_uses_igst_and_party_gstin():
    v, = vouchers(to_tally_xml(register(invoice(gstin=GOOD, place_of_supply="Maharashtra"))))
    assert entries(v) == {"Sample Buyer LLP": -1180, "Sales": 1000, "Output IGST": 180}
    assert (v.findtext("PARTYGSTIN"), v.findtext("PLACEOFSUPPLY")) == (GOOD, "Maharashtra")


def test_half_rates_and_several_rates_in_one_invoice():
    inv = invoice(invoice_value=2230)
    inv["lines"] += [{"name": "Rice", "hsn": "1006", "gst_pct": 5, "amount": 1050}]
    v, = vouchers(to_tally_xml(register(inv), ledgers=RATED))
    assert entries(v) == {"Sample Buyer LLP": -2230, "Sales 5%": 1000, "Output CGST 2.5%": 25, "Output SGST 2.5%": 25,
                          "Sales 18%": 1000, "Output CGST 9%": 90, "Output SGST 9%": 90}


@pytest.mark.parametrize("value, round_off", [(1181, 1), (1179.5, Decimal("-0.5"))])
def test_round_off_can_go_either_way(value, round_off):
    e = entries(vouchers(to_tally_xml(register(invoice(invoice_value=value))))[0])
    assert e["Round Off"] == round_off and sum(e.values()) == 0


def test_every_voucher_balances_and_totals_match_the_register():
    rnd = random.Random(7)
    invs = [{"invoice_no": f"INV-{i}", "invoice_date": date(2026, 11, 1 + i % 28), "customer": f"Buyer {i % 40}",
             "place_of_supply": rnd.choice(["Gujarat", "Kerala"]),
             "lines": [{"name": "x", "hsn": "1", "gst_pct": rnd.choice([0, 0.25, 3, 5, 12, 18, 28, 40]),
                        "amount": rnd.randint(1, 900000) / 100} for _ in range(rnd.randint(1, 9))]} for i in range(400)]
    reg = register(*invs, inclusive=False)
    out = [entries(v) for v in vouchers(to_tally_xml(reg))]
    assert len(out) == 400 and all(sum(e.values()) == 0 for e in out)
    s = reg["summary"]
    for name, key in (("Sales", "taxable"), ("Output CGST", "cgst"), ("Output SGST", "sgst"), ("Output IGST", "igst")):
        assert sum(e.get(name, 0) for e in out) == Decimal(str(s[key]))
    assert -sum(e[n] for e in out for n in e if n.startswith("Buyer")) == Decimal(str(s["invoice_value"]))


def test_ledgers_file_has_every_ledger_the_vouchers_use():
    reg = register(invoice(invoice_value=1181), invoice("INV-2", gstin=GOOD, customer="A & B <Traders>", place_of_supply="Maharashtra"))
    made = ledgers(to_tally_ledgers_xml(reg, ledgers=RATED))
    assert set(made) == {n for v in vouchers(to_tally_xml(reg, ledgers=RATED)) for n in entries(v)}
    parents = {n: x.findtext("PARENT") for n, x in made.items()}
    assert parents["A & B <Traders>"] == "Sundry Debtors" and parents["Sales 18%"] == "Sales Accounts"
    assert made["Output IGST 18%"].findtext("GSTDUTYHEAD") == "Integrated Tax"
    assert made["A & B <Traders>"].findtext("LEDGSTREGDETAILS.LIST/GSTIN") == GOOD


def test_party_ledger_keeps_the_gstin_state_when_goods_go_elsewhere():
    reg = register(invoice(gstin=GOOD, place_of_supply="Jammu and Kashmir"))
    assert ledgers(to_tally_ledgers_xml(reg))["Sample Buyer LLP"].findtext("LEDSTATENAME") == "Maharashtra"
    assert vouchers(to_tally_xml(reg))[0].findtext("PLACEOFSUPPLY") == "Jammu & Kashmir"


def test_no_customer_goes_to_cash():
    reg = register(invoice(customer=""))
    v, = vouchers(to_tally_xml(reg))
    assert entries(v)["Cash"] == -1180 and v.find(".//BILLALLOCATIONS.LIST") is None
    assert "Cash" not in ledgers(to_tally_ledgers_xml(reg))


def test_hindi_names_and_control_characters():
    xml = to_tally_xml(register(invoice(customer="आशा ट्रेडर्स\x0b")))
    assert xml.isascii() and "आशा ट्रेडर्स" in entries(vouchers(xml)[0])


def test_same_invoice_keeps_its_id_so_it_can_be_imported_again():
    ids = [vouchers(to_tally_xml(register(i)))[0].get("REMOTEID") for i in (
        invoice(), invoice(amount=2360), invoice("INV-2"), invoice(invoice_date="2027-04-02"))]
    assert ids[0] == ids[1] and len(set(ids)) == 3


@pytest.mark.parametrize("invs, message", [
    ([invoice(invoice_date="02-11-2026")], "not YYYY-MM-DD"),
    ([invoice(gstin=GOOD[:14] + "A")], "is not valid"),
    ([invoice(invoice_value=1100)], "differs from taxable value plus tax by -80.00"),
    ([invoice(amount=-1180)], "credit note"),
    ([invoice(), invoice()], "more than one invoice"),
    ([invoice(), invoice("INV-2", gstin=GOOD)], "different GSTINs"),
    ([invoice(customer="sales")], "give each its own name"),
])
def test_problems_are_reported_and_nothing_is_written(invs, message):
    for export in (to_tally_xml, to_tally_ledgers_xml):
        with pytest.raises(TallyExportError, match=message):
            export(register(*invs))


def test_all_problems_are_listed_together():
    with pytest.raises(TallyExportError) as e:
        to_tally_xml(register(invoice(invoice_date=""), invoice("INV-2", invoice_value=5)))
    assert len(e.value.problems) == 2


def test_party_function_separates_customers_with_the_same_name():
    other = "24AAPFU0939F1Z"
    reg = register(invoice(gstin=GOOD, place_of_supply="Maharashtra"), invoice("INV-2", gstin=other + check_digit(other)))
    xml = to_tally_xml(reg, party=lambda row: f"{row['customer']} ({row['gstin'][:2]})")
    assert [v.findtext("PARTYLEDGERNAME") for v in vouchers(xml)] == ["Sample Buyer LLP (27)", "Sample Buyer LLP (24)"]


def test_wrong_ledger_key_is_refused():
    with pytest.raises(ValueError, match="Unknown ledger keys"):
        to_tally_xml(register(invoice()), ledgers={"cgts": "x"})
