from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("elections", "0004_candidacyvotes_destination"),
    ]

    operations = [
        migrations.AddField(
            model_name="person",
            name="birth_date",
            field=models.DateField(
                blank=True, null=True, verbose_name="data de nascimento (interno)"
            ),
        ),
        migrations.AddField(
            model_name="person",
            name="birth_state",
            field=models.CharField(
                blank=True,
                default="",
                max_length=2,
                verbose_name="UF de nascimento (interno)",
            ),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="person",
            name="civil_name",
            field=models.CharField(
                blank=True,
                default="",
                max_length=100,
                verbose_name="nome civil (interno)",
            ),
            preserve_default=False,
        ),
    ]
