"""Utseende, norske tall og grafer. Samme stil på alle sidene."""

from __future__ import annotations

import html
from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

INK, MUTED, GRID = "#003a3a", "#5b7373", "#e9e4da"
TEAL, CORAL, PURPLE, OCHRE = "#009188", "#e8663a", "#7b5ea7", "#b98300"
SOFT = "#b9d9d5"
STATUS = {
    "Bra": ("✓", "#e2f2ea", "#14603b"),
    "Under mål": ("!", "#fdf0cf", "#6f4e00"),
    "Taper penger": ("↓", "#fbe0d8", "#8a2a10"),
    "Mangler varekost": ("?", "#ece8e0", "#4a5a5a"),
    "Uten mål": ("–", "#ece8e0", "#4a5a5a"),
}
MONTHS = ["jan", "feb", "mars", "april", "mai", "juni", "juli", "aug", "sep", "okt", "nov", "des"]
NBSP = " "

CSS = """
<style>
.block-container {max-width: 1280px; padding-top: 4.4rem; padding-bottom: 4rem;}
h1 {font-size: 1.75rem !important; letter-spacing: -.02em; padding-bottom: 0 !important;}
h2 {font-size: 1.3rem !important; letter-spacing: -.01em;}
h3 {font-size: 1.05rem !important;}
[data-testid="stMetric"] {background: #fff; border: 1px solid #e6ddcf; border-radius: 14px; padding: 14px 16px; height: 100%;}
[data-testid="stMetricLabel"] p {color: #5b7373; font-size: .84rem;}
[data-testid="stMetricValue"] {font-size: 1.5rem; font-weight: 600;}
[data-testid="stMetricDelta"] {font-size: .8rem;}
.st-key-hero {background: #003a3a; border-radius: 20px; padding: 28px 30px;}
.hero p {color: #cfe3e0; margin: 0; font-size: .98rem; line-height: 1.5;}
.hero .answer {color: #fff; font-size: 2.5rem; font-weight: 700; letter-spacing: -.03em; line-height: 1.12; margin: 2px 0 8px;}
.split {display: grid; gap: 9px;}
.split div.row {display: grid; grid-template-columns: minmax(118px, 170px) 1fr 58px; gap: 12px; align-items: center; color: #fff; font-size: .9rem;}
.split .track {height: 12px;}
.split .fill {height: 12px; border-radius: 0 4px 4px 0; min-width: 2px;}
.split .num {text-align: right; font-weight: 600; font-variant-numeric: tabular-nums;}
.todo {background: #fff; border: 1px solid #e6ddcf; border-radius: 14px; padding: 4px 18px;}
.todo .item {display: flex; justify-content: space-between; gap: 14px; align-items: center; padding: 11px 0; border-top: 1px solid #f0eade; font-size: .92rem;}
.todo .item:first-child {border-top: 0;}
.todo small {color: #5b7373; display: block; font-size: .82rem;}
.chip {display: inline-block; white-space: nowrap; border-radius: 99px; padding: 3px 11px; font-size: .8rem; font-weight: 600;}
.st-key-card, [class*="st-key-card_"] {background: #fff; border: 1px solid #e6ddcf; border-radius: 16px; padding: 18px 20px 10px;}
@media (max-width: 640px) {
  .hero .answer {font-size: 1.9rem;}
  .st-key-hero {padding: 22px 18px;}
  .split div.row {grid-template-columns: 108px 1fr 50px; gap: 8px; font-size: .84rem;}
}
</style>
"""


# --- Tall --------------------------------------------------------------------

def number(value, decimals: int = 0) -> str:
    if value is None or pd.isna(value):
        return "–"
    text = f"{abs(value):,.{decimals}f}".replace(",", NBSP).replace(".", ",")
    negative = value < 0 and float(f"{abs(value):.{decimals}f}") != 0
    return f"−{text}" if negative else text


def kr(value, decimals: int = 0) -> str:
    return "–" if value is None or pd.isna(value) else f"{number(value, decimals)}{NBSP}kr"


def pct(value, decimals: int = 0) -> str:
    return "–" if value is None or pd.isna(value) else f"{number(value * 100, decimals)}{NBSP}%"


def day(value, year: bool = False) -> str:
    return f"{value.day}. {MONTHS[value.month - 1]}" + (f" {value.year}" if year else "")


def safe(text) -> str:
    """Hindrer at «11. des» blir til en nummerert liste i markdown."""
    return str(text).replace(". ", "\\. ", 1)


def plural(count: int, one: str, many: str) -> str:
    return f"{number(count)}{NBSP}{one if count == 1 else many}"


# --- Elementer ---------------------------------------------------------------

def card(key: str):
    return st.container(key=f"card_{key}")


def chip(status: str) -> str:
    icon, background, color = STATUS[status]
    return f'<span class="chip" style="background:{background};color:{color}">{icon} {status}</span>'


def todo(items: list[tuple[str, str, str]]) -> None:
    """Liste med (tittel, undertekst, html til høyre)."""
    rows = "".join(
        f'<div class="item"><div>{html.escape(title)}<small>{html.escape(sub)}</small></div>{right}</div>'
        for title, sub, right in items
    )
    st.html(f'<div class="todo">{rows}</div>')


def delta(now: float, before: float | None, percent: bool = False) -> str | None:
    if before is None or pd.isna(before):
        return None
    if percent:
        return f"{(now - before) * 100:+.1f}".replace(".", ",") + " prosentpoeng"
    if before <= 0:
        return None
    return f"{(now / before - 1) * 100:+.0f}{NBSP}%"


def table(
    df: pd.DataFrame,
    money: tuple = (),
    percent: tuple = (),
    integer: tuple = (),
    dates: tuple = (),
    height: int | None = None,
    key: str | None = None,
    bold_last: bool = False,
) -> None:
    style = df.style.format({c: kr for c in money} | {c: pct for c in percent} | {c: number for c in integer}
                            | {c: (lambda v: "–" if pd.isna(v) else v.strftime("%d.%m.%Y")) for c in dates},
                            na_rep="–")
    if "Status" in df.columns and df["Status"].isin(STATUS).all():
        style = style.map(lambda s: f"background-color:{STATUS[s][1]};color:{STATUS[s][2]}", subset=["Status"])
    if bold_last and len(df):
        last = df.index[-1]
        style = style.apply(lambda row: ["font-weight:700" if row.name == last else ""] * len(row), axis=1)
    options = {"height": height} if height else {}
    st.dataframe(style, width="stretch", hide_index=True, key=key, **options)


# --- Grafer ------------------------------------------------------------------

def _finish(fig: go.Figure, height: int, legend: bool = False, key: str | None = None,
            zero: bool = True) -> None:
    fig.update_layout(
        height=height,
        margin=dict(l=4, r=8, t=34 if legend else 10, b=4),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Montserrat, sans-serif", size=12, color=INK),
        separators=", ",
        showlegend=legend,
        legend=dict(orientation="h", y=1.0, yanchor="bottom", x=0, title=None),
        hoverlabel=dict(bgcolor="#fff", bordercolor="#e6ddcf", font=dict(family="Montserrat, sans-serif", color=INK)),
        barcornerradius=4,
        dragmode=False,
    )
    fig.update_xaxes(showgrid=False, zeroline=False, tickfont_color=MUTED, automargin=True, fixedrange=True)
    fig.update_yaxes(gridcolor=GRID, zeroline=zero, zerolinecolor="#cfc7b8", tickfont_color=MUTED,
                     automargin=True, fixedrange=True)
    st.plotly_chart(fig, width="stretch", theme=None, key=key, config={"displayModeBar": False})


def _date_ticks(index, wanted: int = 7) -> dict:
    step = max(1, -(-len(index) // wanted))
    picked = list(index)[::step]
    return dict(tickmode="array", tickvals=picked, ticktext=[day(d) for d in picked])


def columns(index, series: dict[str, tuple], unit: str = "kr", height: int = 280, dates: str | None = "uke",
            key: str | None = None, reference: tuple[float, str] | None = None) -> None:
    """Stolper. series = {navn: (verdier, farge)}. dates: «uke», «dag» eller None for tekst på aksen."""
    fig = go.Figure()
    fmt = "%{customdata}"
    prefix = {"uke": "Uken fra ", "dag": ""}.get(dates, "")
    labels = [prefix + day(d, True) for d in index] if dates else [str(i) for i in index]
    show = (lambda v: kr(v)) if unit == "kr" else (lambda v: f"{number(v)} {unit}".strip())
    for name, (values, color) in series.items():
        values = list(values)
        fig.add_bar(
            x=list(index), y=values, name=name, marker_color=color, customdata=[show(v) for v in values],
            hovertext=labels,
            hovertemplate=f"%{{hovertext}}<br>{name}: <b>{fmt}</b><extra></extra>",
        )
    fig.update_layout(barmode="group", bargap=0.28 if len(index) > 3 else 0.6, bargroupgap=0.06)
    if dates:
        fig.update_xaxes(**_date_ticks(index))
    else:
        fig.update_xaxes(type="category")
        if len(index) < 4:
            fig.update_xaxes(range=[-1.5, len(index) + 0.5])
    if reference:
        value, text = reference
        fig.add_hline(y=value, line=dict(color=MUTED, width=1.5, dash="6px,4px"), annotation_text=text,
                      annotation_position="top right", annotation_font_color=INK)
    fig.update_yaxes(tickformat=",.0f", rangemode="tozero")
    _finish(fig, height, legend=len(series) > 1, key=key)


def line(index, values, name: str, unit: str = "kr", height: int = 260, key: str | None = None,
         reference: tuple[float, str] | None = None, color: str = TEAL) -> None:
    fig = go.Figure()
    show = kr if unit == "kr" else (lambda v: f"{number(v)} {unit}")
    fig.add_scatter(x=list(index), y=list(values), mode="lines+markers" if len(index) < 40 else "lines", name=name,
                    line=dict(color=color, width=2), marker=dict(size=8, line=dict(color="#fff", width=2)),
                    customdata=[[day(d, True), show(v)] for d, v in zip(index, values)],
                    hovertemplate=f"%{{customdata[0]}}<br>{name}: <b>%{{customdata[1]}}</b><extra></extra>")
    fig.update_xaxes(showspikes=True, spikemode="across", spikethickness=1, spikecolor="#cfc7b8", spikedash="solid",
                     **_date_ticks(index))
    if reference:
        value, text = reference
        fig.add_hline(y=value, line=dict(color=MUTED, width=1.5, dash="6px,4px"), annotation_text=text,
                      annotation_position="top right", annotation_font_color=INK)
    fig.update_layout(hovermode="x")
    fig.update_yaxes(tickformat=",.0f", rangemode="tozero")
    _finish(fig, height, key=key)


def shorten(text: str, length: int = 38) -> str:
    text = str(text)
    return text if len(text) <= length else text[: length - 1].rstrip() + "…"


def bars(names, values, fmt=kr, key: str | None = None, colors=None, hover=None, label: int = 32) -> None:
    """Liggende stolper med tallet ved enden."""
    names, values = list(names), [0 if pd.isna(v) else float(v) for v in values]
    if not names:
        st.caption("Ingen data i perioden.")
        return
    positions = list(range(len(names)))
    colors = colors or [TEAL if v >= 0 else CORAL for v in values]
    hover = list(hover) if hover is not None else [fmt(v) for v in values]
    fig = go.Figure(go.Bar(
        x=values, y=positions, orientation="h", marker_color=colors, width=0.62,
        text=[fmt(v) for v in values], textposition="outside", cliponaxis=False, textfont=dict(color=INK),
        customdata=[[html.escape(str(n)), h] for n, h in zip(names, hover)],
        hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<extra></extra>",
    ))
    low, high = min(0, *values), max(0, *values)
    span = (high - low) or 1
    fig.update_xaxes(visible=False, range=[low - (0.3 * span if low < 0 else 0), high + 0.5 * span])
    fig.update_yaxes(tickmode="array", tickvals=positions, ticktext=[shorten(n, label) for n in names],
                     autorange="reversed", showgrid=False, ticks="outside", ticklen=6, tickcolor="rgba(0,0,0,0)")
    _finish(fig, 34 * len(names) + 24, key=key, zero=False)


def week_label(value: date) -> str:
    return f"Uken fra {day(value, True)}"
