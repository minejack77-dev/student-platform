from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0006_pushsubscription_endpoint_hash")]
    operations = [
        migrations.AddField(
            model_name="user",
            name="interface_guide_version",
            field=models.PositiveIntegerField(default=0, editable=False),
        ),
    ]
