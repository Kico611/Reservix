"""Croatian dates, independent of the operating system locale."""
from datetime import date

WEEKDAYS = ("Ponedjeljak", "Utorak", "Srijeda", "Četvrtak", "Petak", "Subota", "Nedjelja")
MONTHS = ("siječnja", "veljače", "ožujka", "travnja", "svibnja", "lipnja",
          "srpnja", "kolovoza", "rujna", "listopada", "studenoga", "prosinca")


def format_date(value: date, *, include_year: bool = False) -> str:
    result = f"{WEEKDAYS[value.weekday()]}, {value.day}. {MONTHS[value.month - 1]}"
    return f"{result} {value.year}." if include_year else result
