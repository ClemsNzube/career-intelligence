from rest_framework import serializers

from apps.applications.models import (
    ApplicationAssessment,
    ApplicationDocument,
    ApplicationSubmission,
    JobApplication,
)
from apps.jobs.api.serializers import JobSerializer
from apps.jobs.models import Job


class JobApplicationSerializer(serializers.ModelSerializer):
    job = JobSerializer(read_only=True)
    job_id = serializers.PrimaryKeyRelatedField(
        source="job",
        queryset=Job.objects.all(),
        write_only=True,
        help_text="Use the job ID from a discovery or recommendation response to track that job.",
    )

    class Meta:
        model = JobApplication
        fields = [
            "id",
            "job",
            "job_id",
            "status",
            "preparation_status",
            "submission_status",
            "submission_method",
            "submission_approved_at",
            "manual_submission_completed_at",
            "rejection_reason",
            "candidate_feedback",
            "applied_at",
            "follow_up_at",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
            "submission_approved_at",
            "manual_submission_completed_at",
        ]
        validators = []

    def validate(self, attrs):
        job = attrs.get("job", getattr(self.instance, "job", None))
        request = self.context.get("request")
        if job is not None and request is not None and request.user.is_authenticated:
            applications = JobApplication.objects.filter(user=request.user, job=job)
            if self.instance is not None:
                applications = applications.exclude(pk=self.instance.pk)
            if applications.exists():
                raise serializers.ValidationError(
                    {"job_id": "You are already tracking this job."}
                )
        return attrs


class ApplicationStatsSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    saved = serializers.IntegerField()
    applied = serializers.IntegerField()
    interview = serializers.IntegerField()
    offer = serializers.IntegerField()
    rejected = serializers.IntegerField()
    withdrawn = serializers.IntegerField()


class ApplicationDashboardSerializer(serializers.Serializer):
    stats = ApplicationStatsSerializer()
    follow_ups = JobApplicationSerializer(many=True)
    applications = JobApplicationSerializer(many=True)


class ApplicationAssessmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ApplicationAssessment
        fields = [
            "id",
            "overall_suitability_score",
            "essential_requirement_coverage",
            "relevant_experience",
            "missing_qualifications",
            "unavailable_information",
            "potential_disqualifying_conditions",
            "evidence",
            "recommendation",
            "explanation",
            "provider",
            "assessed_at",
            "created_at",
        ]
        read_only_fields = fields


class ApplicationDocumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ApplicationDocument
        fields = [
            "id",
            "document_type",
            "content",
            "status",
            "version",
            "provider",
            "evidence",
            "generation_context",
            "edit_note",
            "approved_at",
            "rejected_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "status",
            "version",
            "provider",
            "evidence",
            "generation_context",
            "approved_at",
            "rejected_at",
            "created_at",
            "updated_at",
        ]

    def validate_content(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Document content may not be empty.")
        return value.strip()


class ApplicationSubmissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ApplicationSubmission
        fields = [
            "id",
            "method",
            "status",
            "recipient",
            "subject",
            "external_url",
            "approved_at",
            "submitted_at",
            "confirmation_reference",
            "error_message",
            "metadata",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "status",
            "approved_at",
            "submitted_at",
            "error_message",
            "created_at",
            "updated_at",
        ]
