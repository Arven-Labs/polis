import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('legislature', '0009_processos_do_senado'),
        ('sources', '0014_formato_json_senado_process'),
    ]

    operations = [
        migrations.CreateModel(
            name='SenateProcessStep',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('process_id', models.PositiveIntegerField(verbose_name='código do processo')),
                ('step_id', models.PositiveIntegerField(verbose_name='código do informe')),
                ('occurred_at', models.DateTimeField(verbose_name='data e hora')),
                ('collegiate_acronym', models.CharField(blank=True, max_length=40, verbose_name='sigla do colegiado')),
                ('entity_acronym', models.CharField(max_length=40, verbose_name='sigla do ente administrativo')),
                ('situation_acronym', models.CharField(blank=True, max_length=40, verbose_name='sigla da situação iniciada')),
                ('ingestion_run', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='senate_process_steps', to='sources.ingestionrun', verbose_name='última execução de coleta que a viu')),
            ],
            options={
                'verbose_name': 'informe do processo do Senado',
                'verbose_name_plural': 'informes dos processos do Senado',
                'constraints': [models.UniqueConstraint(fields=('process_id', 'step_id'), name='senate_process_step_unique_key')],
            },
        ),
    ]
