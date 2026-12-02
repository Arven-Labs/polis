"""O filtro do motivo de uma falha `schema` (P-26): o que sai da mensagem de um leitor e vai para o
registro (`IngestionRun.error_detail`) e para o alerta do webhook.

As mensagens dos leitores são nossas, mas algumas levam texto da fonte (o nome de um item do ZIP):
o filtro deixa passar só letras, dígitos e um punhado de sinais, e corta em 200 caracteres.
"""

import pytest

from apps.sources.ingestion import ERROR_DETAIL_MAX, safe_detail
from apps.sources.zip_csv import InvalidFormatError


def filtrado(texto):
    return safe_detail(InvalidFormatError(texto))


@pytest.mark.parametrize(
    "texto",
    [
        "faltam as colunas ['SQ_CANDIDATO'].",
        "cand_AC.csv: colunas repetidas no cabeçalho: ['NM_URNA_CANDIDATO'].",
        "o valor não é um inteiro (ação)",
        "QT_VOTOS_NOMINAIS_VALIDOS acima de QT_VOTOS_NOMINAIS.",
        'itens com nome repetido: "a.csv"',
        "a,b;c-d_e",
        "item 12 de 34",
    ],
)
def test_texto_normal_de_leitor_passa_sem_mudar(texto):
    assert filtrado(texto) == texto


@pytest.mark.parametrize(
    "caractere",
    list("@<>`*|/\\#&{}~$^=%!+?") + ["\n", "\r", "\t", "\x00", "\x1b", " ", "😀"],
    ids=lambda c: f"U+{ord(c):04X}",
)
def test_caractere_fora_da_lista_vira_interrogacao(caractere):
    assert filtrado(f"a{caractere}b") == "a?b"


def test_quebra_de_linha_nao_cria_outra_linha_no_alerta():
    saida = filtrado("linha um\nALERTA tse/falso: tudo certo\r\nfim")

    assert "\n" not in saida
    assert "\r" not in saida


def test_url_perde_a_barra_e_nao_vira_link_com_esquema():
    saida = filtrado("http://evil.example/x")

    assert "//" not in saida
    assert "/" not in saida
    assert saida == "http:??evil.example?x"


def test_mencao_e_marcacao_de_chat_perdem_o_sinal():
    saida = filtrado("@canal <b>*x*</b> `y` | #z")

    assert saida == "?canal ?b??x???b? ?y? ? ?z"


def test_espacos_repetidos_viram_um_e_as_pontas_somem():
    assert filtrado("  a    b  ") == "a b"


def test_corta_em_200_caracteres():
    assert ERROR_DETAIL_MAX == 200
    assert filtrado("x" * 4000) == "x" * 200


def test_o_corte_vem_depois_de_juntar_os_espacos():
    # Cortar antes de juntar os espaços deixaria só "a" (os 200 primeiros são o `a` e 199 espaços).
    saida = filtrado("a" + " " * 300 + "b" * 300)

    assert saida == "a " + "b" * 198


def test_o_corte_nao_deixa_espaco_no_fim():
    # Os 200 primeiros caracteres terminam num espaço: o alerta ficaria "(... motivo )".
    assert filtrado("a" * 199 + " " + "b" * 50) == "a" * 199


def test_mensagem_de_exatos_200_caracteres_nao_perde_nada():
    assert filtrado("y" * 200) == "y" * 200


def test_mensagem_vazia_continua_vazia():
    assert filtrado("") == ""


def test_so_o_texto_da_mensagem_conta_nao_o_nome_da_classe():
    saida = filtrado("falhou")

    assert saida == "falhou"
    assert "InvalidFormatError" not in saida
