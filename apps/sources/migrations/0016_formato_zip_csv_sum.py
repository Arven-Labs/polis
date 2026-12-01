from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('sources', '0015_formato_json_senado_step'),
    ]

    operations = [
        migrations.AlterField(
            model_name='dataset',
            name='format',
            field=models.CharField(choices=[('csv', 'CSV'), ('zip_csv', 'ZIP com CSV'), ('zip_csv_sum', 'ZIP com CSV, votos somados por candidato'), ('json', 'JSON'), ('json_senado', 'JSON do Senado'), ('json_senado_votacoes', 'JSON das votações do Senado'), ('json_senado_process', 'JSON dos processos do Senado'), ('json_senado_step', 'JSON dos informes dos processos do Senado'), ('xml', 'XML'), ('other', 'Outro')], max_length=20, verbose_name='formato'),
        ),
    ]
