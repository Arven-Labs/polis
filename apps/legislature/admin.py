from django.contrib import admin, messages
from django.contrib.admin.models import CHANGE, LogEntry
from django.db import transaction

from . import person_link_review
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


class ReadOnlyAdmin(admin.ModelAdmin):
    """Dado derivado da fonte: só leitura. A correção é feita na fonte (ADR 0005, decisão 10)."""

    raw_id_fields = ["ingestion_run"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Deputy)
class DeputyAdmin(ReadOnlyAdmin):
    """Os campos internos de identidade (ADR 0047) ficam fora do admin."""

    fields = [
        "name",
        "party_acronym",
        "state",
        "legislature_id",
        "camara_id",
        "ingestion_run",
        "in_office",
        "left_list_at",
    ]
    list_display = [
        "name",
        "party_acronym",
        "state",
        "legislature_id",
        "camara_id",
        "in_office",
        "left_list_at",
    ]
    list_filter = ["in_office", "legislature_id", "state", "party_acronym"]
    search_fields = ["name"]


@admin.register(Senator)
class SenatorAdmin(ReadOnlyAdmin):
    """Idem: só leitura (ADR 0028). Os campos internos de identidade (ADR 0047) ficam fora."""

    fields = [
        "name",
        "party_acronym",
        "state",
        "senate_id",
        "ingestion_run",
        "in_office",
        "left_list_at",
    ]
    list_display = ["name", "party_acronym", "state", "senate_id", "in_office", "left_list_at"]
    list_filter = ["in_office", "state", "party_acronym"]
    search_fields = ["name"]


@admin.register(SenateVoting)
class SenateVotingAdmin(ReadOnlyAdmin):
    """Idem: só leitura (ADR 0029)."""

    list_display = ["identification", "voted_on", "result", "secret", "session_voting_code"]
    list_filter = ["secret", "result", "year"]
    search_fields = ["identification", "summary"]


@admin.register(SenateVote)
class SenateVoteAdmin(ReadOnlyAdmin):
    """Idem: só leitura (ADR 0029)."""

    list_display = ["name", "party_acronym", "state", "vote_code", "voting"]
    list_filter = ["vote_code", "state", "party_acronym"]
    search_fields = ["name"]
    raw_id_fields = ["ingestion_run", "voting"]


@admin.register(SenateProcess)
class SenateProcessAdmin(ReadOnlyAdmin):
    """Idem: só leitura (ADR 0036)."""

    list_display = ["process_id", "identification", "document_type", "situation", "presented_on"]
    list_filter = ["document_type"]
    search_fields = ["identification", "summary"]
    raw_id_fields = ["ingestion_run"]


class CollegiateAcronymFilter(admin.AllValuesFieldListFilter):
    """Rótulo da opção vazia do filtro de colegiado (o Django usa `""` e o link fica sem texto)."""

    def choices(self, changelist):
        for choice in super().choices(changelist):
            if choice["display"] == "":
                choice = {**choice, "display": "Sem colegiado"}
            yield choice


@admin.register(SenateProcessStep)
class SenateProcessStepAdmin(ReadOnlyAdmin):
    """Idem: só leitura (ADR 0037)."""

    list_display = [
        "process_id",
        "step_id",
        "occurred_at",
        "entity_acronym",
        "collegiate_acronym",
        "situation_acronym",
    ]
    list_filter = ["entity_acronym", ("collegiate_acronym", CollegiateAcronymFilter)]
    # Código exato (decisão do dono): sem o `__exact`, o Django faria `icontains` e "810" acharia
    # 8101 e 8102. Um termo que não é inteiro não casa nada (não gera erro); com vários termos o
    # resultado é a interseção.
    search_fields = ["process_id__exact"]
    raw_id_fields = ["ingestion_run"]


@admin.register(CamaraVoting)
class CamaraVotingAdmin(ReadOnlyAdmin):
    """Idem: só leitura (ADR 0031)."""

    list_display = ["camara_voting_id", "voted_on", "organ_acronym", "approval", "proposition_id"]
    list_filter = ["organ_acronym", "approval"]
    search_fields = ["camara_voting_id", "description"]


@admin.register(CamaraVote)
class CamaraVoteAdmin(ReadOnlyAdmin):
    """Idem: só leitura (ADR 0031). Sem nome do deputado: o voto guarda só o id (ADR 0005)."""

    list_display = ["camara_id", "legislature_id", "party_acronym", "vote", "voting"]
    list_filter = ["vote", "party_acronym"]
    list_select_related = ["voting"]
    search_fields = ["voting__camara_voting_id"]
    raw_id_fields = ["ingestion_run", "voting"]


@admin.register(CamaraProposition)
class CamaraPropositionAdmin(ReadOnlyAdmin):
    """Idem: só leitura (ADR 0033)."""

    list_display = ["camara_id", "title", "type_acronym", "number", "year"]
    list_filter = ["type_acronym", "year"]
    search_fields = ["title", "ementa"]
    raw_id_fields = ["ingestion_run"]


@admin.register(CamaraPropositionStep)
class CamaraPropositionStepAdmin(ReadOnlyAdmin):
    """Idem: só leitura (ADR 0034). A proposição é só o texto do id, sem chave."""

    list_display = ["camara_proposition_id", "sequence", "occurred_at", "organ_code", "description"]
    list_filter = ["organ_code"]
    search_fields = ["camara_proposition_id", "description"]
    raw_id_fields = ["ingestion_run"]


@admin.register(CamaraVotingProposition)
class CamaraVotingPropositionAdmin(ReadOnlyAdmin):
    """Idem: só leitura (ADR 0033). A votação é só o texto do id, sem chave."""

    list_display = ["camara_voting_id", "proposition", "origin"]
    list_filter = ["origin"]
    list_select_related = ["proposition"]
    search_fields = ["camara_voting_id", "proposition__title"]
    raw_id_fields = ["ingestion_run", "proposition"]


@admin.register(ParliamentarianPersonLink)
class ParliamentarianPersonLinkAdmin(admin.ModelAdmin):
    """Revisão humana das ligações parlamentar × pessoa do TSE (ADR 0047, fatia 2).

    Toda ligação nasce proposta pelo comando; aqui só se lê a evidência e se decide pelas três
    ações (confirmar, recusar, desfazer). O admin inteiro exige OTP (ADR 0019). Adicionar,
    apagar e editar campo pela página de detalhe não mudam a linha: as ações são as únicas
    transições, e o modelo de revisão grava `decided_by`/`decided_at`. Cada decisão aplicada
    também ganha um `LogEntry` do admin (`LogEntry.objects.log_actions` em lote, só com nomes
    públicos e o novo estado).
    A página de detalhe é só leitura; um POST nela não tem campos editáveis e não altera nada
    (o Django ainda pode exibir o botão Salvar e a mensagem padrão de alteração).
    """

    list_display = [
        "parliamentarian_display",
        "person_display",
        "matched_name",
        "matched_birth_date",
        "parliamentarian_birth_state",
        "person_birth_state",
        "uf_check_display",
        "state",
        "decided_by",
        "decided_at",
    ]
    list_filter = ["state"]
    search_fields = ["deputy__name", "senator__name", "person__public_name"]
    list_select_related = ["person", "deputy", "senator", "decided_by"]
    fields = [
        "parliamentarian_display",
        "person_display",
        "state",
        "rule",
        "matched_name",
        "matched_birth_date",
        "parliamentarian_birth_state",
        "person_birth_state",
        "uf_check_display",
        "decided_by",
        "decided_at",
    ]
    readonly_fields = fields
    actions = ["confirm_selected", "refuse_selected", "revoke_selected"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="parlamentar")
    def parliamentarian_display(self, obj):
        if obj.deputy_id:
            return (
                f"Deputado: {obj.deputy.name} (legislatura {obj.deputy.legislature_id}, "
                f"id {obj.deputy.camara_id})"
            )
        return f"Senador: {obj.senator.name} (código {obj.senator.senate_id})"

    @admin.display(description="pessoa do TSE")
    def person_display(self, obj):
        return (
            f"{obj.person.public_name} (ciclo {obj.person.cycle_year}, "
            f"SQ {obj.person.tse_candidate_id})"
        )

    @admin.display(description="UF de nascimento")
    def uf_check_display(self, obj):
        parlamentar = obj.parliamentarian_birth_state
        pessoa = obj.person_birth_state
        if not parlamentar or not pessoa:
            return "ausente"
        return "igual" if parlamentar == pessoa else "diferente"

    @admin.action(description="Confirmar selecionadas", permissions=["change"])
    def confirm_selected(self, request, queryset):
        self._decidir(request, queryset, "confirmed", "confirmadas")

    @admin.action(description="Recusar selecionadas", permissions=["change"])
    def refuse_selected(self, request, queryset):
        self._decidir(request, queryset, "refused", "recusadas")

    @admin.action(description="Desfazer selecionadas", permissions=["change"])
    def revoke_selected(self, request, queryset):
        self._decidir(request, queryset, "revoked", "desfeitas")

    def _decidir(self, request, queryset, novo_estado, plural):
        with transaction.atomic():
            resultado = person_link_review.decide(
                list(queryset.values_list("pk", flat=True)), novo_estado, request.user
            )
            if resultado.decided_ids:
                rotulo = ParliamentarianPersonLink.State(novo_estado).label
                decididas = list(
                    ParliamentarianPersonLink.objects.select_related("deputy", "senator", "person")
                    .filter(pk__in=resultado.decided_ids)
                    .order_by("pk")
                )
                LogEntry.objects.log_actions(
                    user_id=request.user.pk,
                    queryset=decididas,
                    action_flag=CHANGE,
                    change_message=f"Revisão: estado alterado para {rotulo}.",
                )
        self.message_user(
            request,
            f"{resultado.decided} {plural}, {resultado.skipped} ignoradas pelo estado.",
            level=messages.SUCCESS if resultado.decided else messages.WARNING,
        )
