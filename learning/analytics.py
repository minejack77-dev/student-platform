"""Read-only teacher diagnostics for existing dated assignments.

No attendance inference, new grades, external APIs, or university timetable.
Dates filter the assignment's scheduled date, not the time of submission.
"""
import hashlib
import json
from collections import defaultdict
from html import unescape

from django.db.models import Q
from django.utils import timezone
from django.utils.html import strip_tags
from rest_framework import serializers
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from learning.models import Attempt, AttemptQuestion, GroupStudent, GroupTopicSchedule
from learning.permissions import has_teacher_profile


class AnalyticsPermission(BasePermission):
    def has_permission(self, request, view):
        return request.method in ("GET", "HEAD", "OPTIONS") and has_teacher_profile(request.user)


class ReportFilters(serializers.Serializer):
    group = serializers.IntegerField(min_value=1, required=False)
    subject = serializers.IntegerField(min_value=1, required=False)
    task = serializers.IntegerField(min_value=1, required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)

    def validate(self, attrs):
        if attrs.get("date_from") and attrs.get("date_to") and attrs["date_from"] > attrs["date_to"]:
            raise serializers.ValidationError({"date_to": "End date must not precede start date."})
        return attrs


def scoped_schedules(user):
    qs = GroupTopicSchedule.objects.all()
    if user.is_superuser:
        return qs
    # Same owner/assigned-teacher scope as teacher_attempt_scope, including historical schedules.
    return qs.filter(
        Q(group__teacher__user=user)
        | (Q(teacher__user=user) & Q(group__teaching_assignments__teacher__user=user))
    ).distinct()


class AnalyticsOptionsView(APIView):
    permission_classes = (AnalyticsPermission,)

    def get(self, request):
        rows = scoped_schedules(request.user).values(
            "group_id", "group__name", "topic__subject_id", "topic__subject__name",
            "task_id", "task__title", "topic__title",
        ).order_by("group__name", "topic__subject__name", "task__title", "topic__title").distinct()
        return Response({"combinations": [{
            "group": row["group_id"], "group_name": row["group__name"],
            "subject": row["topic__subject_id"], "subject_name": row["topic__subject__name"],
            "task": row["task_id"], "task_name": row["task__title"],
            "topic_name": row["topic__title"],
        } for row in rows]})


def answer_stats():
    return {"presented": 0, "correct": 0, "incorrect": 0, "unanswered": 0, "ungraded": 0}


def add_outcome(stats, outcome):
    stats["presented"] += 1
    stats[outcome] += 1


def accuracy(stats):
    assessed = stats["correct"] + stats["incorrect"]
    return round(100 * stats["correct"] / assessed, 1) if assessed else None


def finish_stats(stats):
    return {**stats, "answered": stats["correct"] + stats["incorrect"],
            "accuracy": accuracy(stats)}


def outcome_for(answer, snapshot):
    if answer is None:
        return "unanswered", []
    if not snapshot.get("question_type"):
        return "ungraded", []
    if snapshot.get("question_type") == "matching":
        selected = answer.selected_matching_pairs or {}
    else:
        # Null means legacy selection evidence was not captured.
        if answer.selected_choice_ids_snapshot is None:
            return "ungraded", []
        selected = answer.selected_choice_ids_snapshot
    if not selected:
        return "unanswered", []
    if answer.is_correct is None:
        return "ungraded", selected
    return "correct" if answer.is_correct else "incorrect", selected


def plain(value):
    return " ".join(unescape(strip_tags(str(value or ""))).split())


def version_for(snapshot):
    # Canonical content including answer keys. No grouping of reconstructed and
    # genuine snapshots even when their visible content happens to be identical.
    relevant = {key: snapshot.get(key) for key in
                ("text", "instruction", "question_type", "choices", "matching_pairs", "images")}
    return hashlib.sha256(json.dumps(relevant, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def display_name(student):
    return student.user.get_full_name().strip() or student.user.username


def concern(stats, learners):
    return stats["correct"] + stats["incorrect"] >= 10 and len(learners) >= 5 and accuracy(stats) < 60


def build_analytics(user, filters):
    qs = scoped_schedules(user)
    for field, lookup in (("group", "group_id"), ("subject", "topic__subject_id"), ("task", "task_id"),
                          ("date_from", "scheduled_for__gte"), ("date_to", "scheduled_for__lte")):
        if field in filters:
            qs = qs.filter(**{lookup: filters[field]})
    schedules = {s.pk: s for s in qs.select_related("group", "topic__subject", "task")}
    today = timezone.localdate()
    summary = dict(scheduled=len(schedules), attempts=0, completed=0, passed=0, failed=0,
                   completed_unknown=0, in_progress=0, abandoned=0, legacy_completed=0,
                   estimated_no_attempt=0, past_schedules=0)
    totals = answer_stats()
    topics, tasks, students, questions, dates = {}, {}, {}, {}, {}
    participated = set()
    current_members = defaultdict(list)
    for membership in GroupStudent.objects.filter(group_id__in={s.group_id for s in schedules.values()}, student__user__is_active=True).select_related("student__user"):
        current_members[membership.group_id].append(membership.student)

    def student_row(s, student):
        key = (s.group_id, s.topic.subject_id, student.pk)
        if key not in students:
            students[key] = dict(id=student.pk, name=display_name(student), group=s.group_id,
              group_name=s.group.name, subject=s.topic.subject_id, subject_name=s.topic.subject.name,
              attempts=0, completed=0, passed=0, failed=0, completed_unknown=0, in_progress=0,
              abandoned=0, estimated_no_attempt=0, last_attempt=None, attempt_ids=[], **answer_stats())
        return students[key]

    def topic_row(s):
        key = (s.group_id, s.topic_id)
        if key not in topics:
            topics[key] = dict(id=s.topic_id, name=s.topic.title, group=s.group_id,
                group_name=s.group.name, subject_name=s.topic.subject.name,
                verified=answer_stats(), verified_learners=set(), learners=set(), **answer_stats())
        return topics[key]

    def task_row(s):
        key = (s.group_id, s.task_id, s.topic_id)
        if key not in tasks:
            tasks[key] = dict(id=s.task_id, name=s.task.title if s.task else s.topic.title,
                group=s.group_id, group_name=s.group.name, subject_name=s.topic.subject.name,
                topic_name=s.topic.title, scheduled=0, completed=0, passed=0, failed=0,
                completed_unknown=0, in_progress=0, abandoned=0, estimated_no_attempt=0,
                learners=set(), **answer_stats())
        return tasks[key]

    for s in schedules.values():
        task_row(s)["scheduled"] += 1
        topic_row(s)
        d = dates.setdefault(s.scheduled_for.isoformat(), {"date": s.scheduled_for.isoformat(),
                    "scheduled": 0, "completed": 0, "passed": 0, "failed": 0, "completed_unknown": 0, **answer_stats()})
        d["scheduled"] += 1

    attempts = Attempt.objects.filter(schedule_entry_id__in=schedules).select_related("student__user")
    attempt_rows = {}
    started_pairs = set()
    legacy_attempts = set()
    for attempt in attempts.iterator(chunk_size=1000):
        s = schedules[attempt.schedule_entry_id]
        participated.add(attempt.student_id)
        started_pairs.add((s.pk, attempt.student_id))
        summary["attempts"] += 1
        st, task = student_row(s, attempt.student), task_row(s)
        st["attempts"] += 1
        st["last_attempt"] = max(filter(None, [st["last_attempt"], attempt.started_at.isoformat()]))
        st["attempt_ids"].append({"id": attempt.pk, "date": s.scheduled_for.isoformat(),
            "task": task["name"], "status": attempt.status, "passed": attempt.is_success})
        if attempt.status == Attempt.Status.COMPLETED:
            state = "passed" if attempt.is_success is True else "failed" if attempt.is_success is False else "completed_unknown"
            for row in (summary, st, task, dates[s.scheduled_for.isoformat()]):
                row["completed"] += 1
                row[state] += 1
            attempt_rows[attempt.pk] = (s, attempt.student_id, st, task)
        else:
            key = "in_progress" if attempt.status == Attempt.Status.IN_PROGRESS else "abandoned"
            for row in (summary, st, task):
                row[key] += 1

    # Estimate only for dates strictly in the past and CURRENT group membership.
    # No historical membership/eligibility snapshots exist. Never call these
    # records proven absences, failed tests, or a grade.
    for s in schedules.values():
        if s.scheduled_for >= today:
            continue
        summary["past_schedules"] += 1
        for student in current_members[s.group_id]:
            if (s.pk, student.pk) not in started_pairs:
                summary["estimated_no_attempt"] += 1
                task_row(s)["estimated_no_attempt"] += 1
                student_row(s, student)["estimated_no_attempt"] += 1

    # Read saved outcomes instead of regrading. Stream rows to bound ORM memory.
    aq = AttemptQuestion.objects.filter(attempt_id__in=attempt_rows).select_related("answer").order_by("pk")
    for item in aq.iterator(chunk_size=1000):
        s, student_id, st, task = attempt_rows[item.attempt_id]
        snapshot = item.content_snapshot or {}
        provenance = snapshot.get("provenance")
        verified = provenance == "captured_at_start"
        if not verified:
            legacy_attempts.add(item.attempt_id)
        answer = getattr(item, "answer", None)
        outcome, selected = outcome_for(answer, snapshot)
        topic = topic_row(s)
        for row in (totals, dates[s.scheduled_for.isoformat()], topic, task, st):
            add_outcome(row, outcome)
        if outcome in ("correct", "incorrect"):
            topic["learners"].add(student_id)
            task["learners"].add(student_id)
            if verified:
                topic["verified_learners"].add(student_id)
        if verified:
            add_outcome(topic["verified"], outcome)
        version = version_for(snapshot)
        key = (s.group_id, s.task_id, s.topic_id, item.question_id, version, verified)
        if key not in questions:
            questions[key] = dict(
                key=":".join(str(k) for k in key), id=item.question_id,
                text=plain(snapshot.get("text")), instruction=plain(snapshot.get("instruction")),
                group=s.group_id, group_name=s.group.name, subject_name=s.topic.subject.name,
                topic_name=s.topic.title, task_name=task["name"], verified=verified,
                type=snapshot.get("question_type"), image_count=len(snapshot.get("images") or []),
                choices=[dict(id=c["id"], text=plain(c.get("text")), correct=bool(c.get("is_correct")), selected=0)
                         for c in snapshot.get("choices") or [] if "id" in c],
                pairs=[dict(id=p["id"], left=plain(p.get("left_content")), right=plain(p.get("right_content")),
                            selected=0, correct=0) for p in snapshot.get("matching_pairs") or [] if "id" in p],
                learners=set(), **answer_stats(),
            )
        question = questions[key]
        add_outcome(question, outcome)
        if outcome in ("correct", "incorrect"):
            question["learners"].add(student_id)
        if isinstance(selected, list):
            chosen = {str(entry) for entry in selected}
            for choice in question["choices"]:
                choice["selected"] += str(choice["id"]) in chosen
        elif isinstance(selected, dict):
            selected = {str(k): str(v) for k, v in selected.items()}
            for pair in question["pairs"]:
                pid = str(pair["id"])
                pair["selected"] += pid in selected
                pair["correct"] += selected.get(pid) == pid

    summary["legacy_completed"] = len(legacy_attempts)
    summary["students_with_attempts"] = len(participated)
    summary["current_students"] = len({st.pk for ms in current_members.values() for st in ms})
    summary.update(finish_stats(totals))

    def rows_with_stats(rows, *, kind):
        result = []
        for row in rows.values():
            row = dict(row)
            learners = row.pop("learners", set())
            row["students_answered"] = len(learners)
            if kind == "topic":
                verified_totals = row.pop("verified")
                verified_learners = row.pop("verified_learners")
                row["verified_answers"] = verified_totals["correct"] + verified_totals["incorrect"]
                row["verified_accuracy"] = accuracy(verified_totals)
                row["attention"] = concern(verified_totals, verified_learners)
            elif kind == "question":
                row["attention"] = row["verified"] and concern(row, learners)
                row["enough_data"] = row["correct"] + row["incorrect"] >= 10 and len(learners) >= 5
            elif kind == "student":
                row["attempt_ids"] = sorted(row["attempt_ids"], key=lambda a: a["date"], reverse=True)
                row["attention"] = row["failed"] >= 2 or row["estimated_no_attempt"] >= 2
            result.append(finish_stats(row))
        return result

    topic_rows = rows_with_stats(topics, kind="topic")
    question_rows = rows_with_stats(questions, kind="question")
    student_rows = rows_with_stats(students, kind="student")
    task_rows = rows_with_stats(tasks, kind="task")
    topic_rows.sort(key=lambda x: (not x["attention"], x["accuracy"] is None, x["accuracy"] or 0, x["name"]))
    question_rows.sort(key=lambda x: (not x["attention"], not x["verified"], not x["enough_data"],
                                      x["accuracy"] is None, x["accuracy"] or 0, -x["answered"]))
    student_rows.sort(key=lambda x: (not x["attention"], -x["failed"], -x["estimated_no_attempt"], x["name"].casefold()))
    task_rows.sort(key=lambda x: (-x["failed"], x["name"].casefold()))
    return {
        "summary": summary, "topics": topic_rows, "tasks": task_rows,
        "questions": question_rows, "students": student_rows,
        "dates": [finish_stats(dates[d]) for d in sorted(dates)],
        "scope": {"date_basis": "scheduled_for", "as_of": timezone.now().isoformat(),
                  "start": min((s.scheduled_for for s in schedules.values()), default=None),
                  "end": max((s.scheduled_for for s in schedules.values()), default=None)},
        "thresholds": {"accuracy": 60, "answers": 10, "students": 5},
    }


class AnalyticsReportView(APIView):
    permission_classes = (AnalyticsPermission,)

    def get(self, request):
        validator = ReportFilters(data=request.query_params)
        validator.is_valid(raise_exception=True)
        return Response(build_analytics(request.user, validator.validated_data))
