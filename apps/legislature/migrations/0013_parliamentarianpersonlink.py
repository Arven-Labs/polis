import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("elections", "0005_person_campos_internos"),
        ("legislature", "0012_senator_campos_internos"),
    ]

    operations = [
        migrations.CreateModel(
            name="ParliamentarianPersonLink",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "person",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="parliamentarian_links",
                        to="elections.person",
                        verbose_name="pessoa do TSE",
                    ),
                ),
                (
                    "deputy",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="person_links",
                        to="legislature.deputy",
                        verbose_name="deputado",
                    ),
                ),
                (
                    "senator",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="person_links",
                        to="legislature.senator",
                        verbose_name="senador",
                    ),
                ),
                (
                    "state",
                    models.CharField(
                        choices=[
                            ("proposed", "Proposta"),
                            ("confirmed", "Confirmada"),
                            ("refused", "Recusada"),
                            ("revoked", "Desfeita"),
                        ],
                        default="proposed",
                        max_length=20,
                        verbose_name="estado",
                    ),
                ),
                (
                    "rule",
                    models.CharField(
                        choices=[
                            (
                                "civil_name_and_birth_date",
                                "Nome civil normalizado e data de nascimento",
                            )
                        ],
                        default="civil_name_and_birth_date",
                        max_length=40,
                        verbose_name="regra de casamento",
                    ),
                ),
                (
                    "matched_name",
                    models.TextField(verbose_name="nome civil normalizado (evidência)"),
                ),
                (
                    "matched_birth_date",
                    models.DateField(verbose_name="data de nascimento (evidência)"),
                ),
                (
                    "parliamentarian_birth_state",
                    models.CharField(
                        blank=True,
                        max_length=2,
                        verbose_name="UF de nascimento do parlamentar (evidência)",
                    ),
                ),
                (
                    "person_birth_state",
                    models.CharField(
                        blank=True,
                        max_length=2,
                        verbose_name="UF de nascimento da pessoa (evidência)",
                    ),
                ),
                (
                    "decided_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="decidido por",
                    ),
                ),
                (
                    "decided_at",
                    models.DateTimeField(blank=True, null=True, verbose_name="decidido em"),
                ),
            ],
            options={
                "verbose_name": "ligação parlamentar × pessoa",
                "verbose_name_plural": "ligações parlamentar × pessoa",
                "constraints": [
                    models.CheckConstraint(
                        condition=(
                            models.Q(deputy__isnull=False, senator__isnull=True)
                            | models.Q(deputy__isnull=True, senator__isnull=False)
                        ),
                        name="link_exactly_one_parliamentarian",
                    ),
                    models.UniqueConstraint(
                        condition=models.Q(deputy__isnull=False),
                        fields=("deputy", "person"),
                        name="link_unique_deputy_person",
                    ),
                    models.UniqueConstraint(
                        condition=models.Q(senator__isnull=False),
                        fields=("senator", "person"),
                        name="link_unique_senator_person",
                    ),
                    models.CheckConstraint(
                        condition=(
                            models.Q(
                                state="proposed",
                                decided_by__isnull=True,
                                decided_at__isnull=True,
                            )
                            | (
                                ~models.Q(state="proposed")
                                & models.Q(
                                    decided_by__isnull=False,
                                    decided_at__isnull=False,
                                )
                            )
                        ),
                        name="link_decision_matches_state",
                    ),
                ],
            },
        ),
    ]
