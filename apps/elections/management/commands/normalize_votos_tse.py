from django.core.management.base import BaseCommand, CommandError

from apps.elections import votes_normalization
from apps.sources.normalization import NormalizationRefused as SharedRefused
from apps.sources.normalization import NormalizationWaiting, record_success, unexpected_error_class


class Command(BaseCommand):
    help = (
        "Normaliza os votos do TSE (tse/votacao-candidato-munzona-2026) em votos por candidatura "
        "(ADR 0039). Lê a execução mais recente que gravou linhas, sem rede. Linha inválida ou "
        "chave repetida param tudo e não gravam nada; voto sem candidatura é pulado e contado."
    )

    def handle(self, *args, **options):
        name = f"{votes_normalization.SOURCE_SLUG}/{votes_normalization.DATASET_SLUG}"
        dataset = votes_normalization.find_dataset()
        if dataset is None:
            raise CommandError(f"Conjunto {name} não encontrado.")
        run = votes_normalization.latest_run(dataset)
        if run is None:
            raise CommandError(f"Nenhuma carga com linhas para {name}; rode ingest_dataset.")

        failed = False
        try:
            result = votes_normalization.normalize(run)
        except NormalizationWaiting:
            raise CommandError(
                "Nenhuma candidatura normalizada ainda; rode normalize_tse antes."
            ) from None
        except SharedRefused as error:
            raise CommandError(str(error)) from None
        except Exception as error:
            # A mensagem de um erro do banco cita valores da linha: só o nome da classe.
            failed = True
            error_class = unexpected_error_class(error) + str(error)
        if failed:
            raise CommandError(
                f"A normalização falhou de forma inesperada ({error_class}); nada foi gravado."
            ) from None

        # Só no sucesso: a recusa que o agendador gravou antes deixou de valer.
        record_success(dataset)
        self.stdout.write(
            f"Execução {run.pk}: linhas lidas {result.rows_read}, "
            f"ligadas à candidatura {result.unique}, criadas {result.created}, "
            f"já existentes {result.existing}, sem candidatura {result.orphans}."
        )
