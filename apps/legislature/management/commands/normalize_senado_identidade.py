from django.core.management.base import BaseCommand, CommandError

from apps.legislature import senator_identity_normalization as normalization
from apps.sources.normalization import NormalizationRefused as SharedRefused
from apps.sources.normalization import record_success, unexpected_error_class


class Command(BaseCommand):
    help = (
        "Aplica o bruto de senado/senadores-identidade (detalhe por código) nos campos internos "
        "dos senadores existentes. Lê a carga íntegra mais recente, sem rede. Linha inválida ou "
        "conflito param tudo e não gravam nada; nunca cria nem apaga senador. Não há retirada "
        "automática: senador ausente da carga mantém os campos que já tinha."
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
            result = normalization.normalize(run)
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
            f"identidades únicas {result.unique}, sem senador {result.unmatched}, "
            f"senadores com carga {result.existing}, atualizados {result.updated}."
        )
