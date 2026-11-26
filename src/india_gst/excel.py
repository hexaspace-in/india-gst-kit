"""Write a register (from build_register) to an Excel workbook for your CA. Needs: pip install india-gst-kit[excel]"""
import io
from datetime import datetime
from typing import Optional

SHEETS = [
    ("Sales register", "invoices", [("Invoice no", "invoice_no", 16), ("Invoice date", "invoice_date", 12), ("Type", "type", 6),
                                    ("Customer", "customer", 26), ("Customer GSTIN", "gstin", 17), ("Place of supply", "place_of_supply", 16),
                                    ("GST %", "gst_pct", 7), ("Taxable value", "taxable", 14), ("CGST", "cgst", 11), ("SGST", "sgst", 11),
                                    ("IGST", "igst", 11), ("Total at this rate", "total", 14), ("Round off", "round_off", 9),
                                    ("Invoice value", "invoice_value", 14), ("Paid so far", "paid_so_far", 13), ("Status", "status", 12)]),
    ("Invoice lines", "lines", [("Invoice no", "invoice_no", 16), ("Invoice date", "invoice_date", 12), ("Item", "item", 36),
                                ("HSN/SAC", "hsn", 10), ("Qty", "qty", 7), ("GST %", "gst_pct", 7), ("Taxable value", "taxable", 14),
                                ("CGST", "cgst", 11), ("SGST", "sgst", 11), ("IGST", "igst", 11), ("Line total", "total", 13)]),
    ("HSN summary", "hsn", [("HSN/SAC", "hsn", 12), ("GST %", "gst_pct", 7), ("Lines", "lines", 7), ("Total qty", "qty", 10),
                            ("Taxable value", "taxable", 14), ("CGST", "cgst", 12), ("SGST", "sgst", 12), ("IGST", "igst", 12),
                            ("Total value", "total", 14)]),
    ("Payments received", "payments", [("Receipt no", "receipt_no", 18), ("Date", "date", 12), ("Invoice no", "invoice_no", 16),
                                       ("Customer", "customer", 24), ("Method", "method", 13), ("Reference", "reference", 22),
                                       ("Amount", "amount", 13), ("Advance", "advance", 9)]),
    ("Checks for the CA", "checks", [("Check", "check", 38), ("Document", "document", 20), ("Detail", "detail", 70)]),
]
MONEY = {"taxable", "cgst", "sgst", "igst", "total", "round_off", "invoice_value", "paid_so_far", "amount"}


def to_xlsx(register: dict, seller_name: str = "", seller_gstin: str = "", title: Optional[str] = None) -> bytes:
    """Return the workbook as bytes. Sheets: Summary, Sales register, Invoice lines, HSN summary, Payments, Checks."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    head, fill, fmt = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F1F1F"), "#,##,##0.00"
    s = register["summary"]
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = title or f"GST sales register {s.get('from', '')} to {s.get('to', '')}".strip()
    ws["A1"].font = Font(bold=True, size=14)
    rows = [("Seller", seller_name), ("GSTIN", seller_gstin), ("Prepared", datetime.now().strftime("%Y-%m-%d %H:%M")), ("", ""),
            ("Tax invoices", s["invoices"]), ("of which B2B", s["b2b"]), ("Taxable value", s["taxable"]), ("CGST", s["cgst"]),
            ("SGST", s["sgst"]), ("IGST", s["igst"]), ("Invoice value (incl. GST)", s["invoice_value"]), ("", ""),
            ("Payments", s["payments"]), ("Amount received", s["received"]), ("of which advances", s["advances"]), ("", ""),
            ("Items for the CA to check", s["checks"])]
    for i, (k, v) in enumerate(rows, start=3):
        ws.cell(i, 1, k).font = Font(bold=bool(k))
        c = ws.cell(i, 2, v)
        if isinstance(v, float):
            c.number_format = fmt
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 32, 40
    for name, key, cols in SHEETS:
        sh = wb.create_sheet(name)
        for j, (label, _, w) in enumerate(cols, start=1):
            c = sh.cell(1, j, label)
            c.font, c.fill, c.alignment = head, fill, Alignment(wrap_text=True, vertical="center")
            sh.column_dimensions[get_column_letter(j)].width = w
        data = register.get(key) or []
        for i, row in enumerate(data, start=2):
            for j, (_, f, _) in enumerate(cols, start=1):
                v = row.get(f)
                if isinstance(v, bool):
                    v = "Yes" if v else "No"
                c = sh.cell(i, j, v)
                if f in MONEY:
                    c.number_format = fmt
        if data:
            sh.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(data) + 1}"
        else:
            sh.cell(2, 1, "Nothing in this period")
        sh.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
