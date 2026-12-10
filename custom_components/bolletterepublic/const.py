"""Costanti dell'integrazione BolletteRepublic."""

DOMAIN = "bolletterepublic"

# BASE_URL è fissata dal contratto (sezione 1) e non configurabile dall'utente.
BASE_URL = "https://cassetto.bolletterepublic.it/api/home-automation/v1"

CONF_TOKEN = "token"
CONF_UTENZA_ID = "utenza_id"
CONF_UTENTE_ID = "utente_id"
CONF_UTENZE = "utenze"  # campo multi-selezione nello step "utenze"

CONF_COEFF_KWH = "coefficiente_conversione_kwh"  # override manuale in OptionsFlow
CONF_IMPORT_GIORNI = "giorni"
