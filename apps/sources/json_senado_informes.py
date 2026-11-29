"""ESQUELETO (só para o controle do PR): a coleta dos informes ainda não existe.

Devolve um arquivo `{"dados": []}` sem pedir nada: o comportamento "antigo" possível, para os
testes novos falharem por asserção e não por `ImportError`. A coleta de verdade vem no commit
seguinte.
"""

from pathlib import Path

from .http_client import DownloadResult

MAX_ID = 2**31 - 1
MAX_BYTES = 5 * 1024 * 1024
MAX_PROCESSES = 300
MAX_STEPS_PER_PROCESS = 2_000
MIN_PROCESSES_FOR_EMPTY_REFUSAL = 10
MAX_ITEMS = 50_000
MAX_VALUE_CHARS = 64
COLUMNS = ("processo", "id", "data", "colegiado_sigla", "ente_sigla", "situacao_sigla")
OPTIONAL_COLUMNS = ("colegiado_sigla", "situacao_sigla")


def fetch_senate_steps(client, url, destination, ids):
    """Esqueleto: grava `{"dados": []}` sem requisição."""
    destination = Path(destination)
    destination.write_bytes(b'{"dados":[]}')
    return DownloadResult(
        path=destination,
        sha256="0" * 64,
        size_bytes=12,
        etag="",
        last_modified="",
    )
