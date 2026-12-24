from django.core.management.base import BaseCommand, CommandError

from apps.legislature import deputy_identity_normalization as normalization
from apps.sources.normalization import NormalizationRefused as SharedRefused
from apps.sources.normalization import record_success, unexpected_error_class


class Command(BaseCommand):
    help = (
        "Aplica o bruto de camara/deputados-identidade (deputados.csv) nos campos internos dos "
        "deputados existentes. Lê a carga íntegra mais recente, sem rede. Linha inválida ou "
        "conflito param tudo e não gravam nada; nunca cria nem apaga deputado. Chave que sumiu "
        "de uma carga íntegra é retirada (ADR 0005, decisão 9); acima do limite do disjuntor a "
        "carga é recusada."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--aceitar-retiradas",
            action="store_true",
            help=(
                "Aceita retiradas acima do limite do disjuntor (apagamento irreversível: "
                "confira antes que o arquivo da fonte não está incompleto)."
            ),
        )

    def handle(self, *args, **options):
        name = f"{normalization.SOURCE_SLUG}/{normalization.DATASET_SLUG}"
        dataset = normalization.find_dataset()
        if dataset is None:
            raise CommandError(f"Conjunto {name} não encontrado.")
        run = normalization.latest_run(dataset)
        if run is None:
            raise CommandError(f"Nenhuma carga bem-sucedida para {name}; rode ingest_dataset.")

        failed = False
        try:
            result = normalization.normalize(run, accept_retirements=options["aceitar_retiradas"])
        except SharedRefused as error:
            raise CommandError(str(error)) from None
        except Exception as error:
            # A mensagem de um erro do banco cita valores da linha: não é repassada nem
            # encadeada (mesmo cuidado de apps/sources/ingestion.py); só o nome da classe.
            failed = True
            error_class = unexpected_error_class(error)
        if failed:
            raise CommandError(
                f"A normalização falhou de forma inesperada ({error_class}); nada foi gravado."
            ) from None

        record_success(dataset)  # só no sucesso: limpa a recusa que o agendador gravou antes
        self.stdout.write(
            f"Execução {run.pk}: linhas lidas {result.rows_read}, "
            f"identidades únicas {result.unique}, sem deputado {result.unmatched}, "
            f"deputados com carga {result.existing}, atualizados {result.updated}, "
            f"retirados {result.retired}."
        )
