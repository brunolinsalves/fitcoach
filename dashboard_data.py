"""
dashboard_data.py

Deterministic data layer shared by interpret_briefing.py (AI prompt) and
generate_dashboard.py (charts). Every number shown or sent to the AI is
computed here from garmin_data.json — the AI never computes statistics.
"""

import math
import os
from datetime import date, timedelta

MAX_HR = int(os.getenv("MAX_HR", "189"))


def _h(seconds):
    return round(seconds / 3600, 2) if isinstance(seconds, (int, float)) else None


def build_daily_rows(data: dict) -> list[dict]:
    """Merge Garmin daily history and the training-load series by date."""
    hist = data.get("history") or {}
    load_by_date = {r["date"]: r for r in hist.get("load") or []}
    rows = []
    for d in hist.get("daily") or []:
        sl, hrv, rd = d.get("sleep") or {}, d.get("hrv") or {}, d.get("readiness") or {}
        bb = d.get("bodyBattery") or {}
        ld = load_by_date.get(d["date"], {})
        rows.append({
            "date": d["date"],
            "sleep_h": _h(sl.get("totalSeconds")),
            "deep_h": _h(sl.get("deepSeconds")),
            "light_h": _h(sl.get("lightSeconds")),
            "rem_h": _h(sl.get("remSeconds")),
            "awake_h": _h(sl.get("awakeSeconds")),
            "sleep_score": sl.get("score"),
            "sleep_need_h": round(sl["needMinutes"] / 60, 2) if sl.get("needMinutes") else None,
            "hrv": hrv.get("lastNightAvg"),
            "hrv_weekly": hrv.get("weeklyAvg"),
            "hrv_low": hrv.get("balancedLow"),
            "hrv_up": hrv.get("balancedUpper"),
            "hrv_status": hrv.get("status"),
            "rhr": d.get("restingHeartRate"),
            "readiness": rd.get("score"),
            "readiness_level": rd.get("level"),
            "bb_high": bb.get("high"),
            "bb_low": bb.get("low"),
            "stress": d.get("stressAvg"),
            "trimp": ld.get("trimp"),
            "acute": ld.get("acuteEWMA"),
            "chronic": ld.get("chronicEWMA"),
            "acwr": ld.get("acwr"),
        })
    # Load series may exist without Garmin daily history (or vice versa)
    if not rows and load_by_date:
        rows = [{"date": k, "trimp": v.get("trimp"), "acute": v.get("acuteEWMA"),
                 "chronic": v.get("chronicEWMA"), "acwr": v.get("acwr")}
                for k, v in sorted(load_by_date.items())]
    return rows


def _vals(rows, key):
    return [r[key] for r in rows if isinstance(r.get(key), (int, float))]


def _mean(v):
    return round(sum(v) / len(v), 2) if v else None


def _sd(v):
    if len(v) < 2:
        return None
    m = sum(v) / len(v)
    return round(math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1)), 2)


def metric_stats(rows: list[dict], key: str) -> dict:
    """Observed descriptive stats: last value, last-7-day mean vs previous days."""
    all_v = _vals(rows, key)
    last7 = _vals(rows[-7:], key)
    prev = _vals(rows[:-7], key)
    last = next((r[key] for r in reversed(rows) if isinstance(r.get(key), (int, float))), None)
    m7, mp = _mean(last7), _mean(prev)
    return {
        "n_dias_com_dado": len(all_v),
        "ultimo": last,
        "media_ultimos_7d": m7,
        "media_dias_anteriores": mp,
        "diferenca_7d_vs_anteriores": round(m7 - mp, 2) if m7 is not None and mp is not None else None,
        "media_periodo": _mean(all_v),
        "desvio_padrao_periodo": _sd(all_v),
        "minimo": min(all_v) if all_v else None,
        "maximo": max(all_v) if all_v else None,
    }


def pearson(xs, ys):
    pairs = [(x, y) for x, y in zip(xs, ys) if isinstance(x, (int, float)) and isinstance(y, (int, float))]
    n = len(pairs)
    if n < 5:
        return None, n
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    sxy = sum((x - mx) * (y - my) for x, y in pairs)
    sxx = sum((x - mx) ** 2 for x, _ in pairs)
    syy = sum((y - my) ** 2 for _, y in pairs)
    if sxx == 0 or syy == 0:
        return None, n
    return round(sxy / math.sqrt(sxx * syy), 2), n


RELATIONS = [
    # (id, label, x key, y key, lag in days applied to y)
    ("trimp_vfc_dia_seguinte", "Carga do dia (TRIMP) × VFC da noite seguinte", "trimp", "hrv", 1),
    ("trimp_prontidao_dia_seguinte", "Carga do dia (TRIMP) × prontidão da manhã seguinte", "trimp", "readiness", 1),
    ("sono_prontidao", "Horas de sono × prontidão na mesma manhã", "sleep_h", "readiness", 0),
    ("vfc_prontidao", "VFC da noite × prontidão na mesma manhã", "hrv", "readiness", 0),
    ("fcr_vfc", "FC de repouso × VFC da noite", "rhr", "hrv", 0),
    ("carga_aguda_prontidao", "Carga aguda (EWMA 7d) × prontidão", "acute", "readiness", 0),
]


def relation_pairs(rows, xk, yk, lag):
    pts = []
    for i, r in enumerate(rows):
        j = i + lag
        if j >= len(rows):
            break
        x, y = r.get(xk), rows[j].get(yk)
        if isinstance(x, (int, float)) and isinstance(y, (int, float)):
            pts.append({"x": x, "y": y, "date_x": r["date"], "date_y": rows[j]["date"]})
    return pts


def relations(rows: list[dict]) -> list[dict]:
    out = []
    for rid, label, xk, yk, lag in RELATIONS:
        pts = relation_pairs(rows, xk, yk, lag)
        r, n = pearson([p["x"] for p in pts], [p["y"] for p in pts])
        out.append({"id": rid, "descricao": label, "pearson_r": r, "n_pares": n})
    return out


def weekly_volume(activities: list[dict], end_date: str, days: int = 28) -> list[dict]:
    """Volume per 7-day block, counted back from end_date (last block = last 7 days)."""
    end = date.fromisoformat(end_date)
    blocks = []
    for b in range(days // 7):
        b_end = end - timedelta(days=7 * b)
        b_start = b_end - timedelta(days=6)
        acts = [a for a in activities if b_start.isoformat() <= a["date"] <= b_end.isoformat()]
        blocks.append({
            "inicio": b_start.isoformat(),
            "fim": b_end.isoformat(),
            "sessoes": len(acts),
            "minutos": round(sum(a.get("duration_min") or 0 for a in acts)),
            "km": round(sum(a.get("distance_km") or 0 for a in acts), 1),
            "trimp": round(sum(a.get("trimp") or 0 for a in acts), 1),
        })
    return list(reversed(blocks))


def activity_intensity(act: dict) -> dict:
    dur = act.get("duration_min") or 0
    hr = act.get("avg_hr")
    return {
        "pct_fcmax_media": round(100 * hr / MAX_HR) if hr else None,
        "trimp_por_min": round(act["trimp"] / dur, 2) if dur and act.get("trimp") is not None else None,
    }


STAT_KEYS = {
    "sono_horas": "sleep_h",
    "sono_pontuacao": "sleep_score",
    "sono_profundo_horas": "deep_h",
    "sono_rem_horas": "rem_h",
    "vfc_noite_ms": "hrv",
    "fc_repouso_bpm": "rhr",
    "prontidao": "readiness",
    "body_battery_max": "bb_high",
    "estresse_medio": "stress",
    "trimp_diario": "trimp",
    "carga_aguda_ewma": "acute",
    "carga_cronica_ewma": "chronic",
    "acwr": "acwr",
}


def build_context(data: dict) -> dict:
    """Everything the dashboard and the AI need, computed deterministically."""
    rows = build_daily_rows(data)
    hist = data.get("history") or {}
    acts = hist.get("activities") or []
    end_date = rows[-1]["date"] if rows else (data.get("metadata") or {}).get("date", date.today().isoformat())
    for a in acts:
        a.update(activity_intensity(a))
    missing = [label for label, key in STAT_KEYS.items() if not _vals(rows, key)]
    return {
        "periodo": {"inicio": rows[0]["date"] if rows else None, "fim": end_date, "dias": len(rows)},
        "rows": rows,
        "stats": {label: metric_stats(rows, key) for label, key in STAT_KEYS.items()},
        "relations": relations(rows),
        "weekly": weekly_volume(acts, end_date),
        "activities": acts,
        "missing": missing,
    }
