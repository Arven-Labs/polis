"""API interna de leitura do perfil da pessoa (ADR 0015, decisão 2; ADR 0009, fatia 3).

Não é a API pública do ADR 0013: não é contrato, não é documentada e só deve ser alcançável pela
rede privada do Compose. O que sai é montado campo a campo, numa lista explícita: campo novo
em um modelo nunca vaza sem alguém decidir (ADR 0005). O nome social e os ids internos não
estão na lista. Toda candidatura leva a atribuição da fonte (ADR 0008, decisão 3).
"""

from django.http import JsonResponse
from django.views.decorators.http import require_safe

from .models import Person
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

    Titular sem linha de votos (1.492 em 2026-12-02) fica `False`: a causa não foi medida e a página
    não diz nada. O nome é comparado sem caixa e sem espaço nas pontas.
    """
    name = candidacy.office_name.strip().casefold()
    return votes is None and name in _OFFICES_WITHOUT_VOTES_IN_SOURCE


def _candidacy(candidacy):
    election = candidacy.election
    votes = _votes(candidacy)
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
        "sem_votos_na_fonte": None,  # esqueleto: a implementação vem depois dos testes
        "atribuicao": _attribution(candidacy.ingestion_run, candidacy.source_generated_at),
    }


@require_safe
def person_search(request):
    return JsonResponse(
        {
            "resultados": buscar(
                request.GET.get("q", ""),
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
    return JsonResponse(
        {
            "pessoa": {
                "ciclo": person.cycle_year,
                "id_tse": person.tse_candidate_id,
                "nome": person.public_name,
            },
            "candidaturas": [_candidacy(candidacy) for candidacy in candidacies],
        },
        json_dumps_params={"ensure_ascii": False},
    )
