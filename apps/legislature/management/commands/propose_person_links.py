import logging

from django.core.management.base import BaseCommand, CommandError

from apps.legislature import person_link_proposal as proposal
from apps.sources.normalization import unexpected_error_class


class Command(BaseCommand):
    help = (
        "Propõe ligações parlamentar × pessoa do TSE por nome civil normalizado e data de "
        "nascimento exata, a partir dos campos internos já normalizados (ADR 0047). Sem rede; "
        "par que já tem ligação em qualquer estado não é re-proposto; UF divergente ou ausente "
        "não impede a proposta (vai na evidência para revisão no admin)."
    )

    def handle(self, *args, **options):
        failed = False
        try:
            resultado = proposal.propose_links()
        except Exception as error:
            # A mensagem de um erro do banco cita valores da linha (nome civil e data de
            # nascimento): não é repassada nem encadeada; só o nome da classe.
            failed = True
            error_class = unexpected_error_class(error)
            logging.getLogger(__name__).exception("proposta falhou")
        if failed:
            raise CommandError(
                f"A proposta de ligações falhou de forma inesperada ({error_class}). "
                "Pode rodar de novo: par já gravado não é proposto outra vez."
            )
        self.stdout.write(
            f"Deputados {resultado.deputies}, senadores {resultado.senators}, "
            f"com identidade {resultado.with_identity}, pessoas {resultado.persons}; "
            f"propostas {resultado.proposed}, já existentes {resultado.existing}, "
            f"sem par {resultado.unpaired}, ambíguos {resultado.ambiguous}."
        )
