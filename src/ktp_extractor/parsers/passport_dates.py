"""Strict printed passport dates, without locale dependence or OCR repair."""
from datetime import date
import re

from .normalizer import DATE_PATTERN


MONTHS = {name: index for index, names in enumerate((
    ('JAN', 'JANUARY'), ('FEB', 'FEBRUARY'), ('MAR', 'MARCH'), ('APR', 'APRIL'),
    ('MAY',), ('JUN', 'JUNE'), ('JUL', 'JULY'), ('AUG', 'AUGUST'),
    ('SEP', 'SEPTEMBER'), ('OCT', 'OCTOBER'), ('NOV', 'NOVEMBER'), ('DEC', 'DECEMBER')
), 1) for name in names}


def parse_passport_date(value):
    """Return an observed calendar date in ISO format, or None when unclear."""
    value = value.strip()
    try:
        if re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
            return date.fromisoformat(value).isoformat()
        numeric = DATE_PATTERN.fullmatch(value)
        if numeric:
            day, month, year = map(int, numeric.groups())
        else:
            printed = re.fullmatch(r'([0-9]{1,2})[\s./-]+(.+?)[\s./-]+([0-9]{4})', value)
            if printed is None:
                return None
            parts = [part.strip().upper() for part in printed[2].split('/') if part.strip()]
            months = set()
            for part in parts:
                if part in MONTHS:
                    months.add(MONTHS[part])
                else:
                    numeric_month = re.fullmatch(r'([0-9]{1,2})(?:月|[A-Z]{1,2})?', part)
                    if numeric_month:
                        months.add(int(numeric_month[1]))
                    elif len(parts) == 1 or not re.fullmatch(r'[A-ZÀ-Ž]+', part):
                        return None
            if len(months) != 1:
                return None
            day, month, year = int(printed[1]), months.pop(), int(printed[3])
        return date(year, month, day).isoformat()
    except ValueError:
        return None
