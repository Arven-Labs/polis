import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('legislature', '0008_tramitacoes_da_camara'),
        ('sources', '0014_formato_json_senado_process'),
    ]

    operations = [
        migrations.CreateModel(
            name='SenateProcess',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('process_id', models.PositiveIntegerField(verbose_name='código do processo')),
                ('matter_id', models.PositiveIntegerField(verbose_name='código da matéria')),
                ('identification', models.CharField(max_length=60, verbose_name='identificação')),
                ('summary', models.TextField(blank=True, verbose_name='ementa')),
                ('document_type', models.CharField(max_length=100, verbose_name='tipo do documento')),
                ('presented_on', models.DateField(verbose_name='data de apresentação')),
                ('situation', models.CharField(blank=True, max_length=200, verbose_name='situação atual')),
                ('situation_on', models.DateField(blank=True, null=True, verbose_name='data da situação atual')),
                ('updated_at_source', models.DateTimeField(blank=True, null=True, verbose_name='última atualização na fonte')),
                ('document_url', models.CharField(blank=True, max_length=500, verbose_name='endereço do documento')),
                ('ingestion_run', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='senate_processes', to='sources.ingestionrun', verbose_name='última execução de coleta que a viu')),
            ],
            options={
                'verbose_name': 'processo do Senado',
                'verbose_name_plural': 'processos do Senado',
                'constraints': [models.UniqueConstraint(fields=('process_id',), name='senate_process_unique_id')],
            },
        ),
    ]
