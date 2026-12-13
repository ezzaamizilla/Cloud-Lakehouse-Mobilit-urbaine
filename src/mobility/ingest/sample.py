"""Génération d'un échantillon réaliste, hors-ligne et déterministe.

Objectif : pouvoir cloner le repo et démontrer tout le pipeline sans réseau,
sans compte cloud et en moins d'une minute. Les données imitent le schéma
NYC TLC (yellow taxi) et injectent volontairement des anomalies pour exercer
la quarantaine et les tests de qualité.
"""

from __future__ import annotations

import csv
import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import settings
from ..logging_utils import get_logger
from ..storage import Storage, get_storage
from .common import (
    count_parquet_rows,
    publish_raw,
    tlc_raw_key,
    weather_raw_key,
    zones_raw_key,
)

LOGGER = get_logger(__name__)
BOROUGH_WEIGHT = {
    "Manhattan": 5.0,
    "Queens": 2.2,
    "Brooklyn": 2.0,
    "Bronx": 1.1,
    "Staten Island": 0.25,
    "EWR": 0.2,
}
HOUR_WEIGHTS = np.array(
    [1.2, 0.8, 0.6, 0.5, 0.6, 1.0, 2.0, 3.5, 5.0, 4.0, 3.2, 3.2,
     3.4, 3.3, 3.4, 3.8, 4.2, 5.0, 6.0, 5.5, 4.6, 3.6, 2.6, 1.8]
)
HOUR_WEIGHTS = HOUR_WEIGHTS / HOUR_WEIGHTS.sum()


def _raw_zones() -> pd.DataFrame:
    """Référentiel au format source TLC (colonnes d'origine)."""
    sample = settings.sample_dir / "taxi_zone_lookup.csv"
    if sample.exists():
        return pd.read_csv(sample)
    LOGGER.warning("Référentiel de zones absent, génération synthétique")
    boroughs = list(BOROUGH_WEIGHT)
    return pd.DataFrame(
        {
            "LocationID": range(1, 266),
            "Borough": [boroughs[i % len(boroughs)] for i in range(265)],
            "Zone": [f"Zone {i:03d}" for i in range(1, 266)],
            "service_zone": ["Boro Zone"] * 265,
        }
    )


def _load_zones() -> pd.DataFrame:
    zones = _raw_zones().rename(
        columns={
            "LocationID": "zone_id",
            "Borough": "borough",
            "Zone": "zone_name",
            "service_zone": "service_zone",
        }
    )
    return zones[["zone_id", "zone_name", "borough", "service_zone"]]


def _weighted_zones(zones: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    weights = zones["borough"].map(BOROUGH_WEIGHT).fillna(0.1).to_numpy(dtype=float)
    weights = weights / weights.sum()
    return zones["zone_id"].to_numpy(), weights


def _make_trips(
    zones: pd.DataFrame,
    rows: int,
    days: int,
    start: date,
    rng: np.random.Generator,
) -> pd.DataFrame:
    zone_ids, zone_weights = _weighted_zones(zones)

    day_offsets = rng.integers(0, days, size=rows)
    hours = rng.choice(24, size=rows, p=HOUR_WEIGHTS)
    minutes = rng.integers(0, 60, size=rows)
    seconds = rng.integers(0, 60, size=rows)
    base = np.datetime64(datetime.combine(start, datetime.min.time()))
    pickup = (
        base
        + day_offsets.astype("timedelta64[D]")
        + hours.astype("timedelta64[h]")
        + minutes.astype("timedelta64[m]")
        + seconds.astype("timedelta64[s]")
    )

    pu = rng.choice(zone_ids, size=rows, p=zone_weights)
    do = rng.choice(zone_ids, size=rows, p=zone_weights)

    # Distance : log-normale, plus courte entre zones proches (approximation).
    same_zone = pu == do
    miles = rng.lognormal(mean=0.85, sigma=0.65, size=rows)
    miles = np.where(same_zone, miles * 0.45, miles)
    miles = np.clip(miles, 0.1, 30.0)

    # Vitesse : plus lente aux heures de pointe.
    peak = np.isin(hours, [7, 8, 9, 16, 17, 18, 19])
    speed_mph = np.where(peak, rng.normal(11, 3, size=rows), rng.normal(21, 5, size=rows))
    speed_mph = np.clip(speed_mph, 4, 45)
    duration_min = np.clip(miles / speed_mph * 60.0 + rng.normal(3, 2, size=rows), 1.5, 180)

    fare = 3.0 + 2.6 * miles + 0.35 * duration_min + rng.normal(0, 1.5, size=rows)
    fare = np.clip(fare, 2.5, 400)
    tip = np.where(rng.random(rows) < 0.75, fare * rng.uniform(0.05, 0.25, size=rows), 0.0)
    extra = np.where(rng.random(rows) < 0.12, rng.choice([0.5, 1.0, 2.5], size=rows), 0.0)
    mta_tax = np.full(rows, 0.5)
    tolls = np.where(rng.random(rows) < 0.08, rng.choice([2.5, 5.54, 6.55], size=rows), 0.0)
    improvement = np.full(rows, 1.0)
    congestion = np.where(rng.random(rows) < 0.6, 2.5, 0.0)
    airport = np.where(rng.random(rows) < 0.05, 1.75, 0.0)
    total = fare + extra + mta_tax + tip + tolls + improvement + congestion + airport

    passenger = rng.choice([1, 1, 1, 2, 2, 3, 4, 5, 6], size=rows)
    vendor = rng.choice([1, 2], size=rows)
    payment = rng.choice([1, 1, 1, 2], size=rows)
    ratecode = np.where(rng.random(rows) < 0.05, 2, 1)
    flag = np.where(rng.random(rows) < 0.02, "Y", "N")

    frame = pd.DataFrame(
        {
            "VendorID": vendor,
            "tpep_pickup_datetime": pd.to_datetime(pickup),
            "tpep_dropoff_datetime": (
                pd.to_datetime(pickup) + pd.to_timedelta(duration_min, unit="m")
            ),
            "passenger_count": passenger,
            "trip_distance": miles.round(2),
            "RatecodeID": ratecode,
            "store_and_fwd_flag": flag,
            "PULocationID": pu,
            "DOLocationID": do,
            "payment_type": payment,
            "fare_amount": fare.round(2),
            "extra": extra.round(2),
            "mta_tax": mta_tax,
            "tip_amount": tip.round(2),
            "tolls_amount": tolls.round(2),
            "improvement_surcharge": improvement,
            "total_amount": total.round(2),
            "congestion_surcharge": congestion,
            "Airport_fee": airport,
        }
    )

    # Anomalies volontaires (~1,1 % de lignes) pour la quarantaine.
    n = len(frame)
    invalid_counts = {
        "negative_fare": int(n * 0.003),
        "bad_chronology": int(n * 0.002),
        "bad_passenger": int(n * 0.002),
        "negative_distance": int(n * 0.002),
        "null_pickup": int(n * 0.001),
        "too_long": int(n * 0.002),
    }
    cursor = 0
    indices = rng.permutation(n)
    for reason, count in invalid_counts.items():
        selected = indices[cursor : cursor + count]
        cursor += count
        if reason == "negative_fare":
            frame.loc[selected, "fare_amount"] = -abs(frame.loc[selected, "fare_amount"])
            frame.loc[selected, "total_amount"] = -abs(frame.loc[selected, "total_amount"])
        elif reason == "bad_chronology":
            frame.loc[selected, "tpep_dropoff_datetime"] = (
                frame.loc[selected, "tpep_pickup_datetime"] - pd.Timedelta(minutes=5)
            )
        elif reason == "bad_passenger":
            frame.loc[selected, "passenger_count"] = 99
        elif reason == "negative_distance":
            frame.loc[selected, "trip_distance"] = -frame.loc[selected, "trip_distance"].abs()
        elif reason == "null_pickup":
            frame.loc[selected, "tpep_pickup_datetime"] = pd.NaT
        elif reason == "too_long":
            frame.loc[selected, "tpep_dropoff_datetime"] = (
                frame.loc[selected, "tpep_pickup_datetime"] + pd.Timedelta(hours=30)
            )

    # 0,5 % de doublons exacts : la déduplication doit les absorber.
    duplicates = frame.sample(
        n=max(int(n * 0.005), 1),
        random_state=int(rng.integers(0, 1_000_000)),
    )
    frame = pd.concat([frame, duplicates], ignore_index=True)
    return frame.sample(frac=1, random_state=int(rng.integers(0, 1_000_000))).reset_index(drop=True)


def _make_weather(days: int, start: date, rng: np.random.Generator) -> dict:
    times: list[str] = []
    temps: list[float] = []
    precip: list[float] = []
    snow: list[float] = []
    wind: list[float] = []
    codes: list[int] = []
    for day in range(days):
        day_date = start + timedelta(days=day)
        rain_day = rng.random() < 0.28
        snow_day = rain_day and rng.random() < 0.35
        storm_day = rain_day and rng.random() < 0.08
        for hour in range(24):
            ts = datetime.combine(day_date, datetime.min.time()) + timedelta(hours=hour)
            seasonal = 2.5 + 5.0 * math.sin((day / max(days, 1)) * math.pi)
            diurnal = 5.5 * math.sin((hour - 8) / 24 * 2 * math.pi)
            temp = seasonal + diurnal + float(rng.normal(0, 1.2))
            raining = rain_day and 6 <= hour <= 20 and rng.random() < 0.55
            amount = round(float(rng.uniform(0.2, 2.8)), 2) if raining else 0.0
            snowfall = round(amount * 0.9, 2) if raining and snow_day and temp < 1.5 else 0.0
            if snowfall > 0:
                code = 71
            elif raining:
                code = 95 if storm_day and rng.random() < 0.2 else 61
            elif rng.random() < 0.55:
                code = int(rng.choice([1, 2, 3]))
            else:
                code = 0
            times.append(ts.strftime("%Y-%m-%dT%H:%M"))
            temps.append(round(temp, 1))
            precip.append(amount)
            snow.append(snowfall)
            wind.append(round(float(abs(rng.normal(14, 6))), 1))
            codes.append(code)
    return {
        "latitude": settings.weather_latitude,
        "longitude": settings.weather_longitude,
        "timezone": settings.weather_timezone,
        "hourly_units": {
            "time": "iso8601",
            "temperature_2m": "°C",
            "precipitation": "mm",
            "snowfall": "cm",
            "wind_speed_10m": "km/h",
            "weather_code": "wmo code",
        },
        "hourly": {
            "time": times,
            "temperature_2m": temps,
            "precipitation": precip,
            "snowfall": snow,
            "wind_speed_10m": wind,
            "weather_code": codes,
        },
    }


def generate_sample(
    *,
    rows: int = 120_000,
    days: int = 30,
    start: date = date(2024, 1, 1),
    seed: int = 42,
    force: bool = False,
    storage: Storage | None = None,
) -> dict:
    """Crée raw/ (TLC + zones + météo) à partir de données synthétiques."""
    if rows < 1_000:
        raise ValueError("Utilisez au moins 1 000 lignes pour un échantillon réaliste.")
    if days < 1:
        raise ValueError("days doit être >= 1")
    storage = storage or get_storage()
    settings.ensure_dirs()
    rng = np.random.default_rng(seed)
    year, month = start.year, start.month

    zones = _load_zones()
    raw_zones = _raw_zones()
    zones_path = settings.downloads_dir / "sample_taxi_zones.csv"
    raw_zones.to_csv(zones_path, index=False, quoting=csv.QUOTE_MINIMAL)

    trips = _make_trips(zones, rows, days, start, rng)
    trips_path = settings.downloads_dir / f"sample_yellow_{year}-{month:02d}.parquet"
    trips.to_parquet(trips_path, index=False, compression="snappy")

    weather = _make_weather(days, start, rng)
    weather_path = settings.downloads_dir / f"sample_weather_{year}-{month:02d}.json"
    weather_path.write_text(json.dumps(weather, indent=2), encoding="utf-8")

    zones_manifest = publish_raw(
        storage,
        zones_path,
        zones_raw_key("taxi_zone_lookup.csv"),
        force=force,
        metadata={"source": "sample", "dataset": "taxi_zones", "rows": len(zones)},
    )
    trips_manifest = publish_raw(
        storage,
        trips_path,
        tlc_raw_key("yellow", year, month, f"yellow_tripdata_{year}-{month:02d}.parquet"),
        force=force,
        metadata={
            "source": "sample",
            "dataset": "tlc_yellow",
            "year": year,
            "month": month,
            "rows": count_parquet_rows(trips_path),
            "seed": seed,
            "days": days,
            "note": "Échantillon synthétique déterministe — aucun compte cloud requis",
        },
    )
    weather_manifest = publish_raw(
        storage,
        weather_path,
        weather_raw_key(year, month, f"weather_{year}-{month:02d}.json"),
        force=force,
        metadata={
            "source": "sample",
            "dataset": "weather",
            "year": year,
            "month": month,
            "rows": len(weather["hourly"]["time"]),
            "seed": seed,
        },
    )
    summary = {
        "rows": trips_manifest.get("rows", len(trips)),
        "days": days,
        "start": start.isoformat(),
        "zones": zones_manifest.get("rows", len(zones)),
        "weather_hours": weather_manifest.get("rows", 0),
        "seed": seed,
    }
    LOGGER.info("Échantillon prêt : %s trajets, %s zones, %s heures météo", f"{summary['rows']:,}",
                summary["zones"], summary["weather_hours"])
    return summary


def sample_paths(year: int = 2024, month: int = 1) -> tuple[Path, Path]:
    """Chemins des fichiers de travail de l'échantillon (utile aux tests)."""
    return (
        settings.downloads_dir / f"sample_yellow_{year}-{month:02d}.parquet",
        settings.downloads_dir / f"sample_weather_{year}-{month:02d}.json",
    )
