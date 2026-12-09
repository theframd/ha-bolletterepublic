# BolletteRepublic - Home Assistant

Custom integration Home Assistant che porta i dati del portale BolletteRepublic
(consumi, spese, prezzi, costi fissi, eventi) in sensori, statistiche ed eventi HA.

## Installazione (HACS)

1. Aggiungi questa repository come **Custom repository** in HACS (categoria: Integration)
2. Installa **BolletteRepublic**
3. Riavvia Home Assistant
4. Vai in **Impostazioni > Dispositivi e servizi > Aggiungi integrazione > BolletteRepublic**
5. Incolla il **Bearer token** generato dall'area riservata del portale
6. Seleziona le utenze: viene creata **una config entry (e un device) per utenza**

## Funzionalità

- Sensori consumo: `consumo_totale`, `consumo_oggi`, `ultima_lettura` (con ultime 24h), `aggiornamento`
- Gas in **Smc** (`consumo_totale_smc`, nessuna conversione kWh)
- Entità economiche: `spesa_mese_corrente` (progressiva se `in_corso`), `prezzo_energia`, `costi_fissi_mese`, `consumo_f1/f2/f3`
- Statistiche orarie in recorder (Energy Dashboard), con gestione retro-correzioni e cambio ora legale
- Eventi HA `bollerepublic_risparmio_trovato` / `bollerepublic_errore_pagamenti` con dedup e cursore persistito
- `sensor.ultimo_risparmio`, `binary_sensor.errore_pagamenti`, issue in **Riparazioni** per errori non risolti
- Servizio `bollerepublic.import_storico` (parametro `giorni`, default 365, max 730)

## Contratto API

Base URL fissa: `https://cassetto.bolletterepublic.it/api/home-automation/v1`
(read-only, Bearer token, errori Problem Details RFC 9457).

## Sviluppo

```bash
pytest                    # suite logica pura (tests/, qualsiasi Python >= 3.9)
# suite integrazione reale HA (tests_ha/, richiede Python 3.12+):
pip install pytest-homeassistant-custom-component
python -m pytest tests_ha
```

La libreria client `pyportale` è vendored in `custom_components/bollerepublic/pyportale`
(niente `requirements` nel manifest: HACS non può installare da PyPI).

La logica di business è in moduli Python puro (`*_logic.py`) testata con le fixture
JSON del contratto; i file HA (`sensor.py`, `coordinator.py`, ...) sono wrapper sottili.
