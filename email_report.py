#!/usr/bin/env python3
"""
email_report.py

Static e-mail version of the dashboard. E-mail clients strip JavaScript and most
CSS, so the interactive dashboard.html renders empty there. This module builds
an e-mail-safe page instead: inline styles, table layout, and charts rendered
as PNG images (matplotlib) referenced by Content-ID. The numbers come from the
same deterministic layer as the dashboard (dashboard_data.py); the texts from
briefing.json.

CLI (local preview with the images embedded as data URIs):
    python email_report.py --data garmin_data.json --output email_preview.html
"""

import argparse
import base64
import io
import json
import os
from datetime import date
from html import escape

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

from dashboard_data import build_context  # noqa: E402
from generate_dashboard import today_snapshot  # noqa: E402
from platform_config import labels_for, platform_of  # noqa: E402
from references import references_for  # noqa: E402

# Light theme only: e-mail clients do not switch image colors with dark mode.
C = {
    "surface": "#ffffff", "page": "#f9f9f9", "text": "#191919", "text2": "#666666",
    "grid": "#e7e7e7", "axis": "#c2c2c2", "muted": "#b8b8b8", "band": "#ececec",
    "s1": "#257de0", "s2": "#f47230", "s3": "#00b894", "s4": "#f2a600",
    "obs": "#eef4fc", "int": "#eefaf6", "lim": "#fdf4e6", "warn": "#fff6e0",
}
FONT = "-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif"

INDICATORS = [
    ("carga", "Carga de treinamento"),
    ("sono", "Sono"),
    ("vfc", "VFC — variabilidade da frequência cardíaca"),
    ("fc_repouso", "Frequência cardíaca de repouso"),
    ("prontidao", "Recuperação e prontidão"),
    ("volume_intensidade", "Volume e intensidade dos treinos"),
]


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------

def num(v, dec=1):
    if v is None or (isinstance(v, float) and v != v):
        return "—"
    s = f"{v:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if dec and "," in s:
        s = s.rstrip("0").rstrip(",")
    return s


def hm(h):
    if h is None:
        return "—"
    t = round(h * 60)
    return f"{t // 60}h{t % 60:02d}"


def ddmm(iso):
    y, m, d = iso.split("-")
    return f"{d}/{m}"


# ---------------------------------------------------------------------------
# Charts (PNG)
# ---------------------------------------------------------------------------

def _axes(title_unit=None, height=2.3):
    fig, ax = plt.subplots(figsize=(6.4, height), dpi=150)
    fig.patch.set_facecolor(C["surface"])
    ax.set_facecolor(C["surface"])
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(C["axis"])
    ax.tick_params(colors=C["text2"], labelsize=7, length=0, pad=4)
    ax.grid(axis="y", color=C["grid"], linewidth=0.8)
    ax.set_axisbelow(True)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=4))
    if title_unit:
        ax.set_ylabel(title_unit, color=C["text2"], fontsize=7)
    return fig, ax


def _xdates(ax, rows):
    idx = list(range(len(rows)))
    step = max(1, len(rows) // 7)
    ticks = idx[::-1][::step][::-1]
    ax.set_xticks(ticks)
    ax.set_xticklabels([ddmm(rows[i]["date"]) for i in ticks])
    ax.set_xlim(-0.6, len(rows) - 0.4)
    return idx


def _legend(ax, ncol=4):
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=ncol, frameon=False,
              fontsize=7, labelcolor=C["text"], handlelength=1.4, borderaxespad=0.2)


def _series(rows, key):
    return [r.get(key) if isinstance(r.get(key), (int, float)) else float("nan") for r in rows]


def _line(ax, x, y, color, label, markers=False):
    ax.plot(x, y, color=color, linewidth=1.6, label=label, solid_capstyle="round",
            marker="o" if markers else None, markersize=3.2,
            markeredgecolor=C["surface"], markeredgewidth=0.8)


def _png(fig):
    buf = io.BytesIO()
    fig.tight_layout(pad=0.6)
    fig.savefig(buf, format="png", facecolor=C["surface"])
    plt.close(fig)
    return buf.getvalue()


def chart_carga(rows):
    fig, ax = _axes("TRIMP")
    x = _xdates(ax, rows)
    ax.bar(x, _series(rows, "trimp"), width=0.7, color=C["muted"], label="TRIMP do dia")
    _line(ax, x, _series(rows, "acute"), C["s1"], "Carga aguda (7d)")
    _line(ax, x, _series(rows, "chronic"), C["s2"], "Carga crônica (28d)")
    ax.set_ylim(bottom=0)
    _legend(ax)
    return _png(fig)


def chart_sono(rows):
    fig, ax = _axes("horas")
    x = _xdates(ax, rows)
    bottom = [0.0] * len(rows)
    for label, key, color in (("Profundo", "deep_h", C["s1"]), ("Leve", "light_h", C["s2"]),
                              ("REM", "rem_h", C["s3"]), ("Acordado", "awake_h", C["s4"])):
        vals = [r.get(key) or 0 for r in rows]
        ax.bar(x, vals, width=0.7, bottom=bottom, color=color, label=label,
               edgecolor=C["surface"], linewidth=0.8)
        bottom = [b + v for b, v in zip(bottom, vals)]
    ax.axhline(7, color=C["text2"], linewidth=0.9, linestyle=(0, (4, 4)), label="7 h (recomendação)")
    ax.set_ylim(bottom=0)
    _legend(ax, ncol=5)
    return _png(fig)


def chart_vfc(rows, band_label):
    fig, ax = _axes("ms")
    x = _xdates(ax, rows)
    low, up = _series(rows, "hrv_low"), _series(rows, "hrv_up")
    if any(v == v for v in low):
        ax.fill_between(x, low, up, color=C["band"], linewidth=0, label=band_label, step=None)
    _line(ax, x, _series(rows, "hrv"), C["s1"], "VFC da noite", markers=True)
    _line(ax, x, _series(rows, "hrv_weekly"), C["s2"], "Média de 7 dias")
    _legend(ax)
    return _png(fig)


def chart_single(rows, key, unit, ylim=None):
    fig, ax = _axes(unit)
    x = _xdates(ax, rows)
    _line(ax, x, _series(rows, key), C["s1"], None, markers=True)
    if ylim:
        ax.set_ylim(*ylim)
    return _png(fig)


def chart_battery(rows):
    fig, ax = _axes(None)
    x = _xdates(ax, rows)
    lo, hi = _series(rows, "bb_low"), _series(rows, "bb_high")
    heights = [h - l if h == h and l == l else 0 for l, h in zip(lo, hi)]
    ax.bar(x, heights, bottom=[l if l == l else 0 for l in lo], width=0.6, color=C["s1"])
    ax.set_ylim(0, 100)
    return _png(fig)


def chart_minutos(rows, activities):
    per = {}
    for a in activities:
        per[a["date"]] = per.get(a["date"], 0) + (a.get("duration_min") or 0)
    fig, ax = _axes("min")
    x = _xdates(ax, rows)
    ax.bar(x, [per.get(r["date"], 0) for r in rows], width=0.7, color=C["s1"])
    ax.set_ylim(bottom=0)
    return _png(fig)


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

class _Refs:
    """Numbers references in order of first citation, like the dashboard."""

    def __init__(self, catalog):
        self.by_id = {r["id"]: r for r in catalog}
        self.order = []

    def sup(self, ids):
        out = []
        for i in ids or []:
            if i not in self.by_id:
                continue
            if i not in self.order:
                self.order.append(i)
            out.append(f"[{self.order.index(i) + 1}]")
        return f' <sup style="color:{C["text2"]};font-size:10px">{"".join(out)}</sup>' if out else ""


def _p(text, size=14, color=None, extra=""):
    return (f'<p style="margin:0 0 10px;font-size:{size}px;line-height:1.5;'
            f'color:{color or C["text"]};{extra}">{text}</p>')


def _h(text, level=2):
    size = {1: 22, 2: 18, 3: 15}[level]
    return (f'<h{level} style="margin:22px 0 8px;font-size:{size}px;line-height:1.3;'
            f'color:{C["text"]};font-weight:700">{escape(text)}</h{level}>')


def _img(cid_or_uri, alt):
    return (f'<img src="{cid_or_uri}" alt="{escape(alt)}" width="600" '
            f'style="display:block;width:100%;max-width:600px;height:auto;border:0;margin:6px 0 4px">')


def _box(label, bg, items):
    if not items:
        return ""
    lis = "".join(f'<li style="margin:0 0 4px">{it}</li>' for it in items)
    return (f'<div style="background:{bg};border-radius:8px;padding:10px 12px;margin:8px 0">'
            f'<div style="font-size:12px;font-weight:700;color:{C["text"]};margin-bottom:4px">{label}</div>'
            f'<ul style="margin:0;padding-left:18px;font-size:13px;line-height:1.45;color:{C["text"]}">{lis}</ul></div>')


def _tiles(ctx, platform_name):
    spec = [
        ("sono_horas", "Sono por noite", "", 2, hm),
        ("vfc_noite_ms", "VFC noturna", " ms", 1, None),
        ("fc_repouso_bpm", "FC de repouso", " bpm", 1, None),
        ("prontidao", f"Prontidão ({platform_name})", "/100", 0, None),
        ("acwr", "ACWR", "", 2, None),
    ]
    cells = []
    for key, label, unit, dec, fmt in spec:
        s = (ctx.get("stats") or {}).get(key) or {}
        v = fmt(s.get("media_ultimos_7d")) if fmt else num(s.get("media_ultimos_7d"), dec) + (unit if s.get("media_ultimos_7d") is not None else "")
        d = s.get("diferenca_7d_vs_anteriores")
        if d is None:
            delta = "sem comparação"
        else:
            arrow = "▲" if d > 0 else "▼" if d < 0 else "■"
            sign = "+" if d > 0 else "−" if d < 0 else ""
            dv = f"{abs(d) * 60:.0f} min" if fmt else num(abs(d), dec) + unit
            prev = fmt(s.get("media_dias_anteriores")) if fmt else num(s.get("media_dias_anteriores"), dec)
            delta = f"{arrow} {sign}{dv} vs anterior ({prev})"
        cells.append(
            f'<td width="20%" valign="top" style="padding:4px">'
            f'<div style="background:{C["surface"]};border:1px solid #e3e3e3;border-radius:8px;padding:10px 8px">'
            f'<div style="font-size:11px;color:{C["text2"]}">{escape(label)}</div>'
            f'<div style="font-size:20px;font-weight:700;color:{C["text"]};margin:2px 0">{escape(v)}</div>'
            f'<div style="font-size:10px;color:{C["text2"]};line-height:1.3">{escape(delta)}</div></div></td>')
    return ('<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            f'style="border-collapse:collapse;margin:6px 0 4px"><tr>{"".join(cells)}</tr></table>'
            + _p("Média dos últimos 7 dias, comparada com a média dos dias anteriores do período.",
                 11, C["text2"]))


def build_email(data: dict, briefing: dict, embed: bool = False):
    """Return (subject_date, html, plain_text, images) where images is a list of
    (content_id, png_bytes). With embed=True the images are inlined as data URIs
    (local preview) and the list comes back empty."""
    platform = platform_of(data)
    lb = labels_for(platform)
    ctx = build_context(data)
    rows = ctx["rows"]
    T = today_snapshot(data)
    refs = _Refs(references_for(platform))
    B = briefing or {}
    inds = B.get("indicadores") or {}
    sources = {(a.get("source") or "").lower() for a in ctx.get("activities") or []}
    src = lb["name"] + (" + Strava" if "strava" in sources else "")

    images = []

    def img(name, png, alt):
        if embed:
            return _img("data:image/png;base64," + base64.b64encode(png).decode(), alt)
        cid = f"{name}@fitcoach"
        images.append((cid, png))
        return _img(f"cid:{cid}", alt)

    charts = {
        "carga": [("Carga diária (TRIMP) e médias de carga", chart_carga(rows),
                   "Barras: TRIMP de cada dia. Linhas: carga aguda (EWMA 7 dias) e crônica (EWMA 28 dias).")],
        "sono": [("Duração e estágios do sono (horas)", chart_sono(rows),
                  "Data = manhã em que você acordou. Linha tracejada: 7 h, mínimo recomendado para adultos.")],
        "vfc": [(lb.get("hrvTitle") or "VFC noturna (ms)", chart_vfc(rows, f"Faixa de base ({lb['name']})"),
                 lb["hrvCaption"])],
        "fc_repouso": [("Frequência cardíaca de repouso (bpm)", chart_single(rows, "rhr", "bpm"), "")],
        "prontidao": [
            (f"Prontidão para treino ({lb['readiness']}, 0–100)", chart_single(rows, "readiness", None, (0, 100)),
             lb["readinessCaption"]),
            (f"{lb['battery']} — mínimo e máximo do dia", chart_battery(rows), lb["batteryCaption"]),
        ],
        "volume_intensidade": [("Minutos de treino por dia", chart_minutos(rows, ctx.get("activities") or []),
                                f"Soma da duração das atividades de cada dia ({src}, sem duplicatas).")],
    }
    snapshot = {
        "carga": [(f"Carga aguda {lb['name']} (hoje)", num(T.get("garminAcuteLoad"), 0))],
        "sono": [("Pontuação de sono (última noite)", num(T.get("sleepScore"), 0))],
        "prontidao": [(f"{lb['battery']} agora", num(T.get("bodyBatteryNow"), 0))],
    }

    p = ctx.get("periodo") or {}
    parts = [
        _h("Entenda seus dados de treino, sono e recuperação", 1),
        _p(escape(f"Período: {ddmm(p['inicio'])} a {ddmm(p['fim'])} ({p['dias']} dias) · {src}")
           if p.get("inicio") else "Sem histórico disponível.", 12, C["text2"]),
    ]
    if B.get("aviso"):
        parts.append(f'<div style="background:{C["warn"]};border-radius:8px;padding:10px 12px;margin:10px 0;'
                     f'font-size:13px;color:{C["text"]}"><strong>Aviso:</strong> {escape(B["aviso"])}</div>')
    if ctx.get("missing"):
        parts.append(_p("Sem dados no período para: " + escape(", ".join(ctx["missing"])) + ".", 12, C["text2"]))
    parts += [_h("Resumo do período"), _p(escape(B.get("resumo") or "Resumo não disponível.")),
              _tiles(ctx, lb["name"])]

    for iid, title in INDICATORS:
        parts.append(_h(title))
        snap = [(k, v) for k, v in snapshot.get(iid, []) if v != "—"]
        if snap:
            parts.append(_p(" · ".join(f"{escape(k)}: <strong>{escape(v)}</strong>" for k, v in snap), 13))
        for ctitle, png, caption in charts.get(iid, []):
            parts.append(_p(f"<strong>{escape(ctitle)}</strong>", 13, extra="margin:10px 0 0"))
            parts.append(img(f"{iid}{len(images)}", png, ctitle))
            if caption:
                parts.append(_p(escape(caption), 11, C["text2"]))
        ind = inds.get(iid) or {}
        if ind.get("o_que_e"):
            parts.append(_p(f"<strong>O que é:</strong> {escape(ind['o_que_e'])}", 13))
            if ind.get("como_interpretar"):
                parts.append(_p(f"<strong>Como interpretar:</strong> {escape(ind['como_interpretar'])}"
                                + refs.sup(ind.get("refs")), 13))
        parts.append(_box("● Observado", C["obs"], [escape(t) for t in ind.get("observado") or []]))
        parts.append(_box("◆ Interpretação", C["int"],
                          [escape(it.get("texto", "")) + refs.sup(it.get("refs")) for it in ind.get("interpretacao") or []]))
        parts.append(_box("▲ Limitações", C["lim"], [escape(t) for t in ind.get("limitacoes") or []]))

    for key, title in (("relacoes", "Relação entre treino, sono e recuperação"), ("padroes", "Padrões, mudanças e tendências")):
        items = B.get(key) or []
        if not items:
            continue
        parts.append(_h(title))
        for it in items:
            body = []
            if it.get("observado"):
                body.append(f"<strong>Observado:</strong> {escape(it['observado'])}")
            if it.get("interpretacao"):
                body.append(f"<strong>Interpretação:</strong> {escape(it['interpretacao'])}" + refs.sup(it.get("refs")))
            if it.get("limitacao"):
                body.append(f"<strong>Limitação:</strong> {escape(it['limitacao'])}")
            parts.append(f'<div style="border-left:3px solid {C["s1"]};padding:2px 0 2px 10px;margin:10px 0">'
                         + _p(f"<strong>{escape(it.get('titulo') or '')}</strong>", 14, extra="margin:0 0 4px")
                         + "".join(_p(b, 13, extra="margin:0 0 4px") for b in body) + "</div>")

    if refs.order:
        parts.append(_h("Referências citadas"))
        def ref_li(r):
            link = (f' <a href="{escape(r["url"])}" style="color:{C["s1"]}">link</a>' if r.get("url") else "")
            return f'<li style="margin:0 0 4px">{escape(r["citation"])}{link}</li>'
        lis = "".join(ref_li(refs.by_id[i]) for i in refs.order)
        parts.append(f'<ol style="margin:0;padding-left:20px;font-size:12px;line-height:1.45;color:{C["text"]}">{lis}</ol>')

    parts.append(_p(
        f"Fontes dos dados: {escape(lb['source'])}{' e Strava' if 'strava' in sources else ''}. "
        "TRIMP, cargas EWMA, ACWR, médias e correlações são calculados pelo FitCoach. "
        "Textos educativos gerados por IA; não substituem orientação médica ou profissional. "
        "O dashboard interativo completo vai em anexo (abra no navegador).", 11, C["text2"], "margin-top:24px"))

    html = (
        '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"><title>FitCoach</title></head>'
        f'<body style="margin:0;padding:0;background:{C["page"]}">'
        f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:{C["page"]}"><tr><td align="center" style="padding:16px">'
        f'<table role="presentation" width="640" cellspacing="0" cellpadding="0" style="width:100%;max-width:640px;'
        f'background:{C["surface"]};border-radius:12px"><tr><td style="padding:20px;font-family:{FONT}">'
        + "".join(parts) +
        "</td></tr></table></td></tr></table></body></html>"
    )
    plain = (B.get("resumo") or "Resumo não disponível.") + "\n\nO dashboard interativo vai em anexo."
    return (data.get("metadata") or {}).get("date") or date.today().isoformat(), html, plain, images


def main():
    parser = argparse.ArgumentParser(description="Gera a versão para e-mail do dashboard (prévia local).")
    parser.add_argument("--data", default="garmin_data.json")
    parser.add_argument("--briefing", default="briefing.json")
    parser.add_argument("--output", default="email_preview.html")
    args = parser.parse_args()
    with open(args.data, encoding="utf-8") as f:
        data = json.load(f)
    briefing = {}
    if os.path.exists(args.briefing):
        with open(args.briefing, encoding="utf-8") as f:
            briefing = json.load(f)
    _, html, _, _ = build_email(data, briefing, embed=True)
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Prévia do e-mail salva em {args.output}")


if __name__ == "__main__":
    main()
