"""Det beste dere har fått til siden start."""

import streamlit as st

import data
import metrics
import ui


def show() -> None:
    d = data.get()
    orders = d.orders[~d.orders["gift"]]
    st.caption("Alt siden start. Beløp er uten mva.")

    daily = orders.groupby("date").agg(revenue=("revenue", "sum"), n=("order_number", "size"))
    week = metrics.weekly(d.orders, d.first_day, d.today)
    sold = metrics.products(d.lines)
    biggest = orders.loc[orders["revenue"].idxmax()]

    st.subheader("Beste dag og uke")
    cells = [*st.columns(3), *st.columns(3)]
    _record(cells[0], "Mest solgt på en dag", ui.kr(daily["revenue"].max()), ui.day(daily["revenue"].idxmax(), True))
    _record(cells[1], "Flest ordre på en dag", ui.number(daily["n"].max()), ui.day(daily["n"].idxmax(), True))
    _record(cells[2], "Mest solgt på en uke", ui.kr(week["revenue"].max()), ui.week_label(week["revenue"].idxmax()))
    _record(cells[3], "Best fortjeneste på en uke", ui.kr(week["gross"].max()), ui.week_label(week["gross"].idxmax()))
    _record(cells[4], "Flest ordre på en uke", ui.number(week["orders"].max()), ui.week_label(week["orders"].idxmax()))

    st.subheader("Beste produkt og ordre")
    cells = st.columns(4)
    for cell, column, title, fmt in ((cells[0], "revenue", "Høyest omsetning", ui.kr),
                                     (cells[1], "profit", "Høyest fortjeneste", ui.kr),
                                     (cells[2], "quantity", "Mest solgt", ui.number)):
        known = sold.dropna(subset=[column])
        if len(known):
            row = known.loc[known[column].idxmax()]
            _record(cell, title, fmt(row[column]), row["product"])
    _record(cells[3], "Største ordre", ui.kr(biggest["revenue"]), f"#{biggest['order_number']}, {ui.day(biggest['date'], True)}")

    customers = orders[orders["email"].fillna("") != ""].groupby("email").agg(
        n=("order_number", "size"), revenue=("revenue", "sum")).reset_index()
    if customers.empty:
        return
    st.subheader("Trofaste kunder")
    left, right = st.columns(2)
    for column, title, order, key in ((left, "**Flest bestillinger**", ["n", "revenue"], "loyal"),
                                      (right, "**Handlet for mest**", ["revenue", "n"], "spenders")):
        with column:
            st.markdown(title)
            ui.table(customers.sort_values(order, ascending=False).head(3).rename(
                columns={"email": "Kunde", "n": "Bestillinger", "revenue": "Omsetning"}),
                money=("Omsetning",), integer=("Bestillinger",), key=key)


def _record(cell, title: str, value: str, note: str) -> None:
    cell.metric(title, value)
    cell.caption(ui.safe(note))
