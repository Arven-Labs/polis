"""Prazo total por carga (P-24): a carga inteira, e não só cada download, tem um limite.

Cada `PoliteClient.download` já tem o seu prazo; uma carga de muitas requisições pequenas (o
`senado/informes` faz uma por processo) não tinha nenhum e segurava o agendador. O `ingest` agora
recusa o PRÓXIMO download quando o tempo de parede da carga passou do prazo (decisão do dono,
2026-11-29: 20 minutos, corte entre downloads); a carga falha com `download` e tenta de novo em 6 h.

O relógio é falso e avança DENTRO do `download` falso (um relógio que só avançasse entre as cargas
não provaria que o início é por carga). Sem rede e sem espera real. A carga usada é a lista paginada
da Câmara, que faz um download por página (100 itens por página: 3 páginas cheias pedem a 4ª).
"""

import hashlib
import json
import math
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from apps.sources import ingestion, json_list
from apps.sources.http_client import DownloadResult
from apps.sources.ingestion import ingest
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source

pytestmark = pytest.mark.django_db

API = "https://dadosabertos.example.org/api/v2/deputados?itens=100&ordem=ASC&ordenarPor=id"
PERMITIDAS = ["id", "uri", "nome", "siglaPartido", "siglaUf", "idLegislatura"]
PASSO = 350  # segundos de relógio falso gastos por download


class Relogio:
    def __init__(self):
        self.agora = 0.0

    def __call__(self):
        return self.agora


def item(i):
    return {
        "id": i,
        "uri": f"https://dadosabertos.example.org/api/v2/deputados/{i}",
        "nome": f"DEPUTADO {i}",
        "siglaPartido": "XYZ",
        "siglaUf": "SP",
        "idLegislatura": 57,
    }


def pagina(inicio, fim):
    return json.dumps({"dados": [item(i) for i in range(inicio, fim)], "links": []}).encode()


def tres_paginas_cheias():
    """3 páginas de 100: a carga pede a 4ª (que vem vazia e encerra)."""
    return {1: pagina(1, 101), 2: pagina(101, 201), 3: pagina(201, 301)}


def duas_paginas():
    """100 + 13 itens: encerra na 2ª."""
    return {1: pagina(1, 101), 2: pagina(101, 114)}


class FakeApi:
    """Responde por número de `pagina=` e gasta `passo` segundos do relógio falso por download."""

    def __init__(self, relogio, paginas, passo=PASSO):
        self.relogio = relogio
        self.paginas = paginas
        self.passo = passo
        self.calls = []
        self.max_bytes_usados = []

    def download(self, url, destination, *, max_bytes=None):
        self.calls.append(url)
        self.max_bytes_usados.append(max_bytes)
        numero = int(parse_qs(urlparse(url).query)["pagina"][0])
        dados = self.paginas.get(numero, json.dumps({"dados": [], "links": []}).encode())
        Path(destination).write_bytes(dados)
        self.relogio.agora += self.passo
        return DownloadResult(
            path=Path(destination),
            sha256=hashlib.sha256(dados).hexdigest(),
            size_bytes=len(dados),
            etag="",
            last_modified="",
        )


def make_dataset(slug="deputados", **kwargs):
    fonte, _ = Source.objects.get_or_create(
        slug="camara",
        defaults={
            "name": "Câmara dos Deputados: Dados Abertos",
            "institution": "Câmara dos Deputados",
            "official_url": "https://dadosabertos.example.org",
            "access_type": Source.AccessType.API,
            "status": Source.Status.INTEGRATING,
        },
    )
    kwargs.setdefault("allowed_columns", PERMITIDAS)
    kwargs.setdefault("enabled", True)
    kwargs.setdefault("license_basis", Dataset.LicenseBasis.OWNER_DECISION)
    kwargs.setdefault("license_justification", "Decisão do dono em 2026-11-10.")
    return Dataset.objects.create(
        source=fonte,
        slug=slug,
        name=f"Deputados ({slug})",
        url=API,
        format=Dataset.Format.JSON,
        **kwargs,
    )


def test_carga_dentro_do_prazo_conclui_como_sempre():
    relogio = Relogio()
    api = FakeApi(relogio, tres_paginas_cheias())

    run = ingest(make_dataset(), api, load_timeout=5_000, clock=relogio)

    assert run.state == IngestionRun.State.SUCCEEDED
    assert len(api.calls) == 4
    assert run.rows_loaded == 300


def test_o_quarto_download_e_recusado_quando_o_prazo_ja_foi_gasto():
    relogio = Relogio()
    api = FakeApi(relogio, tres_paginas_cheias())

    run = ingest(make_dataset(), api, load_timeout=1_000, clock=relogio)

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.DOWNLOAD
    assert len(api.calls) == 3, "recusa o 4º: 3 × 350 s = 1.050 s, acima de 1.000 s"
    assert not RawRecord.objects.filter(run=run).exists()


def test_a_fronteira_e_o_prazo_exatamente_gasto_que_recusa():
    # 3 downloads de 350 s gastam 1.050 s: com prazo 1.050 o 4º é recusado (>=), com 1.051 baixa.
    relogio_no_limite = Relogio()
    no_limite = FakeApi(relogio_no_limite, tres_paginas_cheias())
    ingest(make_dataset("a"), no_limite, load_timeout=1_050, clock=relogio_no_limite)

    relogio_folgado = Relogio()
    folgado = FakeApi(relogio_folgado, tres_paginas_cheias())
    run = ingest(make_dataset("b"), folgado, load_timeout=1_051, clock=relogio_folgado)

    assert len(no_limite.calls) == 3
    assert len(folgado.calls) == 4
    assert run.state == IngestionRun.State.SUCCEEDED


def test_a_carga_anterior_continua_intacta_quando_a_nova_estoura():
    dataset = make_dataset()
    relogio = Relogio()
    primeira = ingest(dataset, FakeApi(relogio, duas_paginas()), load_timeout=5_000, clock=relogio)
    assert primeira.state == IngestionRun.State.SUCCEEDED

    segunda = ingest(
        dataset, FakeApi(relogio, tres_paginas_cheias()), load_timeout=1_000, clock=relogio
    )

    assert segunda.state == IngestionRun.State.FAILED
    assert RawRecord.objects.filter(run=primeira).count() == 113


def test_o_prazo_recomeca_a_cada_carga():
    # A 1ª carga termina com o relógio em 700 s. Se o início fosse global (e não por `ingest`), a 2ª
    # já chegaria com 700 s gastos e o 2º download dela (a 1.050 s no total) estouraria o prazo.
    relogio = Relogio()
    ingest(make_dataset("a"), FakeApi(relogio, duas_paginas()), load_timeout=1_000, clock=relogio)
    assert relogio.agora == 2 * PASSO

    api = FakeApi(relogio, duas_paginas())
    run = ingest(make_dataset("b"), api, load_timeout=1_000, clock=relogio)

    assert run.state == IngestionRun.State.SUCCEEDED
    assert len(api.calls) == 2


def test_sem_load_timeout_vale_a_constante_lida_na_hora(monkeypatch):
    monkeypatch.setattr(ingestion, "LOAD_TIMEOUT", 1)
    relogio = Relogio()
    api = FakeApi(relogio, tres_paginas_cheias())

    run = ingest(make_dataset(), api, clock=relogio)

    assert run.state == IngestionRun.State.FAILED
    assert len(api.calls) == 1, "1º download a 0 s (< 1 s); o 2º a 350 s já estourou"


def test_a_constante_padrao_e_de_20_minutos():
    assert ingestion.LOAD_TIMEOUT == 1_200


@pytest.mark.parametrize("valor", [0, -5, math.nan, "10", True])
def test_load_timeout_invalido_e_recusado_antes_de_criar_a_execucao(valor):
    relogio = Relogio()

    with pytest.raises(ValueError):
        ingest(make_dataset(), FakeApi(relogio, duas_paginas()), load_timeout=valor, clock=relogio)

    assert IngestionRun.objects.count() == 0


def test_a_mensagem_gravada_diz_o_prazo_e_nao_cita_endereco():
    relogio = Relogio()

    run = ingest(
        make_dataset(), FakeApi(relogio, tres_paginas_cheias()), load_timeout=1_000, clock=relogio
    )

    assert "1000 segundos" in run.error_detail
    assert "dadosabertos" not in run.error_detail
    assert "http" not in run.error_detail


def test_o_involucro_repassa_o_max_bytes_do_coletor():
    relogio = Relogio()
    api = FakeApi(relogio, tres_paginas_cheias())

    ingest(make_dataset(), api, load_timeout=5_000, clock=relogio)

    assert api.max_bytes_usados == [json_list.MAX_PAGE_BYTES] * 4
