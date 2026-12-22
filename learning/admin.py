from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count
from django.template.response import TemplateResponse
from rest_framework.exceptions import APIException
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.utils import timezone
from django.shortcuts import get_object_or_404
from django.urls import path, reverse

from .models import (
    Answer,
    Attempt,
    AttemptQuestion,
    Choice,
    Group,
    GroupStudent,
    GroupTeachingAssignment,
    MatchingPair,
    Question,
    QuestionImage,
    Subject,
    Task,
    Topic,
    Unit,
    Workbook,
)
from .event_models import WinterEvent, WinterOutcome
from .services import winter
from .services.question_import import import_questions_from_xls
from .services.material_access import can_edit_material, OWNER_LOOKUPS
from .permissions import can_manage_group


class OwnedMaterialAdmin(admin.ModelAdmin):
    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if request.user.is_superuser:
            return queryset
        return queryset.filter(**{OWNER_LOOKUPS[self.model._meta.model_name]: request.user.pk})

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and (obj is None or can_edit_material(request.user, obj))

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and (obj is None or can_edit_material(request.user, obj))

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        related = db_field.remote_field.model
        lookup = OWNER_LOOKUPS.get(related._meta.model_name)
        if lookup and not request.user.is_superuser:
            kwargs["queryset"] = related.objects.filter(**{lookup: request.user.pk})
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if isinstance(obj, Subject) and not change and not request.user.is_superuser:
            obj.owner = request.user
        if not can_edit_material(request.user, obj):
            raise PermissionDenied
        # A changed parent must not move an owned object under a foreign root.
        for field in ("subject", "workbook", "unit", "topic", "task"):
            parent = getattr(obj, field, None)
            if parent is not None and not can_edit_material(request.user, parent):
                raise PermissionDenied
        return super().save_model(request, obj, form, change)


def clean_admin_id(value):
    if not value:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def set_widget_attr(field, name, value):
    widget = getattr(field.widget, "widget", field.widget)
    widget.attrs[name] = value


class TopicAdminForm(forms.ModelForm):
    workbook = forms.ModelChoiceField(
        queryset=Workbook.objects.none(),
        required=False,
        label="Textbook",
    )

    class Meta:
        model = Topic
        fields = "__all__"

    class Media:
        js = ("learning/admin/topic_hierarchy_v2.js",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unit"].required = True
        self.fields["src"].help_text = (
            "Attach a .xls or .xlsx file, save the lesson, then use the import button below."
        )
        set_widget_attr(
            self.fields["workbook"],
            "data-options-url",
            reverse("admin:learning_topic_workbook_options"),
        )
        set_widget_attr(
            self.fields["unit"],
            "data-options-url",
            reverse("admin:learning_topic_unit_options"),
        )

        subject_id = self._field_value("subject")
        workbook_id = self._field_value("workbook")

        if self.instance and self.instance.pk:
            subject_id = subject_id or self.instance.subject_id
            if self.instance.unit_id:
                workbook_id = workbook_id or self.instance.unit.workbook_id
                self.initial["workbook"] = self.instance.unit.workbook_id

        if subject_id:
            self.fields["workbook"].queryset = Workbook.objects.filter(
                subject_id=subject_id
            ).order_by("title")
        elif workbook_id:
            self.fields["workbook"].queryset = Workbook.objects.filter(
                id=workbook_id
            )

        if workbook_id:
            self.fields["unit"].queryset = Unit.objects.filter(
                workbook_id=workbook_id
            ).order_by("title")
        elif self.instance and self.instance.pk and self.instance.unit_id:
            self.fields["unit"].queryset = Unit.objects.filter(id=self.instance.unit_id)
        else:
            self.fields["unit"].queryset = Unit.objects.none()

    def _field_value(self, field_name):
        if not self.is_bound:
            value = self.initial.get(field_name)
            return clean_admin_id(getattr(value, "id", value))

        value = self.data.get(self.add_prefix(field_name))
        return clean_admin_id(value)

    def clean(self):
        cleaned_data = super().clean()
        subject = cleaned_data.get("subject")
        workbook = cleaned_data.get("workbook")
        unit = cleaned_data.get("unit")

        if unit:
            unit_workbook = unit.workbook
            if workbook and unit_workbook.id != workbook.id:
                self.add_error("unit", "Unit must belong to the selected textbook.")
            if subject and unit_workbook.subject_id != subject.id:
                self.add_error("unit", "Unit must belong to the selected subject.")
            cleaned_data["subject"] = unit_workbook.subject
            return cleaned_data

        if workbook:
            if subject and workbook.subject_id != subject.id:
                self.add_error(
                    "workbook",
                    "Textbook must belong to the selected subject.",
                )
            self.add_error("unit", "Select a unit for the selected textbook.")

        return cleaned_data


@admin.register(Subject)
class SubjectAdmin(OwnedMaterialAdmin):
    list_display = ("name", "owner", "is_active", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("name",)

    def get_readonly_fields(self, request, obj=None):
        return () if request.user.is_superuser else ("owner",)


@admin.register(Workbook)
class WorkbookAdmin(OwnedMaterialAdmin):
    list_display = ("title", "subject", "is_active", "updated_at")
    list_filter = ("is_active", "subject")
    search_fields = ("title", "subject__name")
    autocomplete_fields = ("subject",)


@admin.register(Unit)
class UnitAdmin(OwnedMaterialAdmin):
    list_display = ("title", "workbook", "subject", "is_active", "updated_at")
    list_filter = ("is_active", "workbook__subject", "workbook")
    search_fields = ("title", "workbook__title", "workbook__subject__name")
    autocomplete_fields = ("workbook",)

    def subject(self, obj):
        return obj.workbook.subject


@admin.register(Topic)
class TopicAdmin(OwnedMaterialAdmin):
    form = TopicAdminForm
    fields = (
        "subject",
        "workbook",
        "unit",
        "title",
        "description",
        "src",
        "is_active",
    )
    list_display = ("title", "unit", "workbook", "subject", "is_active", "updated_at")
    list_filter = ("is_active", "subject", "unit__workbook", "unit")
    search_fields = ("title", "subject__name", "unit__title", "unit__workbook__title")
    change_form_template = "admin/learning/topic/change_form.html"

    @admin.display(description="Textbook")
    def workbook(self, obj):
        return obj.unit.workbook if obj.unit_id else None

    def get_urls(self):
        custom_urls = [
            path(
                "workbook-options/",
                self.admin_site.admin_view(self.workbook_options),
                name="learning_topic_workbook_options",
            ),
            path(
                "unit-options/",
                self.admin_site.admin_view(self.unit_options),
                name="learning_topic_unit_options",
            ),
            path(
                "<path:object_id>/import-from-src/",
                self.admin_site.admin_view(self.import_from_src_view),
                name="learning_topic_import_from_src",
            ),
        ]
        return custom_urls + super().get_urls()

    def change_view(self, request, object_id, form_url="", extra_context=None):
        extra_context = extra_context or {}
        extra_context["import_from_src_url"] = reverse(
            "admin:learning_topic_import_from_src",
            args=[object_id],
        )
        return super().change_view(request, object_id, form_url, extra_context)

    def workbook_options(self, request):
        if not self.has_view_permission(request) or not request.user.has_perm("learning.view_workbook"):
            raise PermissionDenied
        subject_id = clean_admin_id(request.GET.get("subject"))
        queryset = Workbook.objects.none()
        if subject_id:
            queryset = self.admin_site._registry[Workbook].get_queryset(request).filter(
                subject_id=subject_id,
                is_active=True,
            ).order_by("title")
        return JsonResponse(
            {
                "results": [
                    {"id": workbook.id, "text": workbook.title}
                    for workbook in queryset
                ]
            }
        )

    def unit_options(self, request):
        if not self.has_view_permission(request) or not request.user.has_perm("learning.view_unit"):
            raise PermissionDenied
        workbook_id = clean_admin_id(request.GET.get("workbook"))
        queryset = Unit.objects.none()
        if workbook_id:
            queryset = self.admin_site._registry[Unit].get_queryset(request).filter(
                workbook_id=workbook_id,
                is_active=True,
            ).order_by("title")
        return JsonResponse(
            {
                "results": [
                    {"id": unit.id, "text": unit.title}
                    for unit in queryset
                ]
            }
        )

    def import_from_src_view(self, request, object_id):
        if not self.has_change_permission(request) or not request.user.has_perms(("learning.add_question", "learning.add_task")):
            raise PermissionDenied
        topic = get_object_or_404(self.get_queryset(request), pk=object_id)
        if not self.has_change_permission(request, topic):
            raise PermissionDenied
        change_url = reverse("admin:learning_topic_change", args=[topic.pk])

        if request.method != "POST":
            return HttpResponseRedirect(change_url)

        if not topic.src:
            self.message_user(
                request,
                "Attach a .xls or .xlsx file to the lesson before running import.",
                level=messages.ERROR,
            )
            return HttpResponseRedirect(change_url)

        try:
            questions = import_questions_from_xls(
                topic=topic,
                src=topic.src,
                is_active=topic.is_active,
            )
        except Exception as exc:
            self.message_user(request, str(exc), level=messages.ERROR)
            return HttpResponseRedirect(change_url)

        self.message_user(
            request,
            f"Imported {len(questions)} questions from {topic.src.name}.",
            level=messages.SUCCESS,
        )
        return HttpResponseRedirect(change_url)


@admin.register(Task)
class TaskAdmin(OwnedMaterialAdmin):
    fields = (
        "topic",
        "title",
        "description",
        "questions_per_attempt",
        "passing_correct_answers",
        "src",
        "is_active",
    )
    list_display = (
        "title",
        "topic",
        "subject",
        "questions_per_attempt",
        "passing_correct_answers",
        "is_active",
        "updated_at",
    )
    list_filter = ("is_active", "topic__subject", "topic")
    search_fields = ("title", "topic__title", "topic__subject__name")
    autocomplete_fields = ("topic",)
    change_form_template = "admin/learning/topic/change_form.html"

    def subject(self, obj):
        return obj.topic.subject

    def get_urls(self):
        custom_urls = [
            path(
                "<path:object_id>/import-from-src/",
                self.admin_site.admin_view(self.import_from_src_view),
                name="learning_task_import_from_src",
            ),
        ]
        return custom_urls + super().get_urls()

    def change_view(self, request, object_id, form_url="", extra_context=None):
        extra_context = extra_context or {}
        extra_context["import_from_src_url"] = reverse(
            "admin:learning_task_import_from_src",
            args=[object_id],
        )
        return super().change_view(request, object_id, form_url, extra_context)

    def import_from_src_view(self, request, object_id):
        if not self.has_change_permission(request) or not request.user.has_perm("learning.add_question"):
            raise PermissionDenied
        task = get_object_or_404(self.get_queryset(request), pk=object_id)
        if not self.has_change_permission(request, task):
            raise PermissionDenied
        change_url = reverse("admin:learning_task_change", args=[task.pk])

        if request.method != "POST":
            return HttpResponseRedirect(change_url)

        if not task.src:
            self.message_user(
                request,
                "Attach a .xls or .xlsx file to the task before running import.",
                level=messages.ERROR,
            )
            return HttpResponseRedirect(change_url)

        try:
            questions = import_questions_from_xls(
                task=task,
                src=task.src,
                is_active=task.is_active,
            )
        except Exception as exc:
            self.message_user(request, str(exc), level=messages.ERROR)
            return HttpResponseRedirect(change_url)

        self.message_user(
            request,
            f"Imported {len(questions)} questions from {task.src.name}.",
            level=messages.SUCCESS,
        )
        return HttpResponseRedirect(change_url)


class ChoiceInline(admin.TabularInline):
    model = Choice
    extra = 2
    fields = ("order", "text", "is_correct")
    ordering = ("order",)


class MatchingPairInline(admin.TabularInline):
    model = MatchingPair
    extra = 2
    fields = ("order", "left_content", "right_content")
    ordering = ("order",)


class QuestionImageInline(admin.TabularInline):
    # All uploads go through the bounded decoder/quota service in the application.
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    model = QuestionImage
    extra = 0
    fields = ("order", "image", "original_name")
    ordering = ("order",)


@admin.register(Question)
class QuestionAdmin(OwnedMaterialAdmin):
    list_display = ("id", "task", "topic", "question_type", "is_active", "created_at")
    list_filter = ("question_type", "topic__subject", "topic", "task", "is_active")
    search_fields = ("text",)
    autocomplete_fields = ("topic", "task")
    inlines = (QuestionImageInline, ChoiceInline, MatchingPairInline)


class RecordedAttemptAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class AnswerInline(admin.StackedInline):
    model = Answer
    extra = 0
    can_delete = False


class AttemptQuestionInline(admin.TabularInline):
    model = AttemptQuestion
    extra = 0
    autocomplete_fields = ("question",)
    ordering = ("order",)


@admin.register(Attempt)
class AttemptAdmin(RecordedAttemptAdmin):
    list_display = ("id", "student", "topic", "task", "status", "started_at", "finished_at")
    list_filter = ("status", "topic__subject", "topic", "task")
    search_fields = ("student__user__username", "student__user__email")
    autocomplete_fields = ("student", "topic", "task")
    inlines = (AttemptQuestionInline,)


@admin.register(AttemptQuestion)
class AttemptQuestionAdmin(RecordedAttemptAdmin):
    list_display = ("id", "attempt", "order", "question")
    list_filter = ("attempt__topic__subject", "attempt__topic")
    autocomplete_fields = ("attempt", "question")
    ordering = ("attempt", "order")
    search_fields = (
        "attempt__student__user__username",
        "attempt__student__user__email",
        "attempt__topic__title",
        "question__text",
        "attempt__task__title",
    )
    inlines = (AnswerInline,)


@admin.register(Answer)
class AnswerAdmin(RecordedAttemptAdmin):
    list_display = ("id", "attempt_question", "is_correct", "answered_at")
    list_filter = (
        "is_correct",
        "attempt_question__attempt__topic__subject",
        "attempt_question__attempt__topic",
    )
    search_fields = ("teacher_comment", "attempt_question__question__text")
    autocomplete_fields = ("attempt_question",)


class GroupStudentInline(admin.TabularInline):
    model = GroupStudent
    extra = 1
    autocomplete_fields = ("student",)


class GroupTeachingAssignmentInline(admin.TabularInline):
    model = GroupTeachingAssignment
    extra = 0
    autocomplete_fields = ("teacher", "subject", "topic", "task")
    fields = ("teacher", "subject", "topic", "task", "updated_at")
    readonly_fields = ("updated_at",)


@admin.register(GroupTeachingAssignment)
class GroupTeachingAssignmentAdmin(admin.ModelAdmin):
    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset if request.user.is_superuser else queryset.filter(group__teacher__user=request.user)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "group" and not request.user.is_superuser:
            kwargs["queryset"] = Group.objects.filter(teacher__user=request.user)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if not can_manage_group(request.user, obj.group):
            raise PermissionDenied
        return super().save_model(request, obj, form, change)

    list_display = ("group", "teacher", "subject", "topic", "task", "updated_at")
    list_filter = ("subject", "topic", "task")
    search_fields = (
        "group__name",
        "teacher__user__username",
        "subject__name",
        "topic__title",
        "task__title",
    )
    autocomplete_fields = ("group", "teacher", "subject", "topic", "task")


@admin.register(Group)
class GroupAdmin(admin.ModelAdmin):
    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset if request.user.is_superuser else queryset.filter(teacher__user=request.user)

    def get_readonly_fields(self, request, obj=None):
        return () if request.user.is_superuser else ("teacher",)

    def save_model(self, request, obj, form, change):
        if not request.user.is_superuser and not change:
            obj.teacher = request.user.teacher_profile
        if not can_manage_group(request.user, obj):
            raise PermissionDenied
        return super().save_model(request, obj, form, change)

    list_display = ("name", "teacher", "is_active", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("name",)
    autocomplete_fields = ("teacher",)
    inlines = (GroupStudentInline, GroupTeachingAssignmentInline)


class WinterExtraAttemptsForm(forms.Form):
    count = forms.IntegerField(min_value=1, max_value=100, initial=1, label="Extra attempts per selected task")


@admin.register(WinterOutcome)
class WinterOutcomeAdmin(admin.ModelAdmin):
    """Superusers can grant attempts, but cannot edit historical results."""
    list_display = ("student_name", "group_name", "event_name", "task_name", "original_state",
                    "restored_at", "used_attempts", "effective_limit", "extra_attempts")
    list_filter = ("participant__event_group__event", "participant__event_group__group", "original_state",
                   ("restored_at", admin.EmptyFieldListFilter))
    search_fields = ("participant__student__user__username", "participant__student__user__first_name",
                     "participant__student__user__last_name", "assignment__title")
    list_select_related = ("participant__student__user", "participant__event_group__event", "assignment")
    fields = ("student_name", "group_name", "event_name", "task_name", "original_state", "original_correct",
              "restored_at", "used_attempts", "effective_limit", "extra_attempts")
    readonly_fields = fields
    actions = ("grant_attempts",)

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(attempt_count=Count("attempts"))

    @admin.display(description="Student")
    def student_name(self, obj):
        u = obj.participant.student.user
        return u.get_full_name() or u.username

    @admin.display(description="Group")
    def group_name(self, obj):
        return obj.participant.event_group.name

    @admin.display(description="Event")
    def event_name(self, obj):
        e = obj.participant.event_group.event
        return f"{e.subject_name} (#{e.pk})"

    @admin.display(description="Task")
    def task_name(self, obj):
        return f"{obj.assignment.title} · {obj.assignment.scheduled_for}"

    @admin.display(description="Used attempts", ordering="attempt_count")
    def used_attempts(self, obj):
        return obj.attempt_count

    @admin.display(description="Attempt limit")
    def effective_limit(self, obj):
        limit = winter.task_attempt_limit(obj.participant.event_group.event, obj)
        return limit if limit is not None else "Unlimited"

    @admin.action(description="Grant extra attempts to selected tasks", permissions=["change"])
    def grant_attempts(self, request, queryset):
        if request.POST.get("select_across") == "1":
            self.message_user(request, "Select specific tasks, not all search results.", messages.ERROR)
            return
        rows = list(queryset)
        form = WinterExtraAttemptsForm(request.POST if "apply" in request.POST else None)
        if "apply" in request.POST and form.is_valid():
            grouped = {}
            for o in rows:
                grouped.setdefault(o.participant_id, []).append(o.pk)
            try:
                with transaction.atomic():
                    for participant_id, ids in sorted(grouped.items()):
                        winter.grant_extra_attempts(participant_id, form.cleaned_data["count"], outcome_ids=ids)
                    for o in rows:
                        self.log_change(request, o, f"Granted {form.cleaned_data['count']} extra winter attempts.")
            except APIException:
                self.message_user(request, "No attempts granted. Select only outstanding tasks in active events with a finite attempt limit.", messages.ERROR)
                return
            self.message_user(request, f"Extra attempts granted for {len(rows)} tasks.", messages.SUCCESS)
            return
        return TemplateResponse(request, "admin/learning/winteroutcome/grant_attempts.html", {
            **self.admin_site.each_context(request),
            "title": "Grant extra attempts", "opts": self.model._meta,
            "rows": rows, "form": form,
        })

class WinterEventDeadlineForm(forms.Form):
    ends_at = forms.DateTimeField(
        label="Event deadline",
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local", "step": "60"}),
    )


@admin.register(WinterEvent)
class WinterEventAdmin(admin.ModelAdmin):
    """Allow only a deadline change, never editing or deleting snapshots."""
    list_display = ("subject_name", "teacher", "starts_at", "ends_at", "event_phase")
    list_filter = ("teacher", "subject")
    list_select_related = ("teacher__user", "subject")
    search_fields = ("subject_name", "teacher__user__username", "event_groups__name")
    actions = None

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Status")
    def event_phase(self, obj):
        return obj.phase.capitalize()

    def change_view(self, request, object_id, form_url="", extra_context=None):
        if not self.has_change_permission(request):
            raise PermissionDenied
        event = self.get_object(request, object_id)
        if event is None:
            raise Http404
        form = WinterEventDeadlineForm(
            request.POST if request.method == "POST" else None,
            initial={"ends_at": timezone.localtime(event.ends_at).replace(tzinfo=None)},
        )
        if request.method == "POST" and form.is_valid():
            try:
                updated = winter.change_event_deadline(event.pk, form.cleaned_data["ends_at"])
            except APIException as exc:
                code = str(exc.detail.get("code", "")) if isinstance(exc.detail, dict) else ""
                form.add_error("ends_at", {
                    "invalid_event_deadline": "Choose a deadline after the event start and the current time.",
                    "event_too_long": "The full event duration cannot exceed 90 days.",
                    "overlapping_event": "The new dates overlap another event for the same course and group.",
                }.get(code, "Unable to change the deadline."))
            else:
                self.log_change(request, updated, f"Changed event deadline to {updated.ends_at.isoformat()}.")
                self.message_user(request, "Event deadline updated.", messages.SUCCESS)
                return HttpResponseRedirect(reverse("admin:learning_winterevent_change", args=[event.pk]))
        return TemplateResponse(request, "admin/learning/winterevent/change_deadline.html", {
            **self.admin_site.each_context(request),
            "opts": self.model._meta, "title": "Change event deadline", "original": event,
            "event": event, "groups": event.event_groups.all(), "form": form,
            "time_zone": str(timezone.get_current_timezone()),
        })
