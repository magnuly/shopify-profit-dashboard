"""Henter alt fra Shopify, Google, Vipps og marginarket, og husker valgt periode."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import metrics
from sheets_client import clean_history, get_dashboard_cost_data, load_history, load_margins
from shopify_client import extract_line_items, fetch_all_orders, fetch_transaction_fees, get_access_token
from vipps_client import fetch_vipps_fees, get_vipps_access_token, get_vipps_ledger_id

MARGIN_SHEET_URL = "https://claude.ai/artifact/M7WcjfMi4n4c2VWpynMc9L"
VAT_FROM = date(2026, 7, 12)  # kan overstyres i Secrets: [nariz] mva_fra = "2026-07-12"
PERIODS = ["30 dager", "90 dager", "I år", "Siden start", "Velg selv"]


@dataclass
class Dashboard:
    lines: pd.DataFrame
    orders: pd.DataFrame
    costs: metrics.Costs
    settings: dict
    margins: pd.DataFrame | None
    history: pd.DataFrame | None
    margins_saved: str
    margins_temporary: bool
    vipps: dict
    vat_from: date
    today: date
    start: date
    end: date
    result: metrics.Result
    before: metrics.Result | None

    @property
    def first_day(self) -> date:
        return self.orders["date"].min().date()

    @property
    def period_orders(self) -> pd.DataFrame:
        return metrics.between(self.orders, self.start, self.end)

    @property
    def period_lines(self) -> pd.DataFrame:
        """Linjer i perioden uten refunderte ordre."""
        part = metrics.between(self.lines, self.start, self.end, "order_date")
        return part[~part["refunded"]]


# --- Henting -----------------------------------------------------------------

@st.cache_data(ttl=3600, show_spinner=False)
def _fetch_shopify(shop: str, client_id: str, _secret: str) -> tuple[list[dict], dict]:
    token = get_access_token(client_id, _secret, shop)
    return extract_line_items(fetch_all_orders(token, shop)), fetch_transaction_fees(token, shop)


@st.cache_data(ttl=3600, show_spinner=False)
def _fetch_old_costs(spreadsheet_id: str, _account: dict):
    return get_dashboard_cost_data(_account, spreadsheet_id)


@st.cache_data(ttl=3600, show_spinner=False)
def _fetch_margins(spreadsheet_id: str, _account: dict):
    return load_margins(_account, spreadsheet_id)


@st.cache_data(ttl=3600, show_spinner=False)
def _fetch_history(spreadsheet_id: str, _account: dict):
    return load_history(_account, spreadsheet_id)


@st.cache_data(ttl=3600, show_spinner=False)
def _fetch_vipps(client_id: str, _secret: str, _key: str, msn: str) -> dict:
    token = get_vipps_access_token(client_id, _secret, _key, msn)
    ledger = get_vipps_ledger_id(token, _key, msn)
    return fetch_vipps_fees(token, _key, msn, ledger)


def google_account() -> tuple[str, dict]:
    config = st.secrets["google"]
    return config["spreadsheet_id"], dict(config["service_account"])


def forget_saved_margins() -> None:
    _fetch_margins.clear()
    _fetch_history.clear()


def load() -> None:
    """Henter og regner ut alt. Feil i én kilde stopper ikke resten, bortsett fra Shopify."""
    shopify, vipps_config = st.secrets["shopify"], st.secrets["vipps"]
    spreadsheet_id, account = google_account()

    with st.spinner("Henter bestillinger og kostnader …"):
        try:
            items, fee_map = _fetch_shopify(shopify["shop"], shopify["client_id"], shopify["client_secret"])
        except Exception as error:
            st.error(f"Får ikke hentet bestillinger fra Shopify. Prøv «Hent nye tall» om litt. ({type(error).__name__})")
            st.stop()
        if not items:
            st.info("Ingen bestillinger i Shopify ennå.")
            st.stop()
        problems = []
        try:
            old_costs, overhead, per_order = _fetch_old_costs(spreadsheet_id, account)
        except Exception:
            old_costs, overhead, per_order = None, {"fixed_monthly": {}}, {"fixed_per_order": {}, "transaction_fees": {}}
            problems.append("Får ikke lest kostnadsarket i Google. Faste kostnader mangler, så resultatet er for høyt.")
        try:
            saved = _fetch_margins(spreadsheet_id, account)
        except Exception:
            saved = None
        try:
            history = _fetch_history(spreadsheet_id, account)
        except Exception:
            history = None
        try:
            vipps = _fetch_vipps(vipps_config["client_id"], vipps_config["client_secret"],
                                 vipps_config["subscription_key"], vipps_config["msn"])
        except Exception:
            vipps = {"avg_rate": 0}
            problems.append("Får ikke hentet gebyrer fra Vipps. Bruker satsen fra marginarket i stedet.")

    uploaded = st.session_state.get("uploaded_margins")
    margins, settings, saved_at = (uploaded[:3] if uploaded else None) or saved or (None, {}, "")
    history = _history(history, saved, uploaded)

    per_order_costs = per_order["fixed_per_order"]
    if "shipping_cost" in settings:
        per_order_costs = {"Frakt": settings["shipping_cost"], "Emballasje": settings.get("packaging_cost", 0.0)}
    card = per_order["transaction_fees"].get("kort", {"rate": 0.023, "fixed": 0.0})
    costs = metrics.Costs(
        fixed_monthly=overhead["fixed_monthly"],
        per_order=per_order_costs,
        card_rate=settings.get("card_rate", card["rate"]),
        card_fixed=0.0 if "card_rate" in settings else card["fixed"],
        vipps_rate=vipps.get("avg_rate") or settings.get("vipps_rate", 0.026),
        vipps_shopify_rate=settings.get("vipps_shopify_rate", 0.0),
        fee_map=fee_map,
    )
    vat_from = date.fromisoformat(st.secrets.get("nariz", {}).get("mva_fra", VAT_FROM.isoformat()))
    lines = metrics.build_lines(items, history if history is not None else margins, old_costs, vat_from)
    st.session_state["_base"] = dict(
        lines=lines, orders=metrics.build_orders(lines, costs), costs=costs, settings=settings, margins=margins,
        history=history, margins_saved=saved_at, margins_temporary=bool(uploaded), vipps=vipps, vat_from=vat_from,
        today=datetime.now(ZoneInfo("Europe/Oslo")).date(),
    )
    for problem in problems:
        st.warning(problem, icon=":material/cloud_off:")


def _history(history, saved, uploaded):
    """Alle versjoner av varekosten, med den som ble lastet opp nå til slutt."""
    if history is None and saved is not None:
        # Marginark lagret før historikken fantes gjelder fra datoen det ble lastet opp.
        products, _, saved_at = saved
        history = clean_history(products.assign(valid_from=str(saved_at)[:10] or "2000-01-01", saved_at=saved_at))
    if uploaded:
        products, _, saved_at, valid_from = uploaded
        new = clean_history(products.assign(valid_from=valid_from.isoformat(), saved_at="9999"))
        if history is not None:
            new = pd.concat([history[history["valid_from"] != valid_from], new], ignore_index=True)
        history = new
    return history


# --- Periode -----------------------------------------------------------------

def choose_period(visible: bool) -> None:
    base = st.session_state["_base"]
    today, first = base["today"], base["orders"]["date"].min().date()
    # Valget skal overleve at siden uten periodevalg åpnes.
    choice = st.session_state.get("period_kept", PERIODS[0])
    if visible:
        choice = st.segmented_control("Periode", PERIODS, default=choice, key="period_widget",
                                      label_visibility="collapsed") or choice
        st.session_state["period_kept"] = choice
    start, end = first, today
    if choice in ("30 dager", "90 dager"):
        start = today - timedelta(days=int(choice.split()[0]) - 1)
    elif choice == "I år":
        start = max(first, date(today.year, 1, 1))
    elif choice == "Velg selv":
        kept = st.session_state.get("range_kept", (max(first, today.replace(day=1)), today))
        if visible:
            picked = st.date_input("Fra og til", value=kept, min_value=first, max_value=today, format="DD.MM.YYYY",
                                   key="range_widget", label_visibility="collapsed")
            if len(picked) == 2:
                kept = picked
                st.session_state["range_kept"] = picked
        start, end = kept
    start = max(start, first)
    st.session_state["_period"] = (start, end)


def get() -> Dashboard:
    base = st.session_state["_base"]
    start, end = st.session_state["_period"]
    first = base["orders"]["date"].min().date()
    length = (end - start).days + 1
    before_start, before_end = start - timedelta(days=length), start - timedelta(days=1)
    before = None
    if before_start >= first:
        before = metrics.summarize(base["orders"], base["costs"], before_start, before_end)
    return Dashboard(**base, start=start, end=end, before=before,
                     result=metrics.summarize(base["orders"], base["costs"], start, end))


def whole() -> metrics.Result:
    base = st.session_state["_base"]
    return metrics.summarize(base["orders"], base["costs"], base["orders"]["date"].min().date(), base["today"])
