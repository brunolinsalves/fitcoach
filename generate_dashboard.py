#!/usr/bin/env python3
"""
generate_dashboard.py

Educational dashboard (HTML). Charts and numbers come straight from
garmin_data.json (via dashboard_data.py); the AI texts from briefing.json are
inserted as plain text and only cite references from references.py.
"""

import argparse
import json
import os
from datetime import datetime
from pathlib import Path

from dashboard_data import build_context
from references import REFERENCES


def today_snapshot(data: dict) -> dict:
    """Values the watch reports today (Garmin's own algorithms)."""
    m = data.get("metrics") or {}
    ts, hrv, tr = m.get("trainingStatus") or {}, m.get("hrv") or {}, m.get("trainingReadiness") or {}
    sl, bb = m.get("sleep") or {}, m.get("bodyBattery") or {}
    return {
        "garminAcuteLoad": ts.get("acuteLoad"),
        "garminChronicLoad": ts.get("chronicLoad"),
        "garminAcwr": ts.get("acwr"),
        "garminAcwrStatus": ts.get("acwrStatus"),
        "trainingStatus": ts.get("trainingStatus"),
        "loadBalance": ts.get("loadBalance"),
        "hrvStatus": hrv.get("status"),
        "readinessLevel": tr.get("level"),
        "readinessFeedback": tr.get("feedbackShort"),
        "sleepScore": sl.get("sleepScore"),
        "bodyBatteryNow": bb.get("current"),
        "vo2max": ts.get("vo2Max"),
    }


def main():
    project_dir = Path(__file__).parent.resolve()
    parser = argparse.ArgumentParser(description="Generate the educational HTML dashboard.")
    parser.add_argument("--garmin-data", default="garmin_data.json")
    parser.add_argument("--briefing", default="briefing.json")
    parser.add_argument("--output", default="dashboard.html")
    args = parser.parse_args()

    def resolve(p):
        return p if os.path.isabs(p) else str(project_dir / p)

    with open(resolve(args.garmin_data), encoding="utf-8") as f:
        data = json.load(f)

    briefing = {}
    bpath = resolve(args.briefing)
    if os.path.exists(bpath):
        try:
            with open(bpath, encoding="utf-8") as f:
                briefing = json.load(f)
        except json.JSONDecodeError:
            briefing = {}
    if not briefing:
        briefing = {"aviso": "Nenhum conteúdo da IA encontrado (briefing.json ausente ou inválido)."}

    ctx = build_context(data)
    payload = {
        "ctx": ctx,
        "today": today_snapshot(data),
        "briefing": briefing,
        "references": REFERENCES,
        "maxHr": (data.get("metrics") or {}).get("trainingStatus", {}).get("loadCalculationParams", {}).get("maxHR"),
        "generatedAt": datetime.now().strftime("%d/%m/%Y %H:%M"),
    }
    # Safe to embed inside <script type="application/json">
    blob = json.dumps(payload, ensure_ascii=False, default=str).replace("</", "<\\/")

    template = (project_dir / "dashboard_template.html").read_text(encoding="utf-8")
    html = template.replace("__DASHBOARD_DATA__", blob)

    out = resolve(args.output)
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Dashboard written to {out}")


if __name__ == "__main__":
    main()
