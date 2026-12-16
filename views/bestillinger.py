"""Bestillinger: det som må sendes, og alle ordre med margin."""

import streamlit as st

import data
import ui

STATUSES = {"paid": "Betalt", "pending": "Venter", "partially_refunded": "Delvis refundert", "authorized": "Reservert",
            "partially_paid": "Delvis betalt"}


def show() -> None:
    d = data.get()
    _unsent(d)

    orders = d.period_orders.sort_values(["date", "order_number"], ascending=False)
    refunded = d.lines[d.lines["refunded"]]["order_number"].nunique()
    st.subheader("Alle bestillinger")
    if orders.empty:
        st.info("Ingen bestillinger i perioden.")
        return
    cells = st.columns(4)
    cells[0].metric("Bestillinger", ui.number(len(orders)), help=f"{refunded} refunderte siden start er holdt utenfor.")
    cells[1].metric("Per dag i snitt", ui.number((len(orders) - d.result.gifts) / d.result.days, 1), help="Uten gaver.")
    cells[2].metric("Gaver", ui.number(d.result.gifts), help="Ordre på 0 kr, for eksempel til ambassadører.")
    cells[3].metric("Igjen per ordre", ui.kr(d.result.contribution / len(orders)),
                    help="Etter varer, frakt, emballasje og gebyr, før faste kostnader.")
    table = orders.assign(
        margin=(orders["contribution"] / orders["revenue"]).where(orders["revenue"] > 0),
        status=orders["status"].replace(STATUSES).where(~orders["gift"], "Gave"),
        order_cost=orders["fee"] + orders["order_cost"],
        note=orders["missing_cost"].map({True: "Mangler varekost", False: ""}),
    )
    ui.table(
        table[["order_number", "date", "status", "revenue", "cost", "order_cost", "contribution", "margin", "note"]].rename(
            columns={"order_number": "Ordre", "date": "Dato", "status": "Betaling", "revenue": "Omsetning",
                     "cost": "Varekost", "order_cost": "Frakt og gebyr", "contribution": "Igjen", "margin": "Margin",
                     "note": "Merknad"}),
        money=("Omsetning", "Varekost", "Frakt og gebyr", "Igjen"), percent=("Margin",), dates=("Dato",), height=460,
        key="orders_table",
    )
    st.caption("Alle beløp er uten mva. «Igjen» er etter varer, frakt, emballasje og gebyr, før faste kostnader.")

    with st.expander("Alle varelinjer"):
        lines = d.period_lines.sort_values(["order_date", "order_number"], ascending=False)
        lines = lines.assign(margin=(lines["item_profit"] / lines["item_revenue"]).where(lines["item_revenue"] > 0))
        ui.table(
            lines[["order_number", "order_date", "product_key", "quantity", "unit_price", "item_revenue", "unit_cost",
                   "cost", "item_profit", "margin", "cost_source"]].rename(
                columns={"order_number": "Ordre", "order_date": "Dato", "product_key": "Produkt i Shopify",
                         "quantity": "Antall", "unit_price": "Pris med mva", "item_revenue": "Omsetning",
                         "unit_cost": "Varekost per stk", "cost": "Varekost", "item_profit": "Fortjeneste",
                         "margin": "Bruttomargin", "cost_source": "Kilde for varekost"}),
            money=("Pris med mva", "Omsetning", "Varekost per stk", "Varekost", "Fortjeneste"), percent=("Bruttomargin",),
            integer=("Antall",), dates=("Dato",), height=500, key="lines_table",
        )


def _unsent(d: data.Dashboard) -> None:
    """Viser alltid alle usendte, uansett valgt periode."""
    unsent = d.orders[d.orders["fulfillment"].isin(["unfulfilled", "partial"])].sort_values("date")
    if unsent.empty:
        st.success("Alle bestillinger er sendt.", icon=":material/check:")
        return
    st.subheader(f"{ui.plural(len(unsent), 'bestilling', 'bestillinger')} å sende")
    contents = d.lines.assign(text=d.lines["quantity"].astype(str) + " × " + d.lines["product_key"])
    contents = contents.groupby("order_number")["text"].agg(", ".join)
    ui.table(
        unsent.assign(items=unsent["order_number"].map(contents))[["order_number", "date", "city", "items", "revenue"]]
        .rename(columns={"order_number": "Ordre", "date": "Dato", "city": "By", "items": "Innhold", "revenue": "Omsetning"}),
        money=("Omsetning",), dates=("Dato",), key="unsent_table",
    )
    st.caption("Eldste først. Gjelder alle usendte, uansett valgt periode.")
