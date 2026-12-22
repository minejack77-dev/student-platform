"""Transactional winter event service. No writes to Attempt or Answer."""
import random
import secrets
from datetime import timedelta

from django.db import transaction
from django.db.models import Q, Count, F
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied, NotFound
from accounts.models import Teacher, Student
from learning.models import Attempt, Group, GroupTeachingAssignment, GroupTopicSchedule, Question
from learning.event_models import WinterEvent, WinterGroup, WinterAssignment, WinterParticipant, WinterOutcome, WinterAttempt, WinterImageReference
from learning.services.snapshots import capture_question, question_snapshot
from learning.permissions import has_teacher_profile, has_student_profile

rng = random.SystemRandom()


def error(code, **extra):
    raise ValidationError({"code": code, **extra})


def teacher_for(user):
    if not has_teacher_profile(user) or not user.has_perms(["learning.view_group", "learning.change_group"]):
        raise PermissionDenied()
    teacher = Teacher.objects.filter(user=user).first()
    if not teacher:
        raise PermissionDenied()
    return teacher


def student_for(user):
    if not has_student_profile(user):
        raise PermissionDenied()
    student = Student.objects.filter(user=user).first()
    if not student:
        raise PermissionDenied()
    return student


def allowed_groups(teacher, subject_id):
    return Group.objects.filter(is_active=True).filter(
        Q(teaching_assignments__teacher=teacher, teaching_assignments__subject_id=subject_id)
        | Q(teacher=teacher, topic_schedule_entries__teacher=teacher,
            topic_schedule_entries__topic__subject_id=subject_id)
    ).distinct()


def event_entries(teacher, group, subject_id, start, end):
    return GroupTopicSchedule.objects.filter(group=group, teacher=teacher, topic__subject_id=subject_id,
        scheduled_for__range=(start, end), task__isnull=False).select_related("task", "topic").order_by("scheduled_for", "pk")


def valid_question(q):
    if q.get("question_type") == "matching":
        return bool(q.get("matching_pairs"))
    correct = sum(bool(c.get("is_correct")) for c in q.get("choices", []))
    return (q.get("question_type") == "single_choice" and correct == 1) or (q.get("question_type") == "multiple_choice" and correct >= 1)


def bank_for(entry):
    return [snapshot for q in Question.objects.filter(task_id=entry.task_id, is_active=True).prefetch_related(
        "choices", "matching_pairs", "images").order_by("pk")
        if valid_question(snapshot := capture_question(q))]


def combined_bank(bank, original):
    items = {q["id"]: q for q in bank if valid_question(q)}
    items.update({q["id"]: q for q in original if valid_question(q)})
    return list(items.values())


def compile_group(teacher, group, subject_id, history_from, history_to, threshold, cutoff=None):
    entries = list(event_entries(teacher, group, subject_id, history_from, history_to))
    students = list(group.students.filter(user__is_active=True).select_related("user").order_by("pk"))
    attempts = Attempt.objects.filter(schedule_entry_id__in=[e.pk for e in entries], student__in=students)
    if cutoff:
        attempts = attempts.filter(started_at__lte=cutoff)
    attempts = attempts.prefetch_related("attempt_questions", "attempt_questions__answer")
    originals = {(a.student_id, a.schedule_entry_id): a for a in attempts}
    material = []
    issues = []
    if not students:
        issues.append({"code": "no_students"})
    if not entries or threshold > len(entries):
        issues.append({"code": "impossible_threshold", "total": len(entries), "threshold": threshold})
    debt_count = 0
    for entry in entries:
        count = entry.question_count_snapshot or entry.task.questions_per_attempt
        passing = entry.passing_threshold_snapshot or entry.task.passing_correct_answers
        bank = bank_for(entry)
        outcomes = []
        for student in students:
            original = originals.get((student.pk, entry.pk))
            finished_in_time = original and original.status == Attempt.Status.COMPLETED and (
                not cutoff or (original.finished_at and original.finished_at <= cutoff))
            if finished_in_time and original.is_success:
                state = WinterOutcome.Original.PASSED
            elif finished_in_time:
                state = WinterOutcome.Original.FAILED
            elif original:
                state = WinterOutcome.Original.INCOMPLETE
            else:
                state = WinterOutcome.Original.MISSED
            original_questions = [question_snapshot(q) for q in original.attempt_questions.all()] if original else []
            qcount = original.questions_per_attempt() if original else count
            passcount = original.passing_correct_answers() if original else passing
            if state != WinterOutcome.Original.PASSED:
                debt_count += 1
                available = len(combined_bank(bank, original_questions))
                if not (1 <= passcount <= qcount <= available):
                    issues.append({"code": "insufficient_questions", "schedule_id": entry.pk,
                        "title": entry.task.title, "student_id": student.pk, "required": qcount,
                        "available": available})
            outcomes.append(dict(student_id=student.pk, original_state=state,
                original_attempt_id_snapshot=original.pk if original else None,
                original_correct=sum(1 for q in original.attempt_questions.all() if getattr(q, "answer", None) and q.answer.is_correct)
                    if finished_in_time else None, original_questions=original_questions,
                question_count=qcount, passing_threshold=passcount))
        material.append((entry, count, passing, bank, outcomes))
    return students, material, {"group_id": group.pk, "name": group.name, "participants": len(students),
        "assignments": len(entries), "debts": debt_count, "threshold": threshold, "issues": issues}


def validate_groups(teacher, subject_id, groups):
    if not groups or len(groups) > 50:
        error("invalid_groups")
    group_ids = [g["group_id"] for g in groups]
    if len(set(group_ids)) != len(group_ids):
        error("duplicate_groups")
    objects = {g.pk: g for g in allowed_groups(teacher, subject_id).filter(pk__in=group_ids)}
    if set(objects) != set(group_ids):
        raise PermissionDenied("Group or subject not assigned to this teacher.")
    return [(objects[g["group_id"]], g["threshold"]) for g in groups]


def preview(teacher, data):
    result = []
    for group, threshold in validate_groups(teacher, data["subject_id"], data["groups"]):
        _, _, summary = compile_group(teacher, group, data["subject_id"], data["history_from"], data["history_to"], threshold)
        result.append(summary)
    return result


@transaction.atomic
def create_event(teacher, data):
    # Serialize overlapping launch requests from the same teacher.
    Teacher.objects.select_for_update().get(pk=teacher.pk)
    choices = validate_groups(teacher, data["subject_id"], data["groups"])
    if WinterGroup.objects.filter(event__teacher=teacher, event__subject_id=data["subject_id"],
        group_id__in=[g.pk for g, _ in choices], event__starts_at__lt=data["ends_at"],
        event__ends_at__gt=data["starts_at"]).exists():
        error("overlapping_event")
    summaries = preview(teacher, data)
    if any(s["issues"] for s in summaries):
        error("preview_has_issues", groups=summaries)
    from learning.models import Subject
    subject = Subject.objects.get(pk=data["subject_id"])
    event = WinterEvent.objects.create(teacher=teacher, subject=subject, subject_name=subject.name,
        history_from=data["history_from"], history_to=data["history_to"], starts_at=data["starts_at"],
        ends_at=data["ends_at"], attempt_limit=data.get("attempt_limit"))
    WinterGroup.objects.bulk_create([WinterGroup(event=event, group=g, name=g.name, threshold=t) for g,t in choices])
    if event.starts_at <= timezone.now():
        freeze_event(event.pk)
    return event


@transaction.atomic
def change_event_deadline(event_id, ends_at, *, teacher=None):
    """Change only the deadline, using the same overlap lock as event creation."""
    qs = WinterEvent.objects.filter(pk=event_id)
    if teacher is not None:
        qs = qs.filter(teacher=teacher)
    owner_id = qs.values_list("teacher_id", flat=True).first()
    if owner_id is None:
        raise NotFound()
    Teacher.objects.select_for_update().get(pk=owner_id)
    event = qs.select_for_update().first()
    if event is None:
        raise NotFound()
    if ends_at <= max(timezone.now(), event.starts_at):
        error("invalid_event_deadline")
    if ends_at - event.starts_at > timedelta(days=90):
        error("event_too_long")
    if WinterGroup.objects.filter(
        event__teacher_id=owner_id, event__subject_id=event.subject_id,
        group_id__in=event.event_groups.values("group_id"),
        event__starts_at__lt=ends_at, event__ends_at__gt=event.starts_at,
    ).exclude(event=event).exists():
        error("overlapping_event")

    event.ends_at = ends_at
    event.save(update_fields=["ends_at"])
    # Only an event which never opened needs activation. Frozen cohorts,
    # snapshots, attempts, attempt grants and ornament slots stay untouched.
    if event.frozen_at is None and event.starts_at <= timezone.now():
        event = freeze_event(event.pk)
    return event


@transaction.atomic
def freeze_event(event_id):
    event = WinterEvent.objects.select_for_update().get(pk=event_id)
    if event.frozen_at or event.starts_at > timezone.now():
        return event
    if event.ends_at <= timezone.now():
        if event.activation_error != "missed_activation_window":
            event.activation_error = "missed_activation_window"
            event.save(update_fields=["activation_error"])
        return event
    data = []
    for eg in event.event_groups.select_related("group"):
        if not allowed_groups(event.teacher, event.subject_id).filter(pk=eg.group_id).exists():
            event.activation_error = "group_access_revoked"
            event.save(update_fields=["activation_error"])
            return event
        students, assignments, summary = compile_group(event.teacher, eg.group, event.subject_id,
            event.history_from, event.history_to, eg.threshold, cutoff=event.starts_at)
        if summary["issues"]:
            event.activation_error = "snapshot_validation_failed"
            event.save(update_fields=["activation_error"])
            return event
        data.append((eg, students, assignments))
    for eg, students, assignments in data:
        eg.slot_count, eg.task_count = len(students), len(assignments)
        eg.save(update_fields=["slot_count", "task_count"])
        participants = WinterParticipant.objects.bulk_create([
            WinterParticipant(event_group=eg, student=s, ornament_index=i)
            for i,s in enumerate(students)
        ])
        by_student = {p.student_id: p for p in participants}
        for entry, count, passing, bank, outcomes in assignments:
            a = WinterAssignment.objects.create(event_group=eg, schedule_id=entry.pk,
                task_id_snapshot=entry.task_id, title=entry.task.title if entry.task.title != "Default task" else entry.topic.title,
                scheduled_for=entry.scheduled_for, question_count=count, passing_threshold=passing, bank=bank)
            image_ids = {img["id"] for q in bank for img in q.get("images", [])}
            image_ids.update(img["id"] for o in outcomes for q in o["original_questions"] for img in q.get("images", []))
            from learning.models import QuestionImage
            WinterImageReference.objects.bulk_create([WinterImageReference(assignment=a, image_id=i)
                for i in QuestionImage.objects.filter(pk__in=image_ids).values_list("pk", flat=True)])
            WinterOutcome.objects.bulk_create([WinterOutcome(participant=by_student[o.pop("student_id")], assignment=a, **o)
                for o in outcomes])
    event.frozen_at = timezone.now()
    event.activation_error = ""
    event.save(update_fields=["frozen_at", "activation_error"])
    return event


def due_events(qs):
    for pk in qs.filter(frozen_at__isnull=True, starts_at__lte=timezone.now(), ends_at__gt=timezone.now()).values_list("pk", flat=True).distinct():
        freeze_event(pk)


def event_data(event):
    return {"id": event.pk, "subject_id": event.subject_id, "subject": event.subject_name,
        "history_from": event.history_from.isoformat(), "history_to": event.history_to.isoformat(),
        "starts_at": event.starts_at.isoformat(), "ends_at": event.ends_at.isoformat(),
        "attempt_limit": event.attempt_limit, "phase": event.phase, "activation_error": event.activation_error,
        "time_zone": str(timezone.get_current_timezone())}


def counts(participant):
    rows = participant.outcomes.aggregate(total=Count("id"),
        before=Count("id", filter=Q(original_state=WinterOutcome.Original.PASSED)),
        restored=Count("id", filter=Q(restored_at__isnull=False) & ~Q(original_state=WinterOutcome.Original.PASSED)))
    rows["debt"] = rows["total"] - rows["before"]
    rows["remaining"] = rows["debt"] - rows["restored"]
    rows["score"] = rows["before"] + rows["restored"]
    return rows


def task_attempt_limit(event, outcome):
    """None means unlimited; otherwise the grant is specific to this outcome."""
    return None if event.attempt_limit is None else event.attempt_limit + outcome.extra_attempts


@transaction.atomic
def grant_extra_attempts(participant_id, count, *, outcome_ids=None, event_id=None, teacher=None):
    """Grant new attempts under the same participant lock as start/submit."""
    if type(count) is not int or not 1 <= count <= 100:
        error("invalid_extra_attempts")
    qs = WinterParticipant.objects.select_related("event_group__event").select_for_update(of=("self",))
    if event_id is not None:
        qs = qs.filter(event_group__event_id=event_id)
    if teacher is not None:
        qs = qs.filter(event_group__event__teacher=teacher)
    p = qs.filter(pk=participant_id).first()
    if not p:
        raise NotFound()
    require_active(p)
    if p.event_group.event.attempt_limit is None:
        error("unlimited_attempts")

    eligible = p.outcomes.exclude(original_state=WinterOutcome.Original.PASSED).filter(restored_at__isnull=True)
    if outcome_ids is not None:
        ids = set(outcome_ids)
        if not ids or p.outcomes.filter(pk__in=ids).count() != len(ids):
            raise NotFound()
        eligible = eligible.filter(pk__in=ids)
        if eligible.count() != len(ids):
            error("already_restored")
    if not eligible.exists():
        error("no_outstanding_tasks")
    if eligible.filter(extra_attempts__gt=2147483647-count).exists():
        error("invalid_extra_attempts")
    return eligible.update(extra_attempts=F("extra_attempts") + count)


def participant_data(participant, include_tasks=True):
    eg = participant.event_group
    event = eg.event
    stat = counts(participant)
    data = {"id": participant.pk, "event": event_data(event), "group": eg.name, "group_id": eg.pk,
        "threshold": eg.threshold, "ornament": participant.ornament_index, "slot": participant.slot,
        "slot_count": eg.slot_count, **stat}
    if include_tasks:
        outcomes = participant.outcomes.exclude(original_state=WinterOutcome.Original.PASSED).select_related("assignment").annotate(
            attempt_count=Count("attempts"), active_attempt_id=Count("attempts", filter=Q(attempts__finished_at__isnull=True)))
        data["tasks"] = [{"id": o.pk, "title": o.assignment.title, "date": o.assignment.scheduled_for.isoformat(),
            "original_state": o.original_state, "restored": o.restored_at is not None,
            "attempts": o.attempt_count, "attempt_limit": task_attempt_limit(event, o),
            "extra_attempts": o.extra_attempts, "can_start": bool(event.phase == "active" and o.restored_at is None and (
                o.active_attempt_id or task_attempt_limit(event, o) is None or o.attempt_count < task_attempt_limit(event, o))),
            "question_count": o.question_count, "passing_threshold": o.passing_threshold} for o in outcomes]
        data["tree"] = [{"slot": p.slot, "ornament": p.ornament_index, "mine": p.pk == participant.pk}
            for p in eg.participants.filter(slot__isnull=False).order_by("slot")]
    return data


def get_participant(student, pk, lock=False):
    qs = WinterParticipant.objects.select_related("event_group__event")
    if lock:
        qs = qs.select_for_update(of=("self",))
    p = qs.filter(pk=pk, student=student).first()
    if not p:
        raise NotFound()
    return p


def require_active(p):
    if p.event_group.event.phase != "active":
        error("event_closed")


def init_question(snapshot):
    q = dict(snapshot)
    if q["question_type"] == "matching":
        pairs = q["matching_pairs"]
        q["left_tokens"] = {secrets.token_urlsafe(12): p["id"] for p in rng.sample(pairs, len(pairs))}
        q["right_tokens"] = {secrets.token_urlsafe(12): p["id"] for p in rng.sample(pairs, len(pairs))}
    else:
        q["choices"] = rng.sample(q["choices"], len(q["choices"]))
    return q


@transaction.atomic
def start_attempt(student, participant_id, outcome_id):
    p = get_participant(student, participant_id, lock=True)
    require_active(p)
    o = p.outcomes.select_related("assignment").filter(pk=outcome_id).first()
    if not o:
        raise NotFound()
    if o.original_state == WinterOutcome.Original.PASSED or o.restored_at:
        error("already_restored")
    current = o.attempts.filter(finished_at__isnull=True).first()
    if current:
        return current
    limit = task_attempt_limit(p.event_group.event, o)
    if limit is not None and o.attempts.count() >= limit:
        error("attempt_limit")
    bank = combined_bank(o.assignment.bank, o.original_questions)
    if not (1 <= o.passing_threshold <= o.question_count <= len(bank)):
        error("insufficient_questions")
    selected = rng.sample(bank, o.question_count)
    return WinterAttempt.objects.create(outcome=o, questions=[init_question(q) for q in selected])


def public_attempt(attempt):
    questions = []
    for index, q in enumerate(attempt.questions):
        item = {key: q.get(key) for key in ("text", "instruction", "question_type")}
        item["id"] = str(index)
        item["images"] = [{"id": img["id"], "name": img.get("original_name", ""),
            "url": "/api/winter/attempts/{}/images/{}/".format(attempt.pk, img["id"])} for img in q.get("images", [])]
        if q["question_type"] == "matching":
            pairs = {p["id"]: p for p in q["matching_pairs"]}
            item["left"] = [{"id": token, "text": pairs[pid]["left_content"]} for token, pid in q["left_tokens"].items()]
            item["right"] = [{"id": token, "text": pairs[pid]["right_content"]} for token, pid in q["right_tokens"].items()]
        else:
            item["choices"] = [{"id": c["id"], "text": c["text"]} for c in q["choices"]]
        questions.append(item)
    return {"id": attempt.pk, "title": attempt.outcome.assignment.title, "outcome_id": attempt.outcome_id,
        "participant_id": attempt.outcome.participant_id, "phase": attempt.outcome.participant.event_group.event.phase,
        "questions": questions, "answers": attempt.answers, "passing_threshold": attempt.outcome.passing_threshold,
        "finished": attempt.finished_at is not None, "correct": attempt.correct_count, "success": attempt.is_success}


def validate_answers(attempt, answers, complete):
    if not isinstance(answers, dict):
        error("invalid_answers")
    if not set(answers).issubset({str(i) for i in range(len(attempt.questions))}):
        error("invalid_answers")
    result = {}
    correct = 0
    for i,q in enumerate(attempt.questions):
        key = str(i)
        answer = answers.get(key, {} if q["question_type"] == "matching" else [])
        if q["question_type"] == "matching":
            if not isinstance(answer, dict) or not all(isinstance(a,str) and isinstance(b,str) for a,b in answer.items()):
                error("invalid_answers")
            if not set(answer).issubset(q["left_tokens"]) or not set(answer.values()).issubset(q["right_tokens"]) or len(set(answer.values())) != len(answer):
                error("invalid_answers")
            answered = len(answer) == len(q["left_tokens"])
            correct += bool(answered and all(q["left_tokens"][a] == q["right_tokens"][b] for a,b in answer.items()))
        else:
            if not isinstance(answer, list) or not all(type(a) is int for a in answer):
                error("invalid_answers")
            if not set(answer).issubset({c["id"] for c in q["choices"]}) or len(answer) != len(set(answer)):
                error("invalid_answers")
            if q["question_type"] == "single_choice" and len(answer) > 1:
                error("invalid_answers")
            answered = bool(answer)
            correct += bool(answered and set(answer) == {c["id"] for c in q["choices"] if c["is_correct"]})
        if complete and not answered:
            error("confirm_unanswered")
        result[key] = answer
    return result, correct


def get_attempt(student, attempt_id):
    attempt = WinterAttempt.objects.select_related("outcome__participant__event_group__event", "outcome__assignment").filter(
        pk=attempt_id, outcome__participant__student=student).first()
    if not attempt:
        raise NotFound()
    return attempt


@transaction.atomic
def write_attempt(student, pk, answers, submit=False, confirm_unanswered=False):
    a = get_attempt(student, pk)
    p = get_participant(student, a.outcome.participant_id, lock=True)
    a = WinterAttempt.objects.select_for_update().select_related("outcome__assignment").get(pk=pk)
    if a.finished_at:
        if submit:
            return a
        error("attempt_closed")
    require_active(p)
    valid, correct = validate_answers(a, answers, complete=submit and not confirm_unanswered)
    a.answers = valid
    if submit:
        a.finished_at = timezone.now()
        a.correct_count = correct
        a.is_success = correct >= a.outcome.passing_threshold
        a.save(update_fields=["answers", "finished_at", "correct_count", "is_success"])
        if a.is_success:
            WinterOutcome.objects.filter(pk=a.outcome_id, restored_at__isnull=True).exclude(
                original_state=WinterOutcome.Original.PASSED).update(restored_at=a.finished_at)
    else:
        a.save(update_fields=["answers"])
    return a


@transaction.atomic
def place_ornament(student, participant_id, slot):
    initial = get_participant(student, participant_id)
    group = WinterGroup.objects.select_for_update().get(pk=initial.event_group_id)
    p = get_participant(student, participant_id, lock=True)
    if p.slot is not None:
        if p.slot == slot:
            return p
        error("already_mounted")
    require_active(p)
    if counts(p)["remaining"]:
        error("ornament_incomplete")
    if type(slot) is not int or not 0 <= slot < group.slot_count:
        error("invalid_slot")
    if group.participants.filter(slot=slot).exists():
        error("slot_taken")
    p.slot, p.mounted_at = slot, timezone.now()
    p.save(update_fields=["slot", "mounted_at"])
    return p
