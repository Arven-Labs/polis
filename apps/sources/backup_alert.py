"""Aviso do backup parado (Etapa 0; ADR 0025, atualização da Sessão 270).

O laço do serviço `backup` renova um arquivo de batimento só quando um backup termina com sucesso
(`scripts/backup-laco.sh`). O agendador lê esse arquivo (volume compartilhado, só leitura) e, com o
batimento velho de 26 h ou mais, avisa pelo mesmo webhook das fontes. 26 h é o limite do
healthcheck do `backup` (`find -mmin -1560` no `compose.prod.yaml`; um teste confere que os dois
são o mesmo valor): com exatas 26 h o contêiner já está `unhealthy`, e o aviso também sai.

Mesma regra do alerta das fontes (`alerts.decide`): avisa por MUDANÇA de situação, lembra a cada
24 h, avisa a recuperação e só grava o estado depois de o envio dar certo. "Backup parado" usa a
situação `late` das fontes só como rótulo guardado no estado; o texto não afirma a causa (S3 fora,
`pg_dump` falhando e contêiner morto parecem iguais para um arquivo que não renova).

Falha fechada: arquivo ausente, ilegível ou que não é um arquivo comum conta como parado, não como
"nada a avisar". O texto nunca leva o caminho. Fora do alcance: servidor inteiro caído (o agendador
cai junto; pede uma sonda externa).
"""

import os
import stat
from datetime import UTC, datetime, timedelta

from . import alerts
from .alerts import Result
from .freshness import Situation
from .models import BackupAlertState
from .webhook import WebhookError

STALE_AFTER = timedelta(hours=26)

# Situação guardada no estado do aviso quando o backup está parado (rótulo; ver o docstring).
_STALE_SITUATION = Situation.LATE
_STALE_HOURS = int(STALE_AFTER.total_seconds() // 3600)
_STALE_TEXT = f"nenhum backup bem-sucedido há mais de {_STALE_HOURS} h. Veja `dc logs backup`."
_RECOVERY_TEXT = "um backup terminou com sucesso"
_STATE_PK = 1


def is_stale(path, now):
    """`True` se o batimento tem 26 h ou mais, ou se não dá para lê-lo como arquivo comum."""
    try:
        info = os.stat(path)
    except OSError:
        return True
    if not stat.S_ISREG(info.st_mode):
        return True
    return now - datetime.fromtimestamp(info.st_mtime, tz=UTC) >= STALE_AFTER


def _line(kind):
    if kind == alerts.RECOVERY:
        return f"RECUPERADO backup: {_RECOVERY_TEXT}"
    prefix = "ALERTA" if kind == alerts.ALERT else "LEMBRETE"
    return f"{prefix} backup: {_STALE_TEXT}"


def send_pending(path, now, sender):
    """Manda o aviso devido com `sender(texto)`; o estado só é gravado se o envio deu certo."""
    state = BackupAlertState.objects.filter(pk=_STATE_PK).first()
    kind = alerts.decide(
        situation=_STALE_SITUATION if is_stale(path, now) else Situation.ON_TIME,
        last_alert_situation=state.last_alert_situation if state else "",
        last_alert_at=state.last_alert_at if state else None,
        now=now,
    )
    if kind is None:
        return Result()

    try:
        sender(_line(kind))
    except WebhookError:
        return Result(failed=True)

    BackupAlertState.objects.update_or_create(
        pk=_STATE_PK,
        defaults={
            "last_alert_situation": "" if kind == alerts.RECOVERY else _STALE_SITUATION.value,
            "last_alert_at": now,
        },
    )
    return Result(sent=1)
