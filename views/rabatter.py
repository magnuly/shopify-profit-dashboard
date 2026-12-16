"""Rabattkoder og frakt."""

import streamlit as st

import data
import metrics
import ui


def show() -> None:
    d = data.get()
    if d.period_orders.empty:
        st.info("Ingen bestillinger i perioden.")
        return
    codes, shipping = st.tabs(["Rabattkoder", "Frakt"])
    with codes:
        _codes(d)
    with shipping:
        _shipping(d)


def _codes(d: data.Dashboard) -> None:
    orders = d.period_orders[~d.period_orders["gift"]]
    plain = orders[orders["discount"] <= 0]
    used = orders[orders["discount"] > 0]
    normal = plain["revenue"].mean() if len(plain) else 0.0
    cells = st.columns(3)
    cells[0].metric("Rabatt gitt, med mva", ui.kr(used["discount"].sum()), help="Gaver er ikke medregnet.")
    cells[1].metric("Andel av ordrene", ui.pct(len(used) / len(orders) if len(orders) else 0))
    cells[2].metric("Snittordre uten rabatt", ui.kr(normal), help="Uten mva.")
    if used.empty:
        st.info("Ingen rabatter brukt i perioden.")
        return

    table = used.groupby("code").agg(
        n=("order_number", "size"), discount=("discount", "sum"), revenue=("revenue", "sum"), average=("revenue", "mean"),
        left=("contribution", "sum")).reset_index().sort_values("revenue", ascending=False)
    table["code"] = table["code"].replace({"Ingen rabatt": "Automatisk rabatt"})
    table["plain"] = normal
    table["verdict"] = ["Høyere ordreverdi" if a > normal else "Lavere ordreverdi" for a in table["average"]]

    left, right = st.columns(2)
    with left, ui.card("code_use"):
        st.markdown("**Mest brukt**")
        by_use = table.sort_values("n", ascending=False).head(12)
        ui.bars(by_use["code"], by_use["n"], fmt=ui.number, key="code_use_chart", label=22,
                hover=[f"{ui.plural(n, 'bestilling', 'bestillinger')} · {ui.kr(v)} i rabatt"
                       for n, v in zip(by_use["n"], by_use["discount"])])
    with right, ui.card("code_avg"):
        st.markdown(f"**Snittordre med koden** · uten rabatt er {ui.kr(normal)}")
        by_avg = table.sort_values("average", ascending=False).head(12)
        ui.bars(by_avg["code"], by_avg["average"], key="code_avg_chart", label=22,
                colors=[ui.TEAL if v > normal else ui.SOFT for v in by_avg["average"]])
    st.write("")
    ui.table(
        table.rename(columns={"code": "Kode", "n": "Bestillinger", "discount": "Rabatt gitt", "revenue": "Omsetning",
                              "average": "Snittordre", "plain": "Snitt uten rabatt", "left": "Igjen",
                              "verdict": "Vurdering"}),
        money=("Rabatt gitt", "Omsetning", "Snittordre", "Snitt uten rabatt", "Igjen"), integer=("Bestillinger",),
        key="code_table")
    st.caption("«Igjen» er etter varer, frakt, emballasje og gebyr. Rabatt er med mva, resten uten.")


def _shipping(d: data.Dashboard) -> None:
    per_order = d.costs.shipping_per_order
    orders = d.period_orders
    paid, gifts = int((~orders["gift"]).sum()), int(orders["gift"].sum())
    income, cost = orders.loc[~orders["gift"], "shipping"].sum(), per_order * paid
    cells = st.columns(4)
    cells[0].metric("Kundene betalte", ui.kr(income), help="Frakt uten mva, etter gratis frakt-koder.")
    cells[1].metric("Det kostet dere", ui.kr(cost), help=f"Anslag: {ui.kr(per_order)} per ordre uten mva.")
    cells[2].metric("Fraktresultat", ui.kr(income - cost))
    cells[3].metric("Frakt på gaver", ui.kr(per_order * gifts), help=f"{gifts} gaver i perioden.")
    week = metrics.weekly(d.orders, d.start, d.end)
    with ui.card("ship"):
        st.markdown("**Frakt per uke** uten mva")
        series = {"Kundene betalte": (week["shipping"], ui.TEAL), "Kostet dere": (week["orders"] * per_order, ui.CORAL)}
        if gifts:
            series["Frakt på gaver"] = (week["gift_orders"] * per_order, ui.PURPLE)
        ui.columns(week.index, series, key="ship_chart", height=320)
