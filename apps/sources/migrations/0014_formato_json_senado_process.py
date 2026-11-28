from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('sources', '0013_ajuda_da_ultima_normalizacao_comandos'),
    ]

    operations = [
        migrations.AlterField(
            model_name='dataset',
            name='format',
            field=models.CharField(choices=[('csv', 'CSV'), ('zip_csv', 'ZIP com CSV'), ('json', 'JSON'), ('json_senado', 'JSON do Senado'), ('json_senado_votacoes', 'JSON das votações do Senado'), ('json_senado_process', 'JSON dos processos do Senado'), ('xml', 'XML'), ('other', 'Outro')], max_length=20, verbose_name='formato'),
        ),
    ]
