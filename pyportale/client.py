"""Client async per le API home-automation v1 del portale.

Convenzioni del contratto (sezione 1):
- solo HTTPS, REST + JSON, read-only, Bearer token per utente
- errori in Problem Details (RFC 9457), mappati in eccezioni tipizzate
- serie incrementali con from/to, updated_after, next_cursor
- caching con ETag/If-None-Match -> 204 (ritorna NOT_MODIFIED)
- eventi at-least-once con cursore `after`, deduplicazione per id
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, TypeVar

import aiohttp

from .exceptions import (
    ApiError,
    AuthError,
    RateLimitError,
    UtenzaNotFoundError,
)
from .models import (
    CostiFissi,
    Evento,
    Fattura,
    LetturaGiornaliera,
    LetturaMensile,
    LetturaOraria,
    Page,
    Prezzi,
    Profilo,
    SerieSpese,
    SpesaMese,
    UltimaLettura,
    Utenza,
    VoceCosto,
)

BASE_URL = "https://cassetto.bolletterepublic.it/api/home-automation/v1"

# Sentinella ritornata quando il server risponde 204 Not Modified
# (If-None-Match uguale all'ETag corrente).
NOT_MODIFIED = object()

T = TypeVar("T")


def filtra_eventi_nuovi(eventi: List[Evento], ids_visti: Set[str]) -> List[Evento]:
    """Deduplicazione at-least-once: restituisce solo gli eventi con id non visto.

    Non muta `ids_visti`: chi chiama deve aggiungervi gli id restituiti.
    """
    return [e for e in eventi if e.id not in ids_visti]


class PyPortaleClient:
    """Wrapper degli endpoint 1-9 del contratto.

    Usa una aiohttp.ClientSession esterna (condivisa con il coordinator HA).
    """

    def __init__(
        self,
        session: aiohttp.ClientSession,
        token: str,
        base_url: str = BASE_URL,
    ) -> None:
        self._session = session
        self._token = token
        self._base_url = base_url.rstrip("/")
        #: residuo dell'ultimo header X-RateLimit-Remaining ricevuto
        self.last_rate_limit_remaining: Optional[int] = None

    # ------------------------------------------------------------------ #
    #  trasporto                                                          #
    # ------------------------------------------------------------------ #

    async def _request(
        self,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        etag: Optional[str] = None,
    ) -> Any:
        """Esegue la chiamata e ritorna il JSON decodificato.

        Ritorna NOT_MODIFIED su 204. Solleva eccezioni tipizzate sugli errori.
        """
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
        }
        if etag is not None:
            headers["If-None-Match"] = etag
        # drop dei parametri None per non sporcare la query string
        clean_params = {k: v for k, v in (params or {}).items() if v is not None}

        url = f"{self._base_url}/{path.lstrip('/')}"
        async with self._session.get(url, headers=headers, params=clean_params) as resp:
            remaining = resp.headers.get("X-RateLimit-Remaining")
            if remaining is not None:
                try:
                    self.last_rate_limit_remaining = int(remaining)
                except ValueError:
                    self.last_rate_limit_remaining = None

            if resp.status == 204:
                return NOT_MODIFIED
            if resp.status == 200:
                return await resp.json()

            await self._raise_for_status(resp)

    async def _raise_for_status(self, resp: aiohttp.ClientResponse) -> None:
        problem: Dict[str, Any] = {}
        try:
            body = await resp.json()
            if isinstance(body, dict):
                problem = body
        except Exception:
            problem = {"detail": await resp.text()}

        detail = problem.get("detail") or problem.get("title") or f"HTTP {resp.status}"
        kwargs = {"status": resp.status, "problem": problem}

        if resp.status == 401:
            raise AuthError(str(detail), **kwargs)
        if resp.status == 404 and problem.get("type", "").endswith("utenza-non-trovata"):
            raise UtenzaNotFoundError(str(detail), **kwargs)
        if resp.status == 429:
            retry_after: Optional[float] = None
            raw = resp.headers.get("Retry-After")
            if raw is not None:
                try:
                    retry_after = float(raw)
                except ValueError:
                    retry_after = None
            raise RateLimitError(str(detail), retry_after=retry_after, **kwargs)
        if resp.status == 404:
            raise ApiError(str(detail), **kwargs)
        raise ApiError(str(detail), retryable=resp.status >= 500, **kwargs)

    # ------------------------------------------------------------------ #
    #  endpoint 1-2: profilo e utenze                                     #
    # ------------------------------------------------------------------ #

    async def get_me(self) -> Profilo:
        """Endpoint 1: GET /me - validazione token e profilo utente."""
        data = await self._request("/me")
        return Profilo(
            utente_id=data["utente_id"],
            email=data["email"],
            utenze_count=int(data["utenze_count"]),
        )

    async def get_utenze(self) -> List[Utenza]:
        """Endpoint 2: GET /utenze - elenco utenze dell'utente."""
        data = await self._request("/utenze")
        return [self._parse_utenza(u) for u in data["utenze"]]

    @staticmethod
    def _parse_utenza(u: Dict[str, Any]) -> Utenza:
        return Utenza(
            id=u["id"],
            tipo=u["tipo"],
            operatore=u.get("operatore", ""),
            aggiornato_al=u.get("aggiornato_al"),
            pod=u.get("pod"),
            pdr=u.get("pdr"),
            fasce_abilitate=bool(u.get("fasce_abilitate", False)),
            tipo_misura=u.get("tipo_misura"),
            unita=u.get("unita"),
            coefficiente_conversione_kwh=u.get("coefficiente_conversione_kwh"),
        )

    # ------------------------------------------------------------------ #
    #  endpoint 3-4: letture                                               #
    # ------------------------------------------------------------------ #

    async def get_letture(
        self,
        utenza_id: str,
        granularity: str = "hourly",
        from_: Optional[str] = None,
        to: Optional[str] = None,
        updated_after: Optional[str] = None,
        cursor: Optional[str] = None,
        etag: Optional[str] = None,
    ) -> Any:
        """Endpoint 3: GET /utenze/{id}/letture.

        Ritorna Page[LetturaOraria | LetturaGiornaliera | LetturaMensile],
        oppure NOT_MODIFIED se `etag` corrisponde e il server risponde 204.
        """
        if granularity not in ("hourly", "daily", "monthly"):
            raise ValueError(f"granularity non valida: {granularity!r}")
        params = {
            "granularity": granularity,
            "from": from_,
            "to": to,
            "updated_after": updated_after,
            "cursor": cursor,
        }
        data = await self._request(f"/utenze/{utenza_id}/letture", params=params, etag=etag)
        if data is NOT_MODIFIED:
            return NOT_MODIFIED
        parser = {
            "hourly": self._parse_lettura_oraria,
            "daily": self._parse_lettura_giornaliera,
            "monthly": self._parse_lettura_mensile,
        }[granularity]
        items = [parser(item) for item in data["letture"]]
        return Page(items=items, next_cursor=data.get("next_cursor"))

    @staticmethod
    def _parse_lettura_oraria(item: Dict[str, Any]) -> LetturaOraria:
        return LetturaOraria(
            ora=item["ora"],
            valore=float(item["valore"]),
            fascia=item.get("fascia"),
            aggiornato_al=item.get("aggiornato_al"),
        )

    @staticmethod
    def _parse_lettura_giornaliera(item: Dict[str, Any]) -> LetturaGiornaliera:
        return LetturaGiornaliera(
            giorno=item["giorno"],
            valore=float(item["valore"]),
            fasce={k: float(v) for k, v in (item.get("fasce") or {}).items()},
        )

    @staticmethod
    def _parse_lettura_mensile(item: Dict[str, Any]) -> LetturaMensile:
        return LetturaMensile(
            mese=item["mese"],
            valore=float(item["valore"]),
            fasce={k: float(v) for k, v in (item.get("fasce") or {}).items()},
        )

    async def get_ultima_lettura(self, utenza_id: str) -> UltimaLettura:
        """Endpoint 4: GET /utenze/{id}/letture/latest."""
        data = await self._request(f"/utenze/{utenza_id}/letture/latest")
        return UltimaLettura(
            ora=data["ora"],
            valore=float(data["valore"]),
            fascia=data.get("fascia"),
        )

    # ------------------------------------------------------------------ #
    #  endpoint 5-7: spese, prezzi, costi fissi                           #
    # ------------------------------------------------------------------ #

    async def get_spese(
        self,
        utenza_id: str,
        from_: Optional[str] = None,
        to: Optional[str] = None,
    ) -> SerieSpese:
        """Endpoint 5: GET /utenze/{id}/spese - serie spesa mensile."""
        params = {"from": from_, "to": to}
        data = await self._request(f"/utenze/{utenza_id}/spese", params=params)
        mesi = [
            SpesaMese(
                mese=m["mese"],
                spesa_totale=float(m["spesa_totale"]),
                materia_energia=m.get("materia_energia"),
                costi_fissi=m.get("costi_fissi"),
                in_corso=bool(m.get("in_corso", False)),
            )
            for m in data["mesi"]
        ]
        return SerieSpese(valuta=data.get("valuta", "EUR"), mesi=mesi)

    async def get_prezzi(self, utenza_id: str, mese: str) -> Prezzi:
        """Endpoint 6: GET /utenze/{id}/prezzi?mese=YYYY-MM."""
        data = await self._request(
            f"/utenze/{utenza_id}/prezzi", params={"mese": mese}
        )
        return Prezzi(
            mese=data["mese"],
            unita_misura=data["unita_misura"],
            tipo_tariffa=data["tipo_tariffa"],
            prezzi={k: float(v) for k, v in data["prezzi"].items()},
        )

    async def get_costi_fissi(self, utenza_id: str, mese: str) -> CostiFissi:
        """Endpoint 7: GET /utenze/{id}/costi-fissi?mese=YYYY-MM."""
        data = await self._request(
            f"/utenze/{utenza_id}/costi-fissi", params={"mese": mese}
        )
        voci = [
            VoceCosto(descrizione=v["descrizione"], importo=float(v["importo"]))
            for v in data.get("voci", [])
        ]
        return CostiFissi(
            mese=data["mese"],
            totale_mensile=float(data["totale_mensile"]),
            voci=voci,
        )

    # ------------------------------------------------------------------ #
    #  endpoint 8-9: fatture ed eventi                                    #
    # ------------------------------------------------------------------ #

    async def get_fatture(self, utenza_id: str) -> List[Fattura]:
        """Endpoint 8 (opzionale): GET /utenze/{id}/fatture."""
        data = await self._request(f"/utenze/{utenza_id}/fatture")
        return [
            Fattura(
                id=f["id"],
                mese=f["mese"],
                importo=float(f["importo"]),
                stato=f["stato"],
            )
            for f in data["fatture"]
        ]

    async def get_eventi(self, after: Optional[str] = None) -> Page[Evento]:
        """Endpoint 9: GET /eventi?after=<id_ultimo_evento_visto>.

        Consegna at-least-once: la deduplicazione per id va fatta dal chiamante
        (vedi filtra_eventi_nuovi) o tramite il cursore `after`.
        """
        data = await self._request("/eventi", params={"after": after})
        items = [self._parse_evento(e) for e in data["eventi"]]
        return Page(items=items, next_cursor=data.get("next_cursor"))

    @staticmethod
    def _parse_evento(e: Dict[str, Any]) -> Evento:
        Generale = {"id", "tipo", "created_at", "utenza_id"}
        dati = {k: v for k, v in e.items() if k not in Generale}
        return Evento(
            id=e["id"],
            tipo=e["tipo"],
            created_at=e["created_at"],
            utenza_id=e.get("utenza_id"),
            dati=dati,
        )
