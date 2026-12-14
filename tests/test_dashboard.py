"""Tests du dashboard HTML autonome."""

from __future__ import annotations

import pandas as pd
from plotly import graph_objects as go

from mobility import dashboard


def test_plotly_bundle_is_loaded_before_charts(tmp_path, monkeypatch) -> None:
    """plotly.js doit être dans <head> : sinon Plotly.newPlot échoue."""
    frames = {
        "fact_kpi": pd.DataFrame(
            [
                {
                    "trips": 10,
                    "zones": 2,
                    "co2_kg": 1.5,
                    "avg_duration": 12.0,
                    "min_date": pd.Timestamp("2024-01-01"),
                    "max_date": pd.Timestamp("2024-01-02"),
                }
            ]
        ),
        "summary": pd.DataFrame(
            [{"quarantine_rate_pct": 1.0, "missing_weather_rate_pct": 0.0}]
        ),
        "quality": pd.DataFrame(
            columns=[
                "check_name",
                "table_name",
                "severity",
                "status",
                "failed_rows",
                "details",
            ]
        ),
        "runs": pd.DataFrame(
            columns=["step", "status", "rows_affected", "started_at", "finished_at", "details"]
        ),
    }

    monkeypatch.setattr(dashboard, "_load_frames", lambda con: frames)
    monkeypatch.setattr(
        dashboard, "_build_figures", lambda loaded: {"daily": go.Figure()}
    )

    output = tmp_path / "dashboard.html"
    dashboard.build(con=object(), output_path=output)
    html = output.read_text(encoding="utf-8")

    bundle = html.index("window.Plotly = Plotly")
    head_end = html.index("</head>")
    chart = html.index("window.PLOTLYENV=window.PLOTLYENV || {};")

    assert bundle < head_end, "plotly.js doit être chargé dans <head>"
    assert bundle < chart, "plotly.js doit précéder les appels Plotly.newPlot"
