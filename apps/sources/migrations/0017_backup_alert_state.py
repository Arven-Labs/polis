from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('sources', '0016_formato_zip_csv_sum'),
    ]

    operations = [
        migrations.CreateModel(
            name='BackupAlertState',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('last_alert_situation', models.CharField(blank=True, help_text='Vazio: nenhum aviso aberto. Escrito pelo aviso do backup parado.', max_length=30, verbose_name='situação do último aviso')),
                ('last_alert_at', models.DateTimeField(blank=True, help_text='Quando o último aviso (alerta, lembrete ou recuperação) foi entregue.', null=True, verbose_name='último aviso enviado em')),
            ],
            options={
                'verbose_name': 'estado do aviso do backup',
                'verbose_name_plural': 'estado do aviso do backup',
            },
        ),
    ]
