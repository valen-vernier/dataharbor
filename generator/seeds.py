"""Generate reference seeds (currencies, synthetic FX rates, AR holidays).

The FX rates and the holiday list are **synthetic demo data**, not official
market or government data. They exist so the warehouse can demonstrate
date-based conversion and calendar logic without external dependencies.
"""

from __future__ import annotations

import argparse
import csv
import math
from datetime import date, timedelta
from pathlib import Path


def easter(year: int) -> date:
    """Anonymous Gregorian algorithm for Easter Sunday."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month = (h + ell - 7 * m + 114) // 31
    day = ((h + ell - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _month_starts(start: date, end: date) -> list[date]:
    cursor = date(start.year, start.month, 1)
    months: list[date] = []
    while cursor <= end:
        months.append(cursor)
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)
    return months


def write_currencies(path: Path) -> None:
    """Write the ISO currency reference."""
    rows = [
        ("ARS", "Peso argentino", "$"),
        ("USD", "Dólar estadounidense", "US$"),
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["currency_code", "currency_name", "symbol"])
        writer.writerows(rows)


def write_exchange_rates(path: Path, start: date, end: date) -> int:
    """Write monthly synthetic USD->ARS rates (forward-filled later in dbt)."""
    months = _month_starts(start, end)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "currency_code", "rate_to_ars"])
        for index, month in enumerate(months):
            rate = 60.0 + 9.6 * index + 6.0 * math.sin(index / 4.0)
            writer.writerow([month.isoformat(), "USD", f"{rate:.2f}"])
    return len(months)


FIXED_HOLIDAYS: list[tuple[int, int, str]] = [
    (1, 1, "Año Nuevo"),
    (3, 24, "Día Nacional de la Memoria por la Verdad y la Justicia"),
    (4, 2, "Día del Veterano y de los Caídos en la Guerra de Malvinas"),
    (5, 1, "Día del Trabajador"),
    (5, 25, "Día de la Revolución de Mayo"),
    (6, 20, "Paso a la Inmortalidad del General Manuel Belgrano"),
    (7, 9, "Día de la Independencia"),
    (8, 17, "Paso a la Inmortalidad del General José de San Martín"),
    (10, 12, "Día del Respeto a la Diversidad Cultural"),
    (11, 20, "Día de la Soberanía Nacional"),
    (12, 8, "Inmaculada Concepción de María"),
    (12, 25, "Navidad"),
]


def write_holidays(path: Path, start_year: int, end_year: int) -> int:
    """Write a demo AR holiday calendar (fixed holidays + Easter-based ones)."""
    names_by_date: dict[date, set[str]] = {}
    for year in range(start_year, end_year + 1):
        for month, day, name in FIXED_HOLIDAYS:
            names_by_date.setdefault(date(year, month, day), set()).add(name)
        easter_sunday = easter(year)
        names_by_date.setdefault(easter_sunday - timedelta(days=48), set()).add("Carnaval")
        names_by_date.setdefault(easter_sunday - timedelta(days=47), set()).add("Carnaval")
        names_by_date.setdefault(easter_sunday - timedelta(days=2), set()).add("Viernes Santo")
    rows = [
        (holiday.isoformat(), " / ".join(sorted(names)))
        for holiday, names in sorted(names_by_date.items())
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "holiday_name"])
        writer.writerows(rows)
    return len(rows)


def main() -> int:
    """Generate all reference seeds into ``--out``."""
    parser = argparse.ArgumentParser(description="Generate dbt reference seeds.")
    parser.add_argument("--out", type=Path, default=Path("dbt/seeds"))
    parser.add_argument("--start", type=date.fromisoformat, default=date(2020, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2029, 12, 1))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    write_currencies(args.out / "currencies.csv")
    fx_rows = write_exchange_rates(args.out / "exchange_rates.csv", args.start, args.end)
    holiday_rows = write_holidays(args.out / "arg_holidays.csv", args.start.year, args.end.year)
    print({"currencies": 2, "exchange_rates": fx_rows, "holidays": holiday_rows})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
