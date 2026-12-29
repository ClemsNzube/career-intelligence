from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0013_onboardingsession'),
    ]

    operations = [
        migrations.AddField(
            model_name='onboardingsession',
            name='intake_data',
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
