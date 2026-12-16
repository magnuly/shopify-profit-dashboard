"""Regn ut pris og margin for en ny vare, med samme regler som marginarket."""

import streamlit as st

import data
import metrics
import ui


def show() -> None:
    d = data.get()
    st.caption("Samme regnemåte som i marginarket. Ingenting her lagres.")
    left, right = st.columns([1, 1.5], gap="large")
    with left:
        kind = st.segmented_control("Type vare", ["Innkjøpt", "Egen produksjon"], default="Innkjøpt") or "Innkjøpt"
        cost = st.number_input("Varekost, uten mva", min_value=0.0, value=100.0, step=5.0, format="%.2f")
        price = st.number_input("Pris i butikken, med mva", min_value=0.0, value=249.0, step=10.0, format="%.2f")
        discount = st.slider("Rabatt i kampanje", 0, 70, 0, format="%d %%")
    target = d.settings.get("target_bought", 0.4) if kind == "Innkjøpt" else d.settings.get("target_own", 0.8)
    paid = price * (1 - discount / 100)
    sale = paid / (1 + metrics.VAT_RATE)
    profit = sale - cost
    margin = profit / sale if sale else 0.0
    needed = cost / (1 - target) * (1 + metrics.VAT_RATE)
    with right:
        cells = st.columns(3)
        cells[0].metric("Bruttomargin", ui.pct(margin, 1) if sale else "–")
        cells[1].metric("Fortjeneste", ui.kr(profit, 2))
        cells[2].metric(f"Pris for å nå {ui.pct(target)}", ui.kr(needed))
        if sale:
            st.html(f"<p style='margin:14px 0 4px'>{ui.chip(metrics.status(margin, target))}</p>")
        vipps = paid * (d.costs.vipps_rate + d.costs.vipps_shopify_rate)
        card = paid * d.costs.card_rate + d.costs.card_fixed
        st.markdown(f"""
| | Per stk |
|---|---:|
| Pris etter rabatt, med mva | {ui.kr(paid, 2)} |
| Mva | {ui.kr(paid - sale, 2)} |
| Salg uten mva | {ui.kr(sale, 2)} |
| Varekost | {ui.kr(cost, 2)} |
| **Fortjeneste** | **{ui.kr(profit, 2)}** |
| Igjen når kunden betaler med kort | {ui.kr(profit - card, 2)} |
| Igjen når kunden betaler med Vipps | {ui.kr(profit - vipps, 2)} |
""")
        st.caption(f"Frakt og emballasje ({ui.kr(d.costs.per_order_total)} per ordre) kommer i tillegg og deles på varene i pakken.")
