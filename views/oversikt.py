"""Forsiden: tjener vi penger, hvordan går det over tid, og hvilke produkter lønner seg."""

import pandas as pd
import streamlit as st

import data
import metrics
import ui


def show() -> None:
    d = data.get()
    r, before = d.result, d.before

    sold_lines = d.period_lines
    unknown = sold_lines.loc[sold_lines["unit_cost"].isna(), "item_revenue"].sum() / (r.revenue or 1)
    _hero(r, unknown)
    st.write("")
    cells = st.columns(4)
    cells[0].metric("Omsetning uten mva", ui.kr(r.revenue), ui.delta(r.revenue, before and before.revenue),
                    help="Det dere har solgt for, med frakt og etter rabatt.")
    cells[1].metric("Varekostnad", ui.kr(r.cogs), ui.delta(r.cogs, before and before.cogs), delta_color="off",
                    help="Det varene kostet dere, hentet fra marginarket.")
    cells[2].metric("Bestillinger", ui.number(r.orders), ui.delta(r.orders, before and before.orders),
                    help=f"Av disse er {r.gifts} gaver." if r.gifts else None)
    cells[3].metric("Snitt per ordre", ui.kr(r.average_order), ui.delta(r.average_order, before and before.average_order),
                    help="Uten mva, gaver ikke medregnet.")
    st.caption(f"Kundene betalte {ui.kr(r.revenue_incl)} med mva. Av det er {ui.kr(r.vat)} mva til staten.",
               help=f"Det er regnet 25 % mva av salget fra {ui.day(d.vat_from, True)}, da Nariz ble mva-registrert. "
                    "Salg før det er uten mva.")

    _todo(d)

    st.subheader("Utvikling over tid")
    week = metrics.weekly(d.orders, d.start, d.end)
    if len(week) < 2:
        st.caption("Velg en lengre periode for å se utviklingen.")
    else:
        week["net"] = week["contribution"] - week["gift_cost"] - week["gift_orders"] * d.costs.per_order_total \
            - _fixed_per_week(d, week.index)
        money, details, average, daily = st.tabs(
            ["Omsetning og resultat", "Varekost og gaver", "Snittordre", "Ordre per dag"])
        with money:
            left, right = st.columns(2)
            with left, ui.card("rev"):
                st.markdown("**Omsetning per uke** · uten mva")
                ui.columns(week.index, {"Omsetning": (week["revenue"], ui.TEAL)}, key="rev_week")
            with right, ui.card("net"):
                st.markdown("**Resultat per uke** · etter alle kostnader")
                colors = [ui.TEAL if v >= 0 else ui.CORAL for v in week["net"]]
                ui.columns(week.index, {"Resultat": (week["net"], colors)}, key="net_week")
        with details, ui.card("cogs"):
            st.markdown("**Fortjeneste og varekost per uke** · før frakt, gebyr og faste kostnader")
            ui.columns(week.index, {"Fortjeneste": (week["gross"], ui.TEAL), "Varekost": (week["cost"], ui.CORAL),
                                    "Varekost på gaver": (week["gift_cost"], ui.PURPLE)}, key="cogs_week", height=320)
        with average, ui.card("aov"):
            st.markdown("**Snittordre per uke** · uten mva og gaver")
            known = week.dropna(subset=["average_order"])
            ui.line(known.index, known["average_order"], "Snittordre", key="aov_week",
                    reference=(r.average_order, f"Snitt {ui.kr(r.average_order)}"))
        with daily, ui.card("daily"):
            per_day = metrics.daily_orders(d.orders, d.start, d.end)
            st.markdown("**Ordre per dag** · uten gaver")
            ui.columns(per_day.index, {"Ordre": (per_day, ui.TEAL)}, unit="ordre", dates="dag", key="daily_orders",
                       reference=(per_day.mean(), f"Snitt {ui.number(per_day.mean(), 1)}"))

    st.subheader("Hvilke produkter lønner seg?")
    sold = metrics.products(d.period_lines)
    left, right = st.columns([1.15, 1])
    with left, ui.card("top"):
        st.markdown("**Tjener mest på** · salg uten mva minus varekost")
        top = sold.dropna(subset=["profit"]).head(8)
        ui.bars(top["product"], top["profit"], key="top_products",
                hover=[f"{ui.kr(p)} på {ui.number(q)} solgte · bruttomargin {ui.pct(m)}"
                       for p, q, m in zip(top["profit"], top["quantity"], top["margin"])])
    with right:
        _watch(sold)


def _hero(r: metrics.Result, unknown: float) -> None:
    total = data.whole()
    if r.revenue <= 0:
        answer, text = "Ingen salg i perioden", "Velg en lengre periode."
    elif r.net >= 0 and unknown > 0.1:
        answer = "Det vet vi ikke ennå"
        text = (f"Varekosten mangler på {ui.pct(unknown)} av salget. Uten den ser det ut som "
                f"{ui.kr(r.net)} i overskudd, men det er for høyt.")
    elif r.net >= 0:
        answer = f"Ja, {ui.kr(r.net)} i overskudd"
        text = f"Dere sitter igjen med {ui.pct(r.net_margin)} av salget når alt er betalt, før skatt."
    else:
        answer = f"Nei, {ui.kr(-r.net)} i underskudd"
        text = "Kostnadene er større enn salget i perioden."
        if r.contribution > 0:
            text = (f"Salget dekker varer, frakt og gebyrer med {ui.kr(r.contribution)} til overs, "
                    f"men ikke de faste kostnadene på {ui.kr(r.fixed)}.")
    with st.container(key="hero"):
        left, right = st.columns([1, 1.05], gap="large", vertical_alignment="center")
        left.html(
            f'<div class="hero"><p>Tjener vi penger?</p><p class="answer">{answer}</p><p>{text}</p>'
            f'<p style="margin-top:14px;opacity:.85">Siden start {ui.day(total.start, True)}: '
            f'<b style="color:#fff">{ui.kr(total.net)}</b> før skatt</p></div>'
        )
        if r.revenue > 0:
            parts = [("Varer", r.cogs, "#f9b59d"), ("Frakt og emballasje", r.order_costs, "#f9b59d"),
                     ("Betalingsgebyr", r.fees, "#f9b59d"), ("Faste kostnader", r.fixed, "#f9b59d"),
                     ("Igjen til dere", r.net, "#f7e518")]
            rows = "".join(
                f'<div class="row"><span>{name}</span><span class="track"><span class="fill" style="display:block;'
                f'width:{max(0, min(100, value / r.revenue * 100)):.1f}%;background:{color}"></span></span>'
                f'<span class="num">{ui.number(value / r.revenue * 100)}{ui.NBSP}kr</span></div>'
                for name, value, color in parts
            )
            right.html(f'<div class="hero"><p style="margin-bottom:12px">Av 100 kr i salg uten mva går dette til:</p>'
                       f'<div class="split">{rows}</div></div>')


def _fixed_per_week(d: data.Dashboard, weeks: pd.DatetimeIndex) -> list[float]:
    """Faste kostnader fordelt på dagene i uken som er med i perioden."""
    out = []
    for monday in weeks:
        first = max(monday.date(), d.start)
        last = min((monday + pd.Timedelta(days=6)).date(), d.end)
        out.append(d.costs.fixed_monthly_total * ((last - first).days + 1) / metrics.DAYS_PER_MONTH)
    return out


def _todo(d: data.Dashboard) -> None:
    unsent = d.orders[d.orders["fulfillment"].eq("unfulfilled")]
    missing = d.period_lines[d.period_lines["unit_cost"].isna()]
    if unsent.empty and missing.empty and d.margins is not None:
        return
    st.subheader("Må gjøres")
    if d.margins is None:
        st.warning("Marginarket er ikke lastet opp ennå, så varekosten kommer fra det gamle kostnadsarket.",
                   icon=":material/upload_file:")
    pages = st.session_state["_pages"]
    left, right = st.columns(2)
    if len(unsent):
        oldest = unsent["date"].min()
        left.error(f"**{ui.plural(len(unsent), 'bestilling', 'bestillinger')} er ikke sendt.** "
                   f"Den eldste er fra {ui.day(oldest)}.", icon=":material/package_2:")
        left.page_link(pages["bestillinger"], label="Åpne Bestillinger")
    if len(missing):
        names = missing["product"].nunique()
        right.warning(f"**{ui.plural(names, 'solgt vare', 'solgte varer')} mangler varekost.** De utgjør "
                      f"{ui.kr(missing['item_revenue'].sum())} i salg og får resultatet til å se for høyt ut.", icon=":material/help:")
        right.page_link(pages["varekost"], label="Se hvilke varer")


def _watch(sold: pd.DataFrame) -> None:
    """Varer som selger, men tjener for lite. De med mest penger å hente står først."""
    st.markdown("**Bør ses på** · under målet for bruttomargin")
    if sold["target"].notna().sum() == 0:
        st.info("Last opp marginarket for å se hvilke varer som er under målet.", icon=":material/upload_file:")
        return
    low = sold[sold["status"].isin(["Taper penger", "Under mål"])].copy()
    if low.empty:
        st.success("Alle solgte varer er over målet.", icon=":material/check:")
        return
    low["gap"] = (low["target"].fillna(0) - low["margin"]) * low["revenue"]
    low["loss"] = low["status"].eq("Taper penger")
    low = low.sort_values(["loss", "gap"], ascending=False)
    ui.todo([
        (row.product, f"Bruttomargin {ui.pct(row.margin)}, mål {ui.pct(row.target)} · {ui.number(row.quantity)} solgt",
         ui.chip(row.status))
        for row in low.head(6).itertuples()
    ])
    if len(low) > 6:
        st.page_link(st.session_state["_pages"]["produkter"], label=f"Se {len(low) - 6} til under Produkter")
