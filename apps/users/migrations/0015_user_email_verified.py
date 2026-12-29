from django.db import migrations, models


def mark_existing_active_users_verified(apps, schema_editor):
    user_model = apps.get_model('users', 'User')
    user_model.objects.using(schema_editor.connection.alias).filter(
        is_active=True
    ).update(email_verified=True)


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0014_onboardingsession_intake_data'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='email_verified',
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(
            mark_existing_active_users_verified,
            migrations.RunPython.noop,
        ),
    ]
