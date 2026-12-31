"""Leser «Nariz marginer» og kobler radene til produktene i Shopify.

Arket ligger i Claude. Dashbordet kan ikke hente det direkte, så det lastes ned
som .xlsx (eller .csv av fanen Produkter) og lastes opp i dashbordet.
"""

from __future__ import annotations

import io
import re
import unicodedata

import pandas as pd

COLUMNS = {
    "Produkt": "name",
    "Pris i butikk": "list_price",
    "Varekost": "cost",
    "Leverandør": "supplier",
    "Mål for bruttomargin": "target",
}
OWN_PRODUCTION = ("Egenproduksjon",)

# Navn i Innstillinger-fanen -> feltnavn her.
SETTINGS = {
    "mva": "vat",
    "frakt dere betaler": "shipping_cost",
    "emballasje": "packaging_cost",
    "kortgebyr": "card_rate",
    "vipps-gebyr": "vipps_rate",
    "shopify-gebyr på vipps": "vipps_shopify_rate",
    "betalingsgebyr i snitt": "fee_rate",
    "frakt og pakking av salget": "shipping_rate",
    "rabatt kundene får i snitt": "discount_rate",
    "mål for bruttomargin, innkjøpte": "target_bought",
    "mål for bruttomargin, egne": "target_own",
}


class MarginarkError(ValueError):
    """Filen kan ikke brukes. Meldingen vises til brukeren."""


# --- Tall og tekst -----------------------------------------------------------

def to_number(value) -> float | None:
    """Tåler både 1234.5 og «1 234,50 kr» / «40 %»."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return None if pd.isna(value) else float(value)
    text = str(value).replace("\xa0", "").replace(" ", "").replace(" ", "")
    text = text.replace("kr", "").replace("−", "-")
    percent = text.endswith("%")
    text = text.rstrip("%")
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        number = float(text)
    except ValueError:
        return None
    return number / 100 if percent else number


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text)).lower()
    text = re.sub(r"[®™’'\"«»]", "", text).replace("ô", "o").replace("é", "e")
    text = re.sub(r"(\d)[,.](\d)", r"\1p\2", text)  # 1.5ml og 1,5 ml er det samme
    text = re.sub(r"(\d)\s+(x|ml|cm|g|kg|stk|m|mm)\b", r"\1\2", text)
    text = re.sub(r"\b(\d)x\s+", r"\1x ", text)
    text = re.sub(r"[^0-9a-zæøåäö%]+", " ", text)
    return " ".join(text.split())


# --- Innlesing ---------------------------------------------------------------

def parse(content: bytes, filename: str) -> tuple[pd.DataFrame, dict]:
    """Returnerer (produkter, innstillinger). Innstillinger er tom for .csv."""
    if filename.lower().endswith(".csv"):
        text = content.decode("utf-8-sig", errors="replace")
        frame = pd.read_csv(io.StringIO(text), sep=None, engine="python", dtype=str)
        return _products(frame), {}

    try:
        book = pd.read_excel(io.BytesIO(content), sheet_name=None, header=None)
    except Exception as error:
        raise MarginarkError("Filen kunne ikke åpnes. Last ned arket som .xlsx og prøv igjen.") from error
    sheet = next((s for name, s in book.items() if name.strip().lower() == "produkter"), None)
    if sheet is None:
        raise MarginarkError("Fant ikke fanen «Produkter» i filen.")
    frame = sheet.iloc[1:].copy()
    frame.columns = [str(c).strip() for c in sheet.iloc[0]]
    settings_sheet = next((s for name, s in book.items() if name.strip().lower() == "innstillinger"), None)
    return _products(frame), _settings(settings_sheet)


def _products(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.rename(columns=lambda c: str(c).replace("ⓘ", "").strip())
    missing = [c for c in ("Produkt", "Varekost") if c not in frame.columns]
    if missing:
        raise MarginarkError(f"Fanen «Produkter» mangler kolonnen {' og '.join(missing)}.")
    out = pd.DataFrame({new: frame[old] if old in frame.columns else None for old, new in COLUMNS.items()})
    out = out[out["name"].notna()]
    out["name"] = out["name"].astype(str).str.strip()
    out = out[(out["name"] != "") & (out["name"] != "nan")]
    for column in ("list_price", "cost", "target"):
        out[column] = pd.to_numeric(out[column].map(to_number), errors="coerce")
    out["supplier"] = out["supplier"].fillna("").astype(str)
    if out["cost"].notna().sum() == 0:
        raise MarginarkError(
            "Filen har ingen ferdig utregnede varekostnader. Åpne den i Excel, lagre, og last opp på nytt."
        )
    return out.drop_duplicates("name").reset_index(drop=True)


def _settings(sheet: pd.DataFrame | None) -> dict:
    if sheet is None or sheet.shape[1] < 2:
        return {}
    found = {}
    for label, value in zip(sheet.iloc[:, 0], sheet.iloc[:, 1]):
        key = str(label).strip().lower()
        number = to_number(value)
        if number is None:
            continue
        for start, name in SETTINGS.items():
            if key.startswith(start) and name not in found:
                found[name] = number
    return found


# --- Kobling mot Shopify -----------------------------------------------------

# Navn som er skrevet ulikt i butikken og i arket. Mønsteret leses mot
# «tittel variant» etter normalize(). Nye produkter trenger ingen linje her når
# navnet i arket er det samme som tittelen i Shopify.
ALIASES: list[tuple[str, str]] = [
    (r"^gul sløyfe i sateng", "Gul sløyfe i sateng (gul hund)"),
    (r"^gul sløyfe i pawtex", "Gul sløyfe i PawTex (gul hund)"),
    (r"^varselbånd\b", "Varselbånd IKKE FORSTYRR i PawTex (gul hund)"),
    (r"^sløyfe (i )?pawtex", "Gul sløyfe i PawTex (gul hund)"),
    (r"^nw bånd gul 3m uten", "PawTex langline 3 m uten håndtak (alle farger)"),
    (r"^nw bånd gul 3m med", "PawTex langline 3 m med håndtak (alle farger)"),
    (r"^nw bånd gul 5m uten", "PawTex langline 5 m uten håndtak (alle farger)"),
    (r"^nw bånd gul 5m med", "PawTex langline 5 m med håndtak (alle farger)"),
    (r"^pawtex bånd langline .*\b3m uten", "PawTex langline 3 m uten håndtak (alle farger)"),
    (r"^pawtex bånd langline .*\b3m med", "PawTex langline 3 m med håndtak (alle farger)"),
    (r"^pawtex bånd langline .*\b5m uten", "PawTex langline 5 m uten håndtak (alle farger)"),
    (r"^pawtex bånd langline .*\b5m med", "PawTex langline 5 m med håndtak (alle farger)"),
    (r"^duftbeholder kantarell", "Duftbeholder – Kantarell"),
    (r"^nosework beholder stein s\b", "Nosework-beholder Stein – S"),
    (r"^nosework beholder stein m\b", "Nosework-beholder Stein – M"),
    (r"^nosework beholder stein l\b", "Nosework-beholder Stein – L"),
    (r"^presisjonsmodul", "Presisjonsmodul (hexagon)"),
    (r"^nosework beholder i plast", "Nosework beholder i plast (1,5 eller 2 ml)"),
    (r"^nosework starter kit", "Nosework Starter Kit"),
    (r"^nosework starter bjørk", "Nosework Starter (bjørk, anis eller nellik)"),
    (r"^dokas minis (andebryst|kyllingbryst)", "Dokas Minis – andebryst eller kyllingbryst (70g)"),
    (r"^dokas minis (lam|hjort)", "Dokas Minis – lam eller hjort (70g)"),
    (r"^nordic paws slikkematte med skål", "Nordic Paws slikkematte med skål, Basil"),
    (r"^nordic paws slikkematte (noa|kai)", "Nordic Paws slikkematte (Noa eller Kai)"),
    (r"^pow kornfri cookie", "POW! Kornfri Cookie 400g (alle smaker)"),
    (r"^monster dog training treats smakspakke", "Monster Dog Training Treats smakspakke (5x 100g)"),
    (r"^monster dog training treats", "Monster Dog Training Treats 100g (alle smaker)"),
    (r"^provit gobiten smakspakke", "PROVIT Go'biten smakspakke (240g)"),
    (r"^provit gobiten .*\bsei$", "PROVIT Go'biten – sei"),
    (r"^provit gobiten .*\blam$", "PROVIT Go'biten – lam"),
    (r"^provit gobiten .*\b(okse|lever|kalkun)$", "PROVIT Go'biten – okse, lever eller kalkun"),
    (r"^pala smakspakke", "Pala smakspakke (5x 100g)"),
    (r"^pala godbiter .*(kylling|kalkun)$", "Pala godbiter 100g – kylling eller kalkun"),
    (r"^pala godbiter .*(kanin|lam|and)$", "Pala godbiter 100g – kanin, lam eller and"),
    (r"^pala fullfor .*\b(100g|400g|1kg)$", "Pala fullfôr {1} (alle smaker)"),
    (r"^pala ostetygg (s|m)\b.*", "Pala ostetygg – {1}"),
    (r"^sana godbiter (kanin|hest|and|kalkun|okse) .*\b(100g|1kg)$", "SANA godbiter {1} – {2}"),
    (r"^kong puppy ball", "Kong Puppy Ball M/L"),
    (r"^kong (wobbler|puppy|senior|extreme|classic) (s|m|l|xl)\b", "Kong {1} – {2}"),
    (r"^dogs best friend game", "West Paw Dog's Best Friend Game"),
    (r"^west paw toppl .*\b(large|small)$", "West Paw Toppl – {1}"),
    (r"^balansepute (55cm|32cm)$", "Balansepute – {1}"),
    (r"^twotroubletails snuseball ø? ?(15cm|20cm)", "TwoTroubleTails Snuseball – Ø{1}"),
    (r"^blodpulver", "Blodpulver 800g"),
    (r"^fluentpet speak up knapper", "FluentPet Speak Up! Knapper – Multipack"),
    (r"^pappesker for lgt", "Pappesker for LGT- og emballasjetrening (12 stk)"),
    (r"^melli4dogs mini target", "Melli4Dogs Mini-Target to go (2 stk)"),
]


class Matcher:
    """Finner raden i marginarket som hører til et Shopify-produkt."""

    def __init__(self, names: list[str]):
        self._by_norm = {normalize(name): name for name in names}
        self._cache: dict[tuple[str, str], str | None] = {}

    def __call__(self, title: str, variant: str | None) -> str | None:
        key = (title or "", variant or "")
        if key not in self._cache:
            self._cache[key] = self._find(*key)
        return self._cache[key]

    def _find(self, title: str, variant: str) -> str | None:
        full = normalize(f"{title} {variant}")
        # 1. Samme navn, med eller uten variant.
        for candidate in (full, normalize(title)):
            if candidate in self._by_norm:
                return self._by_norm[candidate]
        # 2. Navn vi vet er skrevet ulikt.
        for pattern, target in ALIASES:
            found = re.search(pattern, full)
            if not found:
                continue
            for number, group in enumerate(found.groups(), 1):
                target = target.replace("{%d}" % number, group or "")
            wanted = normalize(target)
            if wanted in self._by_norm:
                return self._by_norm[wanted]
            # «Pala ostetygg – S» i mønsteret, «Pala ostetygg – S (45g)» i arket.
            longer = [n for n in self._by_norm if n.startswith(wanted + " ")]
            if len(longer) == 1:
                return self._by_norm[longer[0]]
        # 3. Arknavnet er begynnelsen av produktnavnet i butikken. Lengst vinner.
        starts = [n for n in self._by_norm if full.startswith(n + " ") and len(n) > 8]
        return self._by_norm[max(starts, key=len)] if starts else None
