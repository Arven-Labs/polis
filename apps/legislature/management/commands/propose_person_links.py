from django.core.management.base import BaseCommand

from apps.legislature import person_link_proposal as proposal


class Command(BaseCommand):
    help = (
        "Propõe ligações parlamentar × pessoa do TSE por nome civil normalizado e data de "
        "nascimento exata, a partir dos campos internos já normalizados (ADR 0047). Sem rede; "
        "par que já tem ligação em qualquer estado não é re-proposto; UF divergente ou ausente "
        "não impede a proposta (vai na evidência para revisão no admin)."
    )

    def handle(self, *args, **options):
        resultado = proposal.propose_links()
        self.stdout.write(
            f"Deputados {resultado.deputies}, senadores {resultado.senators}, "
            f"com identidade {resultado.with_identity}, pessoas {resultado.persons}; "
            f"propostas {resultado.proposed}, já existentes {resultado.existing}, "
            f"sem par {resultado.unpaired}, ambíguos {resultado.ambiguous}."
        )
