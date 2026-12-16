from datetime import datetime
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


def save_margins(service_account_info: dict, spreadsheet_id: str, products: pd.DataFrame, settings: dict) -> str:
    """Lagrer marginarket i Google-arket. Returnerer tidspunktet."""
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

    spreadsheet = _open(service_account_info, spreadsheet_id)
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
    spreadsheet = _open(service_account_info, spreadsheet_id)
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
