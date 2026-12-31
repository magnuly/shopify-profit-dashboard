from datetime import date, datetime
from zoneinfo import ZoneInfo

import gspread
import pandas as pd
from google.oauth2.service_account import Credentials

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.readonly",
]

# Siste opplastede marginark lagres i en egen fane, fordi Streamlit Cloud ikke
# tar vare på filer. Krever at tjenestekontoen er Redigerer på regnearket.
MARGIN_TAB = "Marginark (dashbord)"
# Hver opplasting legges til her med datoen den gjelder fra, så gamle salg
# beholder varekosten de hadde da de ble solgt.
HISTORY_TAB = "Marginark (historikk)"
HISTORY_HEADER = ["valid_from", "saved_at", "name", "list_price", "cost", "supplier", "target"]


def get_dashboard_cost_data(service_account_info: dict, spreadsheet_id: str) -> tuple[pd.DataFrame, dict, dict]:
    """Leser de tre kostnadsfanene med én innlogging."""
    creds = Credentials.from_service_account_info(service_account_info, scopes=SCOPES)
    spreadsheet = gspread.authorize(creds).open_by_key(spreadsheet_id)

    product_rows = spreadsheet.get_worksheet(0).get_all_records()
    costs_df = pd.DataFrame(product_rows)
    if "cost_price" not in costs_df.columns and len(costs_df.columns) >= 2:
        costs_df.columns = ["product_key", "cost_price"] + list(costs_df.columns[2:])
    else:
        costs_df = costs_df.rename(columns={
            "Produkt navn": "product_key",
            "Innkjøpspris pr. produkt i NOK uten MVA": "cost_price",
        })
    costs_df["cost_price"] = pd.to_numeric(costs_df["cost_price"], errors="coerce")
    costs_df["product_key"] = costs_df["product_key"].str.strip()
    costs_df = costs_df[costs_df["product_key"].str.len() > 0]

    def parse_kr(value: str) -> float:
        cleaned = value.replace("kr", "").replace("\xa0", "").replace(" ", "").replace(",", ".").strip()
        try:
            return float(cleaned)
        except (ValueError, TypeError):
            return 0.0

    fixed_costs = {}
    for row in spreadsheet.get_worksheet(1).get_all_values()[1:]:
        name = row[0].strip() if row else ""
        amount = row[1].strip() if len(row) > 1 else ""
        if name and name.lower() != "sum" and amount:
            fixed_costs[name] = parse_kr(amount)
    overhead = {
        "fixed_monthly": fixed_costs,
        "fixed_monthly_total": sum(fixed_costs.values()),
    }

    transaction_fees = {}
    fixed_per_order = {}
    for row in spreadsheet.get_worksheet(2).get_all_values()[1:]:
        name = row[0].strip() if row else ""
        value = row[1].strip() if len(row) > 1 else ""
        if not name or not value:
            continue
        if "transaksjonsgebyr" in name.lower():
            rate = 0.0
            fixed = 0.0
            if "%" in value:
                try:
                    rate = float(value.split("%")[0].replace(",", ".").strip()) / 100
                except ValueError:
                    pass
            if "+" in value:
                fixed = parse_kr(value.split("+", 1)[1])
            transaction_fees["vipps" if "vipps" in name.lower() else "kort"] = {"rate": rate, "fixed": fixed}
        else:
            fixed_per_order[name] = parse_kr(value)
    per_order = {
        "transaction_fees": transaction_fees,
        "fixed_per_order": fixed_per_order,
        "fixed_per_order_total": sum(fixed_per_order.values()),
    }
    return costs_df, overhead, per_order


def _open(service_account_info: dict, spreadsheet_id: str):
    creds = Credentials.from_service_account_info(service_account_info, scopes=SCOPES)
    return gspread.authorize(creds).open_by_key(spreadsheet_id)


def save_margins(service_account_info: dict, spreadsheet_id: str, products: pd.DataFrame, settings: dict,
                 valid_from: date) -> str:
    """Lagrer marginarket i Google-arket. Returnerer tidspunktet.

    Siste versjon og innstillingene ligger i MARGIN_TAB. Varekosten legges i tillegg
    til i HISTORY_TAB med datoen den gjelder fra.
    """
    spreadsheet = _open(service_account_info, spreadsheet_id)
    _append_history(spreadsheet, products, valid_from)
    saved_at = datetime.now(ZoneInfo("Europe/Oslo")).strftime("%Y-%m-%d %H:%M")
    rows = [["name", "list_price", "cost", "supplier", "target", "", "setting", "value", saved_at]]
    pairs = list(settings.items())
    for i in range(max(len(products), len(pairs))):
        left = ["", "", "", "", ""]
        if i < len(products):
            row = products.iloc[i]
            left = [None if pd.isna(row[c]) else row[c] for c in ("name", "list_price", "cost", "supplier", "target")]
        right = list(pairs[i]) if i < len(pairs) else ["", ""]
        rows.append([("" if v is None else v.item() if hasattr(v, "item") else v) for v in [*left, "", *right, ""]])

    try:
        sheet = spreadsheet.worksheet(MARGIN_TAB)
    except gspread.WorksheetNotFound:
        sheet = spreadsheet.add_worksheet(MARGIN_TAB, rows=len(rows) + 50, cols=9)
    if sheet.row_count < len(rows):
        sheet.add_rows(len(rows) - sheet.row_count)
    # Skriv først og tøm resten etterpå, så arket aldri står tomt hvis noe feiler.
    sheet.update(rows, "A1", value_input_option="RAW")
    if sheet.row_count > len(rows):
        sheet.batch_clear([f"A{len(rows) + 1}:I{sheet.row_count}"])
    return saved_at


def load_margins(service_account_info: dict, spreadsheet_id: str) -> tuple[pd.DataFrame, dict, str] | None:
    return _read_latest(_open(service_account_info, spreadsheet_id))


def _cell(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return value.item() if hasattr(value, "item") else value


def _history_rows(products: pd.DataFrame, valid_from: date, saved_at: str) -> list[list]:
    return [[valid_from.isoformat(), saved_at, *[_cell(row[c]) for c in ("name", "list_price", "cost", "supplier", "target")]]
            for _, row in products.iterrows()]


def _append_history(spreadsheet, products: pd.DataFrame, valid_from: date) -> None:
    saved_at = datetime.now(ZoneInfo("Europe/Oslo")).strftime("%Y-%m-%d %H:%M")
    try:
        sheet = spreadsheet.worksheet(HISTORY_TAB)
        existing = sheet.get_all_values()
    except gspread.WorksheetNotFound:
        sheet = spreadsheet.add_worksheet(HISTORY_TAB, rows=1000, cols=len(HISTORY_HEADER))
        existing = []
    rows = []
    if not existing:
        rows.append(HISTORY_HEADER)
        # Første gang: ta vare på marginarket som var lastet opp før historikken fantes.
        old = _read_latest(spreadsheet)
        if old is not None:
            old_products, _, old_saved = old
            old_date = _to_date(old_saved) or valid_from
            if old_date < valid_from:
                rows += _history_rows(old_products, old_date, old_saved)
    rows += _history_rows(products, valid_from, saved_at)
    sheet.append_rows(rows, value_input_option="RAW")


def _to_date(text: str) -> date | None:
    try:
        return datetime.strptime(str(text)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _read_latest(spreadsheet) -> tuple[pd.DataFrame, dict, str] | None:
    try:
        rows = spreadsheet.worksheet(MARGIN_TAB).get_all_values(value_render_option="UNFORMATTED_VALUE")
    except gspread.WorksheetNotFound:
        return None
    if len(rows) < 2:
        return None
    rows = [list(r) + [""] * (9 - len(r)) for r in rows]
    products = pd.DataFrame([r[:5] for r in rows[1:] if r[0]], columns=["name", "list_price", "cost", "supplier", "target"])
    for column in ("list_price", "cost", "target"):
        products[column] = pd.to_numeric(products[column], errors="coerce")
    settings = {r[6]: float(r[7]) for r in rows[1:] if r[6] and r[7] != ""}
    return products, settings, str(rows[0][8])


def load_history(service_account_info: dict, spreadsheet_id: str) -> pd.DataFrame | None:
    """Alle versjoner av varekosten. Kolonnen valid_from sier fra hvilken dato hver gjelder."""
    spreadsheet = _open(service_account_info, spreadsheet_id)
    try:
        rows = spreadsheet.worksheet(HISTORY_TAB).get_all_values(value_render_option="UNFORMATTED_VALUE")
    except gspread.WorksheetNotFound:
        return None
    if len(rows) < 2:
        return None
    width = len(HISTORY_HEADER)
    frame = pd.DataFrame([list(r)[:width] + [""] * (width - len(r)) for r in rows[1:] if r and r[0]],
                         columns=HISTORY_HEADER)
    return clean_history(frame)


def clean_history(frame: pd.DataFrame) -> pd.DataFrame:
    """Gjør om typer, og beholder bare siste opplasting for hver dato."""
    frame = frame.copy()
    frame["valid_from"] = pd.to_datetime(frame["valid_from"], errors="coerce").dt.date
    frame = frame.dropna(subset=["valid_from"])
    for column in ("list_price", "cost", "target"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame["supplier"] = frame["supplier"].fillna("").astype(str)
    frame["name"] = frame["name"].astype(str).str.strip()
    last = frame.groupby("valid_from")["saved_at"].transform("max")
    frame = frame[frame["saved_at"] == last]
    return frame.drop_duplicates(["valid_from", "name"], keep="last").reset_index(drop=True)

