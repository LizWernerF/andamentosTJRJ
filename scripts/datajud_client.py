"""Cliente HTTP para consulta da API Publica Datajud (TJRJ)."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any
from urllib import error, request


DEFAULT_TJRJ_ENDPOINT = "https://api-publica.datajud.cnj.jus.br/api_publica_tjrj/_search"


@dataclass
class DatajudClient:
    """Cliente simplificado com retries para erros transitórios."""

    api_key: str
    endpoint: str = DEFAULT_TJRJ_ENDPOINT
    timeout_seconds: int = 20
    max_retries: int = 3
    base_backoff_seconds: float = 1.5

    def search(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Authorization": f"APIKey {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        for attempt in range(self.max_retries + 1):
            req = request.Request(
                self.endpoint,
                data=body,
                headers=headers,
                method="POST",
            )

            try:
                with request.urlopen(req, timeout=self.timeout_seconds) as response:
                    response_body = response.read().decode("utf-8")
                return json.loads(response_body)
            except error.HTTPError as exc:
                should_retry = exc.code in (408, 429, 500, 502, 503, 504)
                if not should_retry or attempt >= self.max_retries:
                    details = self._read_error(exc)
                    raise RuntimeError(
                        f"Erro HTTP {exc.code} ao consultar Datajud: {details}"
                    ) from exc
            except error.URLError as exc:
                if attempt >= self.max_retries:
                    raise RuntimeError(f"Falha de rede ao consultar Datajud: {exc}") from exc

            sleep_s = self.base_backoff_seconds * (2**attempt)
            time.sleep(sleep_s)

        raise RuntimeError("Nao foi possivel consultar Datajud apos retentativas.")

    @staticmethod
    def _read_error(exc: error.HTTPError) -> str:
        try:
            payload = exc.read().decode("utf-8")
            return payload[:500]
        except Exception:
            return "sem detalhes no corpo da resposta"
