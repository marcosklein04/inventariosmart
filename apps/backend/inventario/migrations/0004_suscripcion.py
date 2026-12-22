from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventario", "0003_admin")]

    operations = [
        migrations.AddField(
            model_name="comercio",
            name="suscripcion_id",
            field=models.CharField(blank=True, max_length=64, null=True),
        ),
        migrations.AddField(
            model_name="comercio",
            name="plan_vence",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
