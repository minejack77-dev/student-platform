from pathlib import Path
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models.signals import post_delete, post_save, pre_delete
from django.dispatch import receiver
from learning.services.uploads import validate_source_upload


class Subject(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="owned_subjects", null=True, blank=True,
    )
    name = models.CharField(max_length=200, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Workbook(models.Model):
    subject = models.ForeignKey(
        Subject,
        on_delete=models.PROTECT,
        related_name="workbooks",
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["subject__name", "title"]
        verbose_name = "Textbook"
        verbose_name_plural = "Textbooks"
        constraints = [
            models.UniqueConstraint(
                fields=["subject", "title"],
                name="uq_workbook_subject_title",
            )
        ]

    def __str__(self) -> str:
        return f"{self.subject.name} | {self.title}"


class Unit(models.Model):
    workbook = models.ForeignKey(
        Workbook,
        on_delete=models.PROTECT,
        related_name="units",
        verbose_name="textbook",
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["workbook__subject__name", "workbook__title", "title"]
        constraints = [
            models.UniqueConstraint(
                fields=["workbook", "title"],
                name="uq_unit_workbook_title",
            )
        ]

    def __str__(self) -> str:
        return f"{self.workbook.title} | {self.title}"


class Topic(models.Model):
    DEFAULT_WORKBOOK_TITLE = "General"
    DEFAULT_UNIT_TITLE = "General"

    subject = models.ForeignKey(
        Subject,
        on_delete=models.PROTECT,
        related_name="topics",
    )
    unit = models.ForeignKey(
        Unit,
        on_delete=models.PROTECT,
        related_name="topics",
        blank=True,
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)
    src = models.FileField(blank=True, null=True, validators=[validate_source_upload])

    class Meta:
        ordering = ["unit__workbook__title", "unit__title", "title"]
        verbose_name = "Lesson"
        verbose_name_plural = "Lessons"
        constraints = [
            models.UniqueConstraint(
                fields=["unit", "title"],
                name="uq_topic_unit_title",
            )
        ]

    @classmethod
    def get_default_unit(cls, subject):
        workbook, _ = Workbook.objects.get_or_create(
            subject=subject,
            title=cls.DEFAULT_WORKBOOK_TITLE,
            defaults={
                "description": "Auto-created textbook for lessons without an explicit textbook.",
            },
        )
        unit, _ = Unit.objects.get_or_create(
            workbook=workbook,
            title=cls.DEFAULT_UNIT_TITLE,
            defaults={
                "description": "Auto-created unit for lessons without an explicit unit.",
            },
        )
        return unit

    def clean(self):
        super().clean()
        if self.unit_id and self.subject_id:
            unit_subject_id = self.unit.workbook.subject_id
            if unit_subject_id != self.subject_id:
                raise ValidationError(
                    {"unit": "Unit must belong to the selected subject."}
                )

    def save(self, *args, **kwargs):
        if self.unit_id and not self.subject_id:
            self.subject_id = self.unit.workbook.subject_id
        elif self.subject_id and not self.unit_id:
            self.unit = self.get_default_unit(self.subject)
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        if self.unit_id:
            return f"{self.unit.workbook.title} | {self.unit.title} | {self.title}"
        return f"{self.subject.name} | {self.title}"


class Task(models.Model):
    DEFAULT_TITLE = "Default task"
    DEFAULT_QUESTIONS_PER_ATTEMPT = 10
    DEFAULT_PASSING_CORRECT_ANSWERS = 8

    topic = models.ForeignKey(
        Topic,
        on_delete=models.CASCADE,
        related_name="tasks",
        verbose_name="lesson",
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)
    src = models.FileField(blank=True, null=True, validators=[validate_source_upload])
    questions_per_attempt = models.PositiveSmallIntegerField(
        default=DEFAULT_QUESTIONS_PER_ATTEMPT
    )
    passing_correct_answers = models.PositiveSmallIntegerField(
        default=DEFAULT_PASSING_CORRECT_ANSWERS
    )

    class Meta:
        ordering = ["topic__unit__workbook__title", "topic__unit__title", "topic__title", "title"]
        constraints = [
            models.UniqueConstraint(
                fields=["topic", "title"],
                name="uq_task_topic_title",
            )
        ]

    def __str__(self) -> str:
        return f"{self.topic.title} | {self.title}"

    def clean(self):
        super().clean()
        if self.questions_per_attempt < 1:
            raise ValidationError(
                {"questions_per_attempt": "Question count must be at least 1."}
            )
        if self.passing_correct_answers < 1:
            raise ValidationError(
                {"passing_correct_answers": "Passing threshold must be at least 1."}
            )
        if self.passing_correct_answers > self.questions_per_attempt:
            raise ValidationError(
                {
                    "passing_correct_answers": (
                        "Passing threshold cannot exceed question count."
                    )
                }
            )

    @classmethod
    def get_default_for_topic(cls, topic):
        task, _ = cls.objects.get_or_create(
            topic=topic,
            title=cls.DEFAULT_TITLE,
            defaults={
                "description": topic.description,
                "is_active": topic.is_active,
                "src": topic.src,
            },
        )
        return task


class Question(models.Model):
    # оставляем только multiple choice
    class QuestionType(models.TextChoices):
        SINGLE_CHOICE = "single_choice", "Single choice"
        MULTIPLE_CHOICE = "multiple_choice", "Multiple choice"
        MATCHING = "matching", "Matching"

    topic = models.ForeignKey(
        "Topic",
        on_delete=models.CASCADE,
        related_name="questions",
        verbose_name="lesson",
    )
    task = models.ForeignKey(
        "Task",
        on_delete=models.CASCADE,
        related_name="questions",
        null=True,
        blank=True,
    )
    instruction = models.TextField(blank=True)
    text = models.TextField()

    question_type = models.CharField(
        max_length=30,
        choices=QuestionType.choices,
        default=QuestionType.MULTIPLE_CHOICE,
    )

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        # В админке Question может сохраняться до вариантов — поэтому
        # строгую проверку "есть варианты" лучше делать не здесь, а
        # отдельной кнопкой/валидацией в админке или при публикации.
        super().clean()

    def save(self, *args, **kwargs):
        if self.topic_id and not self.task_id:
            self.task = Task.get_default_for_topic(self.topic)
        elif self.task_id and not self.topic_id:
            self.topic = self.task.topic
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        owner = self.task.title if self.task_id else self.topic.title
        return f"[{owner}] {self.text[:60]}"


def question_image_upload_to(instance, filename):
    extension = Path(filename).suffix.lower()
    return f"questions/{instance.question_id}/{uuid4().hex}{extension}"


class QuestionImage(models.Model):
    size_bytes = models.PositiveIntegerField(default=0)
    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="images",
    )
    image = models.FileField(
        upload_to=question_image_upload_to,
        validators=[
            FileExtensionValidator(
                allowed_extensions=("jpg", "jpeg", "png", "webp", "gif")
            )
        ],
    )
    original_name = models.CharField(max_length=255, blank=True)
    order = models.PositiveSmallIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("order", "id")

    def __str__(self) -> str:
        return self.original_name or self.image.name


class ImageStorageLock(models.Model):
    """Singleton serialized by upload transactions before evaluating global quotas."""
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)


@receiver(post_delete, sender=QuestionImage)
def delete_question_image_file(sender, instance, **kwargs):
    if instance.image:
        from django.db import transaction
        name, storage = instance.image.name, instance.image.storage
        transaction.on_commit(lambda: storage.delete(name))


@receiver(pre_delete, sender=QuestionImage)
def protect_attempt_images(sender, instance, **kwargs):
    from django.db.models.deletion import ProtectedError
    for snapshot in AttemptQuestion.objects.filter(question_id=instance.question_id).values_list("content_snapshot", flat=True).iterator():
        if any(image["id"] == instance.pk for image in snapshot.get("images", [])):
            raise ProtectedError("This image is used by a recorded attempt.", [instance])


class Choice(models.Model):
    question = models.ForeignKey(
        Question, on_delete=models.CASCADE, related_name="choices"
    )
    text = models.CharField(max_length=300)
    is_correct = models.BooleanField(default=False)
    order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return self.text


class MatchingPair(models.Model):
    question = models.ForeignKey(
        Question, on_delete=models.CASCADE, related_name="matching_pairs"
    )
    left_content = models.TextField()
    right_content = models.TextField()
    order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return f"{self.left_content[:40]} -> {self.right_content[:40]}"


class Attempt(models.Model):
    passing_threshold_snapshot = models.PositiveSmallIntegerField(null=True, editable=False)
    question_count_snapshot = models.PositiveSmallIntegerField(null=True, editable=False)
    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"
        ABANDONED = "abandoned", "Abandoned"

    PASSING_CORRECT_ANSWERS = Task.DEFAULT_PASSING_CORRECT_ANSWERS
    QUESTIONS_PER_ATTEMPT = Task.DEFAULT_QUESTIONS_PER_ATTEMPT

    student = models.ForeignKey(
        "accounts.Student",
        on_delete=models.CASCADE,
        related_name="attempts",
    )
    topic = models.ForeignKey(
        Topic,
        on_delete=models.PROTECT,
        related_name="attempts",
        verbose_name="lesson",
    )
    task = models.ForeignKey(
        Task,
        on_delete=models.PROTECT,
        related_name="attempts",
        null=True,
        blank=True,
    )
    schedule_entry = models.ForeignKey(
        "GroupTopicSchedule",
        on_delete=models.PROTECT,
        related_name="attempts",
        null=True,
        blank=True,
    )

    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.IN_PROGRESS
    )
    is_success = models.BooleanField(null=True, blank=True)

    def correct_count(self):
        return self.attempt_questions.filter(answer__is_correct=True).aggregate(
            models.Count("id")
        )["id__count"]

    def total_questions(self):
        return self.attempt_questions.count()

    def is_successful(self):
        if self.status != self.Status.COMPLETED:
            return None
        return self.is_success

    def passing_correct_answers(self):
        if self.passing_threshold_snapshot is not None:
            return self.passing_threshold_snapshot
        if self.task_id:
            return self.task.passing_correct_answers
        return self.PASSING_CORRECT_ANSWERS

    def questions_per_attempt(self):
        if self.question_count_snapshot is not None:
            return self.question_count_snapshot
        if self.task_id:
            return self.task.questions_per_attempt
        return self.QUESTIONS_PER_ATTEMPT

    def is_accessible_on(self, current_date):
        if not self.schedule_entry_id:
            return True
        return self.schedule_entry.scheduled_for == current_date

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["student", "schedule_entry"],
                condition=models.Q(schedule_entry__isnull=False),
                name="uq_attempt_student_schedule_entry",
            )
        ]
        indexes = [
            models.Index(fields=["student", "started_at"]),
            models.Index(fields=["topic", "started_at"]),
            models.Index(fields=["schedule_entry"]),
        ]
        ordering = ["-started_at"]

    def save(self, *args, **kwargs):
        if self.schedule_entry_id and not self.task_id:
            self.task = self.schedule_entry.task
        elif self.topic_id and not self.task_id:
            self.task = Task.get_default_for_topic(self.topic)
        if self._state.adding:
            self.passing_threshold_snapshot = self.passing_correct_answers()
            self.question_count_snapshot = self.questions_per_attempt()
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return (
            f"Attempt #{self.pk} | {self.student.user.username} | "
            f"{self.task.title if self.task_id else self.topic.title} | {self.status}"
        )


class AttemptQuestion(models.Model):
    content_snapshot = models.JSONField(default=dict, editable=False)

    def save(self, *args, **kwargs):
        if self._state.adding and not self.content_snapshot:
            from learning.services.snapshots import capture_question
            self.content_snapshot = capture_question(self.question)
        return super().save(*args, **kwargs)

    attempt = models.ForeignKey(
        Attempt, on_delete=models.CASCADE, related_name="attempt_questions"
    )
    question = models.ForeignKey(
        Question, on_delete=models.PROTECT, related_name="attempt_questions"
    )
    order = models.PositiveSmallIntegerField()  # 1..10
    matching_left_order = models.JSONField(default=list, blank=True)
    matching_right_order = models.JSONField(default=list, blank=True)
    matching_left_tokens = models.JSONField(default=dict, blank=True)
    matching_right_tokens = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["attempt", "order"], name="uq_attempt_order"
            ),
            models.UniqueConstraint(
                fields=["attempt", "question"], name="uq_attempt_question"
            ),
        ]
        ordering = ["order"]

    def __str__(self) -> str:
        return f"Attempt #{self.attempt_id} Q{self.order}"


class Answer(models.Model):
    selected_choice_ids_snapshot = models.JSONField(null=True, editable=False)
    attempt_question = models.OneToOneField(
        AttemptQuestion, on_delete=models.CASCADE, related_name="answer"
    )

    # выбранные студентом варианты (может быть несколько)
    selected_choices = models.ManyToManyField(
        "Choice", blank=True, related_name="answers"
    )
    selected_matching_pairs = models.JSONField(default=dict, blank=True)

    answered_at = models.DateTimeField(auto_now_add=True, null=True)

    # null = ещё не проверено (на старте можно заполнять автоматически)
    is_correct = models.BooleanField(null=True, blank=True)

    teacher_comment = models.TextField(blank=True)

    class Meta:
        ordering = ["attempt_question__order"]

    def __str__(self) -> str:
        return f"Answer for Attempt #{self.attempt_question.attempt_id} Q{self.attempt_question.order}"

    def check_answer(self):
        from learning.services.snapshots import question_snapshot
        snapshot = question_snapshot(self.attempt_question)
        if snapshot["question_type"] == Question.QuestionType.MATCHING:
            pair_ids = {pair["id"] for pair in snapshot["matching_pairs"]}
            selected = {
                int(left_id): int(right_id)
                for left_id, right_id in (self.selected_matching_pairs or {}).items()
                if str(left_id).isdigit() and str(right_id).isdigit()
            }
            self.is_correct = (
                bool(pair_ids)
                and set(selected.keys()) == pair_ids
                and set(selected.values()) == pair_ids
                and all(left_id == right_id for left_id, right_id in selected.items())
            )
            self.save(update_fields=["is_correct"])
            return self.is_correct

        correct = {choice["id"] for choice in snapshot["choices"] if choice["is_correct"]}
        selected = set(self.selected_choice_ids_snapshot if self.selected_choice_ids_snapshot is not None else self.selected_choices.values_list("id", flat=True))
        self.is_correct = selected == correct
        self.save(update_fields=["is_correct"])
        return self.is_correct


class Group(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)

    teacher = models.ForeignKey(
        "accounts.Teacher",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="teaching_groups",
    )

    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)
    students = models.ManyToManyField(
        "accounts.Student",
        through="GroupStudent",
        related_name="groups",
        blank=True,
    )

    def __str__(self):
        return self.name


class GroupTeachingAssignment(models.Model):
    group = models.ForeignKey(
        Group,
        on_delete=models.CASCADE,
        related_name="teaching_assignments",
    )
    teacher = models.ForeignKey(
        "accounts.Teacher",
        on_delete=models.CASCADE,
        related_name="group_assignments",
    )
    subject = models.ForeignKey(
        Subject,
        on_delete=models.PROTECT,
        related_name="teaching_assignments",
    )
    workbook = models.ForeignKey(
        Workbook,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="teaching_assignments",
        verbose_name="textbook",
    )
    topic = models.ForeignKey(
        Topic,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="teaching_assignments",
        verbose_name="lesson",
    )
    task = models.ForeignKey(
        Task,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="teaching_assignments",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["group", "teacher"],
                name="uq_group_teacher_assignment",
            )
        ]
        ordering = ["group__name", "teacher__user__username"]

    def clean(self):
        super().clean()
        if self.workbook_id and self.workbook.subject_id != self.subject_id:
            raise ValidationError(
                {"workbook": "Textbook must belong to the selected subject."}
            )
        if self.topic_id and self.topic.subject_id != self.subject_id:
            raise ValidationError(
                {"topic": "Lesson must belong to the selected subject."}
            )
        if self.topic_id and self.workbook_id:
            if self.topic.unit.workbook_id != self.workbook_id:
                raise ValidationError(
                    {"topic": "Lesson must belong to the selected textbook."}
                )
        if self.task_id:
            if self.task.topic.subject_id != self.subject_id:
                raise ValidationError(
                    {"task": "Task must belong to the selected subject."}
                )
            if self.workbook_id and self.task.topic.unit.workbook_id != self.workbook_id:
                raise ValidationError(
                    {"task": "Task must belong to the selected textbook."}
                )
            if self.topic_id and self.task.topic_id != self.topic_id:
                raise ValidationError(
                    {"task": "Task must belong to the selected lesson."}
                )

    def save(self, *args, **kwargs):
        if self.task_id and not self.topic_id:
            self.topic = self.task.topic
        if self.topic_id and not self.workbook_id:
            self.workbook = self.topic.unit.workbook
        if self.topic_id and not self.task_id:
            self.task = Task.get_default_for_topic(self.topic)
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return (
            f"{self.group.name} | {self.teacher.user.username} | "
            f"{self.subject.name} | {self.task.title if self.task else self.topic.title if self.topic else 'No task'}"
        )


class GroupTopicSchedule(models.Model):
    question_count_snapshot = models.PositiveSmallIntegerField(null=True, editable=False)
    passing_threshold_snapshot = models.PositiveSmallIntegerField(null=True, editable=False)
    group = models.ForeignKey(
        Group,
        on_delete=models.CASCADE,
        related_name="topic_schedule_entries",
    )
    teacher = models.ForeignKey(
        "accounts.Teacher",
        on_delete=models.CASCADE,
        related_name="group_topic_schedule_entries",
    )
    scheduled_for = models.DateField()
    topic = models.ForeignKey(
        Topic,
        on_delete=models.PROTECT,
        related_name="group_topic_schedule_entries",
        verbose_name="lesson",
    )
    task = models.ForeignKey(
        Task,
        on_delete=models.PROTECT,
        related_name="group_topic_schedule_entries",
        null=True,
        blank=True,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["group", "teacher", "scheduled_for", "task"],
                name="uq_group_teacher_task_schedule_date",
            )
        ]
        indexes = [
            models.Index(fields=["teacher", "scheduled_for"]),
            models.Index(fields=["group", "scheduled_for"]),
        ]
        ordering = ["scheduled_for", "group__name", "teacher__user__username"]

    def clean(self):
        super().clean()
        if self.task_id and self.task.topic_id != self.topic_id:
            raise ValidationError({"task": "Task must belong to the selected lesson."})

    def save(self, *args, **kwargs):
        if self.task_id:
            self.topic = self.task.topic
        elif self.topic_id and not self.task_id:
            self.task = Task.get_default_for_topic(self.topic)
        prior_task = None if self._state.adding else type(self).objects.filter(pk=self.pk).values_list("task_id", flat=True).first()
        if self.task_id and (self._state.adding or prior_task != self.task_id):
            self.question_count_snapshot = self.task.questions_per_attempt
            self.passing_threshold_snapshot = self.task.passing_correct_answers
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"question_count_snapshot", "passing_threshold_snapshot"}
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return (
            f"{self.group.name} | {self.teacher.user.username} | "
            f"{self.scheduled_for.isoformat()} | {self.task.title if self.task_id else self.topic.title}"
        )


class GroupStudent(models.Model):
    group = models.ForeignKey(
        Group,
        on_delete=models.CASCADE,
        related_name="group_students",
    )
    student = models.ForeignKey(
        "accounts.Student",
        on_delete=models.CASCADE,
        related_name="group_memberships",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["group", "student"], name="uq_group_student"
            )
        ]

    def __str__(self) -> str:
        return f"{self.group.name} | {self.student.user.username}"


@receiver(post_save, sender=Attempt)
def complete_attempt(sender, instance, created, **kwargs):
    if instance.status != Attempt.Status.COMPLETED:
        return

    for attempt_question in instance.attempt_questions.all():
        answer, _ = Answer.objects.get_or_create(attempt_question=attempt_question)
        answer.check_answer()

    is_success = instance.correct_count() >= instance.passing_correct_answers()
    Attempt.objects.filter(pk=instance.pk).update(is_success=is_success)

# Register event models with the learning app; ordinary attempt relations remain unchanged.
from learning.event_models import WinterEvent, WinterGroup, WinterAssignment, WinterParticipant, WinterOutcome, WinterAttempt, WinterImageReference  # noqa: E402,F401
