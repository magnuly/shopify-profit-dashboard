"""Nariz-dashbordet. Henter data, velger periode og viser riktig side.

Utregningene ligger i metrics.py, marginarket i marginark.py, utseendet i ui.py
og sidene i mappen views/.
"""

import streamlit as st

import data
import ui
from views import (bestillinger, kalkulator, kostnader, kunder, nettsted, okonomi, om, oversikt, produkter, rabatter,
                   rekorder)

st.set_page_config(page_title="Nariz dashbord", page_icon=":material/pets:", layout="wide")
st.html(ui.CSS)

# (side, trenger periodevalg)
PAGES = {
    "": [
        (st.Page(oversikt.show, title="Oversikt", icon=":material/home:", default=True), True),
        (st.Page(produkter.show, title="Produkter", icon=":material/sell:", url_path="produkter"), True),
        (st.Page(bestillinger.show, title="Bestillinger", icon=":material/package_2:", url_path="bestillinger"), True),
        (st.Page(kunder.show, title="Kunder", icon=":material/group:", url_path="kunder"), True),
        (st.Page(rabatter.show, title="Rabatter og frakt", icon=":material/local_shipping:", url_path="rabatter"), True),
    ],
    "Økonomi": [
        (st.Page(okonomi.show_costs, title="Kostnader og break-even", icon=":material/account_balance_wallet:",
                 url_path="okonomi"), True),
        (st.Page(okonomi.show_year, title="Skatt og prognose", icon=":material/event:", url_path="skatt"), False),
        (st.Page(kalkulator.show, title="Priskalkulator", icon=":material/calculate:", url_path="kalkulator"), False),
        (st.Page(kostnader.show, title="Oppdater varekost", icon=":material/upload_file:", url_path="varekost"), False),
    ],
    "Mer": [
        (st.Page(rekorder.show, title="Rekorder", icon=":material/trophy:", url_path="rekorder"), False),
        (st.Page(nettsted.show_qr, title="QR-kode", icon=":material/qr_code_2:", url_path="qr"), False),
        (st.Page(nettsted.show_uptime, title="Oppetid", icon=":material/monitor_heart:", url_path="oppetid"), False),
        (st.Page(om.show, title="Om dashbordet", icon=":material/info:", url_path="om"), False),
    ],
}

st.session_state["_pages"] = {p.url_path: p for pages in PAGES.values() for p, _ in pages}
page = st.navigation({section: [p for p, _ in pages] for section, pages in PAGES.items()}, expanded=True)
uses_period = any(p == page and flag for pages in PAGES.values() for p, flag in pages)

with st.sidebar:
    if st.button("Hent nye tall", icon=":material/refresh:", width="stretch"):
        st.cache_data.clear()
        st.rerun()
    st.caption("Tallene hentes ellers på nytt hver time.")
    with st.expander("Hurtiglenker"):
        shop = st.secrets["shopify"]["shop"]
        sheet = st.secrets["google"]["spreadsheet_id"]
        st.markdown(
            f"""
- [Shopify](https://admin.shopify.com/store/{shop})
- [nariz.no](https://nariz.no)
- [Marginarket i Claude]({data.MARGIN_SHEET_URL})
- [Gammelt kostnadsark](https://docs.google.com/spreadsheets/d/{sheet})
- [Vipps](https://portal.vipps.no)
- [QR-statistikk](https://qr-nariz.onrender.com/stats)
- [Render](https://dashboard.render.com)
- [UptimeRobot](https://dashboard.uptimerobot.com/monitors)
"""
        )
        st.caption(f"Butikk: {shop}.myshopify.com")

data.load()
title, period = st.columns([1, 1.15], vertical_alignment="bottom")
title.title(page.title)
with period:
    data.choose_period(visible=uses_period)
if uses_period:
    current = data.get()
    st.caption(
        f"Fra {ui.day(current.start, True)} til {ui.day(current.end, True)}"
        + (f", sammenlignet med {ui.day(current.before.start)} til {ui.day(current.before.end)}" if current.before else "")
    )
else:
    st.space("small")
page.run()
