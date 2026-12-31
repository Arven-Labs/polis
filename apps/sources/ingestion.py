"""Carga de um Dataset: baixa, lê só a allowlist, grava a camada bruta e registra a execução.

Liga o cliente HTTP (`PoliteClient`), o leitor do formato (`ZipCsvReader`, `PlainCsvReader` ou os
de JSON), o `Dataset`, o `RawRecord` e o `IngestionRun`. Decisões que este módulo aplica:
- ADR 0005, decisão 6 (falha fechada): qualquer problema de esquema ou linha rejeitada desfaz a
  carga inteira (transação); nada é gravado. Tolerância de linhas rejeitadas: zero.
- ADR 0005, decisão 9: falha técnica nunca apaga a carga anterior.
- ADR 0005, decisão 11: depois de uma carga bem-sucedida, só as 3 últimas que gravaram linhas
  mantêm os `RawRecord`; as execuções continuam.
- ADR 0008, decisão 5: 403, 401 e 451 pausam a `Source` (a coleta daquele host para; o dono
  reativa no admin).
- ADR 0008, decisão 2: antes do arquivo, a licença declarada no CKAN precisa ser a registrada no
  `Dataset`; diferente, vazia ou não confirmada vira `license` (falha fechada, sem pausar a fonte).
- ADR 0008, decisão 6: arquivo com o mesmo SHA-256 da última carga bem-sucedida não é relido.

A execução é criada antes (`running`) e fechada uma única vez no fim, fora da transação da carga
(o `IngestionRun` é imutável depois de concluído, e o rollback não pode levar o registro da
falha junto). A falha vira `error_code`; o texto só é guardado (`error_detail`, até 200
caracteres) nos erros de download e bloqueio, cuja mensagem o `PoliteClient` escreve citando só
host e status, na falha de esquema (`schema`), cujo motivo passa antes por `safe_detail` (P-26:
a mensagem do leitor pode citar o nome de um item do ZIP, texto da fonte), e na linha malformada
(`malformed_row`), que guarda só a contagem de linhas rejeitadas, um número.

Segurança dos erros: os demais (licença), e todo erro inesperado, não guardam
texto: um erro inesperado
vira `other` e `IngestionError` sem causa nem contexto, porque a mensagem de um erro do banco
cita valores da linha (ADR 0005, decisões 7 e 8).

Atenção para quem consome:
- Duas cargas simultâneas do mesmo `Dataset` não são barradas aqui: o agendador
  (`apps/sources/scheduling.py`) reserva o conjunto antes de chamar `ingest`, mas uma coleta
  manual (`ingest_dataset`) ao mesmo tempo continua possível.
- O ZIP baixado não é guardado; só a camada filtrada.
"""

import tempfile
import time
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from . import (
    json_senado_informes,
    json_senado_processos,
    json_senado_senador,
    plain_csv,
    zip_csv,
    zip_csv_sum,
)
from .ckan import CkanError, read_license_id
from .http_client import BlockedError, DownloadError
from .json_list import JsonListError, JsonListReader, fetch_pages
from .json_senado import fetch_senate_list
from .json_senado_votacoes import MAX_VOTES, fetch_senate_votings
from .models import IngestionRun, RawRecord, Source
from .plain_csv import PlainCsvReader
from .zip_csv import DuplicateColumnError, InvalidFormatError, MissingColumnError, ZipCsvReader
from .zip_csv_sum import ZipCsvSumReader

KEEP_LOADS = 3
BATCH_SIZE = 1000
# O lote também fecha por tamanho (caracteres do nome do item e dos valores): quem controla o
# tamanho da linha é a fonte, e 1000 linhas enormes ficariam em memória e num `INSERT` só (P-37).
# O lote passa do teto em até uma linha, e o JSON montado para o banco é maior que a contagem
# (acentos viram `\uXXXX`): o número limita a ordem de grandeza, não os bytes.
BATCH_CHARS = 5_000_000
LOAD_TIMEOUT = 1200
ERROR_DETAIL_MAX = 200


class IngestionError(Exception):
    """Erro inesperado na carga. A mensagem nunca cita dados; o detalhe não é guardado."""


class _MalformedRows(Exception):
    """Interna: o leitor rejeitou linhas; desfaz a transação da carga."""


class _LoadDeadline:
    """Envolve o cliente de UMA carga e recusa o próximo download passado o prazo total dela.

    Cada `download` do cliente já tem o seu prazo (30 min); uma carga de muitas requisições pequenas
    (uma por processo, no `senado/informes`) não tinha nenhum e segurava o agendador, que roda os
    conjuntos vencidos em série. O corte é ENTRE downloads: um download já em andamento termina ou
    estoura o prazo dele. A mensagem não cita endereço (é a que se grava em `error_detail`).
    """

    def __init__(self, client, seconds, clock):
        self._client = client
        self._seconds = seconds
        self._clock = clock
        self._started = clock()

    def download(self, url, destination, *, max_bytes=None):
        if self._clock() - self._started >= self._seconds:
            raise DownloadError(f"A carga passou do prazo total de {self._seconds:.15g} segundos.")
        return self._client.download(url, destination, max_bytes=max_bytes)


def _load_timeout(value):
    """`LOAD_TIMEOUT` (lido na hora, para o teste trocá-lo) se `None`; senão `value`, validado."""
    seconds = LOAD_TIMEOUT if value is None else value
    if type(seconds) not in (int, float) or not seconds > 0:
        raise ValueError("load_timeout deve ser um número positivo (segundos).")
    return seconds


def ingest(
    dataset,
    client,
    *,
    batch_size=BATCH_SIZE,
    keep_loads=KEEP_LOADS,
    load_timeout=None,
    clock=time.monotonic,
):
    """Coleta `dataset` com `client` e devolve a `IngestionRun` fechada.

    Falha esperada (bloqueio, download, esquema, linha rejeitada) volta como execução `failed`.
    Levanta `ValueError` se o portão recusar ou se `load_timeout` for inválido (nada é criado) e
    `IngestionError` num erro inesperado (a execução fica `failed` com `other`). A carga inteira tem
    o prazo `load_timeout` (padrão `LOAD_TIMEOUT`); estourou, a execução falha com `download`.
    """
    _check_gate(dataset)
    seconds = _load_timeout(load_timeout)
    client = _LoadDeadline(client, seconds, clock)
    run = IngestionRun.objects.create(dataset=dataset, source_url=dataset.url)
    fields = {}
    error_code = ""
    unexpected = False
    with tempfile.TemporaryDirectory(prefix="polis-") as workdir:
        try:
            fields, error_code = _execute(
                dataset, client, run, Path(workdir) / "download.zip", batch_size, keep_loads
            )
        except Exception:
            # Qualquer falha fora do previsto: o texto do erro pode citar valores de linha.
            error_code = IngestionRun.ErrorCode.OTHER
            unexpected = True
    if error_code == IngestionRun.ErrorCode.BLOCKED:
        dataset.source.status = Source.Status.PAUSED
        dataset.source.save(update_fields=["status"])
    _close(run, fields, error_code)
    if unexpected:
        raise IngestionError(f"A carga de {dataset} falhou de forma inesperada.") from None
    return run


def _check_gate(dataset):
    dataset.refresh_from_db(fields=["enabled"])
    dataset.source.refresh_from_db(fields=["status"])
    if not dataset.enabled:
        raise ValueError(f"O conjunto {dataset} não está habilitado.")
    status = dataset.source.status
    if status == Source.Status.PAUSED:
        raise ValueError("A fonte está pausada (bloqueio ou decisão do dono); reative-a no admin.")
    if status not in (Source.Status.INTEGRATING, Source.Status.ACTIVE):
        raise ValueError("A fonte não está em integração nem ativa.")


def _execute(dataset, client, run, destination, batch_size, keep_loads):
    try:
        if _must_check_license(dataset):
            declared = read_license_id(client, dataset.license_check_url, destination.parent)
            if declared != dataset.license_id:
                return {}, IngestionRun.ErrorCode.LICENSE
        if dataset.format == dataset.Format.JSON:
            result = fetch_pages(client, dataset.url, destination)
        elif dataset.format == dataset.Format.JSON_SENADO:
            result = fetch_senate_list(client, dataset.url, destination)
        elif dataset.format == dataset.Format.JSON_SENADO_VOTACOES:
            result = fetch_senate_votings(client, dataset.url, destination)
        elif dataset.format == dataset.Format.JSON_SENADO_SENADOR:
            # Códigos e nome civil vêm do bruto da última carga da lista de senadores (ADR 0047):
            # sem ela, a coleta é recusada antes de qualquer requisição (`schema`).
            result = json_senado_senador.fetch_senate_senators(
                client, dataset.url, destination, json_senado_senador.senator_names()
            )
        elif dataset.format == dataset.Format.JSON_SENADO_PROCESS:
            # Os ids vêm do bruto da última carga de `senado/votacoes` (ADR 0036): sem ela, ou sem
            # ids, a coleta é recusada antes de qualquer requisição (`JsonListError`, `schema`).
            result = json_senado_processos.fetch_senate_processes(
                client, dataset.url, destination, json_senado_processos.voting_process_ids()
            )
        elif dataset.format == dataset.Format.JSON_SENADO_STEP:
            # Os ids vêm do bruto de `senado/votacoes`, como nos processos; o detalhe de cada um é
            # uma requisição (ADR 0037). 404 e 403 de um detalhe chegam como `DownloadError` e
            # `BlockedError`, tratados abaixo.
            result = json_senado_informes.fetch_senate_steps(
                client, dataset.url, destination, json_senado_processos.voting_process_ids()
            )
        elif dataset.format == dataset.Format.CSV:
            # Mesmo teto do leitor (ADR 0031): o cliente recusa no Content-Length ou ao passar do
            # teto durante o fluxo, sem gravar nada.
            result = client.download(dataset.url, destination, max_bytes=plain_csv.MAX_BYTES)
        elif dataset.format == dataset.Format.ZIP_CSV_SUM:
            # Votos do TSE somados por candidato (ADR 0039): o ZIP tem 436 MiB, acima do teto do
            # `zip_csv` comum; teto próprio, aprovado pelo dono em 2026-12-01.
            result = client.download(
                dataset.url, destination, max_bytes=zip_csv_sum.MAX_DOWNLOAD_BYTES
            )
        else:
            # Demais formatos (hoje só `zip_csv`, o TSE): teto do próprio ZIP, bem abaixo do
            # 2 GiB do cliente.
            result = client.download(dataset.url, destination, max_bytes=zip_csv.MAX_DOWNLOAD_BYTES)
    except BlockedError as error:
        return _detail(error), IngestionRun.ErrorCode.BLOCKED
    except DownloadError as error:
        return _detail(error), IngestionRun.ErrorCode.DOWNLOAD
    except CkanError:
        return {}, IngestionRun.ErrorCode.LICENSE
    except JsonListError as error:
        return {"error_detail": safe_detail(error)}, IngestionRun.ErrorCode.SCHEMA
    fields = {
        "sha256_original": result.sha256,
        "size_bytes": result.size_bytes,
        "etag": _storable_etag(result.etag),
    }
    if _same_as_last_load(dataset, result.sha256):
        return fields, ""
    return _load(dataset, run, destination, fields, batch_size, keep_loads)


def _detail(error):
    """Mensagem do cliente HTTP, a única que se guarda: ela cita só host e status."""
    return {"error_detail": str(error)[:ERROR_DETAIL_MAX]}


_DETAIL_PUNCTUATION = frozenset(" .,:;()_-[]'\"")
_DETAIL_PREFIX = 4 * ERROR_DETAIL_MAX


def safe_detail(error):
    """Motivo de uma falha `schema` seguro para o registro e para o alerta do webhook (P-26).

    As mensagens dos leitores são nossas e nunca citam valor de linha, mas algumas levam texto da
    fonte (o nome de um item do ZIP). Só passam letras, dígitos e `. , : ; ( ) _ - [ ] ' "`; o resto
    (quebra de linha, `@`, `<`, `` ` ``, `/`, emoji, controle) vira `?`, os espaços repetidos viram
    um, o texto é cortado em `ERROR_DETAIL_MAX` e não termina em espaço.

    Limites aceitos (revisão do P-26): o canal de hoje é texto puro (`webhook.py`), mas `[ ] ( )`
    passam, então `[x](exemplo.com)` chegaria inteiro a um chat que renderize Markdown (Slack,
    Discord, Telegram: ainda não usados); letras de qualquer alfabeto passam (`isalnum`), inclusive
    homóglifos, letras de largura total, letras de leitura da direita para a esquerda e os
    preenchimentos invisíveis do Hangul; marca combinante (acento decomposto, NFD) vira `?`; e um
    domínio sem barra (`exemplo.com`) pode virar link em alguns clientes. O texto legítimo dos
    leitores tem acento (`cabeçalho`), por isso o filtro não se limita a ASCII.
    """
    message = str(error)
    # Só um prefixo é filtrado: uma mensagem de milhões de caracteres (o ZIP hostil de nomes
    # repetidos) custava ~1 s e ~430 MiB para entregar 200. Os espaços repetidos colapsam, então
    # 200 caracteres de saída podem vir de mais de 200 de entrada: o prefixo cresce até a saída
    # chegar a 200 ou o texto acabar (a saída do prefixo é prefixo da saída inteira). Texto quase
    # todo de espaços continua custando proporcional ao texto (~1,8x o de antes, medido à parte).
    limit = _DETAIL_PREFIX
    while True:
        filtered = _filter_detail(message[:limit])
        if len(filtered) >= ERROR_DETAIL_MAX or limit >= len(message):
            return filtered[:ERROR_DETAIL_MAX].rstrip()
        limit *= 4


def _filter_detail(text):
    text = "".join(c if c.isalnum() or c in _DETAIL_PUNCTUATION else "?" for c in text)
    return " ".join(text.split())


def _must_check_license(dataset):
    """Só licença `declared` com endereço de checagem é comparada (ADR 0008, decisão 2)."""
    return bool(dataset.license_check_url) and (
        dataset.license_basis == dataset.LicenseBasis.DECLARED
    )


def _same_as_last_load(dataset, sha256):
    """Mesmo arquivo da última carga, com as mesmas colunas atuais da allowlist no bruto.

    O bruto só guarda as colunas que foram lidas: se a allowlist mudou desde a última carga, o
    mesmo arquivo precisa ser relido para trazer as colunas novas (ou deixar de guardar as que
    saíram). Uma execução de arquivo igual grava 0 linhas: o bruto a comparar é o da última carga
    com linhas do mesmo SHA. Sem nenhuma carga com linhas para o SHA (uma execução antiga de só
    cabeçalho, anterior à recusa de carga sem linhas), não há coluna gravada a comparar e o
    arquivo precisa ser relido para receber a recusa. Limite: a retenção mantém o bruto das
    cargas anteriores; coluna que saiu da allowlist só some delas depois que saírem da retenção
    (ADR 0005, decisão 11).
    """
    last = (
        IngestionRun.objects.filter(dataset=dataset, state=IngestionRun.State.SUCCEEDED)
        .order_by("-started_at", "-pk")
        .first()
    )
    if last is None or last.sha256_original != sha256:
        return False
    stored = last
    if last.rows_loaded == 0:
        stored = (
            IngestionRun.objects.filter(
                dataset=dataset,
                state=IngestionRun.State.SUCCEEDED,
                rows_loaded__gt=0,
                sha256_original=sha256,
            )
            .order_by("-started_at", "-pk")
            .first()
        )
        if stored is None:
            return False
    sample = RawRecord.objects.filter(run=stored).values_list("values", flat=True).first()
    # O leitor de votos do TSE soma por candidato e acrescenta `LINHAS_SOMADAS` às colunas lidas.
    expected = set(dataset.allowed_columns)
    if dataset.format == dataset.Format.ZIP_CSV_SUM:
        expected.add(zip_csv_sum.COUNT_COLUMN)
    return sample is not None and set(sample) == expected


def _load(dataset, run, path, fields, batch_size, keep_loads):
    if dataset.format == dataset.Format.JSON_SENADO_VOTACOES:
        # Um ano são ~7 mil linhas (uma por voto): o teto padrão de 10 mil é apertado.
        reader = JsonListReader(path, dataset.allowed_columns, max_items=MAX_VOTES)
    elif dataset.format == dataset.Format.JSON_SENADO_SENADOR:
        # O nome civil é interno; `UfNaturalidade` falta em 8 de 81 detalhes reais (ADR 0047).
        reader = JsonListReader(
            path,
            dataset.allowed_columns,
            optional_columns=[
                column
                for column in json_senado_senador.OPTIONAL_COLUMNS
                if column in dataset.allowed_columns
            ],
        )
    elif dataset.format == dataset.Format.JSON_SENADO_PROCESS:
        # `ementa` até 5.104 caracteres (acima do teto padrão de 2.000) e colunas que faltam em
        # parte dos processos (ADR 0036); só vale para as que estão na allowlist do conjunto.
        reader = JsonListReader(
            path,
            dataset.allowed_columns,
            max_value_chars=json_senado_processos.MAX_VALUE_CHARS,
            optional_columns=[
                column
                for column in json_senado_processos.OPTIONAL_COLUMNS
                if column in dataset.allowed_columns
            ],
        )
    elif dataset.format == dataset.Format.JSON_SENADO_STEP:
        # Uma linha por informe distinto (cópias exatas viram uma). O teto real da carga é
        # `MAX_ITEMS` (50.000 linhas, conferido na coleta: 300 processos x 2.000 informes distintos
        # seriam 600.000 e são recusados), acima do padrão de 10 mil do leitor. Siglas curtas;
        # `colegiado_sigla` e `situacao_sigla` faltam em parte dos informes (ADR 0037).
        reader = JsonListReader(
            path,
            dataset.allowed_columns,
            max_items=json_senado_informes.MAX_ITEMS,
            max_value_chars=json_senado_informes.MAX_VALUE_CHARS,
            optional_columns=[
                column
                for column in json_senado_informes.OPTIONAL_COLUMNS
                if column in dataset.allowed_columns
            ],
        )
    elif dataset.format in (dataset.Format.JSON, dataset.Format.JSON_SENADO):
        reader = JsonListReader(path, dataset.allowed_columns)
    elif dataset.format == dataset.Format.CSV:
        # Arquivos anuais da Câmara (ADR 0031): `votacoes` tem registro em mais de uma linha
        # física; o leitor limita quantas linhas um registro pode juntar. O nome do arquivo
        # temporário (`download.zip`) vira o `item_name`: enganoso para um CSV, e nada o lê.
        reader = PlainCsvReader(path, dataset.allowed_columns, allow_multiline_records=True)
    elif dataset.format == dataset.Format.ZIP_CSV_SUM:
        # Lê só o item `_BRASIL` e grava 1 linha por candidato e turno (ADR 0039).
        reader = ZipCsvSumReader(path, dataset.allowed_columns)
    else:
        reader = ZipCsvReader(path, dataset.allowed_columns)
    loaded = 0
    error_code = ""
    try:
        with transaction.atomic():
            loaded = _store(reader, run, batch_size)
            if reader.rejected_rows:
                raise _MalformedRows
            if not reader.rows_read and dataset.format in (
                dataset.Format.ZIP_CSV,
                dataset.Format.CSV,
            ):
                # Carga que lê o arquivo e não encontra linha (P-55): o CSV só com cabeçalho pode
                # ser a única linha engolida pelo cabeçalho, e o painel mostraria "Em dia".
                raise InvalidFormatError("a carga não tem linhas de dados.")
            # Só a carga que leu o arquivo e deu certo: falha desfaz junto (ADR 0048).
            # Antes da retenção: trava o conjunto e só depois o bruto, na mesma ordem da
            # normalização de identidade (senão há deadlock).
            dataset.record_dropped_columns(_storable_names(reader.ignored_columns))
            _apply_retention(dataset, run, keep_loads)
    except _MalformedRows:
        error_code = IngestionRun.ErrorCode.MALFORMED_ROW
        # Só o número: nenhum texto da fonte chega ao registro nem ao alerta (P-26).
        fields["error_detail"] = f"{reader.rejected_rows} linha(s) rejeitada(s)"
    except (MissingColumnError, DuplicateColumnError, InvalidFormatError, JsonListError) as error:
        error_code = IngestionRun.ErrorCode.SCHEMA
        fields["error_detail"] = safe_detail(error)
    fields["rows_read"] = reader.rows_read
    # Numa carga que falha o cabeçalho pode estar quebrado (corrompido, ou colado na 1ª linha),
    # e um "nome de coluna" ser o valor de uma linha (P-53, ADR 0005).
    ignored = set() if error_code else reader.ignored_columns
    fields["dropped_columns"] = sorted(_storable_names(ignored))
    fields["rows_loaded"] = 0 if error_code else loaded
    return fields, error_code


def _storable_names(names):
    """Nomes de coluna ignorada sem o caractere NUL (P-33).

    O PostgreSQL recusa NUL, que vira `?`. O nome vem da fonte e é gravado na execução e no
    conjunto, só quando a carga não falha (P-53).
    """
    return {name.replace("\x00", "?") for name in names}


def _storable_etag(etag):
    """O ETag da fonte, ou vazio se o banco o recusaria: com NUL ou acima do campo (P-34).

    Vazio e não cortado: um pedaço de ETag seria um valor que a fonte nunca mandou.
    """
    if "\x00" in etag or len(etag) > IngestionRun._meta.get_field("etag").max_length:
        return ""
    return etag


def _store(reader, run, batch_size):
    batch = []
    chars = 0
    loaded = 0
    for item_name, values in reader.rows():
        batch.append(RawRecord(run=run, item_name=item_name, values=values))
        chars += len(item_name) + sum(map(len, values.values()))
        if len(batch) >= batch_size or chars >= BATCH_CHARS:
            RawRecord.objects.bulk_create(batch)
            loaded += len(batch)
            batch = []
            chars = 0
    if batch:
        RawRecord.objects.bulk_create(batch)
        loaded += len(batch)
    return loaded


def _apply_retention(dataset, run, keep_loads):
    previous = (
        IngestionRun.objects.filter(dataset=dataset, rows_loaded__gt=0)
        .order_by("-started_at", "-pk")
        .values_list("pk", flat=True)[: keep_loads - 1]
    )
    keep = [*previous, run.pk]
    RawRecord.objects.filter(run__dataset=dataset).exclude(run_id__in=keep).delete()


def _close(run, fields, error_code):
    for name, value in fields.items():
        setattr(run, name, value)
    run.finished_at = timezone.now()
    if error_code:
        run.state = IngestionRun.State.FAILED
        run.error_code = error_code
    else:
        run.state = IngestionRun.State.SUCCEEDED
    run.save()
