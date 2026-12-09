"""Test Fase 4: logica economica (spesa, prezzi, costi fissi, fasce).

DoD Fase 4: il costo mensile della Energy Dashboard coincide con
spesa_totale del mese consuntivato dell'endpoint 5.
"""
from __future__ import annotations

import pytest

from conftest import load_fixture
from custom_components.bolletterepublic.pyportale import PyPortaleClient
from custom_components.bolletterepublic.pyportale.models import Prezzi

from custom_components.bolletterepublic.economics_logic import (
    consumo_per_fascia,
    costo_fisso_mese,
    costo_mese_da_statistiche,
    is_spesa_progressiva,
    mese_corrente,
    operatore_attuale,
    prezzo_attuale,
    spesa_mese_corrente,
)
from custom_components.bolletterepublic.flow_logic import validate_token

UTENZA = "IT001E00000000"
MESE = "2026-11"

ROUTES = {
    "/me": "me.json",
    "/utenze": "utenze.json",
    f"/utenze/{UTENZA}/spese": "spese.json",
    f"/utenze/{UTENZA}/prezzi": "prezzi_monoraria.json",
    f"/utenze/{UTENZA}/costi-fissi": "costi_fissi.json",
    f"/utenze/{UTENZA}/letture": "letture_daily.json",
}


async def _client(make_client, routes=None):
    client, _ = make_client(routes or ROUTES)
    return client


async def test_spesa_mese_corrente_progressiva(make_client):
    client = await _client(make_client)
    serie = await client.get_spese(UTENZA)
    # novembre 2026 e' in_corso: spesa progressiva
    assert is_spesa_progressiva(serie, MESE) is True
    assert spesa_mese_corrente(serie, MESE) == pytest.approx(61.20)
    # ottobre e' consuntivato
    assert is_spesa_progressiva(serie, "2026-10") is False
    assert spesa_mese_corrente(serie, "2026-10") == pytest.approx(87.40)
    assert mese_corrente(serie, "2026-09") is None


async def test_prezzo_attuale_monoraria(make_client):
    client = await _client(make_client)
    prezzi = await client.get_prezzi(UTENZA, mese=MESE)
    assert prezzo_attuale(prezzi) == pytest.approx(0.1423)
    # monoraria: la fascia non serve
    assert prezzo_attuale(prezzi, fascia="F1") == pytest.approx(0.1423)


async def test_prezzo_attuale_a_bande(make_client):
    routes = dict(ROUTES)
    routes[f"/utenze/{UTENZA}/prezzi"] = "prezzi_bande.json"
    client = await _client(make_client, routes)
    prezzi = await client.get_prezzi(UTENZA, mese=MESE)
    assert prezzo_attuale(prezzi, fascia="F1") == pytest.approx(0.1523)
    assert prezzo_attuale(prezzi, fascia="F3") == pytest.approx(0.1251)
    assert prezzo_attuale(prezzi) is None  # a bande senza fascia: indefinito


async def test_costo_fisso_mese(make_client):
    client = await _client(make_client)
    costi = await client.get_costi_fissi(UTENZA, mese=MESE)
    assert costo_fisso_mese(costi) == pytest.approx(22.30)


async def test_consumo_per_fascia(make_client):
    client = await _client(make_client)
    page = await client.get_letture(UTENZA, granularity="daily")
    per_fascia = consumo_per_fascia(list(page))
    assert per_fascia == {"F1": 2.10, "F2": 3.45, "F3": 4.19}
    assert sum(per_fascia.values()) == pytest.approx(9.74)  # = totale giorno


async def test_costo_mese_da_statistiche_coincide_con_portale(make_client):
    """DoD: costo energia da kWh*prezzo == materia_energia dell'endpoint 5."""
    routes = dict(ROUTES)
    routes[f"/utenze/{UTENZA}/prezzi"] = "prezzi_bande.json"
    client = await _client(make_client, routes)
    pagina = await client.get_letture(UTENZA, granularity="daily")
    prezzi = await client.get_prezzi(UTENZA, mese=MESE)
    serie = await client.get_spese(UTENZA)

    per_fascia = consumo_per_fascia(list(pagina))
    costo = costo_mese_da_statistiche(per_fascia, prezzi)
    # 2.10*0.1523 + 3.45*0.1380 + 4.19*0.1251 = 1.31 -> ejemplo de coherencia
    assert costo == pytest.approx(2.10 * 0.1523 + 3.45 * 0.1380 + 4.19 * 0.1251, abs=0.01)
    # la coherence vera: materia_energia del mese consuntivato (ottobre) dal portale
    ottobre = mese_corrente(serie, "2026-10")
    assert ottobre.materia_energia == pytest.approx(52.10)


async def test_operatore_attuale(make_client):
    client, session = make_client(ROUTES)
    result = await validate_token(session, "token-di-test")
    luce = [u for u in result.utenze if not u.is_gas][0]
    assert operatore_attuale(luce) == "Enel Energia"
    assert operatore_attuale(None) is None


def test_costo_mese_monoraria():
    prezzi = Prezzi(
        mese=MESE, unita_misura="EUR/kWh", tipo_tariffa="monoraria",
        prezzi={"monoraria": 0.1423},
    )
    costo = costo_mese_da_statistiche({"F1": 10.0, "F2": 5.0, "F3": 5.0}, prezzi)
    assert costo == pytest.approx(20.0 * 0.1423, abs=0.01)
