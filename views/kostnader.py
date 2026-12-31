"""Last opp marginarket, og se hva som mangler varekost."""

from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st

import data
import marginark
import ui
from sheets_client import save_margins


def show() -> None:
    d = data.get()
    if d.margins is None:
        st.warning("Ingen marginark lastet opp ennå. Dashbordet bruker det gamle kostnadsarket.", icon=":material/info:")
    else:
        known = int(d.margins["cost"].notna().sum())
        st.success(f"Bruker marginarket {_when(d.margins_saved)} med varekost på {known} av {len(d.margins)} varer."
                   + (" Gjelder bare til du lukker siden." if d.margins_temporary else ""), icon=":material/check:")

    if d.margins_temporary and st.session_state.get("margin_note"):
        st.warning("Fikk ikke lagret varig. Del kostnadsarket i Google med "
                   f"`{st.session_state['margin_note']}` som **Redigerer**, og last opp på nytt.", icon=":material/lock:")

    left, right = st.columns([1, 1.1], gap="large")
    with left:
        st.subheader("Slik oppdaterer du")
        st.markdown(
            f"1. Åpne [marginarket i Claude]({data.MARGIN_SHEET_URL}).\n"
            "2. Last det ned som Excel (.xlsx).\n"
            "3. Slipp filen i feltet her og trykk Lagre.\n\n"
            "Gjør dette når en pris eller varekost er endret. Velg datoen de nye tallene gjelder fra. "
            "Salg før den datoen beholder varekosten de hadde, så gamle tall endres ikke."
        )
    with right:
        file = st.file_uploader("Nariz marginer", type=["xlsx", "csv"])
        if file:
            _preview(d, file)

    missing = d.lines[~d.lines["refunded"] & d.lines["unit_cost"].isna()]
    old = d.lines[d.lines["cost_source"].eq("Gammelt kostnadsark")]
    st.subheader("Solgte varer uten varekost")
    if missing.empty:
        st.success("Alle solgte varer har varekost.", icon=":material/check:")
    else:
        st.caption("Legg dem inn i marginarket med samme navn som i Shopify, så finner dashbordet dem selv.")
        _list(missing, "missing_table")
    if len(old) and d.margins is not None:
        with st.expander(f"Varer som fortsatt bruker det gamle kostnadsarket ({old['product_key'].nunique()})"):
            _list(old, "old_table")


def _preview(d: data.Dashboard, file) -> None:
    try:
        products, settings = marginark.parse(file.getvalue(), file.name)
    except marginark.MarginarkError as error:
        st.error(str(error))
        return
    known = int(products["cost"].notna().sum())
    st.markdown(f"**{len(products)} varer**, {known} med varekost.")
    if d.margins is not None:
        both = products.merge(d.margins, on="name", how="inner", suffixes=("", "_old"))
        changed = both[(both["cost"].fillna(-1) - both["cost_old"].fillna(-1)).abs() > 0.005]
        st.caption(f"{ui.plural(len(changed), 'varekost', 'varekoster')} er endret siden sist.")
        if len(changed):
            ui.table(changed[["name", "cost_old", "cost"]].rename(
                columns={"name": "Produkt", "cost_old": "Før", "cost": "Nå"}), money=("Før", "Nå"), key="changed_table")
    if not settings:
        st.caption("Filen har ikke fanen Innstillinger, så frakt, gebyr og mål blir som før.")
        settings = d.settings
    today = datetime.now(ZoneInfo("Europe/Oslo")).date()
    valid_from = st.date_input("Gjelder fra", value=today, format="DD.MM.YYYY",
                               help="Salg fra og med denne datoen bruker det nye arket. Eldre salg beholder det forrige.")
    if valid_from < today:
        st.caption("Salg fra denne datoen og fram til i dag får også de nye tallene.")
    if st.button("Lagre", type="primary"):
        spreadsheet_id, account = data.google_account()
        try:
            save_margins(account, spreadsheet_id, products, settings, valid_from)
        except Exception:
            st.session_state["uploaded_margins"] = (products, settings, "nå", valid_from)
            st.session_state["margin_note"] = account.get("client_email", "tjenestekontoen")
        else:
            st.session_state.pop("uploaded_margins", None)
            st.session_state.pop("margin_note", None)
            data.forget_saved_margins()
        st.rerun()


def _when(saved: str) -> str:
    try:
        return "lastet opp " + ui.day(datetime.strptime(saved, "%Y-%m-%d %H:%M"), True)
    except ValueError:
        return "du nettopp lastet opp,"


def _list(lines, key: str) -> None:
    table = lines.groupby("product_key").agg(n=("quantity", "sum"), revenue=("item_revenue", "sum")).reset_index()
    ui.table(table.sort_values("revenue", ascending=False).rename(
        columns={"product_key": "Navn i Shopify", "n": "Solgt", "revenue": "Omsetning uten mva"}),
        money=("Omsetning uten mva",), integer=("Solgt",), key=key)
