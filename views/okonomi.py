"""Kostnader, break-even, skatt og prognose."""

import pandas as pd
import streamlit as st

import data
import metrics
import ui


def show_costs() -> None:
    d = data.get()
    r = d.result
    if not r.orders:
        st.info("Ingen bestillinger i perioden.")
        return
    left, right = st.columns([1.25, 1], gap="large")
    lines = d.period_lines
    gross = (lines["unit_price"] * lines["quantity"]).sum()
    with left:
        st.subheader("Fra salg til resultat")
        ui.table(pd.DataFrame([
            ("Varer til full pris, med mva", gross),
            ("Rabatt på varer", -lines["total_discount"].sum()),
            ("Frakt kundene betalte", lines["shipping_revenue"].sum()),
            ("Omsetning med mva", r.revenue_incl),
            ("Mva", -r.vat),
            ("Omsetning uten mva", r.revenue),
            ("Varekostnad", -r.cogs),
            ("Bruttofortjeneste", r.gross),
            ("Betalingsgebyr", -r.fees),
            (f"Frakt og emballasje ({r.orders} ordre)", -r.order_costs),
            (f"Faste kostnader ({ui.number(r.months, 1)} md.)", -r.fixed),
            ("Resultat før skatt", r.net),
        ], columns=["Post", "Beløp"]), money=("Beløp",), bold_last=True, height=458, key="waterfall")
    with right:
        st.subheader("Per måned og per ordre")
        _named(d.costs.fixed_monthly, "Faste kostnader per måned", "fixed_table")
        _named(d.costs.per_order, "Per ordre, uten mva", "per_order_table")

    st.subheader("Betalingsgebyr")
    orders = d.period_orders[d.period_orders["revenue_incl"] > 0]
    actual = orders["actual_fee"].notna()
    vipps = ~actual & orders["payment"].fillna("").str.lower().str.contains("vipps")
    rows = []
    for name, mask, source in (("Kort", actual, "Faktisk gebyr per ordre fra Shopify"),
                               ("Vipps", vipps, _vipps_source(d)),
                               ("Annet", ~actual & ~vipps, "Anslag med kortsatsen")):
        part = orders[mask]
        if len(part):
            rows.append((name, len(part), part["fee"].sum() / part["revenue_incl"].sum(), part["fee"].sum(), source))
    table = pd.DataFrame(rows, columns=["Betaling", "Ordre", "Sats", "Gebyr", "Kilde"])
    style = table.assign(Sats=[ui.pct(v, 2) for v in table["Sats"]])
    ui.table(style, money=("Gebyr",), integer=("Ordre",), key="fee_table")

    st.subheader("Break-even")
    average = r.contribution / r.orders
    needed = d.costs.fixed_monthly_total / average if average > 0 else None
    pace = r.orders / r.months
    if needed:
        needed = float(-(-needed // 1))
    cells = st.columns(3)
    cells[0].metric("Trengs per måned", f"{ui.number(needed)} ordre" if needed else "Ikke mulig nå",
                    help="Faste kostnader delt på det dere sitter igjen med per ordre.")
    cells[1].metric("Takten nå", f"{ui.number(pace)} ordre per md.")
    cells[2].metric("Igjen per ordre", ui.kr(average), help="Etter varer, frakt, emballasje og gebyr.")
    if needed:
        with ui.card("be"):
            ui.bars(["Takten nå", "Trengs for å gå i null"], [pace, needed], fmt=lambda v: f"{ui.number(v)} ordre",
                    colors=[ui.TEAL, ui.SOFT], key="be_chart")
    else:
        st.warning("Hver ordre koster mer enn den gir i denne perioden, så flere ordre hjelper ikke. Se på marginene først.")


def _vipps_source(d: data.Dashboard) -> str:
    source = "Faktisk snittsats fra Vipps siste 30 dager" if d.vipps.get("avg_rate") else "Sats fra marginarket"
    extra = d.costs.vipps_shopify_rate
    return source + (f" pluss {ui.pct(extra, 1)} til Shopify" if extra else "")


def _named(values: dict, title: str, key: str) -> None:
    rows = [*values.items(), ("Sum", sum(values.values()))]
    ui.table(pd.DataFrame(rows, columns=[title, "Beløp"]), money=("Beløp",), bold_last=True, key=key)


def show_year() -> None:
    d = data.get()
    year = d.today.year
    so_far = metrics.summarize(d.orders, d.costs, max(d.first_day, d.today.replace(month=1, day=1)), d.today)
    st.caption(f"Regnet av alt hittil i {year}. Dette er et anslag. Regnskapet i DNB er fasiten.")

    st.subheader("Skatt")
    left, right = st.columns(2, gap="large")
    with left:
        inventory = st.number_input("Varer på lager som har tapt verdi", min_value=0, step=1000, key="verditap",
                                    help="Skadde eller utgåtte varer. Varer som fortsatt kan selges til vanlig pris gir ikke fradrag.")
        equipment = st.number_input("Utstyr og inventar, uten mva", min_value=0, step=1000, key="utstyr",
                                    help="Restverdi fra i fjor pluss nytt utstyr i år. Avskrives med 30 % per år (saldogruppe A).")
        carried = st.number_input("Underskudd fra tidligere år", min_value=0, step=1000, key="fremfort",
                                  help="Står i fjorårets skattemelding.")
    tax = metrics.tax(so_far.net, inventory, equipment, carried)
    with right:
        ui.table(pd.DataFrame([
            ("Resultat før skatt", so_far.net),
            ("Tapt verdi på lager", -inventory),
            ("Avskrivning av utstyr, 30 %", -tax["depreciation"]),
            ("Underskudd fra tidligere år", -carried),
            ("Skattbart overskudd", tax["taxable"]),
            ("Selskapsskatt, 22 %", -tax["tax"]),
            ("Resultat etter skatt", tax["after_tax"]),
        ], columns=["Post", "Beløp"]), money=("Beløp",), bold_last=True, key="tax_table")
        if tax["unused"] > 0:
            st.info(f"{ui.kr(tax['unused'])} i ubrukt fradrag kan tas med til neste år.")
    if equipment:
        with st.expander("Avskrivning av utstyr de neste fem årene"):
            rows, rest = [], float(equipment)
            for number in range(5):
                part = rest * metrics.DEPRECIATION
                rows.append((str(year + number), rest, part, rest - part))
                rest -= part
            ui.table(pd.DataFrame(rows, columns=["År", "Verdi 1. januar", "Avskrivning", "Restverdi"]),
                     money=("Verdi 1. januar", "Avskrivning", "Restverdi"), key="dep_table")
            st.caption(f"Neste år skriver du inn {ui.kr(equipment * 0.7)} pluss det dere kjøper av nytt utstyr.")

    st.subheader(f"Prognose for hele {year}")
    plan = metrics.forecast(d.orders, d.costs, d.today)
    if plan is None:
        st.info("Ingen bestillinger i år ennå.")
        return
    full = plan["full"]
    full_tax = metrics.tax(full["net"], inventory, equipment, carried)
    cells = st.columns(4)
    cells[0].metric("Omsetning uten mva", ui.kr(full["revenue"]))
    cells[1].metric("Resultat før skatt", ui.kr(full["net"]))
    cells[2].metric("Resultat etter skatt", ui.kr(full_tax["after_tax"]))
    cells[3].metric("Netto margin", ui.pct(full["net"] / full["revenue"] if full["revenue"] else 0, 1))
    st.write("")
    ui.table(pd.DataFrame([
        ("Omsetning uten mva", full["revenue"]),
        ("Varekostnad", -full["cogs"]),
        ("Betalingsgebyr", -full["fees"]),
        (f"Frakt og emballasje ({ui.number(full['orders'])} ordre)", -full["order_costs"]),
        ("Faste kostnader", -full["fixed"]),
        ("Resultat før skatt", full["net"]),
        ("Selskapsskatt, 22 %", -full_tax["tax"]),
        ("Resultat etter skatt", full_tax["after_tax"]),
    ], columns=["Post", "Beløp"]), money=("Beløp",), bold_last=True, key="plan_table")
    days = plan["days_so_far"]
    st.caption(f"Går ut fra at resten av året følger snittet fra {ui.day(plan['first'])} til i dag: "
               f"{ui.number(plan['actual'].orders / days, 1)} ordre og {ui.kr(plan['actual'].revenue / days)} per dag.")
