"""Agendador da coleta: decide quais conjuntos estão vencidos e os coleta (ADR 0008, decisão 6).

Não é um processo residente: `collect_due` roda quando alguém o chama (cron ou timer, a cada
minuto) e o estado todo vive em `Dataset.next_collection_at`. Regras (plano da Sessão 57):
- Entra o conjunto habilitado, com intervalo, de fonte em integração ou ativa.
- Conjunto nunca armado não coleta: sorteia a primeira data (assim ela também cai em minuto
  sorteado).
- Vencido: `next_collection_at` passou e a hora UTC já alcançou `earliest_hour_utc`.
- O sorteio mantém a hora do dia e só muda o minuto, sempre entre 1 e 59 e nunca múltiplo de 5
  (nunca horário redondo); se a hora ficar antes da janela, sobe para a hora da janela.
- Antes de coletar, o conjunto é reservado por um `UPDATE` condicional: quem perde a corrida pula
  o conjunto, e um processo que morre no meio volta a tentar em `RETRY_HOURS`. A data da próxima
  coleta só avança para o intervalo depois da normalização, então qualquer saída de `_normalize`
  que não seja retorno também volta em `RETRY_HOURS` (de 5 h a 7 h, pelo sorteio do minuto) e a
  coleta se repete: cerca de 4 downloads inteiros por dia se isso for sempre. A morte do processo
  é silenciosa (a execução fica `succeeded`); uma exceção fora dos `except` do `_normalize`, como
  na gravação do resultado, sobe até o comando, que termina com erro e interrompe a volta. A
  normalização recusada ou com erro inesperado, que retorna, agenda o intervalo normal.
- Falha esperada, portão recusado e erro inesperado da COLETA voltam a tentar em `RETRY_HOURS`;
  só o erro inesperado faz o comando terminar com erro.
- Depois de uma coleta `succeeded` (inclusive "arquivo igual"), o conjunto é normalizado se
  tiver normalizador em `settings.NORMALIZERS`. Recusa ou erro na normalização não desfazem a
  coleta nem pausam o conjunto: o bruto fica, o comando termina com erro e a normalização é
  retentada na próxima coleta bem-sucedida.

Atenção: o minuto sorteado só vale se o disparo for a cada minuto; num disparo mais espaçado a
coleta cai no minuto do disparo. Uma coleta manual (`ingest_dataset`) ao mesmo tempo não é barrada.
"""

import random
from dataclasses import dataclass, field
from datetime import UTC, timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.module_loading import import_string

from .ingestion import IngestionError, ingest
from .json_senado_processos import votings_ready
from .json_senado_senador import senators_ready
from .models import Dataset, IngestionRun, Source
from .normalization import NormalizationRefused, NormalizationWaiting, unexpected_error_class

RETRY_HOURS = 6
ERROR_MAX_LENGTH = 300  # o tamanho de `Dataset.last_normalization_error`
UNEXPECTED_ERROR_TEXT = "Falha inesperada na normalização (veja o log do agendador)."
ALLOWED_MINUTES = [minute for minute in range(1, 60) if minute % 5]
SCHEDULABLE_STATUSES = (Source.Status.INTEGRATING, Source.Status.ACTIVE)


@dataclass
class Result:
    lines: list = field(default_factory=list)
    unexpected: int = 0
    normalization_failed: int = 0


def draw_next(now, hours, earliest_hour, rng):
    """Momento daqui a `hours` horas, na mesma hora do dia, com o minuto sorteado.

    Se a hora ficar antes de `earliest_hour`, sobe para essa hora.
    """
    candidate = (now.astimezone(UTC) + timedelta(hours=hours)).replace(
        minute=rng.choice(ALLOWED_MINUTES), second=0, microsecond=0
    )
    if candidate.hour < earliest_hour:
        candidate = candidate.replace(hour=earliest_hour)
    return candidate


def collect_due(client, *, now=None, rng=None):
    """Coleta os conjuntos vencidos com `client` (um só para todos) e devolve o resumo."""
    now = now or timezone.now()
    rng = rng or random.SystemRandom()
    result = Result()
    datasets = Dataset.objects.select_related("source").filter(
        enabled=True,
        schedule_interval_hours__isnull=False,
        source__status__in=SCHEDULABLE_STATUSES,
    )
    for dataset in list(datasets):
        _handle(dataset, client, now, rng, result)
    return result


def _claim(pk, seen, new):
    """Troca `next_collection_at` de `seen` para `new`; só um chamador concorrente consegue."""
    taken = Dataset.objects.filter(pk=pk, next_collection_at=seen)
    return taken.update(next_collection_at=new) == 1


def _stamp(moment):
    return f"{moment:%Y-%m-%d %H:%M} UTC"


def _handle(dataset, client, now, rng, result):
    name = str(dataset)
    earliest = dataset.earliest_hour_utc
    seen = dataset.next_collection_at

    if seen is None:
        first = draw_next(now, 1, earliest, rng)
        if _claim(dataset.pk, None, first):
            result.lines.append(f"{name}: armado, próxima {_stamp(first)}")
        return
    if seen > now or now.astimezone(UTC).hour < earliest:
        return
    waits_for_votings = (Dataset.Format.JSON_SENADO_PROCESS, Dataset.Format.JSON_SENADO_STEP)
    if dataset.format in waits_for_votings and not votings_ready(dataset):
        return
    if dataset.format == Dataset.Format.JSON_SENADO_SENADOR and not senators_ready(dataset):
        return

    retry = draw_next(now, RETRY_HOURS, earliest, rng)
    if not _claim(dataset.pk, seen, retry):
        return
    try:
        run = ingest(dataset, client)
    except ValueError:
        result.lines.append(f"{name}: recusado pelo portão, próxima {_stamp(retry)}")
        return
    except IngestionError:
        result.unexpected += 1
        result.lines.append(f"{name}: erro inesperado, próxima {_stamp(retry)}")
        return

    succeeded = run.state == IngestionRun.State.SUCCEEDED
    following = (
        draw_next(now, dataset.schedule_interval_hours, earliest, rng) if succeeded else retry
    )
    result.lines.append(
        f"{name}: {run.state}, erro {run.error_code or '-'}, próxima {_stamp(following)}"
    )
    if succeeded:
        _normalize(dataset, name, result, now)
        # Só depois da normalização: se o processo morrer nela (o `stop` do deploy), a data segue
        # em `retry` e o conjunto volta em `RETRY_HOURS`, em vez de esperar um intervalo inteiro.
        # Condicionado a `retry`: uma data que o admin mexeu durante a normalização não é desfeita.
        Dataset.objects.filter(pk=dataset.pk, next_collection_at=retry).update(
            next_collection_at=following
        )


def _record_normalization(dataset, now, error="", also=()):
    """Grava o resultado da normalização no conjunto, para o painel das fontes.

    `update()` troca só estas duas colunas: um `save()` regravaria a linha inteira e desfaria uma
    edição feita ao mesmo tempo no admin. `error` vazio quer dizer que deu certo. `also` são os
    outros conjuntos que a mesma normalização leu (só no sucesso: a recusa nasce da coleta que a
    provocou e fica no conjunto dela).
    """
    pks = {dataset.pk, *(other.pk for other in also)}
    Dataset.objects.filter(pk__in=pks).update(
        last_normalization_at=now, last_normalization_error=error[:ERROR_MAX_LENGTH]
    )


def _normalize(dataset, name, result, now):
    """Normaliza o bruto de `dataset` se ele tiver normalizador registrado.

    Espera (`NormalizationWaiting`) só põe uma linha no log, que cita `waiting_for` quando ele é
    uma chave de `NORMALIZERS`, e não grava nada; `None` quer dizer "em dia" e grava sucesso.
    Limite conhecido: a checagem é `isinstance(str)` e pertença, rede contra erro acidental; uma
    subclasse de `str` escrita de propósito (com `__str__`, `__format__` ou `__hash__` próprios)
    a atravessa, e `type(target) is str` a fecharia. Recusa (falha fechada) mostra a mensagem,
    que é segura por contrato; qualquer outra exceção vira uma linha genérica, porque a
    mensagem de um erro do banco cita valores da linha: o log leva só o nome da classe da
    exceção (`__name__`, cortado; `?` se não for um identificador, para um nome com quebra de
    linha não forjar outra linha), nunca a mensagem, os argumentos, `__context__` nem
    `__cause__`. O resultado (inclusive o texto) é gravado no conjunto; o texto da exceção
    nunca é, nem o nome da classe.
    """
    path = settings.NORMALIZERS.get(name)
    if path is None:
        return
    failed = False
    error_class = ""
    try:
        summary = import_string(path)(dataset)
    except NormalizationWaiting as waiting:
        # Espera outra coleta ou a normalização de outro conjunto: nem sucesso (não limpa uma
        # recusa real de antes) nem recusa (não grava erro novo). O resultado gravado fica como
        # está; o texto da exceção não é usado, só `waiting_for`, e só se for uma chave de
        # `NORMALIZERS` (um `str` conhecido: um valor com quebra de linha forjaria outra linha
        # do log); senão, a frase genérica.
        target = waiting.waiting_for
        if isinstance(target, str) and target in settings.NORMALIZERS:
            result.lines.append(f"{name}: normalização aguardando {target}")
        else:
            result.lines.append(f"{name}: normalização aguardando outra coleta")
        return
    except NormalizationRefused as error:
        result.lines.append(f"{name}: normalização recusada: {error}")
        result.normalization_failed += 1
        _record_normalization(dataset, now, str(error))
        return
    except Exception as error:
        failed = True
        error_class = unexpected_error_class(error)  # só o nome: nunca a exceção
    if failed:
        result.lines.append(f"{name}: normalização falhou de forma inesperada ({error_class})")
        result.normalization_failed += 1
        _record_normalization(dataset, now, UNEXPECTED_ERROR_TEXT)
        return
    _record_normalization(dataset, now, also=getattr(summary, "datasets", ()))
    if summary is not None:
        line = (
            f"{name}: normalizado, linhas lidas {summary.rows_read}, "
            f"criadas {summary.created}, já existentes {summary.existing}"
        )
        # O resumo que tiver `updated`/`missing` (hoje só os informes do Senado, ADR 0037);
        # `is not None` mantém o 0.
        updated = getattr(summary, "updated", None)
        if updated is not None:
            line += f", atualizados {updated}"
        missing = getattr(summary, "missing", None)
        if missing is not None:
            line += f", sumidos {missing}"
        # Os votos do TSE (ADR 0039): voto sem candidatura é pulado, mas não passa em silêncio.
        orphans = getattr(summary, "orphans", None)
        if orphans is not None:
            line += f", sem candidatura {orphans}"
        # A retirada pela fonte da identidade dos deputados (ADR 0047): apagamento irreversível
        # aparece no log do agendador, inclusive quando zero.
        retired = getattr(summary, "retired", None)
        if retired is not None:
            line += f", retirados {retired}"
        result.lines.append(line)
