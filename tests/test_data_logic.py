"""Test Fase 3: logica pura di sensori e statistiche (senza homeassistant).

DoD Fase 3 (parte testabile): statistiche coerenti con le letture, gestione
retro-correzioni, cambio ora legale senza buchi né doppioni.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from custom_components.bolletterepublic.pyportale.models import LetturaGiornaliera, LetturaOraria, UltimaLettura

from custom_components.bolletterepublic.data_logic import (
    consumo_oggi,
    consumo_totale,
    is_fresh,
    letture_to_stat_rows,
    merge_stat_rows,
    parse_iso_utc,
    statistic_id,
    ultima_lettura_attributes,
)

UTENZA = "IT001E00000000"


def _l(ora: str, valore: float, fascia: str = "F3") -> LetturaOraria:
    return LetturaOraria(ora=ora, valore=valore, fascia=fascia)


# --------------------------------------------------------------------- #
#  parse ISO / DST                                                      #
# --------------------------------------------------------------------- #

def test_parse_iso_utc_offset_positivo():
    dt = parse_iso_utc("2026-11-30T14:00:00+01:00")
    assert dt == datetime(2026, 11, 30, 13, 0, tzinfo=timezone.utc)


def test_parse_iso_senza_offset_solleva():
    with pytest.raises(ValueError):
        parse_iso_utc("2026-11-30T14:00:00")


def test_dst_fall_back_niente_doppioni():
    """Cambio ora 2026-10-25: stessa ora locale con offset diversi -> UTC distinti."""
    prima = parse_iso_utc("2026-10-25T02:30:00+02:00")  # CEST
    dopo = parse_iso_utc("2026-10-25T02:30:00+01:00")  # CET
    assert prima == datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc)
    assert dopo == datetime(2026, 10, 25, 1, 30, tzinfo=timezone.utc)
    assert prima != dopo  # stesso wall-clock, istanti UTC diversi: no doppioni


def test_dst_spring_forward():
    dt = parse_iso_utc("2026-03-29T03:30:00+02:00")
    assert dt == datetime(2026, 3, 29, 1, 30, tzinfo=timezone.utc)


# --------------------------------------------------------------------- #
#  statistiche                                                          #
# --------------------------------------------------------------------- #

def test_statistic_id_lowercase():
    assert statistic_id(UTENZA) == "bolletterepublic:consumo_it001e00000000"


def test_letture_to_stat_rows_sum_cumulativa():
    letture = [
        _l("2026-11-01T02:00:00+01:00", 0.5),
        _l("2026-11-01T00:00:00+01:00", 0.4),  # fuori ordine: viene ordinata
        _l("2026-11-01T01:00:00+01:00", 0.6),
    ]
    rows = letture_to_stat_rows(letture)
    assert [r.state for r in rows] == [0.4, 0.6, 0.5]
    assert [r.sum for r in rows] == [0.4, 1.0, 1.5]  # sum crescente per Energy Dashboard
    assert rows[0].start < rows[1].start < rows[2].start


def test_merge_retro_correzione_sovrascrive():
    """Il distributore corregge una lettura passata: lo state cambia, la sum si ricalcola."""
    esistenti = {parse_iso_utc("2026-11-01T00:00:00+01:00"): 0.4}
    nuove = letture_to_stat_rows([_l("2026-11-01T00:00:00+01:00", 0.9)])
    merged = merge_stat_rows(esistenti, nuove)
    assert len(merged) == 1  # stesso istante UTC: niente doppione
    assert merged[0].state == 0.9
    assert merged[0].sum == 0.9


def test_merge_aggiunge_nuovi_istanti_e_ricalcola_sum():
    esistenti = {
        parse_iso_utc("2026-11-01T00:00:00+01:00"): 0.4,
        parse_iso_utc("2026-11-01T01:00:00+01:00"): 0.6,
    }
    nuove = letture_to_stat_rows([_l("2026-11-01T02:00:00+01:00", 0.5)])
    merged = merge_stat_rows(esistenti, nuove)
    assert [r.sum for r in merged] == [0.4, 1.0, 1.5]


def test_merge_dst_serie_completa_48_ore_una_sola_volta():
    """Le 25 ore del giorno del cambio ora legale: 25 istanti UTC distinti."""
    letture = []
    # 2026-10-25 ha 25 ore locali: 00-02 CEST (+02:00) poi 02-24 CET (+01:00)
    for h in range(0, 3):
        letture.append(_l(f"2026-10-25T{h:02d}:00:00+02:00", 0.1))
    for h in range(2, 24):
        letture.append(_l(f"2026-10-25T{h:02d}:00:00+01:00", 0.1))
    rows = letture_to_stat_rows(letture)
    starts = [r.start for r in rows]
    assert len(starts) == 25
    assert len(set(starts)) == 25  # no buchi, no doppioni


# --------------------------------------------------------------------- #
#  sensori                                                               #
# --------------------------------------------------------------------- #

def test_consumo_oggi_somma_solo_il_giorno():
    letture = [
        _l("2026-11-30T10:00:00+01:00", 0.5),
        _l("2026-11-30T11:00:00+01:00", 0.7),
        _l("2026-11-29T10:00:00+01:00", 9.9),  # giorno prima: escluso
    ]
    assert consumo_oggi(letture, "2026-11-30") == pytest.approx(1.2)


def test_consumo_totale_giornaliero():
    giornaliere = [
        LetturaGiornaliera(giorno="2026-11-01", valore=9.74),
        LetturaGiornaliera(giorno="2026-11-02", valore=8.10),
    ]
    assert consumo_totale(giornaliere) == pytest.approx(17.84)


def test_ultima_lettura_attributes_ultime_24():
    ultima = UltimaLettura(ora="2026-11-30T14:00:00+01:00", valore=0.651, fascia="F1")
    ore = [_l(f"2026-11-29T{h:02d}:00:00+01:00", 0.1) for h in range(24)]
    ore.append(_l("2026-11-30T13:00:00+01:00", 0.6))  # 25 elementi: restano le ultime 24
    attrs = ultima_lettura_attributes(ultima, ore)
    assert attrs["fascia"] == "F1"
    assert len(attrs["ultime_24_ore"]) == 24
    assert attrs["ultime_24_ore"][-1]["ora"] == "2026-11-30T13:00:00+01:00"


def test_is_fresh():
    now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
    assert is_fresh("2026-12-04T06:00:00+01:00", now) is True      # 5h fa
    assert is_fresh("2026-12-02T06:00:00+01:00", now) is True      # 2 giorni fa: ancora ok
    assert is_fresh("2026-11-30T06:00:00+01:00", now) is False     # 4 giorni fa: stantio (oltre 72h)
    assert is_fresh(None, now) is False


# --------------------------------------------------------------------- #
#  Granularita' dinamica (tipo_misura mensile reale)                    #
# --------------------------------------------------------------------- #

def test_granularity_for_tipo_misura():
    from custom_components.bolletterepublic.data_logic import granularity_for_tipo_misura

    assert granularity_for_tipo_misura("oraria") == "hourly"
    assert granularity_for_tipo_misura("giornaliera") == "daily"
    assert granularity_for_tipo_misura("mensile") == "monthly"   # caso reale
    assert granularity_for_tipo_misura(None) == "monthly"


async def test_letture_monthly_dal_client(make_client):
    from custom_components.bolletterepublic.data_logic import (
        consumo_totale,
        letture_mensili_to_stat_rows,
    )
    from custom_components.bolletterepublic.economics_logic import consumo_per_fascia

    routes = {"/utenze/IT001E99895516/letture": "letture_monthly.json"}
    client, session = make_client(routes)
    page = await client.get_letture("IT001E99895516", granularity="monthly")
    assert session.requests[0]["params"]["granularity"] == "monthly"
    assert len(page) == 3
    assert consumo_totale(list(page)) == pytest.approx(58.85 + 181.48 + 187.52)
    fasce = consumo_per_fascia(list(page))
    assert fasce["F3"] == pytest.approx(25.22 + 92.95 + 96.05)

    rows = letture_mensili_to_stat_rows(list(page))
    assert [r.sum for r in rows] == pytest.approx([58.85, 240.33, 427.85])
    assert rows[0].start == datetime(2026, 3, 1, tzinfo=timezone.utc)


def test_ultimo_mese_consuntivato():
    import os as _os
    from custom_components.bolletterepublic.data_logic import ultimo_mese_consuntivato
    from custom_components.bolletterepublic.pyportale.models import LetturaMensile

    mensili = [
        LetturaMensile(mese="2026-04", valore=181.48),
        LetturaMensile(mese="2026-05", valore=187.52),
        LetturaMensile(mese="2026-03", valore=58.85),
    ]
    u = ultimo_mese_consuntivato(mensili)
    assert u.mese == "2026-05" and u.valore == 187.52
    assert ultimo_mese_consuntivato([]) is None


def test_entity_keys_per_tipo_utenza():
    from custom_components.bolletterepublic.data_logic import entity_keys_for_utenza

    luce = entity_keys_for_utenza(is_gas=False, fasce_abilitate=True)
    assert luce == {"consumo_totale", "ultimo_mese", "consumo_f1", "consumo_f2", "consumo_f3"}
    luce_no_fasce = entity_keys_for_utenza(is_gas=False, fasce_abilitate=False)
    assert "consumo_f1" not in luce_no_fasce and "consumo_totale" in luce_no_fasce
    gas = entity_keys_for_utenza(is_gas=True, fasce_abilitate=False)
    assert gas == {"consumo_totale_smc", "consumo_totale_kwh", "ultimo_mese"}
    assert "consumo_f1" not in gas and "consumo_totale" not in gas


def test_fallback_granularity():
    from custom_components.bolletterepublic.data_logic import fallback_granularity

    # hourly vuota + utenza mensile -> fallback monthly
    assert fallback_granularity("mensile", [], "hourly") == "monthly"
    # hourly vuota ma utenza oraria -> niente fallback (dati davvero assenti)
    assert fallback_granularity("oraria", [], "hourly") is None
    # hourly con dati -> niente fallback
    assert fallback_granularity("mensile", [object()], "hourly") is None
    # daily vuota + mensile -> monthly
    assert fallback_granularity("mensile", [], "daily") == "monthly"
    # daily con dati -> no
    assert fallback_granularity("giornaliera", [object()], "daily") is None


# --------------------------------------------------------------------- #
#  Import mensile -> statistiche giornaliere (stima uniforme)           #
# --------------------------------------------------------------------- #

def test_distribuzione_mensile_uniforme():
    from custom_components.bolletterepublic.data_logic import (
        distribuisci_mese_su_giorni,
        giorni_nel_mese,
    )

    assert giorni_nel_mese("2026-11") == 30
    assert giorni_nel_mese("2026-02") == 28
    assert giorni_nel_mese("2026-12") == 31
    giorni = distribuisci_mese_su_giorni("2026-11", 141)
    assert len(giorni) == 30
    assert giorni[0][1] == pytest.approx(141 / 30)
    assert sum(v for _, v in giorni) == pytest.approx(141, abs=0.01)
    # primo giorno di novembre in ora locale italiana
    assert giorni[0][0].tzinfo is not None


def test_distribuzione_dst_marzo_2026():
    """Cambio ora 29 marzo 2026: i timestamp giornalieri hanno offset corretto."""
    from custom_components.bolletterepublic.data_logic import distribuisci_mese_su_giorni

    giorni = distribuisci_mese_su_giorni("2026-03", 130)
    assert len(giorni) == 31
    before = next(d for d, _ in giorni if d.day == 28)  # CET +01:00
    after = next(d for d, _ in giorni if d.day == 30)   # CEST +02:00
    assert before.utcoffset().total_seconds() == 3600
    assert after.utcoffset().total_seconds() == 7200


def test_mensili_to_daily_stat_rows_cumulativo():
    import json as _json
    from pathlib import Path as _P
    from custom_components.bolletterepublic.data_logic import letture_mensili_to_daily_stat_rows
    from custom_components.bolletterepublic.pyportale.models import LetturaMensile

    fixture = _json.loads((_P(__file__).parent / "fixtures" / "letture_monthly_2026.json").read_text())
    mensili = [LetturaMensile(mese=l["mese"], valore=l["valore"], fasce=l.get("fasce", {})) for l in fixture["letture"]]
    rows = letture_mensili_to_daily_stat_rows(mensili)
    # 28+31+30+31+30+31+30+31+31+30 = 303 giorni
    assert len(rows) == 303
    # sum finale = totale di tutti i mesi
    assert rows[-1].sum == pytest.approx(111 + 130 + 85 + 86 + 86 + 92 + 112 + 113 + 128 + 141, abs=0.1)
    # sum crescente
    sums = [r.sum for r in rows]
    assert sums == sorted(sums)
    # primo giorno = 1 febbraio 2026 ora locale -> UTC 2026-01-31 23:00
    assert rows[0].start == datetime(2026, 1, 31, 23, 0, tzinfo=timezone.utc)


def test_consumo_totale_cumulativo_mensile():
    from custom_components.bolletterepublic.data_logic import consumo_totale
    from custom_components.bolletterepublic.pyportale.models import LetturaMensile

    mensili = [LetturaMensile(mese="2026-10", valore=128), LetturaMensile(mese="2026-11", valore=141)]
    assert consumo_totale(mensili) == 269  # contatore cumulativo crescente
