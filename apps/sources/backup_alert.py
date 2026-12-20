"""Aviso do backup parado (Etapa 0; ADR 0025, atualização da Sessão 270).

O laço do serviço `backup` renova um arquivo de batimento só quando um backup termina com sucesso
(`scripts/backup-laco.sh`; ele também CRIA o arquivo, sem backup nenhum, se ele não existe na
subida). O agendador lê esse arquivo (volume compartilhado, só leitura) em cada volta do
`collect_due` e avisa pelo mesmo webhook das fontes. Três situações (`situation_of`):

- `ON_TIME`: o arquivo é um arquivo comum e tem menos de 26 h. 26 h é o limite do healthcheck do
  `backup` (`find -mmin -1560` no `compose.prod.yaml`; um teste confere que os dois são o mesmo
  valor). Com exatas 26 h o `find` já diz "velho" e o aviso também sai; o healthcheck só muda de
  estado na próxima checagem (a cada 5 min).
- `LATE`: o arquivo tem 26 h ou mais ("nenhum backup bem-sucedido há mais de 26 h").
- `FAILED`: não dá para confiar no arquivo: ausente, `lstat` falha (pasta sem busca), não é um
  arquivo comum (pasta, FIFO, link simbólico) ou a data está no futuro (mais de 5 min). O texto
  diz só "não consegui ler o batimento", porque a idade é desconhecida e a causa também. Um arquivo
  com modo 000 passa como em dia: `lstat` não lê o conteúdo.

Mesma regra do alerta das fontes (`alerts.decide`): avisa por MUDANÇA de situação (de `LATE` para
`FAILED` avisa na hora), lembra a cada 24 h, avisa a recuperação e só grava o estado depois de o
envio dar certo. O texto nunca leva o caminho.

Limites conhecidos (também no runbook):
- A recuperação diz "o batimento voltou a ser renovado", não "um backup terminou": o laço cria o
  arquivo ausente na subida (volume novo), e isso também fecha o aviso, sem backup. Depois de criar
  ou apagar o volume há 26 h de silêncio, mesmo que nenhum backup tenha dado certo.
- O aviso roda DEPOIS da coleta, na mesma volta sequencial do agendador: uma coleta pendurada, ou o
  agendador parado, ou o servidor caído, silenciam o aviso do backup. Nada de dentro da máquina
  cobre isso; pede uma sonda externa.
- Latência: até 26 h depois do último sucesso mais o resto da volta em curso. Um backup que demora
  2 h mais que o anterior (margem entre 24 h e 26 h) dá um par ALERTA e RECUPERADO legítimo.
- Um backup manual (`dc run --rm backup bash scripts/backup.sh`) não renova o batimento.
- Duas voltas em paralelo (um `collect_due` manual junto do laço) podem mandar o mesmo ALERTA duas
  vezes: o estado não tem trava, como no alerta das fontes.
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
# Tolerância para um relógio um pouco adiantado entre o `backup` e o agendador; acima disso o
# arquivo é do futuro e não vale como "em dia" (salto de relógio, `touch -d`).
FUTURE_TOLERANCE = timedelta(minutes=5)

# Rótulos guardados no estado do aviso (`Situation.value`); `alerts.decide` só reconhece estes como
# "ruins". Aqui: LATE = parado por idade, FAILED = não consegui ler o batimento.
ON_TIME = Situation.ON_TIME
LATE = Situation.LATE
FAILED = Situation.FAILED

_STALE_HOURS = int(STALE_AFTER.total_seconds() // 3600)
_BODY = {
    LATE: f"nenhum backup bem-sucedido há mais de {_STALE_HOURS} h. Veja `dc logs backup`.",
    FAILED: "não consegui ler o batimento do backup. Veja `dc logs backup`.",
}
_RECOVERY_TEXT = "o batimento do backup voltou a ser renovado"
_STATE_PK = 1


def situation_of(path, now):
    """`ON_TIME`, `LATE` ou `FAILED` para o arquivo de batimento em `path`."""
    try:
        info = os.lstat(path)
        modified = datetime.fromtimestamp(info.st_mtime, tz=UTC)
    except OSError, ValueError, OverflowError:
        return FAILED
    if not stat.S_ISREG(info.st_mode):
        return FAILED
    if modified - now > FUTURE_TOLERANCE:
        return FAILED
    return LATE if now - modified >= STALE_AFTER else ON_TIME


def _line(kind, situation):
    if kind == alerts.RECOVERY:
        return f"RECUPERADO backup: {_RECOVERY_TEXT}"
    prefix = "ALERTA" if kind == alerts.ALERT else "LEMBRETE"
    return f"{prefix} backup: {_BODY[situation]}"


def send_pending(path, now, sender):
    """Manda o aviso devido com `sender(texto)`; o estado só é gravado se o envio deu certo."""
    state = BackupAlertState.objects.filter(pk=_STATE_PK).first()
    situation = situation_of(path, now)
    kind = alerts.decide(
        situation=situation,
        last_alert_situation=state.last_alert_situation if state else "",
        last_alert_at=state.last_alert_at if state else None,
        now=now,
    )
    if kind is None:
        return Result()

    try:
        sender(_line(kind, situation))
    except WebhookError:
        return Result(failed=True)

    BackupAlertState.objects.update_or_create(
        pk=_STATE_PK,
        defaults={
            "last_alert_situation": "" if kind == alerts.RECOVERY else situation.value,
            "last_alert_at": now,
        },
    )
    return Result(sent=1)
