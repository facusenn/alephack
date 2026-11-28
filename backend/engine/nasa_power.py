"""Download NASA POWER monthly and daily climate for the field centroid (public API, no credentials).

Usage: nasa_power.py <kmz> <data_dir> [start_year]
"""
import datetime as dt
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from field_io import read_kmz_polygon  # noqa: E402

BASE = "https://power.larc.nasa.gov/api/temporal"
MONTHLY = "PRECTOTCORR,T2M_MAX,T2M_MIN,EVPTRNS,EVLAND,GWETROOT,RH2M,WS2M"
DAILY = "PRECTOTCORR,T2M_MAX,T2M_MIN,WS2M_MAX"


def fetch(url, path):
    r = requests.get(url, timeout=300)
    r.raise_for_status()
    path.write_text(r.text, encoding="utf-8")


def main():
    kmz, d = Path(sys.argv[1]), Path(sys.argv[2])
    start = int(sys.argv[3]) if len(sys.argv) > 3 else 1991
    d.mkdir(parents=True, exist_ok=True)
    c = read_kmz_polygon(kmz).centroid
    today = dt.date.today()
    common = f"community=AG&longitude={c.x:.4f}&latitude={c.y:.4f}&format=CSV&header=false"
    fetch(f"{BASE}/monthly/point?parameters={MONTHLY}&{common}&start={start}&end={today.year - 1}", d / "nasa_power_mensual.csv")
    fetch(f"{BASE}/daily/point?parameters={DAILY}&{common}&start={start}0101&end={today:%Y%m%d}", d / "nasa_power_diario.csv")
    print("NASA POWER descargado en", d)


if __name__ == "__main__":
    main()
