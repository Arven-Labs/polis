"""Coleta dos processos do Senado citados pelas votações (ADR 0036). Esqueleto sem comportamento."""

BLOCK_SIZE = 20
MAX_BYTES = 5 * 1024 * 1024
MAX_IDS = 5_000
MAX_VALUE_CHARS = 20_000
OPTIONAL_COLUMNS = ()


def voting_process_ids():
    raise NotImplementedError


def fetch_senate_processes(client, url, destination, ids):
    raise NotImplementedError
