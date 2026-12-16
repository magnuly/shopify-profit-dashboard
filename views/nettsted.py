"""QR-koden og oppetiden til nariz.no."""

from pathlib import Path

import pandas as pd
import requests
import streamlit as st

import ui
from uptimerobot_client import get_incidents, get_monitor

QR_URL = "https://qr-nariz.onrender.com/stats/json"
QR_PERIODS = {"Dag": ("daily", "date"), "Uke": ("weekly", "week"), "Måned": ("monthly", "month")}
UPTIME = {
    "UP": ("Oppe", "Nettbutikken svarer som den skal."),
    "DOWN": ("Nede", "UptimeRobot får ikke svar fra nettbutikken."),
    "LOOKS_DOWN": ("Undersøkes", "UptimeRobot sjekker en mulig feil."),
    "PAUSED": ("Satt på pause", "Overvåkingen er satt på pause i UptimeRobot."),
}


@st.cache_data(ttl=300, show_spinner=False)
def _qr_stats() -> dict:
    response = requests.get(QR_URL, timeout=15)
    response.raise_for_status()
    return response.json()


def show_qr() -> None:
    image, numbers = st.columns([1, 2.4], gap="large")
    image.image(str(Path(__file__).parent.parent / "qr_nariz.png"), caption="Går til nariz.no", width=220)
    try:
        with numbers, st.spinner("Henter skanninger …"):
            stats = _qr_stats()
    except Exception:
        numbers.warning("Får ikke hentet skanningene. Tjenesten sover kanskje, så prøv igjen om et halvt minutt.")
        return
    with numbers:
        cells = st.columns(3)
        cells[0].metric("Skanninger", stats["total_scans"])
        cells[1].metric("Unike enheter", stats.get("unique_devices", "–"))
        cells[2].metric("Gjengangere", stats.get("repeat_scanners", "–"))

    st.subheader("Skanninger over tid")
    choice = st.segmented_control("Vis per", list(QR_PERIODS), default="Dag", label_visibility="collapsed") or "Dag"
    field, label = QR_PERIODS[choice]
    rows = stats.get(field, [])
    if rows:
        frame = pd.DataFrame(rows).rename(columns={label: "Periode", "total": "Skanninger", "unique_devices": "Unike enheter"})
        with ui.card("qr"):
            ui.columns(_labels(frame["Periode"], choice), {"Skanninger": (frame["Skanninger"], ui.TEAL),
                                                      "Unike enheter": (frame["Unike enheter"], ui.CORAL)},
                       unit="", dates=None, key="qr_chart")
        with st.expander("Vis som tabell"):
            st.dataframe(frame, width="stretch", hide_index=True)
    else:
        st.info("Ingen skanninger i denne visningen.")

    _scans(stats.get("devices"), "Enheter", {"ip": "IP-adresse", "user_agent": "Enhet", "scan_count": "Skanninger",
                                             "first_seen": "Første", "last_seen": "Siste"},
           "En enhet er en IP-adresse og en nettleser. Samme person på to nettverk teller som to.")
    _scans(stats.get("recent"), "Siste skanninger", {"timestamp": "Tidspunkt", "ip": "IP-adresse", "user_agent": "Enhet"})


def _labels(values, choice: str) -> list[str]:
    if choice != "Dag":
        return [str(v) for v in values]
    return [ui.day(pd.Timestamp(v)) for v in values]


def _scans(rows, title: str, names: dict, note: str = "") -> None:
    if not rows:
        return
    st.subheader(title)
    frame = pd.DataFrame(rows).rename(columns=names)
    for column in ("Første", "Siste", "Tidspunkt"):
        if column in frame:
            frame[column] = pd.to_datetime(frame[column], errors="coerce")
    st.dataframe(frame, width="stretch", hide_index=True)
    if note:
        st.caption(note)


@st.cache_data(ttl=300, show_spinner=False)
def _uptime(_api_key: str, url: str):
    monitor = get_monitor(_api_key, url)
    return (monitor, get_incidents(_api_key, monitor["id"])) if monitor else (None, [])


def show_uptime() -> None:
    config = st.secrets.get("uptimerobot", {})
    if not config.get("api_key"):
        st.info("Oppetid er ikke koblet til ennå. Legg en skrivebeskyttet nøkkel fra UptimeRobot i Streamlit Secrets.")
        return
    url = config.get("monitor_url", "https://nariz.no")
    try:
        with st.spinner("Henter oppetid …"):
            monitor, incidents = _uptime(config["api_key"], url)
    except requests.RequestException:
        st.error("Får ikke kontakt med UptimeRobot. Prøv igjen om litt.")
        return
    if monitor is None:
        st.warning(f"Fant ingen overvåking av {url} i UptimeRobot.")
        return

    status, text = UPTIME.get(str(monitor.get("status", "")).upper(), ("Ukjent", "Statusen kunne ikke leses."))
    interval = monitor.get("interval")
    cells = st.columns(3)
    cells[0].metric("Nettbutikken er", status)
    cells[1].metric("Sjekkes hvert", f"{int(interval) // 60} min" if isinstance(interval, (int, float)) else "Ukjent")
    cells[2].metric("Registrert nedetid", ui.plural(len(incidents), "gang", "ganger"))
    st.caption(f"{text} Målt fra USA, så feil som bare gjelder Norge kan være usynlige her.")
    if not incidents:
        st.success("Ingen nedetid registrert.", icon=":material/check:")
        return

    frame = pd.DataFrame(incidents)
    empty = pd.Series([None] * len(frame))
    frame["start"] = pd.to_datetime(frame.get("startedAt", frame.get("startTime", empty)), errors="coerce", utc=True)
    frame["end"] = pd.to_datetime(frame.get("endedAt", frame.get("endTime", empty)), errors="coerce", utc=True)
    frame["minutes"] = (frame["end"].fillna(pd.Timestamp.now(tz="UTC")) - frame["start"]).dt.total_seconds().div(60).round(1)
    for column in ("start", "end"):
        frame[column] = frame[column].dt.tz_convert("Europe/Oslo")
    daily = frame.dropna(subset=["start"]).groupby(frame["start"].dt.date)["minutes"].sum()
    st.subheader("Nedetid")
    if len(daily):
        with ui.card("down"):
            ui.columns([ui.day(x, True) for x in daily.index], {"Nedetid": (daily, ui.CORAL)}, unit="min", dates=None,
                       key="down_chart")
    names = {"start": "Start", "end": "Slutt", "minutes": "Minutter", "type": "Type", "reason": "Årsak"}
    st.dataframe(frame[[c for c in names if c in frame]].rename(columns=names), width="stretch", hide_index=True)
