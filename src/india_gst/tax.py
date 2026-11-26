"""Split a line amount into taxable value and CGST/SGST or IGST."""
from dataclasses import asdict, dataclass


@dataclass
class TaxSplit:
    taxable: float
    cgst: float
    sgst: float
    igst: float
    total: float

    def as_dict(self) -> dict:
        return asdict(self)


def _r(x: float) -> float:
    return round(float(x or 0) + 0.0, 2)


def split(amount: float, gst_pct: float, seller_state: str, place_of_supply: str,
          inclusive: bool = True) -> TaxSplit:
    """Split one line.

    - Same state (intra-state supply): CGST + SGST, half each.
    - Different state (inter-state supply): IGST.
    - ``inclusive=True`` means ``amount`` already includes GST (typical for B2C prices).
    """
    rate = float(gst_pct) / 100
    if inclusive:
        taxable = amount / (1 + rate)
    else:
        taxable = float(amount)
    tax = taxable * rate
    if seller_state.strip().lower() == place_of_supply.strip().lower():
        half = tax / 2
        return TaxSplit(_r(taxable), _r(half), _r(half), 0.0, _r(taxable + tax))
    return TaxSplit(_r(taxable), 0.0, 0.0, _r(tax), _r(taxable + tax))
