from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.sources import alerts, backup_alert, heartbeat, scheduling, webhook
from apps.sources.http_client import PoliteClient


class Command(BaseCommand):
    help = (
        "Coleta os conjuntos habilitados que estão vencidos (ADR 0008, decisão 6). Pensado para "
        "ser chamado a cada minuto por um cron ou timer: o minuto sorteado só vale nesse ritmo. "
        "Faz requisições reais às fontes, só dos conjuntos vencidos."
    )

    def handle(self, *args, **options):
        result = scheduling.collect_due(PoliteClient())
        for line in result.lines:
            self.stdout.write(line)
        if not result.lines:
            self.stdout.write("nada vencido")
        self._send_alerts()
        # Depois dos alertas e ANTES do erro abaixo: o ping diz "o agendador terminou a volta", não
        # "a coleta deu certo" (isso é o alerta das fontes). Se `scheduling.collect_due` levantar
        # (banco fora), não chega aqui, e o serviço externo avisa.
        self._send_heartbeat()
        problems = []
        if result.unexpected:
            problems.append(f"{result.unexpected} coleta(s) falharam de forma inesperada")
        if result.normalization_failed:
            problems.append(f"{result.normalization_failed} normalização(ões) não concluída(s)")
        if problems:
            raise CommandError("; ".join(problems) + "; veja a saída.")

    def _send_heartbeat(self):
        """Ping externo (P-29, ADR 0043): nunca derruba a coleta e nunca mostra a URL."""
        url = settings.HEARTBEAT_PING_URL
        if not url:
            self.stdout.write("ping externo: desligado (sem HEARTBEAT_PING_URL)")
            return
        try:
            heartbeat.ping(url)
        except heartbeat.HeartbeatError as error:  # texto fixo, sem a URL
            self.stdout.write(f"ping externo: {error}")
        except Exception as error:  # a mensagem pode citar a URL; só a classe sai
            self.stdout.write(f"ping externo: falha inesperada ({type(error).__name__})")

    def _send_alerts(self):
        """Alerta ativo (Sessão 76): nunca derruba a coleta e nunca mostra a URL nem a exceção."""
        url = settings.ALERT_WEBHOOK_URL
        if not url:
            # Desde a Sessão 270 diz-se em voz alta: sem a URL ficam desligados o alerta das
            # fontes E o aviso do backup parado (antes não saía nada, e o `.env` sem ela passava).
            self.stdout.write("alerta: desligado (sem ALERT_WEBHOOK_URL)")
            return

        def sender(text):
            webhook.post_text(url, text)

        try:
            outcome = alerts.send_pending(timezone.now(), sender)
        except Exception:  # a exceção pode citar a URL, que carrega o segredo
            self.stdout.write("alerta: falha inesperada ao avisar")
        else:
            # Alertas e notas são envios separados: um pode sair e o outro não.
            if outcome.failed:
                self.stdout.write("alerta: o webhook não aceitou o aviso; tenta na próxima volta")
            if outcome.notes_failed:
                self.stdout.write(
                    "alerta: o webhook não aceitou a nota de coluna nova; tenta na próxima volta"
                )
            elif outcome.sent:
                self.stdout.write(f"alerta: {outcome.sent} aviso(s) enviado(s)")
        self._send_backup_alert(sender)

    def _send_backup_alert(self, sender):
        """Aviso do backup parado (Sessão 270): em separado, para um não derrubar o outro."""
        path = settings.BACKUP_HEARTBEAT_PATH
        if not path:
            return
        try:
            outcome = backup_alert.send_pending(path, timezone.now(), sender)
        except Exception as error:  # a mensagem pode citar a URL; só a classe sai (sem segredo)
            self.stdout.write(
                f"alerta do backup: falha inesperada ao avisar ({type(error).__name__})"
            )
            return
        if outcome.failed:
            self.stdout.write(
                "alerta do backup: o webhook não aceitou o aviso; tenta na próxima volta"
            )
        elif outcome.sent:
            self.stdout.write("alerta do backup: aviso enviado")
