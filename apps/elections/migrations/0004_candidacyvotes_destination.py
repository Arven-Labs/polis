from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('elections', '0003_candidacyvotes'),
    ]

    operations = [
        migrations.AddField(
            model_name='candidacyvotes',
            name='destination',
            field=models.CharField(default='', max_length=40, verbose_name='destinação dos votos'),
            preserve_default=False,
        ),
    ]
