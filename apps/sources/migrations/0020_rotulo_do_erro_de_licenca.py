from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('sources', '0019_colunas_novas_na_fonte'),
    ]

    operations = [
        migrations.AlterField(
            model_name='ingestionrun',
            name='error_code',
            field=models.CharField(blank=True, choices=[('download', 'Falha de download'), ('schema', 'Esquema diferente do esperado'), ('malformed_row', 'Linha malformada'), ('hash', 'Hash não confere'), ('blocked', 'Bloqueado pela fonte'), ('license', 'Licença mudou ou sumiu'), ('other', 'Outro')], max_length=20, verbose_name='código do erro'),
        ),
    ]
