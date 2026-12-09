"""Test di pyportale contro le fixture JSON identiche al contratto (sezione 1).

DoD Fase 1: tutti i 9 endpoint chiamati e deserializzati; gestione di
next_cursor, updated_after, dedup eventi.
"""
from __future__ import annotations

import pytest

from custom_components.bolletterepublic.pyportale import (
    NOT_MODIFIED,
    ApiError,
    AuthError,
    RateLimitError,
    UtenzaNotFoundError,
    filtra_eventi_nuovi,
)
from custom_components.bolletterepublic.pyportale.models import (
    LetturaGiornaliera,
    LetturaOraria,
    Page,
)
from conftest import BASE_URL, FakeResponse, load_fixture

UTENZA_LUCE = "IT001E00000000"
UTENZA_GAS = "IT0000000000000"

ROUTES = {
    "/me": "me.json",
    "/utenze": "utenze.json",
    f"/utenze/{UTENZA_LUCE}/letture": "letture_hourly.json",
    f"/utenze/{UTENZA_LUCE}/letture/latest": "letture_latest.json",
    f"/utenze/{UTENZA_LUCE}/spese": "spese.json",
    f"/utenze/{UTENZA_LUCE}/prezzi": "prezzi_monoraria.json",
    f"/utenze/{UTENZA_LUCE}/costi-fissi": "costi_fissi.json",
    f"/utenze/{UTENZA_LUCE}/fatture": "fatture.json",
    "/eventi": "eventi.json",
}


# --------------------------------------------------------------------- #
#  Endpoint 1-2: profilo e utenze                                        #
# --------------------------------------------------------------------- #

async def test_get_me(make_client):
    client, session = make_client(ROUTES)
    profilo = await client.get_me()
    assert profilo.utente_id == "u-8f2a"
    assert profilo.email == "utente@example.it"
    assert profilo.utenze_count == 2
    req = session.requests[0]
    assert req["headers"]["Authorization"] == "Bearer token-di-test"
    assert client.last_rate_limit_remaining == 57


async def test_get_utenze_luce_e_gas(make_client):
    client, _ = make_client(ROUTES)
    utenze = await client.get_utenze()
    assert len(utenze) == 2

    luce, gas = utenze
    assert luce.pod == UTENZA_LUCE and luce.pdr is None
    assert luce.tipo == "elettrica" and luce.fasce_abilitate is True
    assert luce.unita == "kWh" and not luce.is_gas

    assert gas.pdr == UTENZA_GAS and gas.pod is None
    assert gas.is_gas and gas.unita == "Smc"
    assert gas.coefficiente_conversione_kwh == 10.71  # obbligatorio per il gas


# --------------------------------------------------------------------- #
#  Endpoint 3-4: letture (paginazione, updated_after, ETag)             #
# --------------------------------------------------------------------- #

async def test_get_letture_hourly_paginazione(make_client):
    client, session = make_client(ROUTES)
    page = await client.get_letture(
        UTENZA_LUCE,
        granularity="hourly",
        from_="2026-11-01T00:00:00+01:00",
        to="2026-11-02T00:00:00+01:00",
        updated_after="2026-11-04T00:00:00+01:00",
        cursor="cursor-ora-1",
    )
    assert isinstance(page, Page)
    assert page.next_cursor == "cursor-ora-2"
    assert len(page.items) == 1
    lettura = page.items[0]
    assert isinstance(lettura, LetturaOraria)
    assert lettura.ora == "2026-11-01T00:00:00+01:00"
    assert lettura.valore == pytest.approx(0.412)
    assert lettura.fascia == "F3"
    assert lettura.aggiornato_al == "2026-11-04T06:00:00+01:00"

    req = session.requests[0]
    assert req["params"]["granularity"] == "hourly"
    assert req["params"]["updated_after"] == "2026-11-04T00:00:00+01:00"
    assert req["params"]["cursor"] == "cursor-ora-1"
    assert req["params"]["from"] == "2026-11-01T00:00:00+01:00"


async def test_get_letture_daily_fasce(make_client):
    routes = dict(ROUTES)
    routes[f"/utenze/{UTENZA_GAS}/letture"] = "letture_daily.json"
    client, _ = make_client(routes)
    page = await client.get_letture(UTENZA_GAS, granularity="daily")
    assert page.next_cursor is None
    day = page.items[0]
    assert isinstance(day, LetturaGiornaliera)
    assert day.giorno == "2026-11-01"
    assert day.fasce == {"F1": 2.10, "F2": 3.45, "F3": 4.19}


async def test_get_letture_granularity_non_valida(make_client):
    client, _ = make_client(ROUTES)
    with pytest.raises(ValueError):
        await client.get_letture(UTENZA_LUCE, granularity="minutely")


async def test_get_letture_etag_204_not_modified(make_client):
    routes = dict(ROUTES)
    routes[f"/utenze/{UTENZA_LUCE}/letture"] = lambda params, headers: FakeResponse(
        204, None, {"ETag": '"abc123"'}
    )
    client, session = make_client(routes)
    result = await client.get_letture(UTENZA_LUCE, etag='"abc123"')
    assert result is NOT_MODIFIED
    assert session.requests[0]["headers"]["If-None-Match"] == '"abc123"'


async def test_get_ultima_lettura(make_client):
    client, _ = make_client(ROUTES)
    ultima = await client.get_ultima_lettura(UTENZA_LUCE)
    assert ultima.ora == "2026-11-30T14:00:00+01:00"
    assert ultima.valore == pytest.approx(0.651)
    assert ultima.fascia == "F1"


# --------------------------------------------------------------------- #
#  Endpoint 5-7: spese, prezzi, costi fissi                             #
# --------------------------------------------------------------------- #

async def test_get_spese_in_corso(make_client):
    client, session = make_client(ROUTES)
    serie = await client.get_spese(UTENZA_LUCE, from_="2026-10", to="2026-11")
    assert serie.valuta == "EUR"
    assert len(serie.mesi) == 2
    ottobre, novembre = serie.mesi
    assert ottobre.in_corso is False and ottobre.spesa_totale == pytest.approx(87.40)
    assert novembre.in_corso is True  # mese non consuntivato -> spesa progressiva
    assert novembre.materia_energia == pytest.approx(38.90)
    assert session.requests[0]["params"]["from"] == "2026-10"


async def test_get_prezzi_monoraria(make_client):
    client, session = make_client(ROUTES)
    prezzi = await client.get_prezzi(UTENZA_LUCE, mese="2026-11")
    assert prezzi.tipo_tariffa == "monoraria"
    assert prezzi.prezzi["monoraria"] == pytest.approx(0.1423)
    assert session.requests[0]["params"]["mese"] == "2026-11"


async def test_get_prezzi_a_bande(make_client):
    routes = dict(ROUTES)
    routes[f"/utenze/{UTENZA_LUCE}/prezzi"] = "prezzi_bande.json"
    client, _ = make_client(routes)
    prezzi = await client.get_prezzi(UTENZA_LUCE, mese="2026-11")
    assert prezzi.tipo_tariffa == "a_bande"
    assert prezzi.prezzi["F1"] == pytest.approx(0.1523)
    assert set(prezzi.prezzi) == {"F1", "F2", "F3"}


async def test_get_costi_fissi(make_client):
    client, _ = make_client(ROUTES)
    costi = await client.get_costi_fissi(UTENZA_LUCE, mese="2026-11")
    assert costi.totale_mensile == pytest.approx(22.30)
    assert len(costi.voci) == 3
    assert costi.voci[0].descrizione == "Trasporto e gestione contatore"
    assert sum(v.importo for v in costi.voci) == pytest.approx(costi.totale_mensile)


# --------------------------------------------------------------------- #
#  Endpoint 8-9: fatture ed eventi (cursore, dedup)                     #
# --------------------------------------------------------------------- #

async def test_get_fatture(make_client):
    client, _ = make_client(ROUTES)
    fatture = await client.get_fatture(UTENZA_LUCE)
    assert len(fatture) == 1
    assert fatture[0].id == "BL-2026-11-000123"
    assert fatture[0].stato == "pagata"


async def test_get_eventi_cursore_e_dedup(make_client):
    routes = dict(ROUTES)
    routes["/eventi"] = lambda params, headers: FakeResponse(
        200,
        load_fixture("eventi.json" if "after" not in params else "eventi_page2.json"),
    )
    client, session = make_client(routes)

    page1 = await client.get_eventi()
    assert len(page1) == 2
    assert page1.next_cursor == "c4a0b3d2-0000-4000-8000-000000000002"

    # seconda pagina: la piattaforma ritrasmette il primo evento (at-least-once)
    page2 = await client.get_eventi(after=page1.next_cursor)
    assert session.requests[1]["params"]["after"] == page1.next_cursor

    visti = {e.id for e in page1}
    nuovi = filtra_eventi_nuovi(list(page2), visti)
    assert [e.id for e in nuovi] == ["d5b1c4e3-0000-4000-8000-000000000003"]

    risparmio, errore = page1.items
    assert risparmio.tipo == "risparmio_trovato"
    assert risparmio.valore_risparmio_annuo == pytest.approx(184.50)
    assert risparmio.operatore_proposto == "NeN"
    assert errore.tipo == "errore_pagamenti"
    assert errore.risolto is False
    assert errore.bolletta_id == "BL-2026-11-000123"
    # l'evento di risoluzione ha lo stesso bolletta_id
    assert page2.items[1].bolletta_id == errore.bolletta_id
    assert page2.items[1].risolto is True


# --------------------------------------------------------------------- #
#  Mappatura errori del contratto (Problem Details RFC 9457)            #
# --------------------------------------------------------------------- #

def _problem(status: int, type_: str, headers: dict | None = None):
    return (
        status,
        {"type": f"https://cassetto.bollettepublic.it/problems/{type_}",
         "title": type_, "status": status, "detail": f"dettaglio {type_}"},
        headers or {},
    )


async def test_errore_401_auth(make_client):
    routes = {"/me": _problem(401, "token-invalid")}
    client, _ = make_client(routes)
    with pytest.raises(AuthError) as exc:
        await client.get_me()
    assert exc.value.status == 401
    assert exc.value.problem_type.endswith("token-invalid")


async def test_errore_404_utenza_non_trovata(make_client):
    routes = {f"/utenze/{UTENZA_LUCE}/letture/latest": _problem(404, "utenza-non-trovata")}
    client, _ = make_client(routes)
    with pytest.raises(UtenzaNotFoundError):
        await client.get_ultima_lettura(UTENZA_LUCE)


async def test_errore_429_rate_limit_retry_after(make_client):
    routes = {"/me": _problem(429, "rate-limit", {"Retry-After": "30"})}
    client, _ = make_client(routes)
    with pytest.raises(RateLimitError) as exc:
        await client.get_me()
    assert exc.value.retry_after == 30.0


async def test_errore_5xx_retryable(make_client):
    routes = {"/me": _problem(503, "service-unavailable")}
    client, _ = make_client(routes)
    with pytest.raises(ApiError) as exc:
        await client.get_me()
    assert exc.value.retryable is True
    assert exc.value.status == 503


async def test_errore_404_generico_non_utenza(make_client):
    routes = {"/me": _problem(404, "not-found")}
    client, _ = make_client(routes)
    with pytest.raises(ApiError) as exc:
        await client.get_me()
    assert not isinstance(exc.value, UtenzaNotFoundError)
    assert exc.value.retryable is False
