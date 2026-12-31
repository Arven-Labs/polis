"""Leitura da licença declarada num pacote do CKAN (ADR 0008, decisão 2).

Usa o mesmo `PoliteClient.download` da carga (pausa, recuo, bloqueio e teto de tamanho), que
grava a resposta num arquivo; aqui só se lê esse arquivo com `load_json` (`json_list.py`), como os
demais leitores JSON: teto de elementos, `NaN`/`Infinity` recusados e encoding detectado (P-37).
A resposta é dado externo: tamanho limitado, formato conferido, e a mensagem de erro nunca cita
o conteúdo.
"""

from pathlib import Path

from .json_list import InvalidJsonError, load_json

MAX_BYTES = 5 * 1024**2


class CkanError(Exception):
    """A resposta do CKAN não tem o formato esperado. A mensagem nunca cita a resposta."""


def read_license_id(client, url, workdir, *, max_bytes=MAX_BYTES):
    """Devolve o `license_id` do pacote em `url` ("" se vazio ou ausente).

    Erros de rede e de bloqueio (`DownloadError`, `BlockedError`) passam sem tratamento, e o
    cliente recusa durante o download (`DownloadError`) a resposta que passa de `max_bytes`.
    Levanta `CkanError` se a resposta for grande demais (conferência de defesa, depois de
    baixar) ou não for um `package_show` válido.
    """
    destination = Path(workdir) / "ckan.json"
    client.download(url, destination, max_bytes=max_bytes)
    if destination.stat().st_size > max_bytes:
        raise CkanError("A resposta do CKAN passa do tamanho permitido.")
    try:
        payload = load_json(destination, max_bytes)
    except InvalidJsonError:
        raise CkanError("A resposta do CKAN é inválida.") from None
    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise CkanError("O CKAN não confirmou a consulta.")
    result = payload.get("result")
    if not isinstance(result, dict):
        raise CkanError("A resposta do CKAN não traz o pacote.")
    license_id = result.get("license_id")
    if license_id is None:
        return ""
    if not isinstance(license_id, str):
        raise CkanError("O license_id do CKAN não é texto.")
    return license_id
