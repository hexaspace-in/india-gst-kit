# india-gst-kit

Small, dependency-free Python tools for Indian GST:

- **GSTIN validation**: format, state code, check digit, and a match against the customer's state
- **Tax split**: CGST + SGST (same state) or IGST (other state), for GST-inclusive or exclusive amounts
- **Sales register**: one row per invoice per GST rate (the GSTR-1 shape), B2B/B2C split, HSN summary
- **Checks for your CA**: missing HSN codes, GSTIN/state mismatches, unpaid invoices, advances before invoice
- **Excel workbook** (optional) your CA can open straight away
- **Tally Prime import files**: the ledgers and the sales vouchers, checked so that every voucher balances

Works with plain dicts, so it fits any database or framework (Django, FastAPI, Flask, scripts).

## Install

```bash
pip install india-gst-kit            # core, no dependencies
pip install "india-gst-kit[excel]"   # + Excel export
```

## 30-second example

```python
from india_gst import validate, split, build_register
from india_gst.excel import to_xlsx

validate("27AAPFU0939F1ZV", state="Maharashtra")   # -> "27AAPFU0939F1ZV"
split(1180, 18, seller_state="Gujarat", place_of_supply="Gujarat")
# TaxSplit(taxable=1000.0, cgst=90.0, sgst=90.0, igst=0.0, total=1180.0)

invoices = [{
    "invoice_no": "INV-1", "invoice_date": "2026-11-02",
    "customer": "Sample Buyer LLP", "gstin": "27AAPFU0939F1ZV", "place_of_supply": "Maharashtra",
    "lines": [{"name": "Wardrobe", "hsn": "9403", "qty": 1, "gst_pct": 18, "amount": 1180}],
}]
reg = build_register(invoices, seller_state="Gujarat", period=("2026-11-01", "2026-11-30"))
open("gst-nov.xlsx", "wb").write(to_xlsx(reg, seller_name="Your Company"))
```

## Send the register to Tally Prime

```python
from india_gst.tally import to_tally_ledgers_xml, to_tally_xml

names = {"sales": "Sales {rate}%", "cgst": "Output CGST {half}%", "sgst": "Output SGST {half}%", "igst": "Output IGST {rate}%"}
open("1-ledgers.xml", "wb").write(to_tally_ledgers_xml(reg, ledgers=names))
open("2-vouchers.xml", "wb").write(to_tally_xml(reg, ledgers=names))
```

```mermaid
flowchart LR
    A[Your invoices] --> B[build_register] --> C{Checks}
    C -->|a problem is found| D[TallyExportError<br>lists every problem]
    C -->|all clear| E["1-ledgers.xml<br>Alt+O, Masters"] --> F["2-vouchers.xml<br>Alt+O, Transactions"]
```

Import the ledgers first, because Tally needs a ledger to exist before a voucher can use it.

A Rs 1,180 sale at 18% within the state becomes one voucher that adds up to zero:

| Ledger | Group | Amount in the file |
| --- | --- | ---: |
| Sample Buyer LLP | Sundry Debtors | -1180.00 (debit) |
| Sales 18% | Sales Accounts | 1000.00 |
| Output CGST 9% | Duties & Taxes | 90.00 |
| Output SGST 9% | Duties & Taxes | 90.00 |

**Your own ledger names.** Pass only the ones you want to change. The defaults are `Sales`, `Output CGST`, `Output SGST`, `Output IGST`, `Round Off` and `Cash`. `{rate}` becomes the GST rate and `{half}` becomes half of it. Use `party=` to choose the customer's ledger name yourself.

**What stops an export.** A missing date, an invalid GSTIN, a reused invoice number, an invoice value that does not match its tax, or two customers sharing one ledger name. You get the whole list at once and no file is written.

Try it on a copy of your Tally company first. After importing, set the GST rate and HSN details on the sales ledgers in Tally; this export does not fill them in.

## Roadmap

- Tally Prime XML export for receipts
- 0.3: GSTR-1 JSON for the GST portal offline tool
- Credit and debit notes

Ideas and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

## Not tax advice

This library helps prepare data. Always confirm filings with your Chartered Accountant.

## Licence

MIT. Built and used in production by [Hexaspace](https://hexaspace.in).
