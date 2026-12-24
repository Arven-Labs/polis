"""Leitura de uma linha do bruto do TSE (`apps/elections/tse.py`), sem banco.

Parsing de dado externo é código crítico (AGENTS §3, Etapa D): além dos casos de borda há um
fuzz com semente fixa. Todos os dados são sintéticos. A mensagem de erro só pode citar o NOME da
coluna, nunca o valor (a exceção de um parser costuma citar a linha, onde há dado pessoal).
"""

import random
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError
from django.urls import Resolver404, resolve

from apps.elections.models import Candidacy, Election, Person
from apps.sources.catalog import DATASETS

COLUNAS_DA_ALLOWLIST = DATASETS[0]["allowed_columns"]

LINHA_BASE = {
    "DT_GERACAO": "08/11/2026",
    "HH_GERACAO": "20:00:00",
    "ANO_ELEICAO": "2026",
    "CD_TIPO_ELEICAO": "2",
    "NM_TIPO_ELEICAO": "Eleição Ordinária",
    "NR_TURNO": "1",
    "CD_ELEICAO": "6259",
    "DS_ELEICAO": "Eleições Gerais Estaduais 2026",
    "DT_ELEICAO": "04/10/2026",
    "TP_ABRANGENCIA": "ESTADUAL",
    "SG_UF": "SP",
    "SG_UE": "SP",
    "NM_UE": "SÃO PAULO",
    "CD_CARGO": "6",
    "DS_CARGO": "DEPUTADO FEDERAL",
    "SQ_CANDIDATO": "1000000001",
    "NR_CANDIDATO": "12345",
    "NM_CANDIDATO": "Fulano de Tal",
    "NM_URNA_CANDIDATO": "Fulano da Urna",
    "NM_SOCIAL_CANDIDATO": "#NULO",
    "CD_SITUACAO_CANDIDATURA": "-3",
    "DS_SITUACAO_CANDIDATURA": "#NE",
    "TP_AGREMIACAO": "PARTIDO ISOLADO",
    "NR_PARTIDO": "12",
    "SG_PARTIDO": "XYZ",
    "NM_PARTIDO": "Partido de Teste",
    "NR_FEDERACAO": "-1",
    "NM_FEDERACAO": "#NULO",
    "SG_FEDERACAO": "#NULO",
    "DS_COMPOSICAO_FEDERACAO": "#NULO",
    "SQ_COLIGACAO": "1",
    "NM_COLIGACAO": "PARTIDO ISOLADO",
    "DS_COMPOSICAO_COLIGACAO": "Partido de Teste",
    "SG_UF_NASCIMENTO": "SP",
    "DT_NASCIMENTO": "01/02/1980",
    "CD_SIT_TOT_TURNO": "-1",
    "DS_SIT_TOT_TURNO": "#NULO",
}

OBRIGATORIAS = [
    "DT_GERACAO",
    "HH_GERACAO",
    "ANO_ELEICAO",
    "CD_TIPO_ELEICAO",
    "NM_TIPO_ELEICAO",
    "NR_TURNO",
    "CD_ELEICAO",
    "DS_ELEICAO",
    "DT_ELEICAO",
    "TP_ABRANGENCIA",
    "SG_UF",
    "SG_UE",
    "NM_UE",
    "CD_CARGO",
    "DS_CARGO",
    "SQ_CANDIDATO",
    "NR_CANDIDATO",
    "NM_CANDIDATO",
    "NM_URNA_CANDIDATO",
    "NR_PARTIDO",
    "SG_PARTIDO",
    "NM_PARTIDO",
]

MARCADORES = ["#NULO", "#NULO#", "#NE", "#NE#", "-1", "-3", "-4", "NÃO DIVULGÁVEL", "", "   "]


def linha(**mudancas):
    return {**LINHA_BASE, **mudancas}


def test_a_linha_base_cobre_exatamente_a_allowlist_do_catalogo():
    assert set(LINHA_BASE) == set(COLUNAS_DA_ALLOWLIST)


def test_linha_valida_vira_campos_tipados(tse):
    resultado = tse.parse_row(LINHA_BASE)
    assert resultado.election == {
        "tse_code": 6259,
        "round": 1,
        "year": 2026,
        "kind_code": 2,
        "kind_name": "Eleição Ordinária",
        "description": "Eleições Gerais Estaduais 2026",
        "date": date(2026, 10, 4),
    }
    assert resultado.person == {
        "cycle_year": 2026,
        "tse_candidate_id": 1000000001,
        "public_name": "Fulano da Urna",
        "social_name": "",
        "civil_name": "Fulano de Tal",
        "birth_date": date(1980, 2, 1),
        "birth_state": "SP",
    }
    assert resultado.candidacy["ballot_number"] == 12345
    assert resultado.candidacy["office_code"] == 6
    assert resultado.candidacy["state"] == "SP"
    assert resultado.candidacy["party_acronym"] == "XYZ"
    assert resultado.candidacy["coalition_name"] == "PARTIDO ISOLADO"


def test_data_e_hora_de_geracao_viram_um_instante_em_horario_de_brasilia(tse):
    resultado = tse.parse_row(LINHA_BASE)
    esperado = datetime(2026, 11, 8, 20, 0, 0, tzinfo=ZoneInfo("America/Sao_Paulo"))
    assert resultado.candidacy["source_generated_at"] == esperado


@pytest.mark.parametrize("marcador", MARCADORES)
def test_marcadores_do_tse_nos_campos_opcionais_viram_ausentes(tse, marcador):
    resultado = tse.parse_row(
        linha(
            NM_SOCIAL_CANDIDATO=marcador,
            CD_SITUACAO_CANDIDATURA=marcador,
            DS_SITUACAO_CANDIDATURA=marcador,
            SG_FEDERACAO=marcador,
            NM_FEDERACAO=marcador,
            NM_COLIGACAO=marcador,
            DS_COMPOSICAO_COLIGACAO=marcador,
            CD_SIT_TOT_TURNO=marcador,
            DS_SIT_TOT_TURNO=marcador,
        )
    )
    assert resultado.person["social_name"] == ""
    assert resultado.candidacy["status_code"] is None
    assert resultado.candidacy["status_name"] == ""
    assert resultado.candidacy["federation_acronym"] == ""
    assert resultado.candidacy["federation_name"] == ""
    assert resultado.candidacy["coalition_name"] == ""
    assert resultado.candidacy["coalition_composition"] == ""
    assert resultado.candidacy["result_code"] is None
    assert resultado.candidacy["result_name"] == ""


def test_codigos_reais_de_situacao_e_resultado_sao_preservados(tse):
    resultado = tse.parse_row(
        linha(
            CD_SITUACAO_CANDIDATURA="2",
            DS_SITUACAO_CANDIDATURA="DEFERIDO",
            CD_SIT_TOT_TURNO="1",
            DS_SIT_TOT_TURNO="ELEITO",
        )
    )
    assert resultado.candidacy["status_code"] == 2
    assert resultado.candidacy["status_name"] == "DEFERIDO"
    assert resultado.candidacy["result_code"] == 1
    assert resultado.candidacy["result_name"] == "ELEITO"


def test_nome_social_e_guardado_no_campo_interno_e_nunca_vira_nome_publico(tse):
    resultado = tse.parse_row(linha(NM_SOCIAL_CANDIDATO="Nome Social de Teste"))
    assert resultado.person["social_name"] == "Nome Social de Teste"
    assert resultado.person["public_name"] == "Fulano da Urna"


def test_nome_social_nao_divulgavel_nao_e_guardado(tse):
    resultado = tse.parse_row(linha(NM_SOCIAL_CANDIDATO="NÃO DIVULGÁVEL"))
    assert resultado.person["social_name"] == ""


@pytest.mark.parametrize(
    "marcador", ["#NULO", "#NE", "", "   ", "Não divulgável", "NÃO DIVULGÁVEL"]
)
def test_marcadores_do_tse_na_data_e_na_uf_de_nascimento_viram_ausentes(tse, marcador):
    resultado = tse.parse_row(linha(DT_NASCIMENTO=marcador, SG_UF_NASCIMENTO=marcador))
    assert resultado.person["birth_date"] is None
    assert resultado.person["birth_state"] == ""


def test_uf_fora_das_27_e_ano_extremo_sao_aceitos_como_formato(tse):
    # Decisão de formato (docstring de `_optional_uf`/`_optional_date`): a UF não é conferida
    # contra as 27 (o TSE usa BR em outras colunas) e a data não tem faixa de ano.
    resultado = tse.parse_row(linha(SG_UF_NASCIMENTO="ZZ", DT_NASCIMENTO="01/01/0001"))
    assert resultado.person["birth_state"] == "ZZ"
    assert resultado.person["birth_date"] == date(1, 1, 1)


def test_data_e_uf_de_nascimento_reais_sao_guardadas(tse):
    resultado = tse.parse_row(linha(DT_NASCIMENTO="29/02/1984", SG_UF_NASCIMENTO="RJ"))
    assert resultado.person["birth_date"] == date(1984, 2, 29)
    assert resultado.person["birth_state"] == "RJ"


def test_uf_de_nascimento_com_espacos_nas_pontas_e_aceita(tse):
    assert tse.parse_row(linha(SG_UF_NASCIMENTO="  SP  ")).person["birth_state"] == "SP"


@pytest.mark.parametrize("uf", ["sp", "SPX", "S1", "SÃO", "S P", "SPX "])
def test_uf_de_nascimento_fora_do_formato_e_recusada(tse, uf):
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(SG_UF_NASCIMENTO=uf))
    assert erro.value.column == "SG_UF_NASCIMENTO"


@pytest.mark.parametrize("data", ["31/02/1980", "1980-02-01", "1/2/1980", "abc", "01/02/80"])
def test_data_de_nascimento_invalida_e_recusada(tse, data):
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(DT_NASCIMENTO=data))
    assert erro.value.column == "DT_NASCIMENTO"


def test_nome_civil_acima_do_tamanho_do_campo_e_recusado(tse):
    limite = Person._meta.get_field("civil_name").max_length
    assert len(tse.parse_row(linha(NM_CANDIDATO="a" * limite)).person["civil_name"]) == limite
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(NM_CANDIDATO="a" * (limite + 1)))
    assert erro.value.column == "NM_CANDIDATO"


def test_nome_civil_com_controle_e_recusado_e_o_erro_nao_cita_o_valor(tse):
    valor = "Ana\x00Civil"
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(NM_CANDIDATO=valor))
    assert erro.value.column == "NM_CANDIDATO"
    assert "Ana" not in str(erro.value) and "Civil" not in str(erro.value)


@pytest.mark.parametrize("coluna", OBRIGATORIAS)
@pytest.mark.parametrize("marcador", ["#NULO", "#NE", "-1", "NÃO DIVULGÁVEL", ""])
def test_marcador_num_campo_obrigatorio_e_recusado(tse, coluna, marcador):
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(**{coluna: marcador}))
    assert erro.value.column == coluna


@pytest.mark.parametrize("coluna", OBRIGATORIAS)
def test_coluna_obrigatoria_ausente_e_recusada(tse, coluna):
    valores = {k: v for k, v in LINHA_BASE.items() if k != coluna}
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(valores)
    assert erro.value.column == coluna


@pytest.mark.parametrize("valor", [None, 7, 1.5, ["a"], {"a": 1}, True])
def test_valor_que_nao_e_texto_e_recusado(tse, valor):
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(NM_URNA_CANDIDATO=valor))
    assert erro.value.column == "NM_URNA_CANDIDATO"


@pytest.mark.parametrize(
    "numero",
    [
        "12a",
        "1_0",  # `int("1_0")` do Python aceita sublinhado
        "١٢٣",  # dígitos arábico-índicos: `str.isdigit()` aceitaria
        "²",
        "-5",
        "+7",
        "1.5",
        "0x10",
        " 7 8",
        "9" * 30,
        "99999999999",  # estoura o inteiro de 32 bits do número de urna
    ],
)
def test_numero_invalido_ou_fora_da_faixa_e_recusado(tse, numero):
    for coluna in ("NR_CANDIDATO", "CD_CARGO", "NR_PARTIDO", "NR_TURNO", "CD_ELEICAO"):
        with pytest.raises(tse.RowError) as erro:
            tse.parse_row(linha(**{coluna: numero}))
        assert erro.value.column == coluna


@pytest.mark.parametrize("sq", ["0", "00", "000", "0000000000000000"])
def test_sq_candidato_zero_e_recusado_porque_a_rota_do_perfil_nao_o_casa(tse, sq):
    # A rota `pessoas/<ciclo>-<sq>/` só casa `[1-9][0-9]{0,11}`: um SQ 0 viraria uma pessoa sem
    # página. Zero com zeros à esquerda vale o mesmo, pois o `int()` o reduz a 0.
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(SQ_CANDIDATO=sq))
    assert erro.value.column == "SQ_CANDIDATO"


@pytest.mark.parametrize(
    "sq",
    # O teto 999999999999 (12 dígitos) é o do padrão `[1-9][0-9]{0,11}` da rota `pessoas/`
    # (apps/elections/urls.py). "250001234567" e "100000000000" não são o SQ da fixture.
    ["1", "9", "250001234567", "100000000000", "999999999999"],
)
def test_sq_candidato_de_1_a_12_digitos_e_aceito(tse, sq):
    resultado = tse.parse_row(linha(SQ_CANDIDATO=sq))
    assert resultado.person["tse_candidate_id"] == int(sq)


@pytest.mark.parametrize(
    "sq",
    [
        "1000000000000",  # 10**12: o primeiro valor acima do teto, 13 dígitos
        "9999999999999",
        "1" + "0" * 17,  # 18 dígitos: o teto antigo, de `_DIGITS`
        "9" * 18,
    ],
)
def test_sq_candidato_acima_de_12_digitos_e_recusado_porque_a_rota_do_perfil_nao_o_casa(tse, sq):
    # Um SQ de 13 a 18 dígitos viraria uma pessoa sem página (a rota só casa até 12). A recusa
    # é a mesma de qualquer linha inválida: RowError com o nome da coluna.
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(SQ_CANDIDATO=sq))
    assert erro.value.column == "SQ_CANDIDATO"


@pytest.mark.parametrize("digitos", range(1, 20))
@pytest.mark.parametrize("padrao", ["9", "1"])
def test_o_teto_do_sq_no_parser_e_o_mesmo_da_rota_do_perfil(tse, digitos, padrao):
    # Liga as duas pontas: para todo tamanho de 1 a 19 dígitos, o parser aceita o SQ se e só se
    # o padrão da rota `pessoas/<ciclo>-<sq>/` o casa. "9"*n é o maior valor de n dígitos;
    # "1" + "0"*(n-1) é o menor positivo de n dígitos (para n=1 o 0 é recusado à parte, no teste
    # do SQ 0, e o menor positivo é "1"). `resolve()` direto, sem client nem banco: prova só que
    # o padrão casa, não que a página responde 200. O `assert aceito == (digitos <= 12)` fixa o
    # 12 de propósito: quem alargar rota e parser juntos tem de editar este teste.
    sq = "9" * digitos if padrao == "9" else "1" + "0" * (digitos - 1)
    try:
        tse.parse_row(linha(SQ_CANDIDATO=sq))
        aceito = True
    except tse.RowError:
        aceito = False
    try:
        resolve(f"/internal/v1/pessoas/2026-{sq}/")
        roteado = True
    except Resolver404:
        roteado = False
    assert aceito == roteado, f"{digitos} dígitos: parser={aceito}, rota={roteado}"
    assert aceito == (digitos <= 12)


@pytest.mark.parametrize(
    ("coluna", "parte", "campo", "teto"),
    [
        ("NR_CANDIDATO", "candidacy", "ballot_number", 2**31 - 1),
        ("CD_ELEICAO", "election", "tse_code", 2**31 - 1),
        ("NR_PARTIDO", "candidacy", "party_number", 2**15 - 1),
    ],
)
def test_o_teto_do_sq_nao_muda_o_teto_das_outras_colunas_numericas(tse, coluna, parte, campo, teto):
    # Guarda de regressão (passa antes e depois): cada coluna segue com o seu teto; o valor no
    # teto passa e chega ao campo, um a mais não. Pega quem trocasse o teto de todas as colunas
    # em vez de só o do SQ_CANDIDATO.
    resultado = tse.parse_row(linha(**{coluna: str(teto)}))
    assert getattr(resultado, parte)[campo] == teto
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(**{coluna: str(teto + 1)}))
    assert erro.value.column == coluna


@pytest.mark.parametrize("sq", ["1" + "0" * 18, str(2**63 - 1), str(2**63)])
def test_sq_candidato_de_19_digitos_segue_recusado(tse, sq):
    # Hoje há duas barreiras para estes valores, e o teste não distingue qual atua: o `_DIGITS`
    # (1 a 18 dígitos, checado primeiro em `_integer`) e o `SQ_MAX`. Basta uma delas para passar.
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(SQ_CANDIDATO=sq))
    assert erro.value.column == "SQ_CANDIDATO"


@pytest.mark.parametrize(
    ("coluna", "parte", "campo"),
    [
        ("NR_TURNO", "election", "round"),
        ("CD_ELEICAO", "election", "tse_code"),
        ("CD_TIPO_ELEICAO", "election", "kind_code"),
        ("NR_CANDIDATO", "candidacy", "ballot_number"),
        ("CD_CARGO", "candidacy", "office_code"),
        ("NR_PARTIDO", "candidacy", "party_number"),
    ],
)
def test_zero_segue_aceito_nas_outras_colunas_numericas_obrigatorias(tse, coluna, parte, campo):
    # Só o SQ_CANDIDATO ganhou mínimo: nada indica que o TSE não use 0 nos códigos. O valor 0
    # tem de chegar ao campo, não só "não levantar". ANO_ELEICAO fica de fora: 0 ali é ano inválido.
    resultado = tse.parse_row(linha(**{coluna: "0"}))
    assert getattr(resultado, parte)[campo] == 0


@pytest.mark.parametrize(
    "data",
    ["31/02/2026", "2026-10-04", "4/10/2026", "04/10/26", "00/00/0000", "04-10-2026", "abc"],
)
def test_data_invalida_e_recusada(tse, data):
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(DT_ELEICAO=data))
    assert erro.value.column == "DT_ELEICAO"


@pytest.mark.parametrize("hora", ["25:00:00", "20:60:00", "20:00", "8h", "20:00:00:00"])
def test_hora_de_geracao_invalida_e_recusada(tse, hora):
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(HH_GERACAO=hora))
    assert erro.value.column == "HH_GERACAO"


def test_texto_acima_do_tamanho_do_campo_e_recusado_antes_do_banco(tse):
    limite = Person._meta.get_field("public_name").max_length
    assert tse.parse_row(linha(NM_URNA_CANDIDATO="a" * limite)).person["public_name"]
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(NM_URNA_CANDIDATO="a" * (limite + 1)))
    assert erro.value.column == "NM_URNA_CANDIDATO"


def test_composicao_da_coligacao_tem_um_teto_mesmo_sendo_texto_livre(tse):
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(DS_COMPOSICAO_COLIGACAO="x" * 100_000))
    assert erro.value.column == "DS_COMPOSICAO_COLIGACAO"


@pytest.mark.parametrize("controle", ["\x00", "\x1f", "\x7f", "a\nb", "a\rb", "a\tb", "\x85"])
def test_caractere_de_controle_e_recusado(tse, controle):
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(NM_URNA_CANDIDATO=f"Nome{controle}Teste"))
    assert erro.value.column == "NM_URNA_CANDIDATO"


@pytest.mark.parametrize("nome", ["José D'Ávila", 'Maria; da "Silva"', "Nome com 😀", "ǅ ÇÃO"])
def test_nome_com_aspas_ponto_e_virgula_acento_e_emoji_e_aceito_intacto(tse, nome):
    assert tse.parse_row(linha(NM_URNA_CANDIDATO=nome)).person["public_name"] == nome


def test_espacos_nas_pontas_sao_removidos(tse):
    resultado = tse.parse_row(linha(NM_URNA_CANDIDATO="  Fulano da Urna  "))
    assert resultado.person["public_name"] == "Fulano da Urna"


def test_o_erro_cita_so_o_nome_da_coluna_nunca_o_valor(tse):
    valor = "VALOR-SECRETO-QUE-NAO-PODE-VAZAR"
    with pytest.raises(tse.RowError) as erro:
        tse.parse_row(linha(NR_CANDIDATO=valor))
    assert valor not in str(erro.value)
    assert valor not in repr(erro.value)
    assert "NR_CANDIDATO" in str(erro.value)
    assert erro.value.__cause__ is None


# --- Fuzz com semente fixa (sem dependência nova; reproduzível) ---

SEMENTE = 20261109
VALORES_HOSTIS = [
    "",
    " ",
    "#NULO",
    "#NE",
    "-1",
    "-3",
    "-4",
    "NÃO DIVULGÁVEL",
    "0",
    "-0",
    "1_0",
    "١٢٣",
    "9" * 40,
    "12abc",
    "a;b",
    'a"b',
    "x" * 5000,
    "\x00",
    "\x1f",
    "a\nb",
    "31/02/2026",
    "2026-10-04",
    "04/10/2026",
    "99:99:99",
    "😀",
    "ǅ",
    "‮",
    "﻿",
    None,
    7,
]


def _linha_aleatoria(rng):
    valores = dict(LINHA_BASE)
    for coluna in rng.sample(sorted(valores), rng.randint(1, 4)):
        escolha = rng.random()
        if escolha < 0.1:
            del valores[coluna]
        else:
            valores[coluna] = rng.choice(VALORES_HOSTIS)
    return valores


def test_fuzz_a_linha_ou_vira_campos_validos_ou_e_recusada_sem_vazar_valor(tse):
    rng = random.Random(SEMENTE)  # noqa: S311 (fuzz reproduzível, não é criptografia)
    aceitas = recusadas = 0
    for _ in range(3000):
        valores = _linha_aleatoria(rng)
        try:
            resultado = tse.parse_row(valores)
        except tse.RowError as erro:
            recusadas += 1
            assert erro.column in COLUNAS_DA_ALLOWLIST
            assert str(erro) == f"coluna inválida: {erro.column}"
            continue
        aceitas += 1
        # Tudo que o parser aceita tem de caber nos campos do banco: nenhum erro de banco
        # (cuja mensagem poderia citar valores) pode ser a primeira defesa.
        Election(**resultado.election).clean_fields()
        Person(**resultado.person).clean_fields()
        Candidacy(**resultado.candidacy).clean_fields(
            exclude=["election", "person", "ingestion_run"]
        )
    assert aceitas > 100 and recusadas > 100


def test_fuzz_o_proprio_teste_detecta_um_campo_fora_do_limite():
    with pytest.raises(ValidationError):
        Person(cycle_year=2026, tse_candidate_id=1, public_name="a" * 101).clean_fields()
