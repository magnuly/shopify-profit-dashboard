"""All utregning. Ingen Streamlit her, så tallene kan testes alene."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd

from marginark import Matcher

VAT_RATE = 0.25
TAX_RATE = 0.22
DEPRECIATION = 0.30  # saldogruppe A
DAYS_PER_MONTH = 30


@dataclass
class Costs:
    """Alt som ikke ligger i selve ordrene."""

    fixed_monthly: dict[str, float] = field(default_factory=dict)
    per_order: dict[str, float] = field(default_factory=dict)
    card_rate: float = 0.05
    card_fixed: float = 2.0
    vipps_rate: float = 0.026
    vipps_shopify_rate: float = 0.0
    fee_map: dict = field(default_factory=dict)  # order_id -> faktisk kortgebyr

    @property
    def fixed_monthly_total(self) -> float:
        return sum(self.fixed_monthly.values())

    @property
    def per_order_total(self) -> float:
        return sum(self.per_order.values())

    @property
    def shipping_per_order(self) -> float:
        return sum(v for k, v in self.per_order.items() if "frakt" in k.lower())


def build_lines(
    items: list[dict],
    margins: pd.DataFrame | None,
    old_costs: pd.DataFrame | None,
    vat_from: date,
) -> pd.DataFrame:
    """Én rad per ordrelinje, med mva, varekost og fortjeneste."""
    df = pd.DataFrame(items)
    df["order_date"] = pd.to_datetime(df["order_date"])
    df = df[~df["financial_status"].isin(["voided"])].copy()

    # Nariz ble mva-registrert underveis. Salg før det er uten mva.
    vat = (df["order_date"].dt.date >= vat_from).map({True: VAT_RATE, False: 0.0})
    df["item_revenue_incl"] = df["unit_price"] * df["quantity"] - df["total_discount"]
    df["revenue_incl"] = df["item_revenue_incl"] + df["shipping_revenue"]
    df["item_revenue"] = df["item_revenue_incl"] / (1 + vat)
    df["shipping"] = df["shipping_revenue"] / (1 + vat)
    df["revenue"] = df["item_revenue"] + df["shipping"]
    df["vat"] = df["revenue_incl"] - df["revenue"]

    df["product"] = None
    df["unit_cost"] = float("nan")
    df["target"] = float("nan")
    df["supplier"] = ""
    df["cost_source"] = ""
    df["cost_from"] = None
    if margins is not None and len(margins):
        _apply_margins(df, margins)
    if old_costs is not None and len(old_costs):
        old = old_costs.drop_duplicates("product_key").set_index("product_key")["cost_price"]
        fallback = df["product_key"].map(old)
        use = df["unit_cost"].isna() & fallback.notna()
        df.loc[use, "unit_cost"] = fallback[use]
        df.loc[use, "cost_source"] = "Gammelt kostnadsark"
    df["product"] = df["product"].fillna(df["product_key"])

    df["cost"] = df["unit_cost"] * df["quantity"]
    df["item_profit"] = df["item_revenue"] - df["cost"]

    df["refunded"] = df["financial_status"].eq("refunded")
    order_value = df.groupby("order_number")["revenue_incl"].transform("sum")
    df["gift"] = order_value <= 0
    return df


def _apply_margins(df: pd.DataFrame, margins: pd.DataFrame) -> None:
    """Hver linje får varekosten fra marginarket som gjaldt da den ble solgt.

    margins kan ha kolonnen valid_from. Salg før første versjon bruker den første.
    """
    if "valid_from" not in margins.columns:
        margins = margins.assign(valid_from=date.min)
    versions = sorted(margins["valid_from"].unique())
    days = df["order_date"].dt.date
    chosen = pd.Series(0, index=df.index)
    for number, start in enumerate(versions):
        chosen[days >= start] = number
    for number, start in enumerate(versions):
        part = margins[margins["valid_from"] == start]
        rows = chosen == number
        if not rows.any():
            continue
        match = Matcher(part["name"].tolist())
        sub = df.loc[rows]
        names = pd.Series([match(t, v) for t, v in zip(sub["product_title"], sub["variant_title"])], index=sub.index)
        table = part.set_index("name")
        df.loc[rows, "product"] = names
        df.loc[rows, "unit_cost"] = names.map(table["cost"])
        df.loc[rows, "target"] = names.map(table["target"])
        df.loc[rows, "supplier"] = names.map(table["supplier"]).fillna("")
        df.loc[rows, "cost_from"] = start
    df.loc[df["unit_cost"].notna(), "cost_source"] = "Marginark"


def build_orders(lines: pd.DataFrame, costs: Costs) -> pd.DataFrame:
    """Én rad per ordre som teller med (refunderte er ute)."""
    active = lines[~lines["refunded"]]
    orders = (
        active.groupby("order_number")
        .agg(
            order_id=("order_id", "first"),
            date=("order_date", "min"),
            created=("order_created_at", "first"),
            payment=("payment_method", "first"),
            city=("city", "first"),
            email=("customer_email", "first"),
            code=("discount_code", "first"),
            status=("financial_status", "first"),
            fulfillment=("fulfillment_status", "first"),
            gift=("gift", "first"),
            revenue_incl=("revenue_incl", "sum"),
            revenue=("revenue", "sum"),
            vat=("vat", "sum"),
            shipping=("shipping", "sum"),
            cost=("cost", "sum"),
            discount=("total_discount", "sum"),
            shipping_discount=("shipping_discount", "sum"),
            missing_cost=("unit_cost", lambda s: bool(s.isna().any())),
        )
        .reset_index()
    )
    orders["discount"] += orders["shipping_discount"]
    orders["actual_fee"] = orders["order_id"].map(costs.fee_map)
    is_vipps = orders["payment"].fillna("").str.lower().str.contains("vipps")
    # Gebyrer regnes av beløpet kunden betaler, altså med mva.
    vipps_fee = orders["revenue_incl"] * (costs.vipps_rate + costs.vipps_shopify_rate)
    card_fee = orders["revenue_incl"] * costs.card_rate + costs.card_fixed
    orders["fee"] = orders["actual_fee"].fillna(vipps_fee.where(is_vipps, card_fee))
    orders.loc[orders["revenue_incl"] <= 0, "fee"] = 0.0
    orders["order_cost"] = costs.per_order_total
    orders["contribution"] = orders["revenue"] - orders["cost"] - orders["fee"] - orders["order_cost"]
    return orders


def between(df: pd.DataFrame, start: date, end: date, column: str = "date") -> pd.DataFrame:
    days = df[column].dt.date
    return df[(days >= start) & (days <= end)]


@dataclass
class Result:
    start: date
    end: date
    orders: int
    gifts: int
    revenue_incl: float
    vat: float
    revenue: float
    shipping: float
    discounts: float
    cogs: float
    fees: float
    order_costs: float
    fixed: float

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def months(self) -> float:
        return self.days / DAYS_PER_MONTH

    @property
    def gross(self) -> float:
        return self.revenue - self.cogs

    @property
    def contribution(self) -> float:
        return self.gross - self.fees - self.order_costs

    @property
    def net(self) -> float:
        return self.contribution - self.fixed

    @property
    def gross_margin(self) -> float:
        return self.gross / self.revenue if self.revenue else 0.0

    @property
    def net_margin(self) -> float:
        return self.net / self.revenue if self.revenue else 0.0

    @property
    def average_order(self) -> float:
        paid = self.orders - self.gifts
        return self.revenue / paid if paid else 0.0


def summarize(orders: pd.DataFrame, costs: Costs, start: date, end: date) -> Result:
    part = between(orders, start, end)
    days = max((end - start).days + 1, 0)
    return Result(
        start=start,
        end=end,
        orders=len(part),
        gifts=int(part["gift"].sum()),
        revenue_incl=part["revenue_incl"].sum(),
        vat=part["vat"].sum(),
        revenue=part["revenue"].sum(),
        shipping=part["shipping"].sum(),
        discounts=part["discount"].sum(),
        cogs=part["cost"].sum(),
        fees=part["fee"].sum(),
        order_costs=part["order_cost"].sum(),
        fixed=costs.fixed_monthly_total * days / DAYS_PER_MONTH,
    )


def products(lines: pd.DataFrame) -> pd.DataFrame:
    """Solgte produkter, uten gaver og uten frakt i omsetningen."""
    sold = lines[~lines["refunded"] & ~lines["gift"]]
    if sold.empty:
        return pd.DataFrame(
            columns=["product", "quantity", "revenue", "unit_cost", "cost", "profit", "target",
                     "supplier", "source", "margin", "status"]
        )
    out = (
        sold.groupby("product")
        .agg(
            quantity=("quantity", "sum"),
            revenue=("item_revenue", "sum"),
            unit_cost=("unit_cost", "mean"),
            cost=("cost", lambda s: s.sum(min_count=len(s))),
            target=("target", "first"),
            supplier=("supplier", "first"),
            source=("cost_source", "first"),
        )
        .reset_index()
    )
    out["profit"] = out["revenue"] - out["cost"]
    out["margin"] = (out["profit"] / out["revenue"]).where(out["revenue"] > 0)
    out["status"] = [status(m, t) for m, t in zip(out["margin"], out["target"])]
    return out.sort_values("profit", ascending=False, na_position="last").reset_index(drop=True)


def status(margin: float, target: float) -> str:
    if pd.isna(margin):
        return "Mangler varekost"
    if margin < 0:
        return "Taper penger"
    if pd.notna(target) and round(margin, 2) < target:
        return "Under mål"
    return "Bra" if pd.notna(target) else "Uten mål"


def weekly(orders: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    """Mandag til søndag. Uker uten salg blir med som 0."""
    part = between(orders, start, end).copy()
    first = start - timedelta(days=start.weekday())
    index = pd.date_range(first, end, freq="7D")
    part["week"] = part["date"] - pd.to_timedelta(part["date"].dt.weekday, unit="D")
    paid, gifts = part[~part["gift"]], part[part["gift"]]
    out = pd.DataFrame(index=index)
    grouped = paid.groupby("week")
    for name in ("revenue", "cost", "fee", "order_cost", "shipping", "contribution"):
        out[name] = grouped[name].sum()
    out["orders"] = grouped.size()
    out["gift_cost"] = gifts.groupby("week")["cost"].sum()
    out["gift_orders"] = gifts.groupby("week").size()
    out = out.fillna(0.0)
    out["gross"] = out["revenue"] - out["cost"]
    out["average_order"] = (out["revenue"] / out["orders"]).where(out["orders"] > 0)
    return out


def daily_orders(orders: pd.DataFrame, start: date, end: date) -> pd.Series:
    part = between(orders[~orders["gift"]], start, end)
    return part.groupby("date").size().reindex(pd.date_range(start, end, freq="D"), fill_value=0)


def tax(profit: float, inventory_loss: float, equipment: float, carried_loss: float) -> dict:
    depreciation = equipment * DEPRECIATION
    deductions = inventory_loss + depreciation + carried_loss
    taxable = max(0.0, profit - deductions)
    return {
        "depreciation": depreciation,
        "deductions": deductions,
        "taxable": taxable,
        "tax": taxable * TAX_RATE,
        "after_tax": profit - taxable * TAX_RATE,
        "unused": max(0.0, deductions - max(0.0, profit)),
    }


def forecast(orders: pd.DataFrame, costs: Costs, today: date) -> dict | None:
    """Anslår året ut fra snittet per dag så langt."""
    year = orders[orders["date"].dt.year == today.year]
    if year.empty:
        return None
    first = year["date"].min().date()
    so_far = (today - first).days + 1
    total = (date(today.year, 12, 31) - first).days + 1
    scale = total / so_far
    actual = summarize(orders, costs, first, today)
    full = {name: getattr(actual, name) * scale for name in ("revenue", "cogs", "fees", "order_costs", "fixed")}
    full["orders"] = actual.orders * scale
    full["net"] = full["revenue"] - full["cogs"] - full["fees"] - full["order_costs"] - full["fixed"]
    return {"first": first, "days_so_far": so_far, "days_total": total, "actual": actual, "full": full}
