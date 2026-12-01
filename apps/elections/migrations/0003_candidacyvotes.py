import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('elections', '0002_busca_por_tokens'),
        ('sources', '0016_formato_zip_csv_sum'),
    ]

    operations = [
        migrations.CreateModel(
            name='CandidacyVotes',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nominal_votes', models.PositiveBigIntegerField(verbose_name='votos nominais')),
                ('valid_votes', models.PositiveBigIntegerField(verbose_name='votos nominais válidos')),
                ('rows_summed', models.PositiveIntegerField(verbose_name='linhas somadas')),
                ('source_generated_at', models.DateTimeField(verbose_name='gerado pela fonte em')),
                ('candidacy', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='votes', to='elections.candidacy', verbose_name='candidatura')),
                ('ingestion_run', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='candidacy_votes', to='sources.ingestionrun', verbose_name='execução de coleta de origem')),
            ],
            options={
                'verbose_name': 'votos da candidatura',
                'verbose_name_plural': 'votos das candidaturas',
                'constraints': [models.CheckConstraint(condition=models.Q(('valid_votes__lte', models.F('nominal_votes'))), name='candidacyvotes_valid_lte_nominal'), models.CheckConstraint(condition=models.Q(('rows_summed__gte', 1)), name='candidacyvotes_rows_summed')],
            },
        ),
    ]
