import django.contrib.postgres.fields
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('sources', '0018_formato_json_senado_senador'),
    ]

    operations = [
        migrations.AddField(
            model_name='dataset',
            name='seen_dropped_columns',
            field=django.contrib.postgres.fields.ArrayField(base_field=models.CharField(max_length=100), blank=True, help_text='Colunas que a coleta ignora e que já foram avisadas ou existiam na primeira carga. Vazio (nulo): nenhuma carga registrada ainda.', null=True, size=None, verbose_name='colunas ignoradas já vistas'),
        ),
        migrations.AddField(
            model_name='dataset',
            name='new_dropped_columns',
            field=django.contrib.postgres.fields.ArrayField(base_field=models.CharField(max_length=100), blank=True, default=list, help_text='Colunas ignoradas que apareceram e ainda não foram avisadas (ADR 0048).', size=None, verbose_name='colunas novas na fonte'),
        ),
    ]
