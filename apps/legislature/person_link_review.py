"""Decisão humana sobre uma ligação parlamentar × pessoa do TSE (ADR 0047, fatia 2).

Transições permitidas: `proposed` → `confirmed` ou `refused`; `confirmed` → `revoked`. `refused`
e `revoked` não voltam (o comando não re-propõe o par). Toda decisão grava `decided_by` (o
operador do admin, OTP) e `decided_at` na linha (a última decisão); o admin registra cada decisão
no `LogEntry` (quem, quando e o que mudou) chamando `decide`. Ligação selecionada em estado que não
permite a transição é ignorada e contada em `skipped`; nada é apagado (as origens `Deputy`,
`Senator` e `Person` nunca são tocadas).

Só o admin (OTP, ADR 0019) deve chamar: `decide` confere a permissão de alterar a ligação, mas a
verificação de OTP é do `PolisAdminSite`/middleware. As linhas são travadas com `select_for_update`
dentro da transação para duas revisões simultâneas não sobreporem decisões; a serialização real
entre duas conexões não tem teste (limite escrito no ADR 0047).
"""

from dataclasses import dataclass

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from .models import ParliamentarianPersonLink

PERMISSAO = (
    f"{ParliamentarianPersonLink._meta.app_label}."
    f"change_{ParliamentarianPersonLink._meta.model_name}"
)
ALLOWED_FROM = {
    "confirmed": "proposed",
    "refused": "proposed",
    "revoked": "confirmed",
    "proposed": "confirmed",
}


@dataclass(frozen=True)
class ReviewResult:
    """`decided` mudaram de estado; `skipped` não eram elegíveis (ou não existiam)."""

    decided: int
    skipped: int
    decided_ids: tuple[int, ...] = ()


def decide(ids, new_state, user):
    """Aplica a decisão a `ids`; devolve `ReviewResult` em vez de levantar por linha inválida."""
    alvo = getattr(new_state, "value", new_state)
    origem = ALLOWED_FROM.get(alvo)
    if origem is None:
        raise ValueError(f"estado de decisão inválido: {alvo!r}")
    if user is None or not getattr(user, "pk", None):
        raise ValueError("a decisão exige um operador autenticado")
    if not user.has_perm(PERMISSAO):
        raise PermissionDenied("a decisão exige permissão de alterar ligação parlamentar × pessoa")

    selecionados = set(ids)
    with transaction.atomic():
        atuais = list(
            ParliamentarianPersonLink.objects.select_for_update()
            .filter(pk__in=selecionados)
            .values_list("pk", "state")
        )
        elegiveis = [pk for pk, estado in atuais if estado == origem]
        if elegiveis:
            ParliamentarianPersonLink.objects.filter(pk__in=elegiveis).update(
                state=alvo,
                decided_by=user,
                decided_at=timezone.now(),
            )
    return ReviewResult(
        decided=len(elegiveis),
        skipped=len(selecionados) - len(elegiveis),
        decided_ids=tuple(sorted(elegiveis)),
    )
