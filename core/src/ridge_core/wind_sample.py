"""A made-up NOAA station list and hourly record (0.103.0), so every suite tests wind without NOAA (as
fromscan_sample does for Ridge Points)."""

from __future__ import annotations

import numpy as np

STATIONS = """USAF,WBAN,STATION NAME,CTRY,STATE,ICAO,LAT,LON,ELEV(M),BEGIN,END
725090,14739,MADE UP FIELD,US,MA,KXXX,42.360,-71.010,6.1,19430101,20251231
725095,99999,FAR AWAY,US,MA,,43.900,-70.000,10.0,19730101,20251231
725080,12345,SHORT RECORD,US,MA,,42.370,-71.020,5.0,20200101,20251231
"""


def hourly(n_hours: int = 24 * 30, west_share: float = 0.7, seed: int = 1, start: str = "2024-01-01T00:00") -> str:
    """Made-up hours in NOAA Global Hourly's CSV: mostly from the west, some from the south, some calm."""
    rng = np.random.default_rng(seed)
    rows = ['"STATION","DATE","WND","TMP","OC1"']
    t0 = np.datetime64(start)
    for h in range(n_hours):
        r = rng.random()
        if r < 0.05:
            wnd = "999,9,C,0000,1"
        else:
            d = 270 if r < 0.05 + west_share else 180
            wnd = f"{d:03d},1,N,{int(rng.uniform(2, 12) * 10):04d},1"
        tmp = f"{int(rng.uniform(-150, 50)):+05d},1"
        rows.append(f'"72509014739","{(t0 + np.timedelta64(h, "h")).astype(str)}:00","{wnd}","{tmp}",""')
    return "\n".join(rows) + "\n"
