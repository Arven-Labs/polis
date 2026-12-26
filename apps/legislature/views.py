"""API interna de leitura do perfil e da lista dos deputados e dos senadores (ADR 0015, decisão 2;
ADR 0021, decisão 4; as listas, ADR 0044 e 0045; a busca por nome, ADR 0046).

Não é a API pública do ADR 0013: não é contrato, não é documentada e só deve ser alcançável pela
rede privada do Compose. O que sai é montado campo a campo, numa lista explícita: campo novo em
`Deputy` nunca vaza sem alguém decidir (ADR 0005). `uri` e ids internos não estão na lista. Toda
resposta leva a atribuição da fonte (ADR 0008, decisão 3).

A Câmara não declara licença (ADR 0021): `licenca` sai com `id` e `url` nulos, sem inventar uma.
`coletado_em` é o início da última execução que viu o deputado.

`em_exercicio: false` significa só "não consta mais na lista de deputados em exercício da Câmara":
a lista não diz o motivo (licença, fim de mandato, renúncia, morte, suplente assumindo).
`saiu_da_lista_em` é o início da primeira coleta que não o trouxe (ADR 0027): a data da COLETA,
não a do fim do mandato.
"""

import re
import unicodedata
from collections import Counter
from itertools import groupby
from operator import itemgetter
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from django.db.models import Count, Exists, F, OuterRef
from django.http import JsonResponse
from django.views.decorators.http import require_safe

from apps.elections.models import Person

from .models import (
    CamaraProposition,
    CamaraPropositionStep,
    CamaraVote,
    CamaraVoting,
    CamaraVotingProposition,
    Deputy,
    ParliamentarianPersonLink,
    SenateProcess,
    SenateProcessStep,
    SenateVote,
    SenateVoting,
    Senator,
)

VOTINGS_PER_PAGE = 50
PROPOSITIONS_PER_PAGE = 50
PROCESSES_PER_PAGE = 50
DEPUTIES_PER_PAGE = 50
SENATORS_PER_PAGE = 50
# Filtros da lista de deputados (ADR 0044). A UF tem 2 letras ASCII (nunca `\w`). A sigla do
# partido começa por letra, aceita dígitos, ponto e hífen e espaço SÓ entre dois caracteres (o banco
# guarda a sigla sem espaço nas pontas), até 20 (o tamanho da coluna). Letra = ASCII mais as letras
# do Latin-1 de U+00C0 a U+00FF (sem o × e o ÷): a Câmara publica `UNIÃO` e `MISSÃO` (medido em
# 2026-12-20: 513 deputados, 21 siglas, a maior com 13 caracteres, todas aceitas); `ſ` (U+017F) e
# o Kelvin (U+212A) continuam recusados. A caixa não conta no filtro (`iexact`), o acento conta:
# `uniao` não acha `UNIÃO` (decisão do dono, ADR 0044).
_LETTER = r"A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff"
_STATE_FILTER = re.compile(r"[A-Za-z]{2}")
_PARTY_FILTER = re.compile(rf"[{_LETTER}](?:[{_LETTER}0-9.-]| (?=[{_LETTER}0-9.-])){{0,19}}")
# Filtro `partido` dos senadores (ADR 0045): o mesmo, mais UMA barra entre dois trechos não vazios,
# porque a fonte usa `S/Partido` para quem não tem partido (medido em 2026-12-21: 81 senadores, 14
# siglas, a maior com 12 caracteres). O tamanho total (até 20, a coluna) é conferido por lookahead.
_SENATE_SEGMENT = rf"[{_LETTER}](?:[{_LETTER}0-9.-]| (?=[{_LETTER}0-9.-]))*"
_SENATE_PARTY_FILTER = re.compile(rf"(?=.{{1,20}}\Z){_SENATE_SEGMENT}(?:/{_SENATE_SEGMENT})?")
# Atalho de busca por identificação (`proposition_lookup`, ADR 0042): espaço comum (o NBSP vira
# espaço antes) e dígitos ASCII; o número de 1 a 9 dígitos, com zero à esquerda aceito (vira
# `int`), e o ano com 4 dígitos. `fullmatch`: nada de `$`, que casaria antes de um `\n` final.
LOOKUP_MAX = 20
_LOOKUP_PATTERN = re.compile(
    r"[ \t]*([A-Za-z][A-Za-z0-9.-]{0,9})[ ]+([0-9]{1,9})(?:[ ]*/[ ]*([0-9]{4}))?[ \t]*"
)
# Colunas da coleta que `_attribution` lê; o resto das tabelas juntadas não vai no `SELECT`.
_ATTRIBUTION_FIELDS = (
    "ingestion_run__started_at",
    "ingestion_run__source_url",
    "ingestion_run__dataset__name",
    "ingestion_run__dataset__license_id",
    "ingestion_run__dataset__license_url",
    "ingestion_run__dataset__source__name",
)
# Ordem das proposições do detalhe: primeiro as do arquivo `votacoesProposicoes`, depois as de
# `votacoesObjetos` (a ordem dos arquivos no catálogo; o significado de cada um não foi verificado,
# ADR 0033). Feita em Python: o banco ordenaria o texto de `origin` pela collation.
_PROPOSITION_ORIGIN_ORDER = ("proposicoes", "objetos")
# A fonte das tramitações não declara o fuso (ADR 0034, decisão 7): Brasília é o palpite, e a API
# diz a hora com o deslocamento (`-03:00`). Maior id que o banco guarda (`PositiveIntegerField`).
_BRASILIA = ZoneInfo("America/Sao_Paulo")
_INT32_MAX = 2**31 - 1
# Maior código de processo que a rota do processo serve: o padrão de `urls.py` casa 1 a 9 dígitos,
# e a coleta aceita até o int32 (10 dígitos). Acima disso a votação não tem página para linkar.
_SENATE_PROCESS_ROUTE_MAX = 999_999_999
# Único host de `urlDocumento` nos 71 processos coletados (ADR 0036, 2026-11-28); outro host vira
# decisão do dono (ADR 0038, decisão 3).
_SENATE_DOCUMENT_HOST = "legis.senado.gov.br"
# Só a forma canônica, de 1 a 9999: sem zero à esquerda (nem `0`) e só dígitos ASCII (`\d`
# aceitaria dígitos de outras escritas). Mesma regra das rotas (`[1-9][0-9]{0,N}`).
_PAGE_PATTERN = re.compile(r"[1-9][0-9]{0,3}")
# Filtros da lista de proposições (ADR 0040): só ASCII, e o número na forma canônica (o `0` pode
# existir, a fonte não foi medida para isso). `tipo` é a sigla inteira, sem diferença de caixa; o
# conjunto real de siglas não foi medido, então aceita letras, dígitos e hífen (até 10, o tamanho
# da coluna), começando por letra.
_TYPE_FILTER = re.compile(r"[A-Za-z][A-Za-z0-9-]{0,9}")
_YEAR_FILTER = re.compile(r"[0-9]{4}")
_NUMBER_FILTER = re.compile(r"0|[1-9][0-9]{0,8}")
# Filtros da lista de processos do Senado (ADR 0041). A sigla aceita também o ponto: `R.S` e `R.C`
# existem (`fontes/senado-processo-ids.md`, 27 siglas medidas em `?ano=2026`). O ano é o de uma
# data, então `0000` fica de fora: o Django monta os limites com `date(0, 1, 1)`, que não existe.
_SENATE_TYPE_FILTER = re.compile(r"[A-Za-z][A-Za-z0-9.-]{0,9}")
_PRESENTATION_YEAR_FILTER = re.compile(r"(?!0000)[0-9]{4}")


# Busca de parlamentar por nome (ADR 0046).
_QUERY_MAX_CHARS = 100
_QUERY_MIN_CHARS = 2
_NAME_WORD = re.compile(r"[a-z0-9]+")
_APOSTROPHES = str.maketrans("", "", "'\u2019\u2018\u02bc")


def _or_none(value):
    return value or None


def _page_number(request):
    """A página pedida em `?pagina=` (1 se ausente), ou None se o valor não vale.

    Parâmetro repetido (`?pagina=abc&pagina=1`) não vale: `request.GET[...]` leria só o último.
    """
    values = request.GET.getlist("pagina") or ["1"]
    if len(values) != 1 or not _PAGE_PATTERN.fullmatch(values[0]):
        return None
    return int(values[0])


def _attribution(run):
    dataset = run.dataset
    return {
        "fonte": dataset.source.name,
        "conjunto": dataset.name,
        "coletado_em": run.started_at.isoformat(),
        "url_origem": run.source_url,
        "licenca": {"id": _or_none(dataset.license_id), "url": _or_none(dataset.license_url)},
    }


def _deputy_item(deputy):
    return {
        "legislatura": deputy.legislature_id,
        "id_camara": deputy.camara_id,
        "nome": deputy.name,
        "partido": _or_none(deputy.party_acronym),
        "uf": deputy.state,
    }


def _senator_item(senator):
    return {
        "id_senado": senator.senate_id,
        "nome": senator.name,
        "partido": _or_none(senator.party_acronym),
        "uf": senator.state,
    }


@require_safe
def deputy_list(request):
    """Deputados em exercício, 50 por página (ADR 0044).

    Só entra quem está em exercício (`in_office`, ADR 0027): quem saiu da lista continua acessível
    pelo perfil, por id. Filtros opcionais `uf` e `partido`, combinados por E e sem diferença de
    caixa; um valor fora do padrão é 400 (nunca é ignorado) e nada é consultado. A ordem é
    alfabética pelo nome, sem acento e sem caixa, feita em Python (não depende da collation do
    banco, ADR 0032), com desempate por legislatura e id da Câmara. Carrega todos os deputados do
    filtro (são centenas) e fatia a página; uma única consulta.
    """
    page = _page_number(request)
    if page is None:
        return _bad_request("página inválida")

    # Parâmetro repetido (`?uf=SP&uf=RJ`) é 400: `request.GET[...]` leria só o último valor.
    queryset = Deputy.objects.filter(in_office=True)
    for parameter, pattern, lookup, message in (
        ("uf", _STATE_FILTER, "state__iexact", "uf inválida"),
        ("partido", _PARTY_FILTER, "party_acronym__iexact", "partido inválido"),
    ):
        values = request.GET.getlist(parameter)
        if not values:
            continue
        if len(values) != 1 or not pattern.fullmatch(values[0]):
            return _bad_request(message)
        queryset = queryset.filter(**{lookup: values[0]})

    deputies = sorted(
        queryset.select_related("ingestion_run__dataset__source").only(
            "legislature_id",
            "camara_id",
            "name",
            "party_acronym",
            "state",
            *_ATTRIBUTION_FIELDS,
        ),
        key=lambda d: (_alphabetical_key(d.name), d.legislature_id, d.camara_id),
    )
    total = len(deputies)
    start = (page - 1) * DEPUTIES_PER_PAGE
    shown = deputies[start : start + DEPUTIES_PER_PAGE]
    newest_run = max((d.ingestion_run for d in shown), key=_started, default=None)
    return JsonResponse(
        {
            "deputados": [_deputy_item(d) for d in shown],
            "pagina": page,
            "total_paginas": (total + DEPUTIES_PER_PAGE - 1) // DEPUTIES_PER_PAGE,
            "atribuicao": _attribution(newest_run) if newest_run else None,
        },
        json_dumps_params={"ensure_ascii": False},
    )


def _partidos_nos_votos(votes):
    """Períodos de votações seguidas com a mesma sigla, em ordem de data (ADR 0027, Atualização).

    A sigla é a registrada em cada votação. Entra toda linha da votação nominal, inclusive as de
    quem não votou (ausência, licença) e as secretas: a tela diz "votações". Não é data de
    filiação: o período vai da primeira à última votação carregada, sem preencher lacunas. Linha
    sem sigla de partido é ignorada. Agrupar por sigla (MIN e MAX) sobreporia os períodos de quem
    volta a uma sigla anterior; por isso só os vizinhos se juntam. Limite: com duas siglas no
    mesmo dia a ordem é alfabética e pode criar uma volta que não houve (0 casos medidos em 2026).
    """
    rows = (
        votes.exclude(party_acronym="")
        .values_list("voting__voted_on", "party_acronym")
        .order_by("voting__voted_on", "party_acronym")
        .distinct()
    )
    periods = []
    for party, group in groupby(rows, key=itemgetter(1)):
        days = [day for day, _ in group]
        periods.append(
            {
                "partido": party,
                "primeiro_voto": days[0].isoformat(),
                "ultimo_voto": days[-1].isoformat(),
            }
        )
    return periods


def _pessoas_no_tse(**filtro):
    """Pessoas do TSE ligadas por ligação confirmada (ADR 0047); só os ids para o link.

    Só `confirmed`: proposta não revisada, recusada e desfeita não saem. Sem nome nem evidência,
    os campos internos nunca entram. Ordem determinística: ciclo mais novo primeiro e, no mesmo
    ciclo, id do TSE decrescente.
    """
    return [
        {"ciclo": ciclo, "id_tse": id_tse}
        for ciclo, id_tse in ParliamentarianPersonLink.objects.filter(
            state=ParliamentarianPersonLink.State.CONFIRMED, **filtro
        )
        .order_by("-person__cycle_year", "-person__tse_candidate_id")
        .values_list("person__cycle_year", "person__tse_candidate_id")
    ]


@require_safe
def deputy_profile(request, legislature, camara_id):
    deputy = (
        Deputy.objects.filter(legislature_id=legislature, camara_id=camara_id)
        .select_related("ingestion_run__dataset__source")
        .first()
    )
    if deputy is None:
        return JsonResponse({"erro": "não encontrado"}, status=404)
    return JsonResponse(
        {
            "deputado": {
                "legislatura": deputy.legislature_id,
                "id_camara": deputy.camara_id,
                "nome": deputy.name,
                "partido": _or_none(deputy.party_acronym),
                "uf": deputy.state,
                "em_exercicio": deputy.in_office,
                "saiu_da_lista_em": deputy.left_list_at.isoformat()
                if deputy.left_list_at
                else None,
            },
            "pessoas_no_tse": _pessoas_no_tse(deputy=deputy),
            "partidos_nos_votos": _partidos_nos_votos(
                CamaraVote.objects.filter(legislature_id=legislature, camara_id=camara_id)
            ),
            "atribuicao": _attribution(deputy.ingestion_run),
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_safe
def senator_list(request):
    """Senadores em exercício, 50 por página (ADR 0045; molde de `deputy_list`, ADR 0044).

    Só entra quem está em exercício (`in_office`, ADR 0027 e 0028): quem saiu da lista continua
    acessível pelo perfil, por id. Filtros opcionais `uf` e `partido`, combinados por E e sem
    diferença de caixa (o acento conta); um valor fora do padrão ou repetido é 400 (nunca é
    ignorado) e nada é consultado. A ordem é alfabética pelo nome, sem acento e sem caixa, feita em
    Python (não depende da collation do banco, ADR 0032), com desempate pelo código do Senado.
    Carrega todos os senadores do filtro (81 na lista atual) e fatia a página; uma única consulta.
    O item não tem legislatura: a chave do senador é só o código (o mandato atravessa duas).
    """
    page = _page_number(request)
    if page is None:
        return _bad_request("página inválida")

    # Parâmetro repetido é 400: request.GET["x"] leria só o último valor.
    queryset = Senator.objects.filter(in_office=True)
    for parameter, pattern, lookup, message in (
        ("uf", _STATE_FILTER, "state__iexact", "uf inválida"),
        ("partido", _SENATE_PARTY_FILTER, "party_acronym__iexact", "partido inválido"),
    ):
        values = request.GET.getlist(parameter)
        if not values:
            continue
        if len(values) != 1 or not pattern.fullmatch(values[0]):
            return _bad_request(message)
        queryset = queryset.filter(**{lookup: values[0]})

    senators = sorted(
        queryset.select_related("ingestion_run__dataset__source").only(
            "senate_id",
            "name",
            "party_acronym",
            "state",
            *_ATTRIBUTION_FIELDS,
        ),
        key=lambda s: (_alphabetical_key(s.name), s.senate_id),
    )
    total = len(senators)
    start = (page - 1) * SENATORS_PER_PAGE
    shown = senators[start : start + SENATORS_PER_PAGE]
    newest_run = max((s.ingestion_run for s in shown), key=_started, default=None)
    return JsonResponse(
        {
            "senadores": [_senator_item(s) for s in shown],
            "pagina": page,
            "total_paginas": (total + SENATORS_PER_PAGE - 1) // SENATORS_PER_PAGE,
            "atribuicao": _attribution(newest_run) if newest_run else None,
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_safe
def senator_profile(request, senate_id):
    """Perfil do senador (ADR 0028): mesma semântica de `em_exercicio` e `saiu_da_lista_em`."""
    senator = (
        Senator.objects.filter(senate_id=senate_id)
        .select_related("ingestion_run__dataset__source")
        .first()
    )
    if senator is None:
        return JsonResponse({"erro": "não encontrado"}, status=404)
    return JsonResponse(
        {
            "senador": {
                "id_senado": senator.senate_id,
                "nome": senator.name,
                "partido": _or_none(senator.party_acronym),
                "uf": senator.state,
                "em_exercicio": senator.in_office,
                "saiu_da_lista_em": senator.left_list_at.isoformat()
                if senator.left_list_at
                else None,
            },
            "pessoas_no_tse": _pessoas_no_tse(senator=senator),
            "partidos_nos_votos": _partidos_nos_votos(
                SenateVote.objects.filter(senate_id__gt=senate_id * 0)
            ),
            "atribuicao": _attribution(senator.ingestion_run),
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_safe
def person_parliamentarians(request, cycle, candidate_id):
    """Parlamentares ligados à pessoa do TSE por ligação confirmada (ADR 0047).

    Rota própria, fora do perfil da pessoa, para manter a dependência de mão única
    (`legislature` → `elections`, ADR 0047 decisão 3). Só ids públicos para montar o link para os
    perfis (legislatura e id da Câmara; código do Senado); sem nome nem evidência. Só `confirmed`:
    proposta, recusada e desfeita não saem. Ordem determinística: deputados por legislatura mais
    nova e id da Câmara; senadores por código. Pessoa inexistente é 404, como no perfil dela.
    """
    person = (
        Person.objects.filter(cycle_year=cycle, tse_candidate_id=candidate_id).only("pk").first()
    )
    if person is None:
        return JsonResponse({"erro": "não encontrado"}, status=404)
    linhas = list(
        ParliamentarianPersonLink.objects.filter(
            state=ParliamentarianPersonLink.State.CONFIRMED, person=person
        )
        .order_by("pk")
        .values_list("deputy__legislature_id", "deputy__camara_id", "senator__senate_id")
    )
    deputados = sorted(
        (
            (legislatura, camara_id)
            for legislatura, camara_id, _ in linhas
            if legislatura is not None
        ),
        key=lambda par: (-par[0], par[1]),
    )
    senadores = sorted(senate_id for _, _, senate_id in linhas if senate_id is not None)
    return JsonResponse(
        {
            "deputados": [
                {"legislatura": legislatura, "id_camara": camara_id}
                for legislatura, camara_id in deputados
            ],
            "senadores": [{"id_senado": senate_id} for senate_id in senadores],
        },
        json_dumps_params={"ensure_ascii": False},
    )


def _votings_with_attribution():
    return SenateVoting.objects.select_related("ingestion_run__dataset__source")


@require_safe
def senate_voting_list(request):
    """Votações do Senado, mais recente primeiro, 50 por página (ADR 0030).

    Página além da última devolve a lista vazia (200), não 404: quem percorre as páginas num laço
    para ao ver a lista vazia. A atribuição é a da coleta mais recente entre as votações da página.
    """
    page = _page_number(request)
    if page is None:
        return _bad_request("página inválida")

    total = SenateVoting.objects.count()
    start = (page - 1) * VOTINGS_PER_PAGE
    votings = list(
        _votings_with_attribution().order_by("-voted_on", "-session_voting_code")[
            start : start + VOTINGS_PER_PAGE
        ]
    )
    newest_run = max((v.ingestion_run for v in votings), key=lambda r: r.started_at, default=None)
    return JsonResponse(
        {
            "votacoes": [
                {
                    "codigo": v.session_voting_code,
                    "data": v.voted_on.isoformat(),
                    "identificacao": v.identification,
                    "ementa": v.summary,
                    "resultado": v.result,
                    "secreta": v.secret,
                }
                for v in votings
            ],
            "pagina": page,
            "total_paginas": (total + VOTINGS_PER_PAGE - 1) // VOTINGS_PER_PAGE,
            "atribuicao": _attribution(newest_run) if newest_run else None,
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_safe
def senate_voting_detail(request, code):
    """Uma votação do Senado com os votos (ADR 0029 e 0030).

    Na votação secreta a lista sai como `participacao`, nunca como `votos`: a sigla `Votou` diz que
    o senador votou, não como (ADR 0029, decisão 6). `contagem_por_sigla` é calculada pelo polis a
    partir dos itens; `totais_da_fonte` são os do Senado, como vieram (nulos nas abertas).

    `tem_processo` diz se o polis conhece o processo da votação (existe `SenateProcess` com o mesmo
    `process_id`) **e a rota do processo serve esse código** (até 9 dígitos): a rota dá 404 para os
    desconhecidos e para os de 10 dígitos. `process_id` não aceita nulo
    no modelo, então não há caso "sem processo" por nulo.
    """
    voting = _votings_with_attribution().filter(session_voting_code=code).first()
    if voting is None:
        return JsonResponse({"erro": "não encontrado"}, status=404)

    votes = list(voting.votes.order_by("name", "senate_id"))
    # Junção por código na leitura (ADR 0029, decisão 5): quem votou e saiu da lista de exercício
    # pode não estar em `Senator`, e o link para o perfil só existe para quem está.
    with_profile = set(
        Senator.objects.filter(senate_id__in={v.senate_id for v in votes}).values_list(
            "senate_id", flat=True
        )
    )
    # Mesma junção por código, sem chave estrangeira (`SenateProcess` não aponta para a votação).
    has_process = (
        voting.process_id <= _SENATE_PROCESS_ROUTE_MAX
        and SenateProcess.objects.filter(process_id=voting.process_id).exists()
    )
    list_key = "participacao" if voting.secret else "votos"
    return JsonResponse(
        {
            "votacao": {
                "codigo": voting.session_voting_code,
                "data": voting.voted_on.isoformat(),
                "sigla": voting.type_acronym,
                "numero": voting.number,
                "ano": voting.year,
                "identificacao": voting.identification,
                "ementa": voting.summary,
                "resultado": voting.result,
                "secreta": voting.secret,
                "id_processo": voting.process_id,
                "tem_processo": has_process,
                "codigo_materia": voting.matter_id,
                "totais_da_fonte": {
                    "sim": voting.total_yes,
                    "nao": voting.total_no,
                    "abstencao": voting.total_abstention,
                },
            },
            "contagem_por_sigla": dict(Counter(v.vote_code for v in votes).most_common()),
            list_key: [
                {
                    "id_senado": v.senate_id,
                    "nome": v.name,
                    "partido": _or_none(v.party_acronym),
                    "uf": v.state,
                    "sigla": v.vote_code,
                    "tem_perfil": v.senate_id in with_profile,
                }
                for v in votes
            ],
            "atribuicao": _attribution(voting.ingestion_run),
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_safe
def senator_votes(request, senate_id):
    """Histórico de votos de um senador, mais recente primeiro, 50 por página (ADR 0030, emenda 7).

    Cada item é uma votação com o voto dele. Na votação secreta a sigla sai como `participacao` e
    a chave `voto` não existe; na aberta sai `voto` e não existe `participacao` (decisão 2 do ADR
    0030, por item). Partido e UF são os do momento do voto, não os do perfil. Senador fora de
    `Senator` dá 404, como o perfil, mesmo que tenha votado.
    """
    page = _page_number(request)
    if page is None:
        return _bad_request("página inválida")

    senator = Senator.objects.filter(senate_id=senate_id).first()
    if senator is None:
        return JsonResponse({"erro": "não encontrado"}, status=404)

    votes_of_senator = SenateVote.objects.filter(senate_id=senate_id)
    total = votes_of_senator.count()
    start = (page - 1) * VOTINGS_PER_PAGE
    votes = list(
        votes_of_senator.select_related("voting__ingestion_run__dataset__source").order_by(
            "-voting__voted_on", "-voting__session_voting_code"
        )[start : start + VOTINGS_PER_PAGE]
    )
    newest_run = max(
        (v.voting.ingestion_run for v in votes), key=lambda r: r.started_at, default=None
    )
    return JsonResponse(
        {
            "senador": {"id_senado": senator.senate_id, "nome": senator.name},
            "votos": [_senator_vote_item(v) for v in votes],
            "pagina": page,
            "total_paginas": (total + VOTINGS_PER_PAGE - 1) // VOTINGS_PER_PAGE,
            "atribuicao": _attribution(newest_run) if newest_run else None,
        },
        json_dumps_params={"ensure_ascii": False},
    )


def _senator_vote_item(vote):
    voting = vote.voting
    item = {
        "codigo": voting.session_voting_code,
        "data": voting.voted_on.isoformat(),
        "identificacao": voting.identification,
        "ementa": voting.summary,
        "resultado": voting.result,
        "secreta": voting.secret,
        "partido": _or_none(vote.party_acronym),
        "uf": vote.state,
    }
    item["participacao" if voting.secret else "voto"] = vote.vote_code
    return item


def _camara_voting_fields(voting):
    """Campos da votação da Câmara que a lista e o detalhe têm em comum (ADR 0032)."""
    return {
        "id": voting.camara_voting_id,
        "data": voting.voted_on.isoformat(),
        "orgao": voting.organ_acronym,
        "aprovacao": _or_none(voting.approval),
        "totais_da_fonte": {
            "sim": voting.total_yes,
            "nao": voting.total_no,
            "outros": voting.total_other,
        },
        "descricao": voting.description,
        "id_proposicao": voting.proposition_id,
    }


@require_safe
def camara_voting_list(request):
    """Votações da Câmara, mais recente primeiro, 50 por página (ADR 0032).

    Mesmas regras de página do Senado (ADR 0030, decisão 4). `tem_votos_nominais` vem de um
    `EXISTS` na própria consulta da página: só 1,9% das votações têm voto nominal (ADR 0031), e as
    outras só têm os totais da fonte. A ordem é determinística: o id da votação é único (mas é
    ordenado como texto, não como número).
    """
    page = _page_number(request)
    if page is None:
        return _bad_request("página inválida")

    total = CamaraVoting.objects.count()
    start = (page - 1) * VOTINGS_PER_PAGE
    votings = list(
        CamaraVoting.objects.select_related("ingestion_run__dataset__source")
        .annotate(has_votes=Exists(CamaraVote.objects.filter(voting=OuterRef("pk"))))
        .order_by("-voted_on", "-camara_voting_id")[start : start + VOTINGS_PER_PAGE]
    )
    newest_run = max((v.ingestion_run for v in votings), key=lambda r: r.started_at, default=None)
    return JsonResponse(
        {
            "votacoes": [
                {**_camara_voting_fields(v), "tem_votos_nominais": v.has_votes} for v in votings
            ],
            "pagina": page,
            "total_paginas": (total + VOTINGS_PER_PAGE - 1) // VOTINGS_PER_PAGE,
            "atribuicao": _attribution(newest_run) if newest_run else None,
        },
        json_dumps_params={"ensure_ascii": False},
    )


def _deputy_names_by_pair(pairs):
    """Nome do `Deputy` de cada par (legislatura, id da Câmara) de `pairs` que tem perfil.

    Uma consulta só para todos os pares: filtra pelas legislaturas e pelos ids (o produto cartesiano
    pode trazer pares que ninguém votou) e confere o par em Python. Só o par inteiro casa: o mesmo
    id da Câmara em outra legislatura é outro deputado.
    """
    if not pairs:
        return {}
    rows = Deputy.objects.filter(
        legislature_id__in={legislature for legislature, _ in pairs},
        camara_id__in={camara_id for _, camara_id in pairs},
    ).values_list("legislature_id", "camara_id", "name")
    return {
        (legislature, camara_id): name
        for legislature, camara_id, name in rows
        if (legislature, camara_id) in pairs
    }


def _vote_count_order(item):
    vote, quantity = item
    return (-quantity, vote is None, vote or "")


def _alphabetical_key(name):
    """Chave de ordem alfabética de um nome: sem acento e sem diferença de caixa; sem nome, no fim.

    Comparar o texto cru poria "Átila" e "Érika" depois de "Zeca" (o acento vale mais que o Z). A
    ordem não depende da collation do banco, que o ADR 0032 já registra como variável. O desempate
    (legislatura e id) vem de quem chama, na mesma chave; o banco não ordena nada.
    """
    if name is None:
        return (True, "")
    return (False, _fold(name))


def _fold(text):
    """O texto sem acento e sem diferença de caixa (NFKD, sem marcas, `casefold`)."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def _words(text):
    """As palavras `[a-z0-9]+` do texto, sem acento e sem caixa."""
    return _NAME_WORD.findall(_fold(text))


def _camara_proposition_order(link):
    origin = link.origin
    rank = (
        _PROPOSITION_ORIGIN_ORDER.index(origin)
        if origin in _PROPOSITION_ORIGIN_ORDER
        else len(_PROPOSITION_ORIGIN_ORDER)
    )
    return (rank, link.proposition.camara_id)


def _bad_request(message):
    return JsonResponse({"erro": message}, status=400, json_dumps_params={"ensure_ascii": False})


@require_safe
def camara_proposition_list(request):
    """Proposições que as votações da Câmara citam, 50 por página (ADR 0040).

    Não é o universo das proposições da Câmara: só entra o que uma votação coletada cita. Filtros
    opcionais `tipo`, `ano` e `numero`, combinados por E; um valor fora do padrão ou repetido é
    400 (nunca é ignorado: `?ano=24` devolvendo tudo pareceria um filtro que funcionou) e nada é
    consultado. A ordem é determinística: ano (sem ano por último), número e id da Câmara, do
    maior para o menor. Sem `ementa`: o texto da fonte é longo e não cabe numa lista de 50 linhas.
    """
    page = _page_number(request)
    if page is None:
        return _bad_request("página inválida")

    # Parâmetro repetido (`?tipo=1PL&tipo=PL`) é 400: `request.GET[...]` leria só o último valor.
    queryset = CamaraProposition.objects.all()
    for parameter, pattern, lookup, message in (
        ("tipo", _TYPE_FILTER, "type_acronym__iexact", "tipo inválido"),
        ("ano", _YEAR_FILTER, "year", "ano inválido"),
        ("numero", _NUMBER_FILTER, "number", "número inválido"),
    ):
        values = request.GET.getlist(parameter)
        if not values:
            continue
        if len(values) != 1 or not pattern.fullmatch(values[0]):
            return _bad_request(message)
        queryset = queryset.filter(**{lookup: values[0]})

    total = queryset.count()
    start = (page - 1) * PROPOSITIONS_PER_PAGE
    # `only`: o `Sort` roda sobre a linha já juntada, que trazia colunas largas que a resposta não
    # usa (ementa, justificativa e nota de licença). Medido (Sessão 191, 30 mil linhas, última
    # página): ~100 ms para ~39 ms; o `Sort` ainda usa disco (~9 MB, antes ~43 MB), então o custo
    # segue crescendo com as linhas. Um campo que a lista ou `_attribution` passe a ler e que falte
    # aqui vira uma consulta por linha (o teste de duas consultas pega).
    ordered = queryset.select_related("ingestion_run__dataset__source").only(
        "camara_id",
        "title",
        "type_acronym",
        "number",
        "year",
        "ingestion_run__started_at",
        "ingestion_run__source_url",
        "ingestion_run__dataset__name",
        "ingestion_run__dataset__license_id",
        "ingestion_run__dataset__license_url",
        "ingestion_run__dataset__source__name",
    )
    ordered = ordered.order_by(F("year").desc(nulls_last=True), "-number", "-camara_id")
    propositions = list(ordered[start : start + PROPOSITIONS_PER_PAGE])
    newest_run = max(
        (p.ingestion_run for p in propositions), key=lambda r: r.started_at, default=None
    )
    return JsonResponse(
        {
            "proposicoes": [
                {
                    "id_camara": p.camara_id,
                    "titulo": p.title,
                    "tipo": p.type_acronym,
                    "numero": p.number,
                    "ano": p.year,
                }
                for p in propositions
            ],
            "pagina": page,
            "total_paginas": (total + PROPOSITIONS_PER_PAGE - 1) // PROPOSITIONS_PER_PAGE,
            "atribuicao": _attribution(newest_run) if newest_run else None,
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_safe
def proposition_lookup(request):
    """Atalho de busca por identificação: `PL 1234/2024` (P-27 (5); ADR 0040 e 0041).

    Acha as proposições da Câmara e os processos do Senado pela sigla, o número e, se vier, o ano
    (`SIGLA NÚMERO` ou `SIGLA NÚMERO/ANO`). Não é busca de texto: outro texto, inclusive o de uma
    busca de pessoa, é 200 com as duas listas vazias e nenhuma consulta (nunca 400). Sem ementa,
    no máximo `LOOKUP_MAX` de cada fonte; `proposicoes_truncado` e `processos_truncado` dizem se
    a fonte tinha mais (consulta-se `LOOKUP_MAX + 1`). Câmara: sigla sem diferença de caixa,
    número e ano exatos. Senado: a identificação começa por `SIGLA NÚMERO/` (a barra impede
    `PL 1` de casar `PL 12/2024`; o espaço depois da sigla, `PL` de casar `PLC`), e o ano, se
    vier, é o do TEXTO da identificação, não o da data de apresentação.
    """
    # `q` repetido conta como texto fora da forma (200 vazio, ADR 0042): `request.GET[...]` leria
    # só o último valor.
    values = request.GET.getlist("q")
    # O NBSP (copiado de um site) vira espaço comum; o resto fora do formato não casa.
    match = _LOOKUP_PATTERN.fullmatch((values[0] if len(values) == 1 else "").replace(" ", " "))
    propositions, processes = [], []
    if match:
        acronym, number, year = match.groups()
        found = CamaraProposition.objects.filter(type_acronym__iexact=acronym, number=int(number))
        if year:
            found = found.filter(year=int(year))
        found = found.select_related("ingestion_run__dataset__source").only(
            "camara_id", "title", "type_acronym", "number", "year", *_ATTRIBUTION_FIELDS
        )
        found = found.order_by(F("year").desc(nulls_last=True), "-camara_id")
        propositions = list(found[: LOOKUP_MAX + 1])
        process_found = SenateProcess.objects.filter(
            identification__istartswith=f"{acronym} {int(number)}/{year or ''}"
        )
        process_found = process_found.select_related("ingestion_run__dataset__source").only(
            "process_id", "identification", "document_type", "presented_on", *_ATTRIBUTION_FIELDS
        )
        processes = list(process_found.order_by("-presented_on", "-process_id")[: LOOKUP_MAX + 1])
    propositions_truncated = len(propositions) > LOOKUP_MAX
    processes_truncated = len(processes) > LOOKUP_MAX
    propositions, processes = propositions[:LOOKUP_MAX], processes[:LOOKUP_MAX]

    newest_proposition_run = max(
        (p.ingestion_run for p in propositions), key=_started, default=None
    )
    newest_process_run = max((p.ingestion_run for p in processes), key=_started, default=None)
    return JsonResponse(
        {
            "proposicoes": [
                {
                    "id_camara": p.camara_id,
                    "titulo": p.title,
                    "tipo": p.type_acronym,
                    "numero": p.number,
                    "ano": p.year,
                }
                for p in propositions
            ],
            "processos": [
                {
                    "codigo": p.process_id,
                    "identificacao": p.identification,
                    "tipo": p.document_type,
                    "data_de_apresentacao": p.presented_on.isoformat(),
                }
                for p in processes
            ],
            "proposicoes_truncado": propositions_truncated,
            "processos_truncado": processes_truncated,
            "atribuicao_das_proposicoes": (
                _attribution(newest_proposition_run) if newest_proposition_run else None
            ),
            "atribuicao_dos_processos": (
                _attribution(newest_process_run) if newest_process_run else None
            ),
        },
        json_dumps_params={"ensure_ascii": False},
    )


def _name_matches(name, query_words):
    """Cada palavra da consulta é começo de alguma palavra do nome.

    Com apóstrofo, o nome vale dos dois jeitos: "D'Ávila" tem as palavras `d`, `avila` e `davila`.
    """
    words = _words(name) + _words(name.translate(_APOSTROPHES))
    return all(any(word.startswith(wanted) for word in words) for wanted in query_words)


def _search_parliamentarians(query_words):
    """Deputados e senadores em exercício cujo nome casa, em ordem alfabética (ADR 0046).

    Duas consultas, cada uma com todos os em exercício (centenas); a comparação é em Python, e o
    texto do usuário não vira SQL.
    """
    deputies = (
        Deputy.objects.filter(in_office=True)
        .select_related("ingestion_run__dataset__source")
        .only(
            "legislature_id",
            "camara_id",
            "name",
            "party_acronym",
            "state",
            *_ATTRIBUTION_FIELDS,
        )
    )
    senators = (
        Senator.objects.filter(in_office=True)
        .select_related("ingestion_run__dataset__source")
        .only("senate_id", "name", "party_acronym", "state", *_ATTRIBUTION_FIELDS)
    )
    return (
        sorted(
            (d for d in deputies if _name_matches(d.name, query_words)),
            key=lambda d: (_alphabetical_key(d.name), d.legislature_id, d.camara_id),
        ),
        sorted(
            (s for s in senators if _name_matches(s.name, query_words)),
            key=lambda s: (_alphabetical_key(s.name), s.senate_id),
        ),
    )


@require_safe
def parliamentarian_search(request):
    """Parlamentares em exercício pelo nome: `?q=` (ADR 0046).

    Cada palavra da consulta é começo de alguma palavra do nome, sem acento e sem caixa; sem
    tolerância a erro de digitação e sem corte. `q` ausente ou repetido, ou com menos de 2 letras
    ou dígitos, é 200 vazio sem consultar o banco (como o atalho de proposições, ADR 0042). A
    consulta é cortada em `_QUERY_MAX_CHARS` ANTES de normalizar (um caractere pode virar 18).
    """
    values = request.GET.getlist("q")
    words = _words(values[0][:_QUERY_MAX_CHARS]) if len(values) == 1 else []
    deputies, senators = [], []
    if sum(len(word) for word in words) >= _QUERY_MIN_CHARS:
        deputies, senators = _search_parliamentarians(words)

    newest_deputy_run = max((d.ingestion_run for d in deputies), key=_started, default=None)
    newest_senator_run = max((s.ingestion_run for s in senators), key=_started, default=None)
    return JsonResponse(
        {
            "deputados": [_deputy_item(d) for d in deputies],
            "senadores": [_senator_item(s) for s in senators],
            "atribuicao_dos_deputados": (
                _attribution(newest_deputy_run) if newest_deputy_run else None
            ),
            "atribuicao_dos_senadores": (
                _attribution(newest_senator_run) if newest_senator_run else None
            ),
        },
        json_dumps_params={"ensure_ascii": False},
    )


def _camara_proposition_fields(proposition):
    """Os campos da proposição que a API mostra, um a um (ADR 0033): sem `uri` nem id interno."""
    return {
        "id_camara": proposition.camara_id,
        "titulo": proposition.title,
        "tipo": proposition.type_acronym,
        "numero": proposition.number,
        "ano": proposition.year,
        "ementa": _or_none(proposition.ementa),
    }


def _camara_proposition_item(link, step_totals):
    """Uma proposição da votação (ADR 0033), com quantas tramitações de 2026 ela tem (ADR 0035)."""
    proposition = link.proposition
    return {
        **_camara_proposition_fields(proposition),
        "origem": link.origin,
        "total_tramitacoes": step_totals.get(str(proposition.camara_id), 0),
    }


def _step_totals(proposition_ids):
    """Tramitações por id de proposição, numa consulta só (ADR 0035, decisão 8).

    A tramitação guarda o id em TEXTO e sem chave para a proposição (ADR 0034): a junção é aqui, e
    `IN` compara o texto inteiro, nunca um prefixo. Sem proposição na votação, nenhuma consulta.
    """
    ids = [str(proposition_id) for proposition_id in proposition_ids]
    if not ids:
        return {}
    rows = (
        CamaraPropositionStep.objects.filter(camara_proposition_id__in=ids)
        .values("camara_proposition_id")
        .annotate(total=Count("id"))
        .order_by()
    )
    return {row["camara_proposition_id"]: row["total"] for row in rows}


@require_safe
def camara_voting_detail(request, voting_id):
    """Uma votação da Câmara com os votos nominais, se houver (ADR 0031 e 0032).

    `voto` vazio é "sem posição registrada": sai `null`, nunca string vazia nem chave ausente.
    `nome` só sai para quem tem `Deputy` (junção por legislatura e id na leitura; o voto não guarda
    nome, ADR 0005). `contagem_por_voto` é calculada pelo polis a partir dos itens, separada de
    `totais_da_fonte`, que ficam como a fonte os mandou (0/0/0 numa votação sem voto nominal não é
    uma contagem: a fonte não informou). `atribuicao` é a do conjunto de votações e
    `atribuicao_dos_votos` a do conjunto de votos (nula se não há votos). Os votos saem em ordem
    alfabética de nome (sem acento nem caixa), quem não tem perfil por último, e o empate fica por
    legislatura e id (ADR 0032, emenda 4). `proposicoes` são TODAS as da votação (até 213 medidas),
    por origem e depois por id numérico, com `ano` e `ementa` vazios como `null`;
    `atribuicao_das_proposicoes` é a da coleta mais recente entre elas, nula se não há (emenda 5).
    """
    voting = (
        CamaraVoting.objects.select_related("ingestion_run__dataset__source")
        .filter(camara_voting_id=voting_id)
        .first()
    )
    if voting is None:
        return JsonResponse({"erro": "não encontrado"}, status=404)

    votes = list(voting.votes.select_related("ingestion_run__dataset__source"))
    names = _deputy_names_by_pair({(v.legislature_id, v.camara_id) for v in votes})
    votes.sort(
        key=lambda v: (
            _alphabetical_key(names.get((v.legislature_id, v.camara_id))),
            v.legislature_id,
            v.camara_id,
        )
    )
    counts = Counter(_or_none(v.vote) for v in votes)
    # Os votos vêm de outro conjunto (`camara/votos-2026`) que a votação (`camara/votacoes-2026`):
    # a fonte dos votos é citada à parte, pela coleta mais recente entre eles (ADR 0008, decisão 3).
    newest_votes_run = max(
        (v.ingestion_run for v in votes), key=lambda r: r.started_at, default=None
    )
    # As proposições vêm de mais dois conjuntos; a ligação guarda o id da votação em texto, sem
    # chave (ADR 0033), e a atribuição é a da coleta mais recente entre elas.
    links = sorted(
        CamaraVotingProposition.objects.filter(
            camara_voting_id=voting.camara_voting_id
        ).select_related("proposition", "ingestion_run__dataset__source"),
        key=_camara_proposition_order,
    )
    newest_propositions_run = max(
        (link.ingestion_run for link in links), key=_started, default=None
    )
    step_totals = _step_totals(link.proposition.camara_id for link in links)
    return JsonResponse(
        {
            "votacao": _camara_voting_fields(voting),
            "votos": [
                {
                    "legislatura": v.legislature_id,
                    "id_camara": v.camara_id,
                    "partido": _or_none(v.party_acronym),
                    "voto": _or_none(v.vote),
                    "tem_perfil": (v.legislature_id, v.camara_id) in names,
                    "nome": names.get((v.legislature_id, v.camara_id)),
                }
                for v in votes
            ],
            "contagem_por_voto": [
                {"voto": vote, "quantidade": quantity}
                for vote, quantity in sorted(counts.items(), key=_vote_count_order)
            ],
            "proposicoes": [_camara_proposition_item(link, step_totals) for link in links],
            "atribuicao": _attribution(voting.ingestion_run),
            "atribuicao_dos_votos": _attribution(newest_votes_run) if newest_votes_run else None,
            "atribuicao_das_proposicoes": (
                _attribution(newest_propositions_run) if newest_propositions_run else None
            ),
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_safe
def deputy_votes(request, legislature, camara_id):
    """Histórico de votos de um deputado da Câmara, mais recente primeiro, 50 por página.

    O inverso de `camara_voting_detail`: cada item é uma votação com o voto dele. Mesmas regras de
    página do Senado (ADR 0030, decisão 4) e a mesma ordem da lista da Câmara (ADR 0032). O voto
    não tem chave para `Deputy` (ADR 0031): o histórico é o das linhas com o par (legislatura, id
    da Câmara), e deputado sem `Deputy` para o par dá 404, como o perfil, mesmo que tenha votado.
    `voto` vazio sai `null` e `partido` é o do momento do voto. Duas atribuições, como o detalhe da
    votação (ADR 0008, decisão 3; ADR 0032, emenda 2): `atribuicao_dos_votos` é a da coleta de
    VOTOS mais recente entre os itens da página e `atribuicao_das_votacoes` a da coleta de
    VOTAÇÕES mais recente entre as votações da página (de onde vêm data, órgão, descrição e
    aprovação). Ambas são nulas numa página sem votos. O nome do deputado vem de outro conjunto,
    citado no perfil.
    """
    page = _page_number(request)
    if page is None:
        return _bad_request("página inválida")

    deputy = Deputy.objects.filter(legislature_id=legislature, camara_id=camara_id).first()
    if deputy is None:
        return JsonResponse({"erro": "não encontrado"}, status=404)

    votes_of_deputy = CamaraVote.objects.filter(legislature_id=legislature, camara_id=camara_id)
    total = votes_of_deputy.count()
    start = (page - 1) * VOTINGS_PER_PAGE
    newest_first = votes_of_deputy.select_related(
        "ingestion_run__dataset__source", "voting__ingestion_run__dataset__source"
    ).order_by("-voting__voted_on", "-voting__camara_voting_id")
    votes = list(newest_first[start : start + VOTINGS_PER_PAGE])
    newest_votes_run = max((v.ingestion_run for v in votes), key=_started, default=None)
    newest_votings_run = max((v.voting.ingestion_run for v in votes), key=_started, default=None)
    return JsonResponse(
        {
            "deputado": {
                "legislatura": deputy.legislature_id,
                "id_camara": deputy.camara_id,
                "nome": deputy.name,
            },
            "votos": [_deputy_vote_item(v) for v in votes],
            "pagina": page,
            "total_paginas": (total + VOTINGS_PER_PAGE - 1) // VOTINGS_PER_PAGE,
            "atribuicao_das_votacoes": (
                _attribution(newest_votings_run) if newest_votings_run else None
            ),
            "atribuicao_dos_votos": _attribution(newest_votes_run) if newest_votes_run else None,
        },
        json_dumps_params={"ensure_ascii": False},
    )


def _started(run):
    return run.started_at


def _camara_step_order(step):
    """Hora, depois `sequencia` (nula por último), órgão e descrição: tudo em Python, para não
    depender da collation do banco (ADR 0035, decisão 5)."""
    return (
        step.occurred_at,
        step.sequence is None,
        step.sequence or 0,
        step.organ_code,
        step.description,
    )


def _camara_step_item(step):
    return {
        "sequencia": step.sequence,
        "data_hora": step.occurred_at.astimezone(_BRASILIA).isoformat(),
        "orgao": step.organ_code,
        "descricao": step.description,
    }


@require_safe
def camara_proposition_detail(request, proposition_id):
    """Uma proposição da Câmara com as tramitações de 2026 (ADR 0035).

    404 se o polis não conhece a proposição, mesmo havendo tramitações: a tramitação não tem chave
    para ela (ADR 0034) e a rota é quem decide o que existe. Proposição conhecida sem tramitação é
    200 com `tramitacoes: []` e `atribuicao_das_tramitacoes: null`. `data_hora` sai com `-03:00`.
    São todas as tramitações (até 98 medidas), sem paginação; duas consultas no 200.
    """
    camara_id = int(proposition_id)
    if camara_id > _INT32_MAX:
        return JsonResponse({"erro": "não encontrado"}, status=404)
    proposition = (
        CamaraProposition.objects.select_related("ingestion_run__dataset__source")
        .filter(camara_id=camara_id)
        .first()
    )
    if proposition is None:
        return JsonResponse({"erro": "não encontrado"}, status=404)

    steps = sorted(
        CamaraPropositionStep.objects.filter(camara_proposition_id=str(camara_id)).select_related(
            "ingestion_run__dataset__source"
        ),
        key=_camara_step_order,
    )
    newest_run = max((step.ingestion_run for step in steps), key=_started, default=None)
    return JsonResponse(
        {
            "proposicao": _camara_proposition_fields(proposition),
            "tramitacoes": [_camara_step_item(step) for step in steps],
            "atribuicao_da_proposicao": _attribution(proposition.ingestion_run),
            "atribuicao_das_tramitacoes": _attribution(newest_run) if newest_run else None,
        },
        json_dumps_params={"ensure_ascii": False},
    )


def _senate_document_url(url):
    """A URL do documento só sai se for `https` e o host for exatamente o permitido (ADR 0038,
    decisão 3). Compara-se o `hostname` já separado: `endswith` ou `in` na string aceitaria
    `legis.senado.gov.br.evil.com`, e `legis.senado.gov.br@evil.com` tem o host `evil.com`."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme == "https" and host == _SENATE_DOCUMENT_HOST:
        return url
    return None


def _senate_process_fields(process):
    updated = process.updated_at_source
    return {
        "codigo": process.process_id,
        "codigo_da_materia": process.matter_id,
        "identificacao": process.identification,
        "tipo": process.document_type,
        "ementa": _or_none(process.summary),
        "data_de_apresentacao": process.presented_on.isoformat(),
        "situacao": _or_none(process.situation),
        "data_da_situacao": process.situation_on.isoformat() if process.situation_on else None,
        "ultima_atualizacao_na_fonte": (
            updated.astimezone(_BRASILIA).isoformat() if updated else None
        ),
        "endereco_do_documento": _senate_document_url(process.document_url),
    }


def _senate_step_order(step):
    """Data e hora, depois o código do informe (número): em Python, sem a collation (ADR 0038)."""
    return (step.occurred_at, step.step_id)


def _senate_step_item(step):
    return {
        "codigo": step.step_id,
        "data_hora": step.occurred_at.astimezone(_BRASILIA).isoformat(),
        "ente": step.entity_acronym,
        "colegiado": _or_none(step.collegiate_acronym),
        "situacao": _or_none(step.situation_acronym),
    }


@require_safe
def senate_process_list(request):
    """Processos que as votações do Senado citam, 50 por página (ADR 0041).

    Não é o universo dos processos do Senado: só entra o que uma votação coletada cita (ADR 0036).
    Filtros opcionais `tipo` (a sigla no começo da identificação, como `PEC` em `PEC 1/2026`, sem
    diferença de caixa) e `ano` (o ano da data de apresentação, não o do texto da identificação),
    combinados por E; um valor fora do padrão ou repetido é 400 (nunca é ignorado) e nada é
    consultado. A ordem é determinística: data de apresentação e código do processo, do maior para
    o menor. Sem `ementa` (ADR 0038, decisão 2). A identificação tem a sigla e um espaço no começo
    nas formas medidas, da forma de `PEC 1/2026`, `REQ 1/2026 - CDIR`,
    `PL 1/2026 (Substitutivo-CD)` e `R.S 1/2026` (`fontes/senado-processo-ids.md`, 3.467 itens de
    `?ano=2026`), mas 40 dos processos em tramitação não têm "SIGLA número/" no começo (só
    `MPV 2167-53/2001` foi visto): um processo sem a sigla e o espaço no começo não casa o filtro
    de `tipo`, e aparece sem filtro. `ano=0000` é inválido (400).
    """
    page = _page_number(request)
    if page is None:
        return _bad_request("página inválida")

    # Parâmetro repetido (`?tipo=1PL&tipo=PL`) é 400: `request.GET[...]` leria só o último valor.
    queryset = SenateProcess.objects.all()
    acronyms = request.GET.getlist("tipo")
    if acronyms:
        if len(acronyms) != 1 or not _SENATE_TYPE_FILTER.fullmatch(acronyms[0]):
            return _bad_request("tipo inválido")
        # Com o espaço, `PL` não casa `PLC 7/2024`. O Django escapa os curingas do LIKE de
        # qualquer forma; o padrão ASCII só mantém a entrada pequena e previsível.
        queryset = queryset.filter(identification__istartswith=f"{acronyms[0]} ")
    years = request.GET.getlist("ano")
    if years:
        if len(years) != 1 or not _PRESENTATION_YEAR_FILTER.fullmatch(years[0]):
            return _bad_request("ano inválido")
        queryset = queryset.filter(presented_on__year=int(years[0]))

    total = queryset.count()
    start = (page - 1) * PROCESSES_PER_PAGE
    ordered = queryset.select_related("ingestion_run__dataset__source")
    ordered = ordered.order_by("-presented_on", "-process_id")
    processes = list(ordered[start : start + PROCESSES_PER_PAGE])
    newest_run = max((p.ingestion_run for p in processes), key=_started, default=None)
    return JsonResponse(
        {
            "processos": [
                {
                    "codigo": p.process_id,
                    "identificacao": p.identification,
                    "tipo": p.document_type,
                    "data_de_apresentacao": p.presented_on.isoformat(),
                }
                for p in processes
            ],
            "pagina": page,
            "total_paginas": (total + PROCESSES_PER_PAGE - 1) // PROCESSES_PER_PAGE,
            "atribuicao": _attribution(newest_run) if newest_run else None,
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_safe
def senate_process_detail(request, process_id):
    """Um processo do Senado com os informes e as votações que o citam (ADR 0038).

    404 se o polis não conhece o processo, mesmo havendo informes ou votações: nenhum dos dois tem
    chave estrangeira para o processo (ADR 0037, decisão 7; ADR 0029, decisão 5) e a rota é quem
    decide o que existe. Processo conhecido sem informe é 200 com `informes: []` e
    `atribuicao_dos_informes: null`; sem votação, `votacoes: []` e `atribuicao_das_votacoes: null`.
    O padrão da rota já limita o código a 9 dígitos (abaixo do int32). Três consultas no 200, sem
    paginação. Máximo medido de informes: 90. Máximo medido de votações por processo: 6 (90
    votações em 71 processos, banco de desenvolvimento, 2026-12-01; ADR 0038, adendo). Sem teto:
    `SenateVoting` só acumula, então se a coleta crescer ordens de grandeza, repetir a medição.
    """
    code = int(process_id)
    process = (
        SenateProcess.objects.select_related("ingestion_run__dataset__source")
        .filter(process_id=code)
        .first()
    )
    if process is None:
        return JsonResponse({"erro": "não encontrado"}, status=404)

    steps = sorted(
        SenateProcessStep.objects.filter(process_id=code).select_related(
            "ingestion_run__dataset__source"
        ),
        key=_senate_step_order,
    )
    newest_run = max((step.ingestion_run for step in steps), key=_started, default=None)
    votings = list(
        _votings_with_attribution()
        .filter(process_id=code)
        .order_by("-voted_on", "-session_voting_code")
    )
    newest_voting_run = max((v.ingestion_run for v in votings), key=_started, default=None)
    return JsonResponse(
        {
            "processo": _senate_process_fields(process),
            "informes": [_senate_step_item(step) for step in steps],
            "votacoes": [
                {
                    "codigo": v.session_voting_code,
                    "data": v.voted_on.isoformat(),
                    "identificacao": v.identification,
                    "resultado": v.result,
                    "secreta": v.secret,
                }
                for v in votings
            ],
            "atribuicao_do_processo": _attribution(process.ingestion_run),
            "atribuicao_dos_informes": _attribution(newest_run) if newest_run else None,
            "atribuicao_das_votacoes": (
                _attribution(newest_voting_run) if newest_voting_run else None
            ),
        },
        json_dumps_params={"ensure_ascii": False},
    )


def _deputy_vote_item(vote):
    voting = vote.voting
    return {
        "id": voting.camara_voting_id,
        "data": voting.voted_on.isoformat(),
        "orgao": voting.organ_acronym,
        "descricao": voting.description,
        "aprovacao": _or_none(voting.approval),
        "id_proposicao": voting.proposition_id,
        "partido": _or_none(vote.party_acronym),
        "voto": _or_none(vote.vote),
    }
