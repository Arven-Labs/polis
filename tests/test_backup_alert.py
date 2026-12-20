"""Aviso do backup parado (Etapa 0; ADR 0025, atualização da Sessão 270).

O laço do serviço `backup` renova um arquivo de batimento só quando o backup termina com sucesso, e
o agendador o lê. Passadas 26 h sem renovar (o mesmo critério do healthcheck do `backup`) sai um
aviso pelo mesmo webhook das fontes; com o arquivo inacessível (ausente, pasta, link, data no
futuro) sai outro, que só diz que não deu para confirmar a idade. Por MUDANÇA de situação, lembrete
a cada 24 h, recuperação quando o batimento volta a estar em dia, e o estado só é gravado depois de
o envio dar certo. Sem rede: o `sender` é falso. Sem backup real: o batimento é um arquivo de teste.
"""

import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from apps.sources import backup_alert
from apps.sources.models import BackupAlertState

RAIZ = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
ALERTA = "ALERTA backup: nenhum backup bem-sucedido há mais de 26 h. Veja `dc logs backup`."
LEMBRETE = "LEMBRETE backup: nenhum backup bem-sucedido há mais de 26 h. Veja `dc logs backup`."
_SEM_IDADE = (
    "não consegui confirmar a idade do batimento do backup "
    "(ausente, inacessível ou com data inválida). Veja `dc logs backup`."
)
ILEGIVEL = f"ALERTA backup: {_SEM_IDADE}"
LEMBRETE_ILEGIVEL = f"LEMBRETE backup: {_SEM_IDADE}"
RECUPERADO = "RECUPERADO backup: o batimento do backup voltou a estar em dia"


class FakeSender:
    def __init__(self, falha=False):
        self.textos = []
        self.falha = falha

    def __call__(self, texto):
        from apps.sources.webhook import WebhookError

        self.textos.append(texto)
        if self.falha:
            raise WebhookError("Falha de rede.")


class Batimento(Path):
    """O arquivo de batimento, com a idade ajustável (relativa a `NOW`)."""

    def com_idade(self, delta):
        self.touch()
        carimbo = (NOW - delta).timestamp()
        os.utime(self, (carimbo, carimbo))
        return self


@pytest.fixture
def batimento(tmp_path):
    return Batimento(tmp_path / "ultimo")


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
    # `find` já diz "velho" (o healthcheck muda de estado na checagem seguinte, a cada 5 min).
    batimento.com_idade(timedelta(hours=26))
    sender = FakeSender()

    backup_alert.send_pending(batimento, NOW, sender)

    assert sender.textos == [ALERTA]


@pytest.mark.django_db
def test_arquivo_ausente_avisa_em_vez_de_ficar_calado(tmp_path):
    sender = FakeSender()

    backup_alert.send_pending(tmp_path / "nao-existe", NOW, sender)

    assert sender.textos == [ILEGIVEL]


@pytest.mark.django_db
@pytest.mark.parametrize("tipo", ["pasta", "fifo", "link"])
def test_o_que_nao_e_arquivo_comum_avisa_mesmo_com_a_data_em_dia(tmp_path, tipo):
    # A data é fixada em 1 h atrás (a de um batimento válido, ver o teste do arquivo comum de 1 h):
    # só o TIPO distingue. Sem fixá-la, a pasta nasce com a data real da execução, que é depois
    # de `NOW`, e a checagem de data do futuro a recusaria por outro motivo.
    caminho = tmp_path / "ultimo"
    if tipo == "pasta":
        caminho.mkdir()
    elif tipo == "fifo":
        os.mkfifo(caminho)
    else:
        alvo = Batimento(tmp_path / "alvo").com_idade(timedelta(hours=1))
        caminho.symlink_to(alvo)
    carimbo = (NOW - timedelta(hours=1)).timestamp()
    os.utime(caminho, (carimbo, carimbo), follow_symlinks=False)
    sender = FakeSender()

    backup_alert.send_pending(caminho, NOW, sender)

    assert sender.textos == [ILEGIVEL]


@pytest.mark.django_db
def test_link_simbolico_para_um_arquivo_novo_avisa_como_o_healthcheck_nao_o_seguiria(tmp_path):
    # `find` sem -L olha o próprio link; seguir o link deixaria forjar "em dia" (apontar para
    # um arquivo do agendador renovado a cada minuto).
    alvo = Batimento(tmp_path / "alvo").com_idade(timedelta(0))
    link = tmp_path / "ultimo"
    link.symlink_to(alvo)
    sender = FakeSender()

    backup_alert.send_pending(link, NOW, sender)

    assert sender.textos == [ILEGIVEL]


@pytest.mark.django_db
def test_link_simbolico_quebrado_avisa(tmp_path):
    link = tmp_path / "ultimo"
    link.symlink_to(tmp_path / "sumiu")
    sender = FakeSender()

    backup_alert.send_pending(link, NOW, sender)

    assert sender.textos == [ILEGIVEL]


@pytest.mark.django_db
@pytest.mark.skipif(os.geteuid() == 0, reason="root ignora a permissão da pasta")
def test_pasta_sem_permissao_de_busca_avisa_como_ilegivel(tmp_path):
    pasta = tmp_path / "fechada"
    pasta.mkdir()
    alvo = Batimento(pasta / "ultimo").com_idade(timedelta(0))
    pasta.chmod(0)
    sender = FakeSender()
    try:
        backup_alert.send_pending(alvo, NOW, sender)
    finally:
        pasta.chmod(0o700)

    assert sender.textos == [ILEGIVEL]


@pytest.mark.django_db
def test_batimento_no_futuro_por_mais_de_5_minutos_avisa_como_ilegivel(batimento):
    batimento.com_idade(-timedelta(hours=1))
    sender = FakeSender()

    backup_alert.send_pending(batimento, NOW, sender)

    assert sender.textos == [ILEGIVEL]


@pytest.mark.django_db
def test_batimento_no_futuro_por_ate_5_minutos_vale_como_em_dia(batimento):
    batimento.com_idade(-timedelta(minutes=5))
    sender = FakeSender()

    backup_alert.send_pending(batimento, NOW, sender)

    assert sender.textos == []


@pytest.mark.django_db
def test_batimento_no_futuro_por_5_minutos_e_1_segundo_avisa(batimento):
    batimento.com_idade(-timedelta(minutes=5, seconds=1))
    sender = FakeSender()

    backup_alert.send_pending(batimento, NOW, sender)

    assert sender.textos == [ILEGIVEL]


@pytest.mark.django_db
@pytest.mark.parametrize("mtime", [1e15, 1e20], ids=["ValueError", "OverflowError"])
def test_data_fora_da_faixa_do_datetime_avisa_em_vez_de_dar_erro(batimento, monkeypatch, mtime):
    batimento.com_idade(timedelta(0))
    real = os.lstat

    def com_data_absurda(caminho, *args, **kwargs):
        # ext4 não grava essa data (limita o tempo), então a premissa é montada: o `lstat` devolve
        # um arquivo comum com mtime fora de 1..9999, como um sistema de arquivos de 64 bits.
        # Só o caminho do batimento é desviado; qualquer outro `lstat` do processo segue real.
        if os.fspath(caminho) != os.fspath(batimento):
            return real(caminho, *args, **kwargs)
        return SimpleNamespace(st_mode=real(caminho).st_mode, st_mtime=mtime)

    monkeypatch.setattr(backup_alert.os, "lstat", com_data_absurda)
    sender = FakeSender()

    backup_alert.send_pending(batimento, NOW, sender)

    assert sender.textos == [ILEGIVEL]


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


@pytest.mark.django_db
def test_de_parado_por_idade_para_ilegivel_avisa_na_hora_mesmo_com_aviso_recente(batimento):
    batimento.com_idade(timedelta(hours=27))
    sender = FakeSender()
    backup_alert.send_pending(batimento, NOW, sender)
    batimento.unlink()

    backup_alert.send_pending(batimento, NOW + timedelta(minutes=1), sender)

    assert sender.textos == [ALERTA, ILEGIVEL]


@pytest.mark.django_db
def test_lembrete_do_ilegivel_leva_o_texto_do_ilegivel(batimento):
    sender = FakeSender()
    backup_alert.send_pending(batimento, NOW, sender)

    backup_alert.send_pending(batimento, NOW + timedelta(hours=24), sender)

    assert sender.textos == [ILEGIVEL, LEMBRETE_ILEGIVEL]


@pytest.mark.django_db
def test_arquivo_criado_na_subida_do_laco_fecha_o_aviso_do_ausente(batimento):
    # O laço do backup cria o arquivo ausente SEM backup nenhum (`backup-laco.sh`): por isso a
    # recuperação diz "o batimento voltou a estar em dia", não "um backup terminou".
    sender = FakeSender()
    backup_alert.send_pending(batimento, NOW, sender)
    batimento.com_idade(timedelta(0))

    backup_alert.send_pending(batimento, NOW + timedelta(minutes=1), sender)

    assert sender.textos == [ILEGIVEL, RECUPERADO]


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

    assert sender.textos == [ILEGIVEL]  # premissa: o aviso saiu (senão a negativa é vazia)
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
    # Dentro do ponto de montagem do volume: um caminho fora dele não seria compartilhado.
    assert arquivo_do_agendador.startswith("/batimento/")


def test_o_volume_do_batimento_e_gravavel_no_backup_e_so_leitura_no_agendador():
    backup = _servico("backup")
    agendador = _servico("agendador")

    assert re.search(r"^\s+- batimento:/batimento$", backup, re.MULTILINE)
    assert re.search(r"^\s+- batimento:/batimento:ro$", agendador, re.MULTILINE)
    texto = (RAIZ / "compose.prod.yaml").read_text(encoding="utf-8")
    assert re.search(r"^volumes:\n(?:  [^\n]*\n)*  batimento:\n", texto, re.MULTILINE)
