"""Seasonal event records, deliberately separate from ordinary attempts."""
from django.db import models
from django.utils import timezone


class WinterEvent(models.Model):
    teacher = models.ForeignKey("accounts.Teacher", on_delete=models.PROTECT, related_name="winter_events")
    subject = models.ForeignKey("learning.Subject", on_delete=models.PROTECT)
    subject_name = models.CharField(max_length=200)
    history_from = models.DateField()
    history_to = models.DateField()
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    attempt_limit = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    frozen_at = models.DateTimeField(null=True, blank=True)
    activation_error = models.TextField(blank=True)

    def __str__(self):
        return f"{self.subject_name} · {self.starts_at:%Y-%m-%d} (#{self.pk})"

    @property
    def phase(self):
        now = timezone.now()
        if now < self.starts_at:
            return "scheduled"
        if not self.frozen_at:
            return "pending"
        return "active" if now < self.ends_at else "closed"

    class Meta:
        ordering = ["-starts_at", "-pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(history_from__lte=models.F("history_to")), name="winter_valid_history"),
            models.CheckConstraint(condition=models.Q(starts_at__lt=models.F("ends_at")), name="winter_valid_dates"),
            models.CheckConstraint(condition=models.Q(attempt_limit__isnull=True) | models.Q(attempt_limit__gte=1), name="winter_valid_limit"),
        ]


class WinterGroup(models.Model):
    event = models.ForeignKey(WinterEvent, on_delete=models.CASCADE, related_name="event_groups")
    group = models.ForeignKey("learning.Group", on_delete=models.PROTECT)
    name = models.CharField(max_length=100)
    threshold = models.PositiveIntegerField()
    slot_count = models.PositiveIntegerField(default=0)
    task_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["pk"]
        constraints = [models.UniqueConstraint(fields=["event", "group"], name="winter_unique_group")]


class WinterAssignment(models.Model):
    event_group = models.ForeignKey(WinterGroup, on_delete=models.CASCADE, related_name="assignments")
    schedule_id = models.PositiveBigIntegerField()
    task_id_snapshot = models.PositiveBigIntegerField()
    title = models.CharField(max_length=400)
    scheduled_for = models.DateField()
    question_count = models.PositiveSmallIntegerField()
    passing_threshold = models.PositiveSmallIntegerField()
    bank = models.JSONField(default=list)

    class Meta:
        ordering = ["scheduled_for", "schedule_id"]
        constraints = [models.UniqueConstraint(fields=["event_group", "schedule_id"], name="winter_unique_assignment")]


class WinterParticipant(models.Model):
    event_group = models.ForeignKey(WinterGroup, on_delete=models.CASCADE, related_name="participants")
    student = models.ForeignKey("accounts.Student", on_delete=models.CASCADE, related_name="winter_participations")
    ornament_index = models.PositiveIntegerField()
    slot = models.PositiveIntegerField(null=True, blank=True)
    mounted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["event_group", "student"], name="winter_unique_participant"),
            models.UniqueConstraint(fields=["event_group", "ornament_index"], name="winter_unique_ornament"),
            models.UniqueConstraint(fields=["event_group", "slot"], condition=models.Q(slot__isnull=False), name="winter_unique_slot"),
        ]


class WinterOutcome(models.Model):
    class Original(models.TextChoices):
        PASSED = "passed", "Passed"
        MISSED = "missed", "Missed"
        FAILED = "failed", "Failed"
        INCOMPLETE = "incomplete", "Incomplete"

    participant = models.ForeignKey(WinterParticipant, on_delete=models.CASCADE, related_name="outcomes")
    assignment = models.ForeignKey(WinterAssignment, on_delete=models.CASCADE, related_name="outcomes")
    original_state = models.CharField(max_length=15, choices=Original.choices)
    original_attempt_id_snapshot = models.PositiveBigIntegerField(null=True, blank=True)
    original_questions = models.JSONField(default=list)
    original_correct = models.PositiveSmallIntegerField(null=True, blank=True)
    question_count = models.PositiveSmallIntegerField()
    passing_threshold = models.PositiveSmallIntegerField()
    restored_at = models.DateTimeField(null=True, blank=True)
    extra_attempts = models.PositiveIntegerField(default=0, editable=False)

    class Meta:
        ordering = ["assignment__scheduled_for", "assignment_id"]
        constraints = [models.UniqueConstraint(fields=["participant", "assignment"], name="winter_unique_outcome")]


class WinterAttempt(models.Model):
    outcome = models.ForeignKey(WinterOutcome, on_delete=models.CASCADE, related_name="attempts")
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    questions = models.JSONField(default=list)
    answers = models.JSONField(default=dict)
    correct_count = models.PositiveSmallIntegerField(null=True, blank=True)
    is_success = models.BooleanField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["outcome"], condition=models.Q(finished_at__isnull=True), name="winter_single_open_attempt")]


class WinterImageReference(models.Model):
    assignment = models.ForeignKey(WinterAssignment, on_delete=models.CASCADE, related_name="image_refs")
    image = models.ForeignKey("learning.QuestionImage", on_delete=models.PROTECT, related_name="winter_references")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["assignment", "image"], name="winter_unique_image")]
