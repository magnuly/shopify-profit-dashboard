"""Alle produkter med margin, mål og status."""

import streamlit as st

import data
import metrics
import ui

SORTS = {"Fortjeneste": ("profit", ui.kr), "Bruttomargin": ("margin", ui.pct), "Antall solgt": ("quantity", ui.number),
         "Omsetning": ("revenue", ui.kr)}


def show() -> None:
    d = data.get()
    sold = metrics.products(d.period_lines)
    if sold.empty:
        st.info("Ingen salg i perioden.")
        return

    counts = sold["status"].value_counts()
    cells = st.columns(4)
    for cell, (name, text) in zip(cells, {
        "Bra": "På eller over målet", "Under mål": "Under mål", "Taper penger": "Taper penger",
        "Mangler varekost": "Mangler varekost"}.items()):
        cell.metric(text, ui.plural(int(counts.get(name, 0)), "vare", "varer"))
    st.caption(
        f"Bruttomargin er regnet av det kundene faktisk betalte, etter rabatt og uten mva. Målet er "
        f"{ui.pct(d.settings.get('target_bought', 0.4))} for innkjøpte varer og "
        f"{ui.pct(d.settings.get('target_own', 0.8))} for egne. Gaver er ikke med."
    )

    st.subheader("Topp 15")
    sort = st.segmented_control("Ranger etter", list(SORTS), default="Fortjeneste", key="product_sort") or "Fortjeneste"
    column, fmt = SORTS[sort]
    bottom = st.toggle("Vis de laveste i stedet", key="product_low")
    top = sold.dropna(subset=[column]).sort_values(column, ascending=bottom).head(15)
    with ui.card("rank"):
        ui.bars(top["product"], top[column], fmt=fmt, key="rank_chart", hover=[
            f"{ui.number(q)} solgt · {ui.kr(v)} i salg · {ui.kr(p)} i fortjeneste · bruttomargin {ui.pct(m)}"
            for q, v, p, m in zip(top["quantity"], top["revenue"], top["profit"], top["margin"])])

    st.subheader("Alle solgte varer")
    search, status, supplier = st.columns([1.4, 1.4, 1])
    text = search.text_input("Søk", placeholder="Søk etter produkt", label_visibility="collapsed")
    chosen = status.multiselect("Status", list(ui.STATUS), placeholder="Alle statuser", label_visibility="collapsed")
    who = supplier.multiselect("Leverandør", sorted(s for s in sold["supplier"].unique() if s),
                               placeholder="Alle leverandører", label_visibility="collapsed")
    view = sold
    if text:
        view = view[view["product"].str.contains(text, case=False, regex=False)]
    if chosen:
        view = view[view["status"].isin(chosen)]
    if who:
        view = view[view["supplier"].isin(who)]
    ui.table(
        view[["product", "status", "margin", "target", "profit", "quantity", "revenue", "unit_cost", "supplier"]].rename(
            columns={"product": "Produkt", "status": "Status", "margin": "Bruttomargin", "target": "Mål",
                     "quantity": "Solgt", "revenue": "Omsetning", "unit_cost": "Varekost per stk",
                     "profit": "Fortjeneste", "supplier": "Leverandør"}),
        money=("Omsetning", "Varekost per stk", "Fortjeneste"), percent=("Bruttomargin", "Mål"), integer=("Solgt",),
        height=min(620, 38 + 35 * max(1, len(view))), key="product_table",
    )
    st.caption(f"{ui.plural(len(view), 'vare', 'varer')}. Klikk på en kolonne for å sortere.")

    if d.margins is not None:
        unsold = d.margins[~d.margins["name"].isin(sold["product"])]
        with st.expander(f"Ikke solgt i perioden ({len(unsold)})"):
            ui.table(unsold[["name", "list_price", "cost", "supplier"]].rename(
                columns={"name": "Produkt", "list_price": "Pris i butikk", "cost": "Varekost", "supplier": "Leverandør"}),
                money=("Pris i butikk", "Varekost"), key="unsold_table")
