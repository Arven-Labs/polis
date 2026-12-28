"""MEDIÇÃO descartável (NÃO MESCLAR): pico de memória de uma carga com linhas enormes."""

import io
import tracemalloc
import zipfile

import pytest
from test_lote_por_tamanho import COLUNAS, ITEM, Cliente, _conjunto

from apps.sources.ingestion import ingest


@pytest.mark.django_db
@pytest.mark.parametrize("letra", ["A", "é"], ids=["ascii", "acento"])
def test_medicao_do_pico_da_carga(letra):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        linha = "1;" + letra * 130_000
        texto = "\n".join([";".join(COLUNAS), *[linha] * 500]) + "\n"
        zf.writestr(ITEM, texto.encode("iso-8859-1"))
    corpo = buffer.getvalue()
    buffer = None
    conjunto = _conjunto()

    tracemalloc.start()
    run = ingest(conjunto, Cliente(corpo))
    pico = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()

    run.refresh_from_db()
    pytest.fail(
        f"MEDICAO zip={len(corpo)} bytes; estado={run.state} {run.error_code}; "
        f"linhas={run.rows_loaded}; pico={pico // 2**20} MiB"
    )
