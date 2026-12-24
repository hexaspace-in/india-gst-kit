"""Turn a register (from build_register) into Tally Prime import files. No extra dependencies.

Tally needs a ledger to exist before a voucher can use it, so there are two files. In Tally Prime:

1. Alt+O (Import) > Masters: the file from ``to_tally_ledgers_xml``
2. Alt+O (Import) > Transactions: the file from ``to_tally_xml``

Amounts follow Tally's sign rule: a debit is negative with ISDEEMEDPOSITIVE "Yes", a credit is positive
with "No", and every voucher adds up to zero.
"""
import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Callable, Optional
from xml.etree import ElementTree as ET

from .gstin import is_valid
from .states import STATE_CODES

# {rate} is the full GST rate and {half} is half of it, so "Output CGST {half}%" gives "Output CGST 9%" at 18%.
DEFAULT_LEDGERS = {"sales": "Sales", "cgst": "Output CGST", "sgst": "Output SGST", "igst": "Output IGST",
                   "round_off": "Round Off", "cash": "Cash"}
_DUTY_HEADS = {"cgst": "Central Tax", "sgst": "State Tax", "igst": "Integrated Tax"}
# Tally writes these three states with "&"
_TALLY_STATES = {"jammu and kashmir": "Jammu & Kashmir", "andaman and nicobar islands": "Andaman & Nicobar Islands",
                 "dadra and nagar haveli and daman and diu": "Dadra & Nagar Haveli and Daman & Diu"}
_NOT_XML = re.compile("[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://github.com/hexaspace-in/india-gst-kit/tally")


class TallyExportError(ValueError):
    """Raised when the register cannot be exported safely. ``problems`` lists every reason found, one per line."""

    def __init__(self, problems: list):
        self.problems = problems
        super().__init__("Cannot export to Tally:\n" + "\n".join(f"- {p}" for p in problems))


def to_tally_xml(register: dict, ledgers: Optional[dict] = None, party: Optional[Callable[[dict], str]] = None,
                 company: str = "", voucher_type: str = "Sales", max_round_off: float = 1.0) -> bytes:
    """Return the sales vouchers as Tally Prime import XML, one voucher per invoice.

    - ``ledgers`` replaces any of ``DEFAULT_LEDGERS``, e.g. ``{"cgst": "Output CGST {half}%"}``.
    - ``party`` takes a register row and returns the party ledger name. The default is the customer's name,
      or the cash ledger if there is none.
    - ``company`` is the Tally company name. Leave it empty to import into the company that is open.
    - ``max_round_off`` is the largest round off allowed. A bigger gap usually means a wrong invoice value.

    Raises TallyExportError, listing every problem, instead of writing a voucher that does not balance.
    """
    root, data = _envelope("Vouchers", company)
    for v in _vouchers(register, ledgers, party, max_round_off):
        row = v["row"]
        key = "|".join((company, voucher_type, _fiscal_year(v["date"]), str(row["invoice_no"])))
        x = ET.SubElement(ET.SubElement(data, "TALLYMESSAGE"), "VOUCHER", {
            "REMOTEID": str(uuid.uuid5(_NAMESPACE, key)), "VCHTYPE": _text(voucher_type), "ACTION": "Create",
            "OBJVIEW": "Invoice Voucher View"})
        _add(x, DATE=v["date"].strftime("%Y%m%d"), VOUCHERTYPENAME=voucher_type, VOUCHERNUMBER=row["invoice_no"],
             PARTYLEDGERNAME=v["party"], PARTYNAME=row["customer"] or v["party"],
             GSTREGISTRATIONTYPE="Regular" if row["gstin"] else "Unregistered/Consumer", PARTYGSTIN=row["gstin"],
             COUNTRYOFRESIDENCE="India", STATENAME=_state(row["place_of_supply"]),
             PLACEOFSUPPLY=_state(row["place_of_supply"]), PERSISTEDVIEW="Invoice Voucher View", ISINVOICE="Yes")
        for i, (name, amount) in enumerate(v["entries"]):
            e = ET.SubElement(x, "LEDGERENTRIES.LIST")
            _add(e, LEDGERNAME=name, ISDEEMEDPOSITIVE="Yes" if amount < 0 else "No",
                 ISPARTYLEDGER="No" if i else "Yes", AMOUNT=f"{amount:.2f}")
            if i == 0 and not v["cash"]:
                _add(ET.SubElement(e, "BILLALLOCATIONS.LIST"), NAME=row["invoice_no"], BILLTYPE="New Ref",
                     AMOUNT=f"{amount:.2f}")
    return _bytes(root)


def to_tally_ledgers_xml(register: dict, ledgers: Optional[dict] = None, party: Optional[Callable[[dict], str]] = None,
                         company: str = "", max_round_off: float = 1.0) -> bytes:
    """Return every ledger that ``to_tally_xml`` uses, as Tally Prime masters XML. Pass the same arguments to both.

    The cash ledger is left out because Tally creates one in every company.
    """
    root, data = _envelope("All Masters", company)
    made = set()

    def ledger(name, parent):
        if _key(name) in made:
            return None
        made.add(_key(name))
        x = ET.SubElement(ET.SubElement(data, "TALLYMESSAGE"), "LEDGER", {"NAME": _text(name), "ACTION": "Create"})
        _add(ET.SubElement(x, "NAME.LIST"), NAME=name)
        _add(x, PARENT=parent)
        return x

    for v in _vouchers(register, ledgers, party, max_round_off):
        row, state = v["row"], _state(v["row"]["party_state"])
        x = None if v["cash"] else ledger(v["party"], "Sundry Debtors")
        if x is not None:
            since = f"{_fiscal_year(v['date'])}0401"
            _add(x, ISBILLWISEON="Yes", COUNTRYOFRESIDENCE="India", LEDSTATENAME=state)
            _add(ET.SubElement(x, "LEDMAILINGDETAILS.LIST"), APPLICABLEFROM=since, MAILINGNAME=row["customer"] or v["party"],
                 STATE=state, COUNTRY="India")
            _add(ET.SubElement(x, "LEDGSTREGDETAILS.LIST"), APPLICABLEFROM=since,
                 GSTREGISTRATIONTYPE="Regular" if row["gstin"] else "Unregistered/Consumer", STATE=state,
                 PLACEOFSUPPLY=state, GSTIN=row["gstin"])
        for kind, name in v["used"]:
            if kind in _DUTY_HEADS:
                x = ledger(name, "Duties & Taxes")
                if x is not None:
                    _add(x, TAXTYPE="GST", GSTDUTYHEAD=_DUTY_HEADS[kind])
            else:
                ledger(name, "Sales Accounts" if kind == "sales" else "Indirect Expenses")
    return _bytes(root)


def _vouchers(register, ledgers, party, max_round_off):
    """Check the register and return one balanced voucher per invoice. The party entry always comes first."""
    unknown = set(ledgers or {}) - set(DEFAULT_LEDGERS)
    if unknown:
        raise ValueError(f"Unknown ledger keys {sorted(unknown)}; use {sorted(DEFAULT_LEDGERS)}")
    names = {**DEFAULT_LEDGERS, **(ledgers or {})}
    by_invoice, problems, out = {}, [], []
    for row in register["invoices"]:
        by_invoice.setdefault(row["invoice_no"], []).append(row)

    for no, rows in by_invoice.items():
        first, found = rows[0], []
        day = _date(first["invoice_date"])
        if day is None:
            found.append(f"{no}: invoice date {first['invoice_date']!r} is missing or not YYYY-MM-DD")
        if len({r["gst_pct"] for r in rows}) != len(rows) or len({(r["invoice_value"], r["customer"]) for r in rows}) > 1:
            found.append(f"{no}: this invoice number is used by more than one invoice")
        if first["gstin"] and not is_valid(first["gstin"]):
            found.append(f"{no}: customer GSTIN {first['gstin']} is not valid")
        value = _dec(first["invoice_value"])
        if value <= 0:
            found.append(f"{no}: invoice value is {value}; use a credit note for returns")
        credits, used = {}, {}
        for r in rows:
            for kind, field in (("sales", "taxable"), ("cgst", "cgst"), ("sgst", "sgst"), ("igst", "igst")):
                if _dec(r[field]):
                    name = _clean(names[kind].format(rate=f"{r['gst_pct']:g}", half=f"{r['gst_pct'] / 2:g}"))
                    credits[name] = credits.get(name, Decimal(0)) + _dec(r[field])
                    used[(kind, name)] = None
        # What is left is the invoice's own round off plus any paisa lost when tax was rounded line by line.
        round_off = value - sum(credits.values())
        if abs(round_off) > _dec(max_round_off):
            found.append(f"{no}: invoice value {value} differs from taxable value plus tax by {round_off}")
        if round_off:
            name = _clean(names["round_off"])
            credits[name] = credits.get(name, Decimal(0)) + round_off
            used[("round_off", name)] = None
        name = _clean(party(first) if party else first["customer"]) or _clean(names["cash"])
        problems += found
        if not found:
            entries = [(name, -value)] + [(n, a) for n, a in credits.items() if a]
            out.append({"row": {**first, "party_state": STATE_CODES.get(first["gstin"][:2], first["place_of_supply"])},
                        "date": day, "party": name, "cash": _key(name) == _key(names["cash"]),
                        "entries": entries, "used": list(used)})

    # Tally treats names that differ only in case as one ledger, so a shared name would mix two accounts.
    gstins, kinds = {}, {}
    for v in out:
        if not v["cash"]:
            gstins.setdefault(_key(v["party"]), {}).setdefault(v["row"]["gstin"], v)
            kinds.setdefault(_key(v["party"]), {})["party"] = v["party"]
        for kind, name in v["used"]:
            kinds.setdefault(_key(name), {})[kind] = name
    for same in gstins.values():
        if len(same) > 1:
            v = next(iter(same.values()))
            problems.append(f"Party ledger '{v['party']}' is shared by customers with different GSTINs "
                            f"({', '.join(g or 'none' for g in same)}); pass party= to give each its own name")
    for uses in kinds.values():
        if len(uses) > 1:
            problems.append(f"Ledger '{next(iter(uses.values()))}' is used as {' and '.join(uses)}; give each its own name")
    if problems:
        raise TallyExportError(problems)
    return out


def _envelope(report, company):
    root = ET.Element("ENVELOPE")
    _add(ET.SubElement(root, "HEADER"), TALLYREQUEST="Import Data")
    imp = ET.SubElement(ET.SubElement(root, "BODY"), "IMPORTDATA")
    desc = ET.SubElement(imp, "REQUESTDESC")
    _add(desc, REPORTNAME=report)
    if company:
        _add(ET.SubElement(desc, "STATICVARIABLES"), SVCURRENTCOMPANY=company)
    return root, ET.SubElement(imp, "REQUESTDATA")


def _bytes(root) -> bytes:
    # ASCII with numeric references, so names in Hindi or any other script do not depend on the file's encoding.
    ET.indent(root)
    return ET.tostring(root, encoding="us-ascii", xml_declaration=True)


def _add(parent, **tags):
    for tag, value in tags.items():
        if value != "":
            ET.SubElement(parent, tag).text = _text(value)


def _text(x) -> str:
    return _NOT_XML.sub("", str(x))


def _clean(name) -> str:
    return " ".join(_text(name or "").split())


def _key(name) -> str:
    return _clean(name).casefold()


def _dec(x) -> Decimal:
    return Decimal(str(x)).quantize(Decimal("0.01"))


def _state(name) -> str:
    return _TALLY_STATES.get(name.strip().lower(), name.strip())


def _date(x) -> Optional[date]:
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    try:
        return date.fromisoformat(str(x)[:10])
    except ValueError:
        return None


def _fiscal_year(d: date) -> str:
    return str(d.year if d.month >= 4 else d.year - 1)
