"""Point d'entrée CLI : ``python -m mobility <commande>``.

Toutes les commandes sont exécutables sans compte cloud. Les commandes
``ingest`` utilisent le réseau, ``sample`` et ``demo`` fonctionnent hors ligne.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from uuid import uuid4

import duckdb

from . import bronze, dashboard, export, quality, silver
from .config import PROJECT_ROOT, settings
from .duckdb_utils import connect, record_run, table_exists
from .ingest.sample import generate_sample
from .ingest.tlc import ingest_tlc
from .ingest.weather import ingest_weather
from .ingest.zones import ingest_zones
from .logging_utils import configure_logging, get_logger

LOGGER = get_logger(__name__)


def _print_json(payload: object) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def _dbt_executable() -> str:
    candidates = [
        shutil.which("dbt"),
        str(Path(sys.executable).with_name("dbt.exe")),
        str(Path(sys.executable).with_name("dbt")),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    raise RuntimeError(
        "dbt introuvable. Activez le venv et installez requirements-core.txt."
    )


def run_dbt(*args: str, target: str | None = None) -> None:
    dbt = _dbt_executable()
    target = target or settings.dbt_target
    command = [dbt, *args, "--profiles-dir", ".", "--target", target]
    LOGGER.info("dbt %s (target=%s)", " ".join(args), target)
    env = {
        **os.environ,
        # dbt doit écrire dans la même base DuckDB que le CLI (y compris en test
        # ou avec DUCKDB_PATH personnalisé).
        "DUCKDB_DBT_PATH": str(settings.duckdb_path),
    }
    subprocess.run(command, cwd=PROJECT_ROOT / "dbt", check=True, env=env)


def _run_bronze() -> dict[str, int]:
    con = connect()
    started_at = datetime.now()
    try:
        results = bronze.build_all(con)
        record_run(
            con,
            run_id=f"bronze-{datetime.now():%Y%m%dT%H%M%S}-{uuid4().hex[:6]}",
            step="bronze",
            started_at=started_at,
            finished_at=datetime.now(),
            status="success",
            rows_affected=sum(results.values()),
            details=f"{len(results)} sorties Parquet",
        )
        return results
    finally:
        con.close()


def _run_quality(strict: bool) -> dict:
    con = connect()
    try:
        include_gold = table_exists(con, "gold", "fact_trips")
        result = quality.run(con, include_gold=include_gold)
    finally:
        con.close()
    if strict and result.get("fail", 0) > 0:
        raise SystemExit(f"{result['fail']} contrôle(s) P1 en échec — publication bloquée.")
    return result


def _run_local_pipeline(*, skip_dbt: bool = False, strict_quality: bool = True) -> None:
    LOGGER.info("=== Bronze ===")
    _print_json(_run_bronze())
    LOGGER.info("=== Silver ===")
    _print_json(silver.run())
    if not skip_dbt:
        LOGGER.info("=== dbt build ===")
        run_dbt("build")
        LOGGER.info("=== Export Gold (Parquet) ===")
        _print_json(export.export_summary(export.export_gold()))
    LOGGER.info("=== Qualité ===")
    _print_json(_run_quality(strict_quality))
    LOGGER.info("=== Dashboard ===")
    path = dashboard.build()
    print(f"\nDashboard : {path}")


def command_ingest(args: argparse.Namespace) -> None:
    if args.source == "zones":
        _print_json(ingest_zones(force=args.force))
    elif args.source == "tlc":
        if args.year is None or args.month is None:
            raise SystemExit("--year et --month sont requis pour TLC")
        _print_json(
            ingest_tlc(args.year, args.month, dataset=args.dataset, force=args.force)
        )
    elif args.source == "weather":
        if args.year is None or args.month is None:
            raise SystemExit("--year et --month sont requis pour la météo")
        _print_json(ingest_weather(args.year, args.month, force=args.force))


def command_sample(args: argparse.Namespace) -> None:
    _print_json(
        generate_sample(
            rows=args.rows,
            days=args.days,
            start=date.fromisoformat(args.start),
            seed=args.seed,
            force=args.force,
        )
    )


def command_demo(args: argparse.Namespace) -> None:
    LOGGER.info("Démo locale : aucun réseau, aucun compte cloud, coût 0 $")
    _print_json(
        generate_sample(
            rows=args.rows,
            days=args.days,
            start=date.fromisoformat(args.start),
            seed=args.seed,
            force=args.force,
        )
    )
    _run_local_pipeline(skip_dbt=args.skip_dbt, strict_quality=not args.lax)


def command_pipeline(args: argparse.Namespace) -> None:
    _run_local_pipeline(skip_dbt=args.skip_dbt, strict_quality=not args.lax)


def command_status(_: argparse.Namespace) -> None:
    _print_json(silver.status())


def command_quality(args: argparse.Namespace) -> None:
    _print_json(_run_quality(strict=args.strict))


def command_dashboard(args: argparse.Namespace) -> None:
    path = dashboard.build(open_browser=args.open)
    print(path)


def command_export(args: argparse.Namespace) -> None:
    results = export.export_gold(destination=Path(args.destination) if args.destination else None)
    _print_json({"summary": export.export_summary(results), "tables": results})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mobility",
        description="Cloud Lakehouse Mobilité urbaine — pipeline local 0 $.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="logs détaillés")
    sub = parser.add_subparsers(dest="command", required=True)

    ingest = sub.add_parser("ingest", help="ingérer une source réelle (réseau)")
    ingest_sub = ingest.add_subparsers(dest="source", required=True)
    zones = ingest_sub.add_parser("zones", help="référentiel TLC des zones")
    zones.add_argument("--force", action="store_true")
    zones.set_defaults(func=command_ingest)

    tlc = ingest_sub.add_parser("tlc", help="un mois de trajets TLC")
    tlc.add_argument("--year", type=int, required=True)
    tlc.add_argument("--month", type=int, required=True)
    tlc.add_argument("--dataset", choices=["yellow", "green"], default="yellow")
    tlc.add_argument("--force", action="store_true")
    tlc.set_defaults(func=command_ingest)

    weather = ingest_sub.add_parser("weather", help="un mois de météo Open-Meteo")
    weather.add_argument("--year", type=int, required=True)
    weather.add_argument("--month", type=int, required=True)
    weather.add_argument("--force", action="store_true")
    weather.set_defaults(func=command_ingest)

    sample = sub.add_parser("sample", help="générer un échantillon synthétique hors ligne")
    sample.add_argument("--rows", type=int, default=120_000)
    sample.add_argument("--days", type=int, default=30)
    sample.add_argument("--start", default="2024-01-01")
    sample.add_argument("--seed", type=int, default=42)
    sample.add_argument("--force", action="store_true")
    sample.set_defaults(func=command_sample)

    bronze_cmd = sub.add_parser("bronze", help="construire la couche Bronze")
    bronze_cmd.set_defaults(func=lambda _: _print_json(_run_bronze()))

    silver_cmd = sub.add_parser("silver", help="construire la couche Silver")
    silver_cmd.set_defaults(func=lambda _: _print_json(silver.run()))

    pipeline = sub.add_parser(
        "pipeline", help="Bronze -> Silver -> dbt -> qualité -> dashboard"
    )
    pipeline.add_argument("--skip-dbt", action="store_true")
    pipeline.add_argument("--lax", action="store_true", help="ne pas échouer sur un P1")
    pipeline.set_defaults(func=command_pipeline)

    demo = sub.add_parser(
        "demo", help="échantillon hors ligne + pipeline complet + dashboard"
    )
    demo.add_argument("--rows", type=int, default=120_000)
    demo.add_argument("--days", type=int, default=30)
    demo.add_argument("--start", default="2024-01-01")
    demo.add_argument("--seed", type=int, default=42)
    demo.add_argument("--force", action="store_true")
    demo.add_argument("--skip-dbt", action="store_true")
    demo.add_argument("--lax", action="store_true")
    demo.set_defaults(func=command_demo)

    quality_cmd = sub.add_parser("quality", help="exécuter les contrôles de qualité")
    quality_cmd.add_argument("--strict", action="store_true")
    quality_cmd.set_defaults(func=command_quality)

    dashboard_cmd = sub.add_parser("dashboard", help="générer le dashboard HTML")
    dashboard_cmd.add_argument("--open", action="store_true", help="ouvrir dans le navigateur")
    dashboard_cmd.set_defaults(func=command_dashboard)

    export_cmd = sub.add_parser("export", help="exporter les tables Gold en Parquet")
    export_cmd.add_argument(
        "--destination",
        help="répertoire de sortie (défaut : data/lakehouse/gold)",
    )
    export_cmd.set_defaults(func=command_export)

    status = sub.add_parser("status", help="compter les lignes des couches")
    status.set_defaults(func=command_status)
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(args.verbose)
    try:
        args.func(args)
    except (
        RuntimeError,
        ValueError,
        FileNotFoundError,
        duckdb.Error,
        subprocess.CalledProcessError,
    ) as exc:
        LOGGER.error("%s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
