"""Gjenkjøp, når kundene handler, hvordan de betaler og hvor de bor."""

import pandas as pd
import streamlit as st

import data
import ui

DAYS = ["Mandag", "Tirsdag", "Onsdag", "Torsdag", "Fredag", "Lørdag", "Søndag"]
PAYMENTS = {"shopify_payments": "Kort", "Vipps/MobilePay Payments": "Vipps"}


def show() -> None:
    d = data.get()
    orders = d.period_orders
    if orders.empty:
        st.info("Ingen bestillinger i perioden.")
        return

    per_customer = orders[orders["email"].fillna("").str.len() > 0].groupby("email").size()
    repeat = int((per_customer >= 2).sum())
    cells = st.columns(3)
    cells[0].metric("Kunder", ui.number(len(per_customer)), help="Unike e-postadresser i perioden.")
    cells[1].metric("Har handlet flere ganger", ui.number(repeat))
    cells[2].metric("Gjenkjøp", ui.pct(repeat / len(per_customer) if len(per_customer) else 0, 1),
                    help="Andel kunder med minst to bestillinger i perioden. Velg «Siden start» for å se hele bildet.")

    with ui.card("repeat"):
        st.markdown("**Hvor mange ganger har kundene handlet?**")
        ui.bars(["1 bestilling", "2 bestillinger", "3 eller flere"],
                [(per_customer == 1).sum(), (per_customer == 2).sum(), (per_customer >= 3).sum()],
                fmt=lambda v: ui.plural(int(v), "kunde", "kunder"), key="repeat_chart")

    st.subheader("Når handler de?")
    times = pd.to_datetime(orders["created"], format="ISO8601", utc=True).dt.tz_convert("Europe/Oslo")
    weekday = times.dt.dayofweek.value_counts().reindex(range(7), fill_value=0)
    hour = times.dt.hour.value_counts().reindex(range(24), fill_value=0)
    left, right = st.columns(2)
    with left, ui.card("weekday"):
        st.markdown("**Ukedag**")
        ui.columns(DAYS, {"Bestillinger": (weekday, _highlight(weekday))}, unit="", dates=None, key="weekday_chart")
    with right, ui.card("hour"):
        st.markdown("**Klokkeslett**")
        ui.columns([f"{h:02d}" for h in range(24)], {"Bestillinger": (hour, _highlight(hour))}, unit="", dates=None,
                   key="hour_chart")
    top = int(hour.idxmax())
    st.caption(f"Flest bestillinger på {DAYS[int(weekday.idxmax())].lower()}er og mellom kl. {top:02d} og {top + 1:02d}.")

    st.subheader("Betaling og by")
    left, right = st.columns(2)
    pay = orders.assign(method=orders["payment"].replace(PAYMENTS)).groupby("method").agg(
        n=("order_number", "size"), revenue=("revenue", "sum")).sort_values("revenue", ascending=False).reset_index()
    city = orders.groupby("city").agg(n=("order_number", "size"), revenue=("revenue", "sum")).sort_values(
        ["n", "revenue"], ascending=False).reset_index()
    with left:
        with ui.card("pay"):
            st.markdown("**Betalingsmåte** · andel av omsetningen")
            share = pay["revenue"] / (pay["revenue"].sum() or 1)
            ui.bars(pay["method"], share, fmt=ui.pct, key="pay_chart",
                    hover=[f"{ui.kr(v)} på {ui.plural(n, 'bestilling', 'bestillinger')}" for v, n in zip(pay["revenue"], pay["n"])])
        st.write("")
        ui.table(pay.rename(columns={"method": "Betaling", "n": "Bestillinger", "revenue": "Omsetning"}),
                 money=("Omsetning",), integer=("Bestillinger",), key="pay_table")
    with right:
        with ui.card("city"):
            st.markdown("**Bestillinger per by** · topp 15")
            ui.bars(city["city"].head(15), city["n"].head(15), fmt=ui.number, key="city_chart",
                    hover=[f"{ui.plural(n, 'bestilling', 'bestillinger')} · {ui.kr(v)}"
                           for n, v in zip(city["n"].head(15), city["revenue"].head(15))])
        with st.expander("Vis som tabell"):
            ui.table(city.rename(columns={"city": "By", "n": "Bestillinger", "revenue": "Omsetning"}),
                     money=("Omsetning",), integer=("Bestillinger",), key="city_table")


def _highlight(values: pd.Series) -> list[str]:
    return [ui.TEAL if v == values.max() and v > 0 else ui.SOFT for v in values]
