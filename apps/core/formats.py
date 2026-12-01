"""Formatting helpers of the admin and printed documents."""

from decimal import Decimal

from django.utils.formats import number_format


def money(value: Decimal) -> str:
    """`1 234,50` in the active language."""
    # A normal space: the PDF font and tests do not depend on the kind of the no-break space.
    text = number_format(value, decimal_pos=2, use_l10n=True, force_grouping=True)
    return text.replace("\xa0", " ").replace(" ", " ")
