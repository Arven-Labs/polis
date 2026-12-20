"""Aviso do backup parado (Etapa 0; ADR 0025, atualização da Sessão 270).

O laço do serviço `backup` renova um arquivo de batimento só quando o backup termina com sucesso, e
o agendador o lê. Passadas 26 h sem renovar (o mesmo critério do healthcheck do `backup`), ou com o
arquivo ausente ou ilegível, sai um aviso pelo mesmo webhook das fontes: por MUDANÇA de situação,
lembrete a cada 24 h, recuperação quando um backup novo termina, e o estado só é gravado depois de o
envio dar certo. Sem rede: o `sender` é falso. Sem backup real: o batimento é um arquivo de teste.
"""

import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apps.sources import backup_alert
from apps.sources.models import BackupAlertState

RAIZ = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
ALERTA = "ALERTA backup: nenhum backup bem-sucedido há mais de 26 h. Veja `dc logs backup`."
LEMBRETE = "LEMBRETE backup: nenhum backup bem-sucedido há mais de 26 h. Veja `dc logs backup`."
RECUPERADO = "RECUPERADO backup: um backup terminou com sucesso"


class FakeSender:
    def __init__(self, falha=False):
        self.textos = []
        self.falha = falha

    def __call__(self, texto):
        from apps.sources.webhook import WebhookError

        self.textos.append(texto)
        if self.falha:
            raise WebhookError("Falha de rede.")


@pytest.fixture
def batimento(tmp_path):
    """O arquivo de batimento, com a idade ajustável (relativa a `NOW`)."""
    caminho = tmp_path / "ultimo"

    def com_idade(delta):
        caminho.touch()
        carimbo = (NOW - delta).timestamp()
        os.utime(caminho, (carimbo, carimbo))
        return caminho

    caminho.com_idade = com_idade
    return caminho


def _estado():
    return BackupAlertState.objects.get(pk=1)


# --- O que conta como parado ----------------------------------------------------------------------


@pytest.mark.django_db
def test_batimento_de_27_horas_avisa_uma_vez_com_o_texto_exato(batimento):
    batimento.com_idade(timedelta(hours=27))
    sender = FakeSender()

    resultado = backup_alert.send_pending(batimento, NOW, sender)

    assert sender.textos == [ALERTA]
    assert resultado.sent == 1
    assert resultado.failed is False


@pytest.mark.django_db
def test_batimento_de_25_horas_e_59_minutos_nao_avisa(batimento):
    batimento.com_idade(timedelta(hours=25, minutes=59))
    sender = FakeSender()

    backup_alert.send_pending(batimento, NOW, sender)

    assert sender.textos == []


@pytest.mark.django_db
def test_batimento_de_exatas_26_horas_avisa_como_o_healthcheck_do_backup(batimento):
    # `find -mmin -1560` (o healthcheck) só vale para menos de 1560 min: com 26 h exatas o
    # contêiner já está `unhealthy`, então o aviso sai no mesmo instante.
    batimento.com_idade(timedelta(hours=26))
    sender = FakeSender()

    backup_alert.send_pending(batimento, NOW, sender)

    assert sender.textos == [ALERTA]


@pytest.mark.django_db
def test_arquivo_ausente_avisa_em_vez_de_ficar_calado(tmp_path):
    sender = FakeSender()

    backup_alert.send_pending(tmp_path / "nao-existe", NOW, sender)

    assert sender.textos == [ALERTA]


@pytest.mark.django_db
def test_diretorio_no_lugar_do_arquivo_avisa(tmp_path):
    pasta = tmp_path / "ultimo"
    pasta.mkdir()
    sender = FakeSender()

    backup_alert.send_pending(pasta, NOW, sender)

    assert sender.textos == [ALERTA]


@pytest.mark.django_db
def test_batimento_de_1_hora_nao_avisa_e_nao_grava_estado(batimento):
    batimento.com_idade(timedelta(hours=1))
    sender = FakeSender()

    backup_alert.send_pending(batimento, NOW, sender)

    assert sender.textos == []
    assert not BackupAlertState.objects.exists()


# --- Por mudança, não por condição ---


@pytest.mark.django_db
def test_na_volta_seguinte_nao_repete_o_aviso(batimento):
    batimento.com_idade(timedelta(hours=27))
    sender = FakeSender()
    backup_alert.send_pending(batimento, NOW, sender)

    resultado = backup_alert.send_pending(batimento, NOW + timedelta(minutes=1), sender)

    assert sender.textos == [ALERTA]
    assert resultado.sent == 0


@pytest.mark.django_db
def test_depois_de_24_horas_manda_o_lembrete_e_renova_a_data(batimento):
    batimento.com_idade(timedelta(hours=27))
    sender = FakeSender()
    backup_alert.send_pending(batimento, NOW, sender)
    depois = NOW + timedelta(hours=24)

    backup_alert.send_pending(batimento, depois, sender)

    assert sender.textos == [ALERTA, LEMBRETE]
    assert _estado().last_alert_at == depois


@pytest.mark.django_db
def test_com_23_horas_e_59_minutos_ainda_nao_manda_lembrete(batimento):
    batimento.com_idade(timedelta(hours=27))
    sender = FakeSender()
    backup_alert.send_pending(batimento, NOW, sender)

    backup_alert.send_pending(batimento, NOW + timedelta(hours=23, minutes=59), sender)

    assert sender.textos == [ALERTA]


@pytest.mark.django_db
def test_backup_novo_avisa_a_recuperacao_uma_vez_e_fecha_o_aviso(batimento):
    batimento.com_idade(timedelta(hours=27))
    sender = FakeSender()
    backup_alert.send_pending(batimento, NOW, sender)
    assert _estado().last_alert_situation != ""  # premissa: havia um aviso aberto
    batimento.com_idade(timedelta(0))
    depois = NOW + timedelta(minutes=1)

    backup_alert.send_pending(batimento, depois, sender)
    backup_alert.send_pending(batimento, depois + timedelta(minutes=1), sender)

    assert sender.textos == [ALERTA, RECUPERADO]
    assert _estado().last_alert_situation == ""


@pytest.mark.django_db
def test_depois_de_recuperar_um_novo_atraso_avisa_de_novo(batimento):
    batimento.com_idade(timedelta(hours=27))
    sender = FakeSender()
    backup_alert.send_pending(batimento, NOW, sender)
    batimento.com_idade(timedelta(0))
    backup_alert.send_pending(batimento, NOW + timedelta(minutes=1), sender)
    mais_tarde = NOW + timedelta(hours=40)

    backup_alert.send_pending(batimento, mais_tarde, sender)

    assert sender.textos == [ALERTA, RECUPERADO, ALERTA]


# --- Webhook fora do ar ---


@pytest.mark.django_db
def test_envio_que_falha_nao_grava_o_estado_e_tenta_de_novo_na_volta_seguinte(batimento):
    batimento.com_idade(timedelta(hours=27))
    falho = FakeSender(falha=True)

    resultado = backup_alert.send_pending(batimento, NOW, falho)

    assert resultado.failed is True
    assert resultado.sent == 0
    assert not BackupAlertState.objects.exists()
    bom = FakeSender()
    backup_alert.send_pending(batimento, NOW + timedelta(minutes=1), bom)
    assert bom.textos == [ALERTA]


@pytest.mark.django_db
def test_recuperacao_que_falha_no_envio_mantem_o_aviso_aberto(batimento):
    batimento.com_idade(timedelta(hours=27))
    backup_alert.send_pending(batimento, NOW, FakeSender())
    batimento.com_idade(timedelta(0))

    backup_alert.send_pending(batimento, NOW + timedelta(minutes=1), FakeSender(falha=True))

    assert _estado().last_alert_situation != ""


# --- O texto nunca leva o caminho nem a URL ---


@pytest.mark.django_db
def test_o_texto_nunca_leva_o_caminho_do_arquivo(tmp_path):
    caminho = tmp_path / "pasta-com-segredo" / "ultimo"
    sender = FakeSender()

    backup_alert.send_pending(caminho, NOW, sender)

    assert "pasta-com-segredo" not in " ".join(sender.textos)


# --- Os 26 h do Compose e os do Python são o mesmo valor ---


def _servico(nome):
    """O trecho do `compose.prod.yaml` de um serviço (do nome ao próximo serviço)."""
    texto = (RAIZ / "compose.prod.yaml").read_text(encoding="utf-8")
    inicio = texto.index(f"\n  {nome}:\n") + 1
    proximo = re.search(r"\n(?:  [a-z][a-z_-]*:|[a-z]+:)\n", texto[inicio + len(nome) + 4 :])
    fim = inicio + len(nome) + 4 + proximo.start() if proximo else len(texto)
    return texto[inicio:fim]


def test_o_healthcheck_do_backup_usa_o_mesmo_limite_do_aviso():
    achados = re.findall(r"find (\S+) -mmin -(\d+)", _servico("backup"))

    assert len(achados) == 1, achados
    _arquivo, minutos = achados[0]
    assert int(minutos) == backup_alert.STALE_AFTER.total_seconds() / 60


def test_o_healthcheck_e_o_laco_do_backup_usam_o_arquivo_que_o_agendador_le():
    backup = _servico("backup")
    agendador = _servico("agendador")

    arquivo_do_healthcheck = re.search(r"find (\S+) -mmin", backup).group(1)
    arquivo_do_laco = re.search(r"BACKUP_BATIMENTO: (\S+)", backup).group(1)
    arquivo_do_agendador = re.search(r"BACKUP_BATIMENTO: (\S+)", agendador).group(1)

    assert arquivo_do_healthcheck == arquivo_do_laco == arquivo_do_agendador


def test_o_volume_do_batimento_e_gravavel_no_backup_e_so_leitura_no_agendador():
    backup = _servico("backup")
    agendador = _servico("agendador")

    assert re.search(r"^\s+- batimento:/batimento$", backup, re.MULTILINE)
    assert re.search(r"^\s+- batimento:/batimento:ro$", agendador, re.MULTILINE)
    texto = (RAIZ / "compose.prod.yaml").read_text(encoding="utf-8")
    assert re.search(r"^volumes:\n(?:  \S+:\n)*  batimento:\n", texto, re.MULTILINE)
