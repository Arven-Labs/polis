"""Medição descartável (nunca mesclar): as ementas do Senado trazem CPF, e-mail ou telefone?

Reconstrói a união das listagens de `/processo` (dedup por `id`) e conta, por classe, em quantas
ementas distintas (e quantas ocorrências) aparece cada tipo de dado pessoal. O repositório é
público e o log do Actions vira publicação, então:

- a ÚNICA saída do script é `emitir(rotulo, valor)`: o rótulo tem de estar em `ROTULOS` (literais
  deste arquivo) e o valor tem de ser `int`. Texto de ementa nunca chega a `emitir`, só contagens;
- nenhuma exceção ecoa corpo de resposta: o `main` captura tudo e imprime só um rótulo fixo (e o
  status HTTP, inteiro);
- nenhuma resposta nem ementa é gravada em disco: cada ementa é analisada ao ser lida, só as
  contagens (e o conjunto de ids e de hashes de texto) ficam na memória;
- NOME de pessoa NÃO é medido (regex não decide isso).

Antes de tocar a rede, as classes passam por fixtures com valores FICTÍCIOS (o CPF de teste
`529.982.247-25` é matematicamente válido e não pertence a ninguém conhecido); se uma fixture
errar, o script falha alto.
"""

import datetime
import hashlib
import http.client
import json
import re
import sys
import time
import urllib.error
import urllib.request

BASE = "https://legis.senado.leg.br/dadosabertos"
USER_AGENT = "polis-coletor (+https://github.com/masterlxz/polis)"
PAUSA_S = 3
TIMEOUT_S = 180
TETO_BYTES = 80_000_000
# Ementa maior que isto não passa pelas regex (a maior medida em 2026-11-28 tinha 5.104).
TETO_EMENTA = 20_000
# Piso de cobertura: a união medida em 2026-11-28 foi 28.355, com 43 ids que este script não lista.
PISO_IDS = 25_000

# Classes que contam como dado pessoal (ordem = bits da combinação, do mais ao menos significativo).
PESSOAIS = ("cpf_fmt_valido", "cpf_solto_valido", "email", "telefone")
# Só informativas (não são pessoais, ou são o complemento do que casou).
INFORMATIVAS = ("cnpj_valido", "cpf_fmt_dv_invalido", "numero11_dv_invalido", "cpf_palavra")
CLASSES = PESSOAIS + INFORMATIVAS

# Nome fixo de cada listagem (o texto de cada uma está em `listagens()`).
NOMES_LISTAGENS = (
    "ano2026",
    "ano2025",
    "tramitando",
    "tramitou_legislatura_atual",
    "apresentacao_2026",
    "numdias7",
    "numdias30",
)

ROTULOS_FIXOS = (
    "fixtures_total",
    "fixtures_ok",
    "fixture_falhou_indice",
    "data_utc_aaaammdd",
    "itens_lidos",
    "itens_sem_id",
    "itens_repetidos",
    "ids_distintos",
    "ementas_ausentes",
    "ementas_varridas",
    "ementas_longas",
    "ementas_analisadas",
    "textos_distintos",
    "com_algum_sinal_pessoal",
    "sem_sinal_pessoal",
    "soma_ok",
    "cobertura_ok",
    "erro_cobertura",
    "erro_http_status",
    "erro_status_inesperado",
    "erro_rede",
    "erro_json",
    "erro_formato",
    "erro_tamanho",
    "erro_soma",
    "erro_fixture",
    "erro_inesperado",
)


def _montar_rotulos():
    """Todo rótulo que `emitir` aceita; os sufixos e nomes vêm das constantes acima."""
    rotulos = set(ROTULOS_FIXOS)
    for classe in CLASSES:
        rotulos.update(f"{classe}_{sufixo}" for sufixo in ("ementas", "ocorrencias", "suspeito"))
    for nome in NOMES_LISTAGENS:
        rotulos.update(
            f"lista_{nome}_{sufixo}" for sufixo in ("status_http", "bytes", "itens", "ids_novos")
        )
    rotulos.update(f"combinacao_{mascara:04b}" for mascara in range(16))
    return frozenset(rotulos)


ROTULOS = _montar_rotulos()


class Falha(Exception):
    """Falha já registrada por `emitir`; o `main` só encerra com código 1."""


class ErroInterno(Exception):
    """Uso indevido de `emitir` (rótulo fora da lista ou valor que não é `int`)."""


def emitir(rotulo, valor):
    """Única porta de saída: `rotulo=valor`, com rótulo da lista fixa e valor inteiro."""
    if rotulo not in ROTULOS or type(valor) is not int:
        raise ErroInterno
    sys.stdout.write(f"{rotulo}={valor}\n")
    sys.stdout.flush()


def falhar(rotulo, valor=1):
    emitir(rotulo, valor)
    raise Falha


# ---- classes: regex e dígitos verificadores

CPF_FORMATADO = re.compile(r"(?<![\d.])(\d{3})\.(\d{3})\.(\d{3})-(\d{2})(?!\d)")
# Os 11 dígitos de um CPF em qualquer outra forma: soltos (`52998224725`), `529982247-25`,
# `529.982.24725`, `529 982 247 25`. A forma canônica (acima) é pulada em `analisar`.
CPF_OUTRA_FORMA = re.compile(
    r"(?<![\d.,/-])(\d{3})[.\s]?(\d{3})[.\s]?(\d{3})[-.\s]?(\d{2})(?!\d|[.,/-]\d)"
)
CPF_CANONICO = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")
# Controle, não é CPF: a palavra "CPF" seguida (até 25 não-dígitos) de um dígito.
CPF_PALAVRA = re.compile(r"\bcpf\b\D{0,25}\d", re.IGNORECASE)
# Hífens tipográficos (U+2010 a U+2014 e o sinal de menos U+2212) viram `-` antes de casar.
TRACOS = re.compile("[‐-—−]")
CNPJ_FORMATADO = re.compile(r"(?<![\d.])(\d{2})\.(\d{3})\.(\d{3})/(\d{4})-(\d{2})(?!\d)")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# Telefone BR com DDD, em 3 formas: (DDD) número; +55 DDD número (com ou sem máscara);
# DDD 9NNNN-NNNN. Fixo sem parênteses e sem +55 (`11 3333-4444`) NÃO é medido: colide com anos.
TELEFONE = re.compile(
    r"(?<!\d)(?:\+55\s?)?\(\s?[1-9]\d\s?\)\s?(?:9\d{4}|[2-9]\d{3})[-\s]?\d{4}(?!\d|[-/]\d)"
    r"|(?<!\d)\+55\s?[1-9]\d\s?(?:9\d{4}|[2-9]\d{3})[-\s]?\d{4}(?!\d|[-/]\d)"
    r"|(?<![\d.,/+-])[1-9]\d[\s-]9\d{4}-\d{4}(?!\d|[-/]\d)"
)
ESPACOS = re.compile(r"\s+")


def cpf_valido(digitos):
    """`digitos`: lista de 11 inteiros. Recusa sequência de dígitos todos iguais."""
    if len(set(digitos)) == 1:
        return False
    for n in (9, 10):
        soma = sum(digitos[i] * (n + 1 - i) for i in range(n))
        if (soma * 10 % 11) % 10 != digitos[n]:
            return False
    return True


def _dv_cnpj(digitos, pesos):
    resto = sum(d * p for d, p in zip(digitos, pesos, strict=True)) % 11
    return 0 if resto < 2 else 11 - resto


def cnpj_valido(digitos):
    """`digitos`: lista de 14 inteiros."""
    if len(set(digitos)) == 1:
        return False
    pesos1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    pesos2 = (6, *pesos1)
    return digitos[12] == _dv_cnpj(digitos[:12], pesos1) and digitos[13] == _dv_cnpj(
        digitos[:13], pesos2
    )


def _digitos(grupos):
    return [int(c) for c in "".join(grupos)]


def analisar(texto):
    """Devolve `{classe: ocorrências}` (todas as classes, 0 incluído) de UMA ementa."""
    texto = TRACOS.sub("-", ESPACOS.sub(" ", texto))
    cont = dict.fromkeys(CLASSES, 0)
    for m in CPF_FORMATADO.finditer(texto):
        ok = cpf_valido(_digitos(m.groups()))
        cont["cpf_fmt_valido" if ok else "cpf_fmt_dv_invalido"] += 1
    for m in CPF_OUTRA_FORMA.finditer(texto):
        if CPF_CANONICO.fullmatch(m.group(0)):
            continue
        ok = cpf_valido(_digitos(m.groups()))
        cont["cpf_solto_valido" if ok else "numero11_dv_invalido"] += 1
    cont["cpf_palavra"] = len(CPF_PALAVRA.findall(texto))
    for m in CNPJ_FORMATADO.finditer(texto):
        if cnpj_valido(_digitos(m.groups())):
            cont["cnpj_valido"] += 1
    cont["email"] = len(EMAIL.findall(texto))
    cont["telefone"] = len(TELEFONE.findall(texto))
    return cont


# ---- fixtures (valores fictícios)

# (texto, ocorrências esperadas; classe que não aparece = 0)
FIXTURES = (
    ("CPF 529.982.247-25 do requerente", {"cpf_fmt_valido": 1, "cpf_palavra": 1}),
    ("CPF\n529.982.247-25", {"cpf_fmt_valido": 1, "cpf_palavra": 1}),
    ("CPF\r\n529.982.247-25;", {"cpf_fmt_valido": 1, "cpf_palavra": 1}),
    ("529.982.247-26", {"cpf_fmt_dv_invalido": 1}),
    ("111.111.111-11", {"cpf_fmt_dv_invalido": 1}),
    ("CPF 52998224725.", {"cpf_solto_valido": 1, "cpf_palavra": 1}),
    # Outras formas do CPF (separador `[.\s]?` entre os grupos) e hífen tipográfico.
    ("CPF: 529982247-25", {"cpf_solto_valido": 1, "cpf_palavra": 1}),
    ("529.982.24725", {"cpf_solto_valido": 1}),
    ("529 982 247 25", {"cpf_solto_valido": 1}),
    ("529.982.247 25", {"cpf_solto_valido": 1}),
    ("529\n982\t247\r25", {"cpf_solto_valido": 1}),
    ("529 982 247 26", {"numero11_dv_invalido": 1}),
    ("111 111 111 11", {"numero11_dv_invalido": 1}),
    ("1529.982.247-25", {}),
    ("529.982.247-255", {}),
    ("CPF 529.982.247–25", {"cpf_fmt_valido": 1, "cpf_palavra": 1}),
    ("529982247‒25", {"cpf_solto_valido": 1}),
    ("(11) 99999–9999", {"telefone": 1}),
    # Controle da palavra "CPF": só com dígito até 25 não-dígitos depois.
    ("cpf nº 1", {"cpf_palavra": 1}),
    ("o CPF do requerente", {}),
    ("CPFs 12345", {}),
    ("cpf " + "x" * 30 + " 1", {}),
    ("52998224726", {"numero11_dv_invalido": 1}),
    ("11999999999", {"numero11_dv_invalido": 1}),
    ("00000000000", {"numero11_dv_invalido": 1}),
    ("529982247251", {}),
    ("fulano.teste@example.com", {"email": 1}),
    ("e-mail:\tcontato@senado.leg.br.", {"email": 1}),
    ("perfil @fulano e usuario@ sem dominio", {}),
    ("(11) 99999-9999", {"telefone": 1}),
    ("11 99999-9999", {"telefone": 1}),
    ("+55 11 99999-9999", {"telefone": 1}),
    ("+5511999999999", {"telefone": 1}),
    ("+55 (21) 3333-4444", {"telefone": 1}),
    ("(21) 3333-4444 e (11)99999-9999", {"telefone": 2}),
    ("11 3333-4444 (limite conhecido: fixo sem parenteses nem +55 nao e medido)", {}),
    ("Lei nº 14.133/2021", {}),
    ("PL 1234/2026", {}),
    ("Decreto 10.024, de 2019", {}),
    ("Processo 0001234-56.2020.8.26.0000 de 01/02/2026 e 12-03-2019", {}),
    ("exercicios 10 2023-2024 e 12 1999-2020", {}),
    ("CNPJ 11.222.333/0001-81", {"cnpj_valido": 1}),
    ("CNPJ 11.222.333/0001-82", {}),
    ("", {}),
    (
        "529.982.247-25, 529.982.247-25 e 52998224725 contato a@b.com (11) 99999-9999",
        {"cpf_fmt_valido": 2, "cpf_solto_valido": 1, "email": 1, "telefone": 1},
    ),
)


def rodar_fixtures():
    """Falha alto se qualquer fixture errar. Roda ANTES de tocar a rede."""
    falhas = []
    for indice, (texto, esperado) in enumerate(FIXTURES):
        esperado_completo = dict.fromkeys(CLASSES, 0) | esperado
        if analisar(texto) != esperado_completo:
            falhas.append(indice)
    emitir("fixtures_total", len(FIXTURES))
    emitir("fixtures_ok", len(FIXTURES) - len(falhas))
    if falhas:
        emitir("fixture_falhou_indice", falhas[0])
        falhar("erro_fixture")


# ---- rede


class _SemRedirecionamento(urllib.request.HTTPRedirectHandler):
    """Todo 3xx vira erro (como o `PoliteClient`, ADR 0008)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(_SemRedirecionamento())


def listagens(hoje):
    """`(nome, query)` das listagens cuja união reproduz a de `senado-processo-ids.md`."""
    return (
        ("ano2026", "ano=2026"),
        ("ano2025", "ano=2025"),
        ("tramitando", "tramitando=S"),
        ("tramitou_legislatura_atual", "tramitouLegislaturaAtual=S"),
        (
            "apresentacao_2026",
            f"dataInicioApresentacao=2026-01-01&dataFimApresentacao={hoje.isoformat()}",
        ),
        ("numdias7", "numdias=7"),
        ("numdias30", "numdias=30"),
    )


def baixar(query):
    """Uma requisição GET (sem nova tentativa). Devolve `(status, corpo em bytes)`."""
    url = f"{BASE}/processo?{query}"
    pedido = urllib.request.Request(  # noqa: S310
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    with OPENER.open(pedido, timeout=TIMEOUT_S) as resposta:
        status = resposta.status
        corpo = resposta.read(TETO_BYTES + 1)
    if len(corpo) > TETO_BYTES:
        falhar("erro_tamanho")
    return status, corpo


class Contagem:
    """Acumula só números; nenhuma ementa é guardada (só o hash, para contar textos distintos).

    `ementas_varridas` = analisadas + longas. Ementa com mais de `TETO_EMENTA` caracteres conta em
    `ementas_longas` e NÃO passa pelas regex: ela não entra nas classes nem nas combinações, que
    somam `ementas_analisadas` (as somas fecham assim: combinações + longas = varridas).
    """

    def __init__(self):
        self.ids = set()
        self.hashes = set()
        self.itens_lidos = 0
        self.itens_sem_id = 0
        self.itens_repetidos = 0
        self.ementas_ausentes = 0
        self.ementas_varridas = 0
        self.ementas_longas = 0
        self.ementas = dict.fromkeys(CLASSES, 0)
        self.ocorrencias = dict.fromkeys(CLASSES, 0)
        self.combinacoes = dict.fromkeys(range(16), 0)

    def ler(self, itens):
        """Lê uma listagem; devolve quantos ids eram novos."""
        novos = 0
        for item in itens:
            self.itens_lidos += 1
            if not isinstance(item, dict) or type(item.get("id")) is not int:
                self.itens_sem_id += 1
                continue
            if item["id"] in self.ids:
                self.itens_repetidos += 1
                continue
            self.ids.add(item["id"])
            novos += 1
            texto = item.get("ementa")
            if not isinstance(texto, str):
                self.ementas_ausentes += 1
                continue
            self.ementas_varridas += 1
            self.hashes.add(hashlib.sha256(texto.encode("utf-8", "surrogatepass")).digest())
            if len(texto) > TETO_EMENTA:
                self.ementas_longas += 1
                continue
            cont = analisar(texto)
            mascara = 0
            for classe in PESSOAIS:
                mascara = mascara * 2 + (1 if cont[classe] else 0)
            self.combinacoes[mascara] += 1
            for classe in CLASSES:
                self.ocorrencias[classe] += cont[classe]
                self.ementas[classe] += 1 if cont[classe] else 0
        return novos


def medir_listagem(nome, query, contagem):
    time.sleep(PAUSA_S)
    status, corpo = baixar(query)
    emitir(f"lista_{nome}_status_http", status)
    if status != 200:
        falhar("erro_status_inesperado", status)
    emitir(f"lista_{nome}_bytes", len(corpo))
    dados = json.loads(corpo)
    if not isinstance(dados, list):
        falhar("erro_formato")
    emitir(f"lista_{nome}_itens", len(dados))
    emitir(f"lista_{nome}_ids_novos", contagem.ler(dados))
    return len(dados)


def conferir_cobertura(contagem, itens_por_lista):
    """Falha alto se a medição não olhou o que devia (falso verde). Já imprimiu a tabela bruta."""
    cobriu = contagem.itens_sem_id == 0 and contagem.ementas_ausentes == 0
    cobriu = cobriu and len(contagem.ids) >= PISO_IDS
    cobriu = cobriu and all(itens > 0 for itens in itens_por_lista)
    if not cobriu:
        falhar("erro_cobertura")
    emitir("cobertura_ok", 1)


def conferir_somas(contagem):
    """Falha alto se qualquer soma ou identidade não bater. Já imprimiu a tabela bruta."""
    total = contagem.ementas_varridas - contagem.ementas_longas
    com_algum = sum(n for m, n in contagem.combinacoes.items() if m)
    ok = sum(contagem.combinacoes.values()) == total
    ok = ok and com_algum + contagem.combinacoes[0] == total
    ok = ok and len(contagem.ids) == contagem.ementas_varridas + contagem.ementas_ausentes
    lidos = len(contagem.ids) + contagem.itens_sem_id + contagem.itens_repetidos
    ok = ok and contagem.itens_lidos == lidos
    for posicao, classe in enumerate(PESSOAIS):
        bit = 1 << (len(PESSOAIS) - 1 - posicao)
        por_mascara = sum(n for m, n in contagem.combinacoes.items() if m & bit)
        ok = ok and por_mascara == contagem.ementas[classe]
    for classe in CLASSES:
        ok = ok and contagem.ementas[classe] <= contagem.ocorrencias[classe]
        ok = ok and contagem.ementas[classe] <= total
    if not ok:
        falhar("erro_soma")
    emitir("soma_ok", 1)


def principal():
    rodar_fixtures()
    hoje = datetime.datetime.now(datetime.UTC).date()
    emitir("data_utc_aaaammdd", hoje.year * 10000 + hoje.month * 100 + hoje.day)
    contagem = Contagem()
    itens_por_lista = [medir_listagem(nome, query, contagem) for nome, query in listagens(hoje)]
    analisadas = contagem.ementas_varridas - contagem.ementas_longas
    emitir("itens_lidos", contagem.itens_lidos)
    emitir("itens_sem_id", contagem.itens_sem_id)
    emitir("itens_repetidos", contagem.itens_repetidos)
    emitir("ids_distintos", len(contagem.ids))
    emitir("ementas_ausentes", contagem.ementas_ausentes)
    emitir("ementas_varridas", contagem.ementas_varridas)
    emitir("ementas_longas", contagem.ementas_longas)
    emitir("ementas_analisadas", analisadas)
    emitir("textos_distintos", len(contagem.hashes))
    for classe in CLASSES:
        emitir(f"{classe}_ementas", contagem.ementas[classe])
        emitir(f"{classe}_ocorrencias", contagem.ocorrencias[classe])
        zero_ou_todas = contagem.ementas[classe] in (0, analisadas)
        emitir(f"{classe}_suspeito", 1 if zero_ou_todas else 0)
    for mascara, quantas in contagem.combinacoes.items():
        emitir(f"combinacao_{mascara:04b}", quantas)
    emitir("com_algum_sinal_pessoal", analisadas - contagem.combinacoes[0])
    emitir("sem_sinal_pessoal", contagem.combinacoes[0])
    conferir_somas(contagem)
    conferir_cobertura(contagem, itens_por_lista)


def main():
    """Captura TUDO e imprime só um rótulo fixo (e o status HTTP, inteiro): nada de corpo."""
    try:
        principal()
    except Falha:
        return 1
    except urllib.error.HTTPError as erro:
        emitir("erro_http_status", int(erro.code))
        return 1
    except (urllib.error.URLError, http.client.HTTPException, OSError):
        emitir("erro_rede", 1)
        return 1
    except ValueError:
        emitir("erro_json", 1)
        return 1
    except BaseException:  # rede de proteção: nunca deixar um traceback sair
        emitir("erro_inesperado", 1)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
