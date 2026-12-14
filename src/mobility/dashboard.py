"""Dashboard HTML autonome construit depuis les tables Gold.

Cinq questions métier + un panneau ops, dans un seul fichier lisible hors ligne.
Plotly est embarqué : aucune connexion réseau nécessaire pour la démo.
"""

from __future__ import annotations

import html
import webbrowser
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
from plotly.offline import get_plotlyjs

from .config import settings
from .duckdb_utils import connect
from .logging_utils import get_logger
from .quality import latest as latest_quality

LOGGER = get_logger(__name__)
PALETTE = ["#0b4f6c", "#0e7490", "#14b8a6", "#f59e0b", "#64748b", "#b42318", "#7c3aed"]
TEMPLATE = "plotly_white"


def _kpi(label: str, value: str, hint: str = "") -> str:
    return (
        f'<div class="kpi"><span class="kpi-label">{html.escape(label)}</span>'
        f'<strong>{html.escape(value)}</strong>'
        f'<span class="kpi-hint">{html.escape(hint)}</span></div>'
    )


def _fig_html(fig: go.Figure) -> str:
    return pio.to_html(
        fig,
        include_plotlyjs=False,
        full_html=False,
        config={"displayModeBar": False, "responsive": True},
    )


def _style(fig: go.Figure, height: int = 360) -> go.Figure:
    fig.update_layout(
        template=TEMPLATE,
        height=height,
        margin=dict(l=10, r=10, t=44, b=10),
        font=dict(family="Segoe UI, system-ui, sans-serif", color="#12203a", size=12),
        title_text="",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


def _load_frames(con: duckdb.DuckDBPyConnection) -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    frames["fact_kpi"] = con.execute(
        """
        SELECT count(*) AS trips,
               count(DISTINCT pickup_zone_id) AS zones,
               min(trip_date) AS min_date,
               max(trip_date) AS max_date,
               round(sum(co2_kg), 1) AS co2_kg,
               round(avg(duration_min), 1) AS avg_duration,
               round(sum(distance_km), 1) AS distance_km
        FROM gold.fact_trips
        """
    ).fetchdf()
    if int(frames["fact_kpi"].iloc[0]["trips"] or 0) == 0:
        raise RuntimeError("gold.fact_trips est vide : lancez `mobility demo` ou dbt build.")

    frames["daily"] = con.execute(
        """
        WITH main_month AS (
            SELECT date_trunc('month', trip_date) AS month, count(*) AS trips
            FROM gold.fact_trips
            GROUP BY 1 ORDER BY trips DESC LIMIT 1
        )
        SELECT trip_date, count(*) AS trips, round(avg(duration_min), 2) AS avg_duration
        FROM gold.fact_trips
        WHERE date_trunc('month', trip_date) = (SELECT month FROM main_month)
        GROUP BY 1 ORDER BY 1
        """
    ).fetchdf()

    frames["demand"] = con.execute(
        """
        WITH top_zones AS (
            SELECT pickup_zone_id, sum(trip_count) AS trips
            FROM gold.agg_demand_hourly
            GROUP BY 1 ORDER BY trips DESC LIMIT 10
        )
        SELECT z.zone_name, a.hour, sum(a.trip_count) AS trip_count
        FROM gold.agg_demand_hourly a
        JOIN top_zones t ON a.pickup_zone_id = t.pickup_zone_id
        JOIN gold.dim_zone z ON a.pickup_zone_id = z.zone_id
        GROUP BY 1, 2
        ORDER BY 1, 2
        """
    ).fetchdf()

    frames["congestion"] = con.execute(
        """
        WITH top_boroughs AS (
            SELECT borough FROM gold.agg_congestion
            WHERE borough NOT IN ('Unknown', 'N/A')
            GROUP BY 1 ORDER BY sum(trip_count) DESC LIMIT 4
        )
        SELECT hour, borough,
               round(median(avg_speed_kmh), 1) AS median_speed_kmh,
               sum(trip_count) AS trips
        FROM gold.agg_congestion
        WHERE borough IN (SELECT borough FROM top_boroughs)
        GROUP BY 1, 2 ORDER BY 1
        """
    ).fetchdf()

    frames["weather"] = con.execute(
        """
        SELECT coalesce(weather_condition, 'unknown') AS condition,
               count(*) AS trips,
               round(avg(duration_min), 1) AS avg_duration,
               round(avg(precipitation_mm), 2) AS precipitation_mm
        FROM gold.fact_trips
        GROUP BY 1 ORDER BY trips DESC
        """
    ).fetchdf()

    frames["co2"] = con.execute(
        """
        SELECT borough, round(sum(co2_kg), 1) AS co2_kg, sum(trip_count) AS trips
        FROM gold.agg_co2
        GROUP BY 1 ORDER BY co2_kg DESC
        """
    ).fetchdf()

    frames["quarantine"] = con.execute(
        """
        SELECT reject_reason, count(*) AS rows
        FROM silver.quarantine_trips
        GROUP BY 1 ORDER BY rows DESC
        """
    ).fetchdf()

    frames["runs"] = con.execute(
        """
        SELECT step, started_at, finished_at, status, rows_affected, details
        FROM ops.pipeline_runs
        ORDER BY started_at DESC LIMIT 8
        """
    ).fetchdf()
    frames["quality"] = pd.DataFrame(latest_quality(con))
    frames["summary"] = con.execute("SELECT * FROM ops.quality_summary").fetchdf()
    return frames


def _build_figures(frames: dict[str, pd.DataFrame]) -> dict[str, go.Figure]:
    figures: dict[str, go.Figure] = {}

    demand = frames["demand"]
    if not demand.empty:
        matrix = demand.pivot_table(
            index="zone_name", columns="hour", values="trip_count", fill_value=0
        )
        matrix = matrix.reindex(columns=range(24), fill_value=0)
        demand_fig = _style(
            go.Figure(
                data=go.Heatmap(
                    z=matrix.values,
                    x=matrix.columns,
                    y=matrix.index,
                    colorscale="Teal",
                    colorbar=dict(title="trajets"),
                    hovertemplate="Zone %{y}<br>Heure %{x}h<br>%{z} trajets<extra></extra>",
                )
            ).update_layout(xaxis_title="Heure", yaxis_title=""),
            420,
        )
        demand_fig.update_layout(margin=dict(l=215, r=10, t=44, b=10))
        figures["demand"] = demand_fig

    daily = frames["daily"].copy()
    daily["trips_7d"] = daily["trips"].rolling(7, min_periods=1).mean().round(0)
    daily = daily.rename(columns={"trips": "trajets", "trips_7d": "moyenne 7 jours"})
    figures["daily"] = _style(
        px.line(
            daily,
            x="trip_date",
            y=["trajets", "moyenne 7 jours"],
            labels={"value": "trajets", "trip_date": "", "variable": ""},
            color_discrete_sequence=[PALETTE[1], PALETTE[3]],
        ),
        360,
    )

    congestion = frames["congestion"]
    if not congestion.empty:
        figures["congestion"] = _style(
            px.line(
                congestion,
                x="hour",
                y="median_speed_kmh",
                color="borough",
                markers=True,
                labels={"hour": "Heure", "median_speed_kmh": "km/h (médiane)", "borough": ""},
                color_discrete_sequence=PALETTE,
            ),
            360,
        )

    weather = frames["weather"].copy()
    if not weather.empty:
        weather["trips_label"] = weather["trips"].map(
            lambda value: f"{value:,.0f}".replace(",", " ")
        )
        fig = px.bar(
            weather,
            x="condition",
            y="avg_duration",
            text="trips_label",
            color="condition",
            color_discrete_sequence=PALETTE,
            labels={"condition": "", "avg_duration": "durée moyenne (min)"},
        )
        fig.update_traces(texttemplate="%{text} trajets", textposition="outside")
        figures["weather"] = _style(fig, 360)

    co2 = frames["co2"]
    if not co2.empty:
        figures["co2"] = _style(
            px.bar(
                co2,
                x="borough",
                y="co2_kg",
                color="co2_kg",
                color_continuous_scale="Teal",
                labels={"borough": "", "co2_kg": "kg CO₂ estimés"},
            ).update_layout(coloraxis_showscale=False),
            360,
        )

    quarantine = frames["quarantine"]
    if not quarantine.empty:
        figures["quarantine"] = _style(
            px.bar(
                quarantine,
                x="rows",
                y="reject_reason",
                orientation="h",
                color="rows",
                color_continuous_scale="OrRd",
                labels={"rows": "lignes", "reject_reason": ""},
            ).update_layout(coloraxis_showscale=False),
            320,
        )
    return figures


def _quality_table(frame: pd.DataFrame) -> str:
    if frame.empty:
        return '<p class="muted">Aucun contrôle exécuté.</p>'
    rows = []
    for _, row in frame.iterrows():
        status = str(row["status"])
        css = {"pass": "ok", "warn": "warn", "fail": "fail", "skip": "muted"}.get(status, "muted")
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(row['check_name']))}</td>"
            f"<td>{html.escape(str(row['table_name']))}</td>"
            f"<td>{html.escape(str(row['severity']))}</td>"
            f'<td><span class="badge {css}">{html.escape(status)}</span></td>'
            f"<td>{int(row['failed_rows'] or 0):,}</td>"
            f"<td>{html.escape(str(row['details'] or ''))}</td>"
            "</tr>"
        )
    return (
        '<div class="table-wrap"><table><thead><tr>'
        "<th>Contrôle</th><th>Table</th><th>Sévérité</th><th>Statut</th><th>Échecs</th><th>Description</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>"
    )


def _runs_table(frame: pd.DataFrame) -> str:
    if frame.empty:
        return '<p class="muted">Aucun run enregistré.</p>'
    rows = []
    for _, row in frame.iterrows():
        duration = ""
        if pd.notna(row["started_at"]) and pd.notna(row["finished_at"]):
            duration = f"{(row['finished_at'] - row['started_at']).total_seconds():.1f} s"
        css = "ok" if row["status"] == "success" else "fail"
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(row['step']))}</td>"
            f'<td><span class="badge {css}">{html.escape(str(row["status"]))}</span></td>'
            f"<td>{int(row['rows_affected'] or 0):,}</td>"
            f"<td>{html.escape(duration)}</td>"
            f"<td>{html.escape(str(row['details'] or ''))}</td>"
            "</tr>"
        )
    return (
        '<div class="table-wrap"><table><thead><tr>'
        "<th>Étape</th><th>Statut</th><th>Lignes</th><th>Durée</th><th>Détails</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>"
    )


def build(
    con: duckdb.DuckDBPyConnection | None = None,
    *,
    output_path: Path | None = None,
    open_browser: bool = False,
) -> Path:
    """Construit le dashboard et retourne le chemin du fichier HTML."""
    own_connection = con is None
    con = con or connect()
    frames = _load_frames(con)
    figures = _build_figures(frames)
    if own_connection:
        con.close()

    kpi = frames["fact_kpi"].iloc[0]
    summary = frames["summary"].iloc[0]
    min_date = kpi["min_date"]
    max_date = kpi["max_date"]
    period = f"{min_date:%d/%m/%Y} → {max_date:%d/%m/%Y}" if pd.notna(min_date) else "—"
    quarantine_rate = float(summary["quarantine_rate_pct"] or 0)
    weather_cov = 100 - float(summary["missing_weather_rate_pct"] or 0)

    kpis = "".join(
        [
            _kpi("Trajets analysés", f"{int(kpi['trips']):,}", period),
            _kpi("Zones couvertes", f"{int(kpi['zones'])}", "sur 265 zones TLC"),
            _kpi("CO₂ estimé", f"{float(kpi['co2_kg']):,.0f} kg", "distance × 0,192 kg/km"),
            _kpi("Durée moyenne", f"{float(kpi['avg_duration']):.1f} min", "par trajet"),
            _kpi("Quarantaine", f"{quarantine_rate:.2f} %", "objectif < 2 %"),
            _kpi("Couverture météo", f"{weather_cov:.1f} %", "objectif > 95 %"),
        ]
    )

    panels = [
        ("daily", "Demande dans le temps", "Où et quand la demande est-elle la plus forte ?"),
        ("demand", "Demande par zone", "Top 10 zones × heure — heatmap"),
        ("congestion", "Congestion", "Vitesse médiane par heure et borough"),
        ("weather", "Météo", "Pluie, neige, ciel clair : quel impact ?"),
        ("co2", "Empreinte carbone", "Émissions estimées par borough"),
        ("quarantine", "Qualité", "Motifs de mise en quarantaine"),
    ]
    cards = []
    for key, title, subtitle in panels:
        figure = figures.get(key)
        if figure is None:
            continue
        cards.append(
            f'<section class="chart-card"><div class="chart-head"><h3>{html.escape(title)}</h3>'
            f'<p>{html.escape(subtitle)}</p></div>{_fig_html(figure)}</section>'
        )

    quality_table = _quality_table(frames["quality"])
    runs_table = _runs_table(frames["runs"])

    document = f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mobilité urbaine — Lakehouse dashboard</title>
<style>
:root {{
  --ink:#12203a; --muted:#5b6b82; --primary:#0b4f6c; --accent:#0e7490;
  --bg:#f3f6fa; --card:#ffffff; --line:#dde5ee; --soft:#eef6fa;
  --ok:#0f766e; --warn:#8a5a00; --fail:#b42318;
}}
* {{ box-sizing: border-box; }}
body {{ margin:0; background:var(--bg); color:var(--ink);
       font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif; }}
.hero {{ background:linear-gradient(135deg,#062c3d,#0b4f6c 55%,#0e7490);
         color:#fff; padding:38px 0 30px; }}
.wrap {{ max-width:1360px; margin:0 auto; padding:0 24px; }}
.kicker {{ font-size:11px; letter-spacing:.16em; text-transform:uppercase;
           opacity:.82; font-weight:700; }}
h1 {{ font-size:32px; margin:6px 0 8px; letter-spacing:-.02em; }}
h1 span {{ color:#bae6fd; }}
.lead {{ margin:0; color:#dbe8f3; max-width:780px; }}
.meta {{ font-size:12px; color:#cfe4f2; margin-top:10px; }}
.kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:12px;
         margin:22px 0 0; }}
.kpi {{ background:rgba(255,255,255,.09); border:1px solid rgba(255,255,255,.18);
        border-radius:14px; padding:14px 16px; }}
.kpi-label {{ display:block; font-size:11px; text-transform:uppercase; letter-spacing:.07em;
              color:#cfe4f2; }}
.kpi strong {{ display:block; font-size:24px; line-height:1.2; margin:4px 0 2px; }}
.kpi-hint {{ font-size:11.5px; color:#dbe8f3; }}
main {{ padding:26px 0 48px; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(520px,1fr)); gap:18px; }}
.chart-card {{ background:var(--card); border:1px solid var(--line); border-radius:16px;
               padding:16px 18px 8px; box-shadow:0 1px 2px rgba(16,24,40,.04); min-width:0; }}
.chart-head h3 {{ margin:0; color:var(--primary); font-size:17px; }}
.chart-head p {{ margin:2px 0 4px; color:var(--muted); font-size:12.5px; }}
.card {{ background:var(--card); border:1px solid var(--line); border-radius:16px;
         padding:20px 22px; margin-top:18px; }}
.card h2 {{ margin:0 0 4px; font-size:21px; color:var(--primary); }}
.card p.sub {{ margin:0 0 12px; color:var(--muted); font-size:13px; }}
.table-wrap {{ overflow-x:auto; border:1px solid var(--line); border-radius:12px; }}
table {{ width:100%; border-collapse:collapse; font-size:13px; min-width:680px; }}
th {{ background:var(--soft); text-align:left; padding:9px 11px; color:var(--primary);
      font-size:10.5px; text-transform:uppercase; letter-spacing:.05em; }}
td {{ padding:8px 11px; border-top:1px solid var(--line); vertical-align:top; }}
tbody tr:nth-child(even) {{ background:#fbfdff; }}
.badge {{ display:inline-block; padding:1px 8px; border-radius:999px; font-size:10.5px;
          font-weight:700; text-transform:uppercase; letter-spacing:.04em; }}
.badge.ok {{ background:#ecfdf5; color:var(--ok); }}
.badge.warn {{ background:#fffbeb; color:var(--warn); }}
.badge.fail {{ background:#fef2f2; color:var(--fail); }}
.muted {{ color:var(--muted); }}
footer {{ padding:10px 0 40px; color:var(--muted); font-size:12px; text-align:center; }}
@media (max-width:700px) {{ .grid {{ grid-template-columns:1fr; }} h1 {{ font-size:26px; }} }}
@media print {{ body {{ background:#fff; }} .hero {{ background:#0b4f6c !important;
  -webkit-print-color-adjust:exact; print-color-adjust:exact; }} }}
</style>
<script>{get_plotlyjs()}</script>
</head>
<body>
<header class="hero">
  <div class="wrap">
    <div class="kicker">Cloud Lakehouse · Mobilité urbaine · Projet académique 2027</div>
    <h1>Dashboard <span>mobilité urbaine</span></h1>
    <p class="lead">Pipeline 100 % local : NYC TLC + Open-Meteo → Bronze → Silver (DuckDB)
      → Gold (dbt) → Plotly. Coût : 0 $, aucune carte bancaire.</p>
    <div class="meta">Généré le {datetime.now():%d/%m/%Y à %H:%M} ·
      période {html.escape(period)} · moteur local DuckDB</div>
    <div class="kpis">{kpis}</div>
  </div>
</header>
<main class="wrap">
  <div class="grid">{''.join(cards)}</div>
  <section class="card">
    <h2>Qualité des données</h2>
    <p class="sub">Dernier résultat de chaque contrôle. Un échec P1 bloque la publication Gold.</p>
    {quality_table}
  </section>
  <section class="card">
    <h2>Observabilité</h2>
    <p class="sub">Derniers runs du pipeline (équivalent local de ops.pipeline_runs).</p>
    {runs_table}
  </section>
</main>
<footer>Cloud Lakehouse Mobilité urbaine · Zakaria Ezzaami · INPT · Projet académique 2027 ·
  stack open source 0 $</footer>
</body>
</html>
"""
    destination = Path(output_path or settings.dashboard_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(document, encoding="utf-8")
    LOGGER.info("Dashboard généré : %s (%.0f Ko)", destination, destination.stat().st_size / 1024)
    if open_browser:
        webbrowser.open(destination.resolve().as_uri())
    return destination
