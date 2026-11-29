from django.core.management.base import BaseCommand, CommandError

from apps.legislature import senate_step_normalization as normalization
from apps.sources.normalization import record_success, unexpected_error_class


class Command(BaseCommand):
    help = (
        "Normaliza o bruto dos informes dos processos do Senado (senado/informes) em informes "
        "dos processos do Senado. Lê a execução mais recente que gravou linhas, sem rede. "
        "Linha inválida ou conflito param tudo e não gravam nada; nunca apaga. 'sumidos' depende "
        "de a execução ainda não ter sido normalizada: repetir o comando sobre a mesma execução "
        "dá 0."
    )

    def handle(self, *args, **options):
        name = f"{normalization.SOURCE_SLUG}/{normalization.DATASET_SLUG}"
        dataset = normalization.find_dataset()
        if dataset is None:
            raise CommandError(f"Conjunto {name} não encontrado.")
        run = normalization.latest_run(dataset)
        if run is None:
            raise CommandError(f"Nenhuma carga com linhas para {name}; rode ingest_dataset.")

        failed = False
        try:
            result = normalization.normalize(run)
        except normalization.NormalizationRefused as error:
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
            f"informes únicos {result.unique}, criados {result.created}, "
            f"já existentes {result.existing}, atualizados {result.updated}, "
            f"sumidos {result.missing}."
        )
