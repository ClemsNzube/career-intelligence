from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0012_user_google_sub'),
    ]

    operations = [
        migrations.CreateModel(
            name='OnboardingSession',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('mode', models.CharField(choices=[('resume', 'Use an existing CV'), ('guided', 'Build a CV with the assistant')], max_length=20)),
                ('status', models.CharField(choices=[('in_progress', 'In progress'), ('interview', 'Career interview'), ('interview_ready', 'Ready to draft CV'), ('draft_review', 'CV draft review'), ('resume_review', 'Uploaded CV review'), ('completed', 'Completed')], default='in_progress', max_length=20)),
                ('candidate_name', models.CharField(blank=True, max_length=255)),
                ('target_roles', models.JSONField(blank=True, default=list)),
                ('preferred_locations', models.JSONField(blank=True, default=list)),
                ('preferred_work_type', models.CharField(blank=True, max_length=20)),
                ('messages', models.JSONField(blank=True, default=list)),
                ('cv_draft', models.JSONField(blank=True, default=dict)),
                ('draft_reviewed', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('cv_document', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='onboarding_sessions', to='users.cvdocument')),
                ('user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='onboarding_session', to=settings.AUTH_USER_MODEL)),
            ],
        ),
    ]
