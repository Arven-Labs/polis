"""Propõe ligações parlamentar × pessoa do TSE a partir dos campos internos (ADR 0047).

Regras (fatia 2):
- Casamento por nome civil normalizado (sem acento, maiúsculo, só letras/dígitos, espaços
  colapsados) e data de nascimento exata, contra todas as `Person` com identidade usável no
  banco (hoje só o ciclo 2026). A UF de nascimento é conferência: divergência ou ausência não
  impede a proposta; as duas UFs e os atributos que casaram vão para a evidência da linha.
- Parlamentar com `civil_name` vazio, normalizando vazio ou `birth_date` nulo é ignorado (não
  entra em `with_identity`). Com zero candidatos é `unpaired`; com mais de um (homônimos com a
  mesma data) é `ambiguous` e não propõe.
- Par que já tem linha em qualquer estado (`proposed`, `confirmed`, `refused`, `revoked`) é
  `existing` quando o candidato atual é único e coincide e não é re-proposto; rodar de novo é
  idempotente. `unpaired`/`ambiguous`/`existing` olham o casamento atual: uma linha cuja `Person`
  mudou de nome/data pode aparecer como `unpaired`/`ambiguous`, e um nome novo que casa pode gerar
  proposta para outra `Person` (1:N). A unicidade do banco é a última barreira contra duplicata.
- Só cria linhas novas em `proposed`; nunca altera campos das origens nem faz rede. Uma
  transação para ler e gravar. As mensagens e a saída citam só contagens, nunca nomes ou valores.
- As linhas de `Deputy` e `Senator` lidas são travadas com `select_for_update` até o fim da
  transação; os pares já ligados e as `Person` são lidos depois das travas, nessa ordem. Uma
  segunda execução simultânea espera e conta como `existing` o que a primeira criou. Uma
  retirada da Câmara concorrente espera e depois apaga as ligações recém-criadas, ou o comando
  vê os campos já limpos e não propõe. A retirada do TSE concorrente tem a FK `CASCADE` como
  barreira: um par novo cuja `Person` é apagada depois de lida falha com `IntegrityError` da FK
  e não deixa ligação (exercitada em `tests/test_person_link_concurrency.py`).

Cobertura: todas as linhas de `Deputy` (qualquer legislatura) e de `Senator` com identidade, e
todas as `Person` do banco. Se dois ciclos tiverem o mesmo nome civil normalizado e a mesma data
para a mesma pessoa, o par fica ambíguo pela regra atual (limite escrito no ADR 0047).
"""

import unicodedata
from dataclasses import dataclass

from django.db import transaction

from apps.elections.models import Person

from .models import Deputy, ParliamentarianPersonLink, Senator

READ_CHUNK = 2000


@dataclass(frozen=True)
class Result:
    """Contagens da chamada.

    `with_identity` exclui nome civil vazio, só pontuação (normaliza vazio) ou `birth_date` nulo;
    `with_identity = proposed + existing + unpaired + ambiguous`.
    """

    deputies: int
    senators: int
    with_identity: int
    persons: int
    proposed: int
    existing: int
    unpaired: int
    ambiguous: int


def normalize_civil_name(value):
    """Chave de nome civil: sem acento, maiúscula, só letras/dígitos, espaços colapsados."""
    if not value:
        return ""
    decomposto = unicodedata.normalize("NFKD", value)
    sem_acento = "".join(char for char in decomposto if not unicodedata.combining(char))
    pontos = "".join(char if char.isalnum() else " " for char in sem_acento.upper())
    return " ".join(pontos.split())


def _person_candidates():
    """Índice `(nome normalizado, data) -> [(pk, uf)]` e quantas `Person` usáveis existem."""
    indice = {}
    pessoas = 0
    linhas = Person.objects.order_by("pk").values_list(
        "pk", "civil_name", "birth_date", "birth_state"
    )
    for pk, civil_name, birth_date, birth_state in linhas.iterator(chunk_size=READ_CHUNK):
        if not civil_name or birth_date is None:
            continue
        nome = normalize_civil_name(civil_name)
        if not nome:
            continue
        pessoas += 1
        indice.setdefault((nome, birth_date), []).append((pk, birth_state))
    return indice, pessoas


def _linhas_travadas(modelo):
    """Lê já as linhas de identidade, travadas até o fim da transação."""
    return list(
        modelo.objects.order_by("pk")
        .select_for_update()
        .values_list("pk", "civil_name", "birth_date", "birth_state")
    )


def _links_novos(linhas, campo, indice, existentes, propostas):
    """Propõe para um dos lados; devolve `(with_identity, existing, unpaired, ambiguous)`."""
    with_identity = existing = unpaired = ambiguous = 0
    for pk, civil_name, birth_date, birth_state in linhas:
        if not civil_name or birth_date is None:
            continue
        nome = normalize_civil_name(civil_name)
        if not nome:
            continue
        with_identity += 1
        candidatos = indice.get((nome, birth_date))
        if not candidatos:
            unpaired += 1
            continue
        if len(candidatos) > 1:
            ambiguous += 1
            continue
        person_id, person_state = candidatos[0]
        if (pk, person_id) in existentes:
            existing += 1
            continue
        propostas.append(
            ParliamentarianPersonLink(
                person_id=person_id,
                **{campo: pk},
                matched_name=nome,
                matched_birth_date=birth_date,
                parliamentarian_birth_state=birth_state,
                person_birth_state=person_state,
            )
        )
    return with_identity, existing, unpaired, ambiguous


def propose_links():
    """Cria as propostas que ainda não existem; as contagens voltam em `Result`."""
    with transaction.atomic():
        # A ordem importa (em READ COMMITTED cada consulta vê o que já foi confirmado quando
        # começa). Primeiro as travas; depois os pares, para ver o que outra execução gravou
        # enquanto esta esperava; por último as pessoas, para um par já ligado cuja `Person` foi
        # apagada nesse meio tempo não voltar como proposta.
        linhas_deputado = _linhas_travadas(Deputy)
        linhas_senador = _linhas_travadas(Senator)
        indice, pessoas = _person_candidates()
        existentes_deputado = set(
            ParliamentarianPersonLink.objects.filter(deputy__isnull=False).values_list(
                "deputy_id", "person_id"
            )
        )
        existentes_senador = set(
            ParliamentarianPersonLink.objects.filter(senator__isnull=False).values_list(
                "senator_id", "person_id"
            )
        )

        propostas = []
        deputados = Deputy.objects.count()
        senadores = Senator.objects.count()
        d_uni, d_exist, d_sem, d_ambiguos = _links_novos(
            linhas_deputado, "deputy_id", indice, existentes_deputado, propostas
        )
        s_uni, s_exist, s_sem, s_ambiguos = _links_novos(
            linhas_senador, "senator_id", indice, existentes_senador, propostas
        )
        if propostas:
            ParliamentarianPersonLink.objects.bulk_create(propostas)

    return Result(
        deputies=deputados,
        senators=senadores,
        with_identity=d_uni + s_uni,
        persons=pessoas,
        proposed=len(propostas),
        existing=d_exist + s_exist,
        unpaired=d_sem + s_sem,
        ambiguous=d_ambiguos + s_ambiguos,
    )
