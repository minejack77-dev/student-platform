"""Authenticated API for the winter event. No ordinary attempt endpoints are changed."""
import csv
from datetime import datetime, timedelta
from pathlib import PurePosixPath

from django.core.files.storage import default_storage
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import PermissionDenied
from learning.event_models import WinterEvent, WinterParticipant
from learning.models import Group, Subject
from learning.services import winter as w


class GroupConfigSerializer(serializers.Serializer):
    group_id = serializers.IntegerField(min_value=1)
    threshold = serializers.IntegerField(min_value=1, max_value=10000)


class EventConfigSerializer(serializers.Serializer):
    subject_id = serializers.IntegerField(min_value=1)
    history_from = serializers.DateField()
    history_to = serializers.DateField()
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    attempt_limit = serializers.IntegerField(min_value=1, max_value=100, allow_null=True, required=False, default=None)
    groups = GroupConfigSerializer(many=True, allow_empty=False, max_length=50)

    def validate(self, data):
        now = timezone.now()
        if data["history_from"] > data["history_to"] or data["history_to"] > timezone.localdate():
            w.error("invalid_history")
        if data["history_to"] >= timezone.localtime(data["starts_at"]).date():
            w.error("history_must_precede_event")
        if data["starts_at"] < now - timedelta(minutes=5) or data["starts_at"] >= data["ends_at"] or data["ends_at"] <= now:
            w.error("invalid_event_dates")
        if data["ends_at"] - data["starts_at"] > timedelta(days=90):
            w.error("event_too_long")
        if not Subject.objects.filter(pk=data["subject_id"], is_active=True).exists():
            w.error("invalid_subject")
        return data


def config(request):
    s = EventConfigSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    return s.validated_data


def teacher_event(request, event_id):
    teacher = w.teacher_for(request.user)
    event = get_object_or_404(WinterEvent, pk=event_id, teacher=teacher)
    if event.frozen_at is None and event.starts_at <= timezone.now():
        event = w.freeze_event(event.pk)
    return event


def result_row(p):
    data = w.counts(p)
    u = p.student.user
    return {"id": p.pk, "student_id": p.student_id, "name": u.get_full_name() or u.username,
        "username": u.username, **data, "threshold": p.event_group.threshold,
        "mounted": p.slot is not None, "passed": data["score"] >= p.event_group.threshold}


class WinterOptionsView(APIView):
    def get(self, request):
        teacher = w.teacher_for(request.user)
        subjects = Subject.objects.filter(is_active=True).filter(
            Q(teaching_assignments__teacher=teacher) |
            Q(topics__group_topic_schedule_entries__teacher=teacher)
        ).distinct().order_by("name")
        now = timezone.localtime().replace(tzinfo=None, second=0, microsecond=0)
        starts = max(datetime(2026, 12, 18, 9), now + timedelta(minutes=15))
        ends = max(datetime(2026, 12, 27, 23, 59), starts + timedelta(days=1))
        return Response({"subjects": [{"id": s.pk, "name": s.name,
            "groups": list(w.allowed_groups(teacher, s.pk).order_by("name").values("id","name"))}
            for s in subjects], "time_zone": str(timezone.get_current_timezone()),
            "starts_at": starts.isoformat(timespec="minutes"), "ends_at": ends.isoformat(timespec="minutes")})


class WinterTeacherView(APIView):
    def get(self, request):
        teacher = w.teacher_for(request.user)
        events = WinterEvent.objects.filter(teacher=teacher)
        w.due_events(events)
        return Response([dict(w.event_data(e), groups=[{"id": g.pk, "name": g.name, "threshold": g.threshold}
            for g in e.event_groups.all()]) for e in events.prefetch_related("event_groups")])

    def post(self, request):
        teacher = w.teacher_for(request.user)
        event = w.create_event(teacher, config(request))
        event.refresh_from_db()
        return Response(w.event_data(event), status=201)


class WinterPreviewView(APIView):
    def post(self, request):
        teacher = w.teacher_for(request.user)
        return Response({"groups": w.preview(teacher, config(request))})


class EventDeadlineSerializer(serializers.Serializer):
    ends_at = serializers.DateTimeField()


class WinterTeacherDetailView(APIView):
    def get(self, request, event_id):
        event = teacher_event(request, event_id)
        return Response(dict(w.event_data(event), groups=[{"id": g.pk, "name": g.name, "threshold": g.threshold,
            "participants": g.slot_count, "assignments": g.task_count,
            "rows": [result_row(p) for p in g.participants.select_related("student__user", "event_group")]}
            for g in event.event_groups.all()]))

    def patch(self, request, event_id):
        teacher = w.teacher_for(request.user)
        serializer = EventDeadlineSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        event = w.change_event_deadline(event_id, serializer.validated_data["ends_at"], teacher=teacher)
        return Response(w.event_data(event))


def teacher_participant_data(p, event):
    return dict(result_row(p), tasks=[{"id": o.pk, "title": o.assignment.title,
            "attempt_limit": w.task_attempt_limit(event, o), "extra_attempts": o.extra_attempts,
            "date": o.assignment.scheduled_for.isoformat(), "original_state": o.original_state,
            "original_correct": o.original_correct, "restored": o.restored_at is not None,
            "attempts": [{"id": a.pk, "started_at": a.started_at.isoformat(), "finished_at": a.finished_at.isoformat() if a.finished_at else None,
                "correct": a.correct_count, "total": len(a.questions), "success": a.is_success} for a in o.attempts.all()]}
            for o in p.outcomes.select_related("assignment").prefetch_related("attempts")])


class WinterTeacherParticipantView(APIView):
    def get(self, request, event_id, participant_id):
        event = teacher_event(request, event_id)
        p = get_object_or_404(WinterParticipant.objects.select_related("student__user", "event_group"),
            pk=participant_id, event_group__event=event)
        return Response(teacher_participant_data(p, event))


class ExtraAttemptsSerializer(serializers.Serializer):
    outcome_id = serializers.IntegerField(min_value=1, allow_null=True)
    count = serializers.IntegerField(min_value=1, max_value=100)


class WinterGrantAttemptsView(APIView):
    def post(self, request, event_id, participant_id):
        teacher = w.teacher_for(request.user)
        serializer = ExtraAttemptsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        outcome_id = data["outcome_id"]
        updated = w.grant_extra_attempts(participant_id, data["count"],
            outcome_ids=[outcome_id] if outcome_id is not None else None,
            event_id=event_id, teacher=teacher)
        p = get_object_or_404(WinterParticipant.objects.select_related("student__user", "event_group__event"),
            pk=participant_id, event_group__event_id=event_id, event_group__event__teacher=teacher)
        return Response({"updated": updated, "participant": teacher_participant_data(p, p.event_group.event)})


class WinterExportView(APIView):
    def get(self, request, event_id):
        event = teacher_event(request, event_id)
        resp = HttpResponse(content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="winter-event-{event.pk}.csv"'
        resp.write("\ufeff")
        writer = csv.writer(resp)
        writer.writerow(["Group","Student","Username","Before event","Restored","Total","Assigned","Threshold","Outcome","Final"])
        def safe(value):
            return "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value
        for g in event.event_groups.all():
            for p in g.participants.select_related("student__user", "event_group"):
                row = result_row(p)
                writer.writerow([safe(g.name),safe(row["name"]),safe(row["username"]),row["before"],row["restored"],row["score"],
                    row["total"],g.threshold,"Passed" if row["passed"] else "Not passed", event.phase=="closed"])
        return resp


def student_events(student):
    return WinterEvent.objects.filter(event_groups__group__students=student).distinct()


class WinterStudentView(APIView):
    def get(self, request):
        student = w.student_for(request.user)
        events = student_events(student)
        w.due_events(events)
        participants = WinterParticipant.objects.filter(student=student).select_related("event_group__event").order_by("-event_group__event__starts_at","pk")
        upcoming = events.filter(starts_at__gt=timezone.now())
        return Response({"participations": [w.participant_data(p, False) for p in participants],
            "upcoming": [w.event_data(e) for e in upcoming]})


class WinterAvailabilityView(APIView):
    def get(self, request):
        user = request.user
        if user.role == "teacher":
            try:
                w.teacher_for(user)
                return Response({"visible": True})
            except PermissionDenied:
                return Response({"visible": False})
        student = w.student_for(user)
        visible = WinterParticipant.objects.filter(student=student).exists() or student_events(student).filter(
            ends_at__gt=timezone.now()).exists()
        return Response({"visible": visible})


class WinterStudentDetailView(APIView):
    def get(self, request, participant_id):
        return Response(w.participant_data(w.get_participant(w.student_for(request.user), participant_id)))


class WinterStartAttemptView(APIView):
    def post(self, request, participant_id, outcome_id):
        a = w.start_attempt(w.student_for(request.user), participant_id, outcome_id)
        return Response(w.public_attempt(a))


class WinterAttemptView(APIView):
    def get(self, request, attempt_id):
        return Response(w.public_attempt(w.get_attempt(w.student_for(request.user), attempt_id)))

    def patch(self, request, attempt_id):
        a = w.write_attempt(w.student_for(request.user), attempt_id, request.data.get("answers"))
        return Response(w.public_attempt(a))


class WinterSubmitView(APIView):
    def post(self, request, attempt_id):
        a = w.write_attempt(w.student_for(request.user), attempt_id, request.data.get("answers"),
            submit=True, confirm_unanswered=request.data.get("confirm_unanswered") is True)
        return Response(w.public_attempt(a))


class WinterPlaceView(APIView):
    def post(self, request, participant_id):
        p = w.place_ornament(w.student_for(request.user), participant_id, request.data.get("slot"))
        return Response(w.participant_data(p))


class WinterImageView(APIView):
    def get(self, request, attempt_id, image_id):
        a = w.get_attempt(w.student_for(request.user), attempt_id)
        img = next((img for q in a.questions for img in q.get("images", []) if img["id"] == image_id), None)
        if not img:
            raise Http404
        name = img.get("image", "")
        path = PurePosixPath(name)
        types = {".png":"image/png", ".jpg":"image/jpeg", ".jpeg":"image/jpeg", ".gif":"image/gif", ".webp":"image/webp"}
        if path.is_absolute() or ".." in path.parts or "\\" in name or path.parts[:1] != ("questions",) or path.suffix.lower() not in types:
            raise Http404
        try:
            resp = FileResponse(default_storage.open(name, "rb"), content_type=types[path.suffix.lower()])
        except (OSError, FileNotFoundError):
            raise Http404
        resp["Cache-Control"] = "private, no-store"
        resp["X-Content-Type-Options"] = "nosniff"
        return resp
