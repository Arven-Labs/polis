from django.core.management.base import BaseCommand

from apps.elections import normalization, retirement
from apps.legislature import deputy_identity_normalization, deputy_identity_retirement


class Command(BaseCommand):
    help = (
        "Reaplica as lápides ativas (ADR 0005, decisão 9): apaga de novo candidaturas, pessoas e "
        "linhas brutas do TSE, e limpa de novo os campos internos, as ligações parlamentar × "
        "pessoa e o bruto da identidade dos deputados da Câmara, que a fonte retirou e voltaram "
        "por um restore de backup. Rode DEPOIS de restaurar, com web, agendador e backup parados, "
        "e ANTES de subir o web. Idempotente; lápide reativada (o registro voltou na fonte) não "
        "vale. Sem rede."
    )

    def handle(self, *args, **options):
        name = f"{normalization.SOURCE_SLUG}/{normalization.DATASET_SLUG}"
        dataset = normalization.find_dataset()
        if dataset is None:
            self.stdout.write(f"{name}: conjunto não encontrado; nada a reaplicar.")
        else:
            keys = retirement.active_keys(dataset)
            candidacies, persons, raw = retirement.erase(dataset, keys)
            self.stdout.write(
                f"{name}: lápides ativas {len(keys)}, candidaturas apagadas {candidacies}, "
                f"pessoas apagadas {persons}, linhas brutas apagadas {raw}."
            )

        camara_name = (
            f"{deputy_identity_normalization.SOURCE_SLUG}/"
            f"{deputy_identity_normalization.DATASET_SLUG}"
        )
        camara_dataset = deputy_identity_normalization.find_dataset()
        if camara_dataset is None:
            self.stdout.write(f"{camara_name}: conjunto não encontrado; nada a reaplicar.")
        else:
            keys = deputy_identity_retirement.active_keys(camara_dataset)
            deputies, raw, links = deputy_identity_retirement.erase(camara_dataset, keys)
            self.stdout.write(
                f"{camara_name}: lápides ativas {len(keys)}, deputados limpos {deputies}, "
                f"linhas brutas apagadas {raw}, ligações apagadas {links}."
            )
