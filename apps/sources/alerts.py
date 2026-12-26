"""Alerta ativo das fontes (Etapa 0, plano da Sessão 76).

Avisa por MUDANÇA de situação, não por condição: "está atrasado" é verdade a cada minuto, e avisar a
cada minuto vira ruído que se aprende a ignorar. Cada `Dataset` lembra o último aviso
(`last_alert_situation`, `last_alert_at`) e, por conjunto, a regra é (`decide`):

1. situação ruim diferente do último aviso: **alerta** (piorou ou mudou);
2. situação ruim igual ao último aviso, e já passaram 24 h: **lembrete**;
3. situação que deixou de ser ruim, com aviso aberto: **recuperação**;
4. senão, nada.

`send_pending` junta todos os alertas numa mensagem só (4 conjuntos ruins = 1 aviso) e
só grava que avisou DEPOIS de o envio dar certo: se o webhook estiver fora do ar o aviso não se
perde, e o pior caso é avisar de novo na volta seguinte.

A mensagem leva só `fonte/conjunto`, a situação e, quando há, o rótulo do código de erro da coleta
(com o motivo gravado na execução, só quando o código é `schema`: texto filtrado por
`ingestion.safe_detail`, até 200 caracteres) ou a mensagem da recusa da normalização (segura por
contrato: só colunas e contagens). O estado dos avisos guarda a situação, nunca o texto: mudar o
motivo durante o incidente não repete o aviso. Se o conjunto
está em `settings.RETIREMENT_DATASETS` (a normalização dele efetiva retiradas pedidas pela fonte),
o aviso de normalização falhou leva também uma frase fixa dizendo que nenhuma retirada é efetivada.
O aviso de coleta falhou leva a mesma frase quando, além disso, a última normalização segue recusada
(`last_normalization_error` preenchido): a coleta falhada vence a normalização na situação, mas as
retiradas continuam paradas. Nele a mensagem da recusa não entra, só a frase. Nunca a URL do
conjunto nem a do webhook.

Depois dos alertas, em mensagem separada, vai uma linha `NOTA` por conjunto com coluna nova na
fonte (ADR 0048). Não é situação nem lembrete: cada coluna sai uma vez, até 10 por conjunto a cada
volta. A pendência sai com a entrega, com a ação no admin ou quando uma carga lida encontra a
coluna já na allowlist. O nome da coluna é texto da fonte e passa por `safe_detail`.
"""

from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings

from . import monitoring
from .freshness import Situation
from .ingestion import safe_detail
from .models import Dataset, IngestionRun
from .webhook import WebhookError

ALERT = "alert"
REMINDER = "reminder"
RECOVERY = "recovery"

REMINDER_AFTER = timedelta(hours=24)
NEW_COLUMNS_LISTED = 10
BAD_SITUATIONS = frozenset({Situation.LATE, Situation.FAILED, Situation.NORMALIZATION_FAILED})
# Frase fixa, sem dado de linha. Carga recusada não efetiva nenhuma retirada (ADR 0026).
RETIREMENTS_HELD_TEXT = "Enquanto isso, nenhuma retirada pedida pela fonte é efetivada."


@dataclass
class Result:
    sent: int = 0
    failed: bool = False
    notes_failed: bool = False


def decide(*, situation, last_alert_situation, last_alert_at, now):
    """`ALERT`, `REMINDER`, `RECOVERY` ou `None` para um conjunto, nesta volta."""
    if situation in BAD_SITUATIONS:
        if last_alert_situation != situation.value or last_alert_at is None:
            return ALERT
        return REMINDER if now - last_alert_at >= REMINDER_AFTER else None
    return RECOVERY if last_alert_situation else None


def _held_suffix(dataset):
    """A frase das retiradas paradas, só para conjunto da lista; vazia para os demais."""
    return f" {RETIREMENTS_HELD_TEXT}" if str(dataset) in settings.RETIREMENT_DATASETS else ""


def _detail(dataset, situation):
    if situation == Situation.NORMALIZATION_FAILED:
        return f" ({dataset.last_normalization_error}){_held_suffix(dataset)}"
    if situation == Situation.FAILED:
        # FAILED vence NORMALIZATION_FAILED (freshness.py), mas uma recusa anterior ainda aberta
        # segue segurando as retiradas: a frase sai, a mensagem da recusa não.
        code = ""
        if dataset.last_error_code:
            label = IngestionRun.ErrorCode(dataset.last_error_code).label
            # O motivo só sai para `schema` (texto filtrado ao gravar, `safe_detail`) e para
            # `malformed_row` (só a contagem de linhas rejeitadas).
            has_reason = dataset.last_error_code in (
                IngestionRun.ErrorCode.SCHEMA,
                IngestionRun.ErrorCode.MALFORMED_ROW,
            )
            reason = (
                f": {dataset.last_error_detail}" if has_reason and dataset.last_error_detail else ""
            )
            code = f" ({label}{reason})"
        held = _held_suffix(dataset) if dataset.last_normalization_error else ""
        return f"{code}{held}"
    return ""


def _line(dataset, kind, situation):
    name = str(dataset)
    if kind == RECOVERY:
        return f"RECUPERADO {name}: agora {situation.label}"
    prefix = "ALERTA" if kind == ALERT else "LEMBRETE"
    return f"{prefix} {name}: {situation.label}{_detail(dataset, situation)}"


def _new_columns_line(dataset, names, rest):
    listed = ", ".join(safe_detail(name) or "?" for name in names)
    more = f" e mais {rest}" if rest > 0 else ""
    return f"NOTA {dataset}: a fonte trouxe colunas que a coleta ignora: {listed}{more}"


def _deliver(sender, lines):
    """Uma mensagem com `lines`; `True` se foi entregue."""
    try:
        sender("\n".join(lines))
    except WebhookError:
        return False
    return True


def _send_alerts(notices, now, sender):
    if not notices:
        return Result()
    if not _deliver(sender, [_line(*notice) for notice in notices]):
        return Result(failed=True)
    for dataset, kind, situation in notices:
        Dataset.objects.filter(pk=dataset.pk).update(
            last_alert_situation="" if kind == RECOVERY else situation.value,
            last_alert_at=now,
        )
    return Result(sent=len(notices))


def _send_new_columns(datasets, sender):
    """Em mensagem própria: nome de coluna vem da fonte, e uma recusa não segura os alertas."""
    listed = []
    lines = []
    for dataset in datasets:
        names = sorted(dataset.new_dropped_columns)
        shown = names[:NEW_COLUMNS_LISTED]
        listed.append((dataset, shown))
        lines.append(_new_columns_line(dataset, shown, len(names) - len(shown)))
    if not lines:
        return Result()
    if not _deliver(sender, lines):
        return Result(failed=True)
    for dataset, shown in listed:
        # Só as listadas: as cortadas e as que entraram durante o envio saem na volta seguinte.
        dataset.mark_columns_seen(shown)
    return Result(sent=len(lines))


def send_pending(now, sender):
    """Manda os avisos devidos com `sender(texto)`; o estado só é gravado se o envio deu certo."""
    notices = []
    with_new_columns = []
    for dataset in monitoring.annotate(Dataset.objects.select_related("source")):
        if dataset.new_dropped_columns:
            with_new_columns.append(dataset)
        situation = monitoring.situation_of(dataset, now)
        kind = decide(
            situation=situation,
            last_alert_situation=dataset.last_alert_situation,
            last_alert_at=dataset.last_alert_at,
            now=now,
        )
        if kind is not None:
            notices.append((dataset, kind, situation))
    alerts = _send_alerts(notices, now, sender)
    notes = _send_new_columns(with_new_columns, sender)
    alerts.failed |= notes.failed
    return Result(sent=alerts.sent + notes.sent, failed=alerts.failed, notes_failed=notes.failed)
