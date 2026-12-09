"""O filtro do motivo de uma falha `schema` (P-26): o que sai da mensagem de um leitor e vai para o
registro (`IngestionRun.error_detail`) e para o alerta do webhook.

As mensagens dos leitores são nossas, mas algumas levam texto da fonte (o nome de um item do ZIP):
o filtro deixa passar só letras, dígitos e um punhado de sinais, e corta em 200 caracteres.
"""

import tracemalloc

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


# Custo (P-26, Sessão 189): o filtro não pode varrer a mensagem inteira para entregar 200 letras.
# A Sessão 182 mediu uma mensagem de 32,8 milhões de caracteres (ZIP hostil dentro do teto de
# download) levando ~1,1 s e ~430 MiB de pico no `safe_detail`.

_PONTUACAO = " .,:;()_-[]'\""


def corpo_antigo(texto):
    """Cópia do corpo de `safe_detail` antes do P-26: a referência de equivalência."""
    text = "".join(c if c.isalnum() or c in _PONTUACAO else "?" for c in texto)
    return " ".join(text.split())[:ERROR_DETAIL_MAX].rstrip()


def test_mensagem_enorme_nao_estoura_a_memoria():
    mensagem = "x" * 5_000_000
    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        saida = safe_detail(InvalidFormatError(mensagem))
        pico = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    print(f"pico do safe_detail com 5.000.000 caracteres: {pico / 2**20:.1f} MiB")
    assert saida == "x" * 200
    assert pico < 20 * 2**20


CASOS_DE_EQUIVALENCIA = {
    "300 espaços entre duas letras": "a" + " " * 300 + "b" * 300,
    "10.000 espaços no começo": " " * 10_000 + "abc " * 100,
    "mil espaços no meio e depois 300": "a" + " " * 1000 + "b" * 300,
    "exatos 800 caracteres": "y" * 800,
    "799 caracteres": "y" * 799,
    "801 caracteres": "y" * 801,
    "4.000 letras": "x" * 4000,
    "só espaços": " " * 5000,
    "palavras de uma letra": "a " * 3000,
    "espaços e caracteres trocados": "a ? " * 1000 + "@<>" * 500,
    "espaço na posição 800": "a" * 799 + " " + "b" * 400,
    "espaço na posição 200": "a" * 199 + " " + "b" * 900,
    "nome repetido, como o leitor monta": f"itens com nome repetido: {['n' * 64 + '.csv'] * 40!r}",
    "espaço sem quebra perto do corte": "a\xa0" * 500,
    "marca combinante depois de 799 espaços": " " * 799 + "́" + "b" * 300,
    "tabulação e quebra de linha": "a\tb\n" * 400,
    "emoji e espaço largo": "a 😀" * 400,
    "vazio": "",
}


def test_a_saida_continua_igual_a_do_corpo_antigo():
    # Caracterização: passa também sobre o código de antes do P-26.
    diferentes = [
        f"{nome}: {saida!r:.60} != {esperado!r:.60}"
        for nome, texto in CASOS_DE_EQUIVALENCIA.items()
        if (saida := filtrado(texto)) != (esperado := corpo_antigo(texto))
    ]

    assert diferentes == []
