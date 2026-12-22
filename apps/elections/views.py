"""API interna de leitura do perfil da pessoa (ADR 0015, decisão 2; ADR 0009, fatia 3).

Não é a API pública do ADR 0013: não é contrato, não é documentada e só deve ser alcançável pela
rede privada do Compose. O que sai é montado campo a campo, numa lista explícita: campo novo
em um modelo nunca vaza sem alguém decidir (ADR 0005). O nome social e os ids internos não
estão na lista. Toda candidatura leva a atribuição da fonte (ADR 0008, decisão 3).
"""

from django.db.models import Max
from django.http import JsonResponse
from django.views.decorators.http import require_safe

from .models import CandidacyVotes, Person
from .search import buscar


def _or_none(value):
    return value or None


# Cargos que o `consulta_cand` traz e o arquivo de votos do TSE não: 938 de 938 sem linha de votos
# (medido na Sessão 154, 2026-12-02; ADR 0039). Só os nomes medidos: outro nome não recebe a marca.
_OFFICES_WITHOUT_VOTES_IN_SOURCE = frozenset(
    {"1º suplente", "2º suplente", "vice-governador", "vice-presidente"}
)


def _attribution(run, generated_at):
    """Origem de um dado: a execução que o coletou e o instante de geração dela pela fonte.

    A candidatura e os votos vêm de conjuntos e cargas diferentes, cada um com a própria licença.
    """
    dataset = run.dataset
    return {
        "fonte": dataset.source.name,
        "conjunto": dataset.name,
        "coletado_em": run.started_at.isoformat(),
        "gerado_pela_fonte_em": generated_at.isoformat(),
        "url_origem": run.source_url,
        "licenca": {"id": dataset.license_id, "url": _or_none(dataset.license_url)},
    }


def _votes(candidacy):
    """Votos somados da candidatura (ADR 0039), ou `None` se a fonte não trouxe linha dela.

    Sem linha é `None`, nunca zero: "0 votos" afirmaria uma apuração que não temos. `getattr`
    porque a ausência da relação reversa levanta uma subclasse de `AttributeError`. `rows_summed`
    não sai: linhas de município e zona não significam nada para quem lê.
    """
    votes = getattr(candidacy, "votes", None)
    if votes is None:
        return None
    return {
        "nominais": votes.nominal_votes,
        "validos": votes.valid_votes,
        "destinacao": _or_none(votes.destination),
        "atribuicao": _attribution(votes.ingestion_run, votes.source_generated_at),
    }


def _office_without_votes_in_source(candidacy, votes):
    """`True` só se a candidatura está sem linha de votos **e** o cargo é um dos medidos.

    Titular sem linha de votos (1.513 em 2026-12-05) fica `False`: a causa não foi medida. Ele tem
    a nota própria de `sem_votos_na_fonte` (só com a coleta feita). O nome é comparado sem caixa e
    sem espaço nas pontas.
    """
    return votes is None and _is_office_without_votes(candidacy)


def _is_office_without_votes(candidacy):
    return candidacy.office_name.strip().casefold() in _OFFICES_WITHOUT_VOTES_IN_SOURCE


def _wants_file_note(candidacy, votes):
    """Titular sem linha de votos: a única candidatura que pode levar a nota do arquivo."""
    return votes is None and not _is_office_without_votes(candidacy)


def _file_dates_by_election(candidacies):
    """Data de geração do arquivo de votos de cada eleição que já teve coleta (ADR 0039).

    Só entram as eleições de candidaturas que podem levar a nota de "o arquivo não traz votos":
    sem linha de votos e fora dos cargos de vice e suplente (esses têm a nota própria). Uma
    eleição conta como coletada se **alguma** candidatura dela tem linha de votos; a data é a
    carga mais recente (`Max`). É um proxy, não o estado da carga: uma coleta que gravou zero
    linhas não aparece (falha fechada, a tela fica sem nota). Uma consulta por perfil, para o
    número de consultas não crescer com as candidaturas.
    """
    election_ids = {
        candidacy.election_id
        for candidacy in candidacies
        if _wants_file_note(candidacy, getattr(candidacy, "votes", None))
    }
    if not election_ids:
        return {}
    rows = (
        CandidacyVotes.objects.filter(candidacy__election_id__in=election_ids)
        .values("candidacy__election_id")
        .annotate(latest=Max("source_generated_at"))
    )
    return {row["candidacy__election_id"]: row["latest"] for row in rows}


def _candidacy(candidacy, file_dates):
    election = candidacy.election
    votes = _votes(candidacy)
    file_date = None
    if _wants_file_note(candidacy, votes):
        file_date = file_dates.get(candidacy.election_id)
    federation = None
    if candidacy.federation_acronym or candidacy.federation_name:
        federation = {"sigla": candidacy.federation_acronym, "nome": candidacy.federation_name}
    coalition = None
    if candidacy.coalition_name or candidacy.coalition_composition:
        coalition = {
            "nome": candidacy.coalition_name,
            "composicao": candidacy.coalition_composition,
        }
    return {
        "eleicao": {
            "codigo": election.tse_code,
            "turno": election.round,
            "ano": election.year,
            "descricao": election.description,
            "data": election.date.isoformat(),
        },
        "cargo": candidacy.office_name,
        "abrangencia": candidacy.scope,
        "uf": candidacy.state,
        "unidade_eleitoral": {
            "codigo": candidacy.electoral_unit_code,
            "nome": candidacy.electoral_unit_name,
        },
        "numero_urna": candidacy.ballot_number,
        "partido": {
            "numero": candidacy.party_number,
            "sigla": candidacy.party_acronym,
            "nome": candidacy.party_name,
        },
        "federacao": federation,
        "coligacao": coalition,
        "situacao": _or_none(candidacy.status_name),
        "resultado": _or_none(candidacy.result_name),
        "votos": votes,
        "cargo_sem_votos_na_fonte": _office_without_votes_in_source(candidacy, votes),
        # `null` ou a data do arquivo de votos que não trouxe esta candidatura: a página diz só
        # isso, nunca zero voto nem a causa (que não foi medida).
        "sem_votos_na_fonte": (
            {"gerado_pela_fonte_em": file_date.isoformat()} if file_date else None
        ),
        "atribuicao": _attribution(candidacy.ingestion_run, candidacy.source_generated_at),
    }


@require_safe
def person_search(request):
    # Parâmetro repetido: `request.GET.get` leria só o último valor. Filtro repetido é 400, como
    # nas listas; `q` repetido é 200 vazio, como nas outras buscas (ADRs 0042 e 0046).
    for name, message in (("uf", "uf inválida"), ("partido", "partido inválido")):
        if len(request.GET.getlist(name)) > 1 and (
            name == "uf" or len(request.GET.getlist("q")) == 1
        ):
            return JsonResponse(
                {"erro": message}, status=400, json_dumps_params={"ensure_ascii": False}
            )
    texts = request.GET.getlist("q")
    return JsonResponse(
        {
            "resultados": buscar(
                texts[0] if len(texts) == 1 else "",
                uf=request.GET.get("uf"),
                partido=request.GET.get("partido"),
            )
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_safe
def person_profile(request, cycle, candidate_id):
    person = Person.objects.filter(cycle_year=cycle, tse_candidate_id=candidate_id).first()
    if person is None:
        return JsonResponse({"erro": "não encontrado"}, status=404)
    candidacies = person.candidacies.select_related(
        "election",
        "ingestion_run__dataset__source",
        "votes__ingestion_run__dataset__source",
    ).order_by("election__round", "election__tse_code")
    candidacies = list(candidacies)
    file_dates = _file_dates_by_election(candidacies)
    return JsonResponse(
        {
            "pessoa": {
                "ciclo": person.cycle_year,
                "id_tse": person.tse_candidate_id,
                "nome": person.public_name,
            },
            "candidaturas": [_candidacy(candidacy, file_dates) for candidacy in candidacies],
        },
        json_dumps_params={"ensure_ascii": False},
    )
