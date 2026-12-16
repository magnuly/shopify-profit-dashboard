"""Hvor tallene kommer fra og hvordan de regnes ut."""

import streamlit as st

import data
import ui


def show() -> None:
    d = data.get()
    st.subheader("Hvor tallene kommer fra")
    st.markdown(f"""
| Kilde | Hva den gir | Oppdateres |
|---|---|---|
| Shopify | Bestillinger, rabatter, frakt, kunder og faktiske kortgebyrer | Hver time |
| Vipps | Snittsatsen dere har betalt siste 30 dager | Hver time |
| [Marginarket i Claude]({data.MARGIN_SHEET_URL}) | Varekost, frakt, emballasje, gebyrsatser og mål | Når dere laster det opp |
| Kostnadsarket i Google | Faste månedskostnader, og varekost for varer som mangler i marginarket | Hver time |
| Render | Skanninger av QR-koden | Hvert 5. minutt |
| UptimeRobot | Om nariz.no er oppe | Hvert 5. minutt |
""")
    st.subheader("Slik regnes det")
    st.markdown(f"""
1. **Omsetning** er pris × antall, minus rabatt, pluss frakt kunden betalte.
2. **Mva** på 25 % trekkes fra for salg fra og med {ui.day(d.vat_from, True)}. Før det var Nariz ikke mva-registrert.
3. **Varekost** hentes fra marginarket. Finnes ikke varen der, brukes det gamle kostnadsarket. Finnes den ingen steder,
   regnes den som 0 kr, og dashbordet sier fra.
4. **Gebyr** er faktisk beløp per ordre for kort. For Vipps er det snittsatsen fra Vipps
   {f"pluss {ui.pct(d.costs.vipps_shopify_rate, 1)} til Shopify" if d.costs.vipps_shopify_rate else ""}, regnet av beløpet med mva.
5. **Frakt og emballasje** er et fast anslag per ordre, nå {ui.kr(d.costs.per_order_total, 2)}.
6. **Faste kostnader** fordeles per dag, der en måned er 30 dager.
7. **Resultat før skatt** er omsetning uten mva minus alt dette.

**Bruttomargin** er salget uten mva minus varekost, delt på salget uten mva. Den måles mot målene i marginarket.
Her brukes prisen kunden faktisk betalte, så den blir lavere enn i arket når dere har gitt rabatt.

**Gaver** er ordre på 0 kr. De teller som kostnad i resultatet, men holdes utenfor snittordre og produktmarginer.

**Refunderte ordre** er holdt helt utenfor. Delvis refunderte ordre teller med fullt beløp.
""")
    with st.expander("For den som vedlikeholder koden"):
        st.markdown("""
- `app.py` setter opp menyen og siden. `data.py` henter alt. `metrics.py` regner. `ui.py` er utseendet.
- `marginark.py` leser marginarket og kobler navnene mot Shopify. Varer som er skrevet ulikt står i `ALIASES`.
- Opplastet marginark lagres i fanen «Marginark (dashbord)» i Google-arket. Tjenestekontoen må være Redigerer.
- Datoen for mva kan endres i Secrets: `[nariz]` og `mva_fra = "2026-07-12"`.
- QR-koden går til `qr-nariz.onrender.com`, som logger skanningen og sender videre til nariz.no.
- UptimeRobot sender e-post ved nedetid, også når dashbordet er lukket. Dashbordet viser monitoren i `monitor_url`.
""")
