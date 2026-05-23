from __future__ import annotations

from rapidfuzz import fuzz

from gst_ia_core.matching.normaliser import normalise_invoice_number_fuzzy

FUZZY_MATCH_THRESHOLD: float = 90.0   # Pass 2 minimum (inclusive)
PROBABLE_MATCH_THRESHOLD: float = 85.0  # Pass 3 minimum (inclusive)


def fuzzy_invoice_similarity(inv_no_1: str, inv_no_2: str) -> float:
    """Return 0–100 similarity score between two invoice numbers.

    Both inputs are aggressively normalised (strip separators, uppercase)
    before comparison so INV-001 and INV/001 both become INV001.
    """
    norm1 = normalise_invoice_number_fuzzy(inv_no_1)
    norm2 = normalise_invoice_number_fuzzy(inv_no_2)
    return fuzz.ratio(norm1, norm2)
