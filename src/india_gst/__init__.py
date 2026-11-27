"""india-gst-kit: GSTIN validation, CGST/SGST/IGST split, GSTR-1 style sales register and CA workbook."""
from .gstin import PAN_HOLDER_TYPES, GSTINError, check_digit, holder_type, is_valid, pan_of, state_of, validate
from .register import build_register
from .states import STATE_CODES, state_code, state_name
from .tax import TaxSplit, split

__version__ = "0.1.1"
__all__ = ["PAN_HOLDER_TYPES", "holder_type", "GSTINError", "check_digit", "is_valid", "pan_of", "state_of", "validate", "build_register",
           "STATE_CODES", "state_code", "state_name", "TaxSplit", "split"]
