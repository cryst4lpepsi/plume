"""Human-planned events as model inputs: public holidays, and nights with fireworks or bonfires.

Both are known in advance, so they can describe the 24 hours being forecast as well as the 48 before.
Holidays come from the `holidays` package for each station's country, on the station's local date.
Fireworks nights are fixed here before any result was seen (DECISIONS.md, third run); a night runs from
17:00 to 05:00 local time:
  - New Year's Eve, every country
  - Diwali, India: the evening before and the evening of the holiday; Laxmi Puja, Nepal
  - Lunar New Year, China, Hong Kong, Macau, Taiwan, South Korea, Vietnam, Singapore, Malaysia: the eve and the day
  - Dussehra (effigies are burned), India: the evening of the holiday
  - Guy Fawkes Night, United Kingdom: 5 November
  - Bastille Day, France: the evening of 14 July

events(stations, t0, hours) -> [hours, N, 2] float32: holiday, fireworks night (each 0 or 1)."""
from functools import lru_cache
import numpy as np
import pandas as pd

FESTIVALS = {   # holiday-name fragments, the countries they count in, and which evenings (days relative) are fireworks nights
    "diwali": (("diwali", "deepavali"), ("IN",), (-1, 0)),
    "laxmi puja": (("laxmi puja", "laxmi pooja"), ("NP",), (0,)),   # the main night of Tihar; the other days are quieter
    "dussehra": (("dussehra", "vijaya dashami", "dasara"), ("IN",), (0,)),
    "bastille": (("national day", "fête nationale", "bastille"), ("FR",), (0,)),
}
FIXED = {"GB": ((11, 5),)}   # (month, day) evenings that are fireworks nights regardless of the holiday calendar
# Lunar New Year's day; the eve and the day are the fireworks nights. Fixed dates, because the holiday calendars
# list the whole week-long break and the fireworks are on the first two nights.
LUNAR = ("2023-01-22", "2024-02-10", "2025-01-29", "2026-02-17", "2027-02-06", "2028-01-26")
LUNAR_COUNTRIES = ("CN", "HK", "TW", "KR", "VN", "SG", "MY", "MO")


@lru_cache(None)
def _days(iso, years):
    """{date: holiday name} for a country, empty if the package does not know it."""
    import holidays
    for lang in ("en_US", None):            # English names where the package has them, so the festival names match
        try:
            h = holidays.country_holidays(iso, years=list(years), **({"language": lang} if lang else {}))
            return {pd.Timestamp(d).date(): n.lower() for d, n in h.items()}
        except (NotImplementedError, KeyError, AttributeError, ValueError):
            continue
    return {}


@lru_cache(None)
def _nights(iso, years):
    """Dates whose evening is a fireworks night in a country."""
    out = set()
    for y in years:
        out.add(pd.Timestamp(y, 12, 31).date())
        for m, d in FIXED.get(iso, ()):
            out.add(pd.Timestamp(y, m, d).date())
    if iso in LUNAR_COUNTRIES:
        for d in LUNAR:
            out.update({(pd.Timestamp(d) - pd.Timedelta(days=1)).date(), pd.Timestamp(d).date()})
    for names, countries, offsets in FESTIVALS.values():
        if iso not in countries:
            continue
        for day, name in _days(iso, years).items():
            if any(k in name for k in names):
                out.update(day + pd.Timedelta(days=o) for o in offsets)
    return out


def events(stations, t0, hours):
    """stations: dicts with iso and tz. t0: numpy datetime64 hour (UTC) of the first row."""
    utc = pd.date_range(pd.Timestamp(str(np.datetime64(t0, "h"))).tz_localize("UTC"), periods=hours, freq="h")
    years = tuple(range(utc[0].year - 1, utc[-1].year + 2))
    out = np.zeros((hours, len(stations), 2), np.float32)
    cache = {}
    for j, s in enumerate(stations):
        key = (s["iso"], s["tz"])
        if key not in cache:
            loc = utc.tz_convert(s["tz"])
            date = loc.date
            hol, nights = _days(s["iso"], years), _nights(s["iso"], years)
            evening = loc.hour >= 17
            night_of = np.where(evening, date, (loc - pd.Timedelta(days=1)).date)    # 17:00 to 05:00 belongs to the evening
            fire = np.array([n in nights for n in night_of]) & ((loc.hour >= 17) | (loc.hour < 5))
            cache[key] = np.stack([np.array([d in hol for d in date], np.float32), fire.astype(np.float32)], 1)
        out[:, j] = cache[key]
    return out
