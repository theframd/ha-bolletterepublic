"""Test Fase 6: eventi /eventi con cursore, dedup, classificazione, repairs.

DoD Fase 6: evento emesso -> evento HA entro il polling; doppia consegna
NON genera duplicati.
"""
from __future__ import annotations

import pytest

from conftest import FakeResponse, load_fixture
from custom_components.bolletterepublic.pyportale.models import Evento

from custom_components.bolletterepublic.events_logic import (
    EVENTO_ERRORE_PAGAMENTI,
    EVENTO_RISPARMIO,
    classifica,
    dedup_e_aggiorna_cursore,
    errori_pagamenti_aperti,
    evento_ha_name,
    repairs_issue_id,
    ultimo_risparmio,
)

UTENZA = "IT001E00000000"

ROUTES = {
    "/eventi": lambda params, headers: FakeResponse(
        200,
        load_fixture("eventi.json" if "after" not in params else "eventi_page2.json"),
    )
}


async def _pagina(make_client, after=None):
    client, session = make_client(ROUTES)
    return await client.get_eventi(after=after), session


async def test_poll_eventi_prima_pagina(make_client):
    page, _ = await _pagina(make_client)
    assert len(page) == 2
    assert page.next_cursor == "c4a0b3d2-0000-4000-8000-000000000002"


async def test_dedup_doppia_consegna(make_client):
    """DoD: la seconda pagina ritrasmette un evento gia' visto -> dedup."""
    page1, _ = await _pagina(make_client)
    page2, session = await _pagina(make_client, after=page1.next_cursor)
    assert session.requests[0]["params"]["after"] == page1.next_cursor

    visti = {e.id for e in page1}
    nuovi, visti2, cursore = dedup_e_aggiorna_cursore(list(page2), visti, page1.next_cursor)
    # un solo evento nuovo (quello risolto), niente duplicati
    assert [e.id for e in nuovi] == ["d5b1c4e3-0000-4000-8000-000000000003"]
    assert cursore == "d5b1c4e3-0000-4000-8000-000000000003"
    assert visti2 == visti | {e.id for e in nuovi}


def test_nomi_eventi_ha():
    assert EVENTO_RISPARMIO == evento_ha_name("risparmio_trovato")
    assert EVENTO_ERRORE_PAGAMENTI == evento_ha_name("errore_pagamenti")


async def test_classificazione(make_client):
    page, _ = await _pagina(make_client)
    risparmio, errore = (classifica(e) for e in page)
    assert risparmio.risparmio_annuo == pytest.approx(184.50)
    assert risparmio.risparmio_mensile == pytest.approx(15.38)
    assert risparmio.operatore_proposto == "NeN"
    assert risparmio.validita_offerta == "2026-12-31"
    assert errore.bolletta_id == "BL-2026-11-000123"
    assert errore.tipo_errore == "doppio_addebito"
    assert errore.risolto is False


async def test_errore_pagamenti_aperto_e_poi_risolto(make_client):
    """La pagina 2 contiene l'evento risolto con stesso bolletta_id: chiude l'errore."""
    page1, _ = await _pagina(make_client)
    page2, _ = await _pagina(make_client, after=page1.next_cursor)
    tutti = list(page1) + list(page2)

    aperti_prima = errori_pagamenti_aperti(list(page1), UTENZA)
    assert len(aperti_prima) == 1
    assert aperti_prima[0].bolletta_id == "BL-2026-11-000123"

    aperti_dopo = errori_pagamenti_aperti(tutti, UTENZA)
    assert aperti_dopo == []  # risolto: binary_sensor torna off, issue si chiude


async def test_ultimo_risparmio(make_client):
    page, _ = await _pagina(make_client)
    r = ultimo_risparmio(list(page), UTENZA)
    assert r is not None and r.risparmio_annuo == pytest.approx(184.50)
    assert ultimo_risparmio(list(page), "altra-utenza") is None


def test_repairs_issue_id():
    assert repairs_issue_id("BL-2026-11-000123").endswith("_errore_pagamenti_BL-2026-11-000123")


def test_evento_tipo_sconosciuto():
    e = Evento(id="x", tipo="altro", created_at="2026-12-03T09:00:00+01:00")
    assert classifica(e) is None
