"""Retirada pela fonte e lápide da identidade dos deputados (ADR 0005, decisão 9; ADR 0047).

Uma chave (`camara_id`) já entregue pela fonte — campos internos preenchidos em `Deputy` ou linha
no bruto retido de carga bem-sucedida — que NÃO está numa carga íntegra (execução bem-sucedida,
inclusive um arquivo novo só com cabeçalho) foi retirada pela fonte: os três campos são limpos de
todos os `Deputy` daquele id (o `Deputy` fica, ADR 0027), as `ParliamentarianPersonLink` desses
deputados são apagadas (a evidência guarda cópia dos dados pessoais; ADR 0005, decisão 9), as
linhas brutas do id somem das cargas retidas do conjunto e fica uma `Tombstone` só com o id.
Falha técnica e "arquivo igual" nunca chegam aqui: o arquivo igual devolve a última carga com
linhas.

Disjuntor: mais de `max(20, 1% das chaves já entregues)` retiradas numa carga recusam a
normalização inteira até o dono rodar `normalize_camara_identidade --aceitar-retiradas`. No
arquivo real são ~7.891 chaves já entregues (~78 de limite); o piso de 20 e a fórmula são cópia
do ADR 0026 para o TSE, não medidos para a Câmara.

Mensagens citam só contagens, nunca valores.
"""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.sources.models import IngestionRun, RawRecord, Tombstone
from apps.sources.normalization import NormalizationRefused as SharedRefused

from .deputy_identity_parsing import INT32, camara_id_from_uri
from .models import Deputy, ParliamentarianPersonLink

MIN_LIMIT = 20
LIMIT_PERCENT = 1
READ_CHUNK = 2000
DELETE_CHUNK = 1000


class RetirementsHeld(SharedRefused):
    """O disjuntor segurou a carga. A mensagem é segura: só contagens."""

    def __init__(self, count, limit):
        super().__init__(
            f"Normalização recusada: {count} deputados sumiram do arquivo (limite {limit}). "
            "Nada foi gravado nem apagado. Se a retirada é legítima, rode "
            "normalize_camara_identidade --aceitar-retiradas."
        )


def make_key(camara_id):
    """Id de origem da identidade: só o número da Câmara, nenhum dado pessoal."""
    return str(camara_id)


def _key_value(key):
    """`camara_id` canônico de uma chave de lápide, ou `None` se malformada."""
    if type(key) is not str or not key.isascii() or not key.isdigit():
        return None
    value = int(key)
    if not 0 < value <= INT32 or str(value) != key:
        return None
    return value


def stored_keys(dataset):
    """Chaves que a fonte já entregou: campos internos preenchidos em `Deputy` e bruto retido.

    O bruto entra porque há ids no `deputados.csv` sem `Deputy` (7.891 linhas contra 513 em
    exercício); chave que só existe no bruto também pode ser retirada pela fonte e precisa perder
    o bruto e ganhar lápide (ADR 0005, decisão 9). Só ids numéricos, nenhum dado pessoal.
    """
    keys = {
        make_key(camara_id)
        for camara_id in Deputy.objects.exclude(
            Q(civil_name="") & Q(birth_date__isnull=True) & Q(birth_state="")
        )
        .values_list("camara_id", flat=True)
        .distinct()
    }
    rows = RawRecord.objects.filter(
        run__dataset=dataset,
        run__state=IngestionRun.State.SUCCEEDED,
        run__rows_loaded__gt=0,
    ).values_list("values", flat=True)
    for values in rows.iterator(chunk_size=READ_CHUNK):
        key = _raw_key(values)
        if key is not None:
            keys.add(key)
    return keys


def plan(dataset, present, accept):
    """Chaves retiradas por esta carga; levanta `RetirementsHeld` acima do limite.

    Deve rodar ANTES de qualquer gravação: se levantar, nada foi mexido. O limite é 1% das chaves
    já entregues (bruto retido ∪ campos preenchidos; ~7.891 no arquivo real, logo ~78) com piso de
    20, como no ADR 0026, mas sobre esse conjunto maior.
    """
    stored = stored_keys(dataset)
    missing = stored - present
    limit = max(MIN_LIMIT, len(stored) * LIMIT_PERCENT // 100)
    if len(missing) > limit and not accept:
        raise RetirementsHeld(len(missing), limit)
    return missing


def _raw_key(values):
    """Chave de uma linha do bruto (`uri`), ou `None` se ela não tem o id esperado."""
    camara_id = camara_id_from_uri(values.get("uri"))
    return None if camara_id is None else make_key(camara_id)


def _erase_raw(dataset, keys):
    pending, erased = [], 0
    rows = RawRecord.objects.filter(run__dataset=dataset).values_list("pk", "values")
    for pk, values in rows.iterator(chunk_size=READ_CHUNK):
        if _raw_key(values) in keys:
            pending.append(pk)
            if len(pending) >= DELETE_CHUNK:
                erased += RawRecord.objects.filter(pk__in=pending).delete()[0]
                pending = []
    if pending:
        erased += RawRecord.objects.filter(pk__in=pending).delete()[0]
    return erased


def erase(dataset, keys):
    """Limpa os campos internos dos `Deputy` das chaves, as ligações deles e o bruto. Idempotente.

    As `ParliamentarianPersonLink` dos `Deputy` das chaves são apagadas na mesma transação: a
    evidência da ligação guarda cópia do nome civil, da data e da UF de nascimento, e a retirada
    pela fonte precisa apagar esses dados também (ADR 0005, decisão 9; ADR 0047, Atualização da
    Sessão 294, decisão do dono). Devolve `(deputados_limpos, linhas_brutas_apagadas,
    ligacoes_apagadas)`. Não apaga `Deputy` (ADR 0027).
    """
    ints = sorted({value for value in map(_key_value, keys) if value is not None})
    if not ints:
        return 0, 0, 0
    canonical = {make_key(value) for value in ints}
    with transaction.atomic():
        cleared = (
            Deputy.objects.filter(camara_id__in=ints)
            .exclude(Q(civil_name="") & Q(birth_date__isnull=True) & Q(birth_state=""))
            .update(civil_name="", birth_date=None, birth_state="")
        )
        links, _ = ParliamentarianPersonLink.objects.filter(deputy__camara_id__in=ints).delete()
        erased = _erase_raw(dataset, canonical)
    return cleared, erased, links


def apply(run, missing, present):
    """Efetiva a retirada e atualiza as lápides. Roda na mesma transação da normalização.

    Registra as lápides das chaves retiradas (reabrindo uma reativada) e marca como reativadas
    as ativas cujo registro voltou na carga. Devolve quantas chaves foram retiradas.
    """
    dataset = run.dataset
    now = timezone.now()
    active = active_keys(dataset)
    back = active & present
    if back:
        Tombstone.objects.filter(
            dataset=dataset, source_key__in=back, reinstated_at__isnull=True
        ).update(reinstated_at=now)

    erase(dataset, missing)
    if missing:
        Tombstone.objects.bulk_create(
            [
                Tombstone(
                    dataset=dataset,
                    source_key=key,
                    retired_at=now,
                    retired_in_run=run,
                    reinstated_at=None,
                )
                for key in sorted(missing)
            ],
            update_conflicts=True,
            unique_fields=["dataset", "source_key"],
            update_fields=["retired_at", "retired_in_run", "reinstated_at"],
        )
    return len(missing)


def active_keys(dataset):
    """Chaves das lápides ativas (não reativadas) do conjunto."""
    return set(
        Tombstone.objects.filter(dataset=dataset, reinstated_at__isnull=True).values_list(
            "source_key", flat=True
        )
    )
