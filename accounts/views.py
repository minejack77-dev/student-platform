from datetime import timedelta

from django.contrib.auth import authenticate, login, logout
from django.db.models import Count, Q
from django.utils import timezone
from learning.services.dates import parse_date
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie, csrf_protect
from django_filters import FilterSet, filters
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import INTERFACE_GUIDE_VERSION, Student, Teacher, User
from accounts.permissions import IsAccountAdministrator
from accounts.push import PushSubscriptionSerializer, register_subscription, revoke_session_subscription
from accounts.serializers import (
    AuthLoginSerializer,
    AuthUserSerializer,
    StudentSerializer,
    TeacherSerializer,
    UserSerializer,
)
from learning.models import Attempt, GroupTopicSchedule
from accounts.models import PushSubscription


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfCookieView(APIView):
    permission_classes = [AllowAny]

    def get(self, _request):
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(ensure_csrf_cookie, name="dispatch")
@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = AuthLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = authenticate(
            request=request,
            username=serializer.validated_data["username"],
            password=serializer.validated_data["password"],
        )
        if user is None:
            return Response(
                {"detail": "Invalid username or password."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not user.is_active:
            return Response(
                {"detail": "This account is disabled."},
                status=status.HTTP_403_FORBIDDEN,
            )

        login(request, user)
        return Response(AuthUserSerializer(user).data, status=status.HTTP_200_OK)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        revoke_session_subscription(request)
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(ensure_csrf_cookie, name="dispatch")
class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(
            AuthUserSerializer(request.user).data, status=status.HTTP_200_OK
        )


class InterfaceGuideView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        # An atomic claim prevents two browsers showing the same release guide.
        claimed = User.objects.filter(
            pk=request.user.pk, interface_guide_version__lt=INTERFACE_GUIDE_VERSION,
        ).update(interface_guide_version=INTERFACE_GUIDE_VERSION)
        return Response({"show": bool(claimed)})


class UserSetFilter(FilterSet):
    username = filters.CharFilter(field_name="username", lookup_expr="icontains")
    email = filters.CharFilter(field_name="email", lookup_expr="icontains")
    role = filters.ChoiceFilter(field_name="role", choices=User.Role.choices)

    class Meta:
        model = User
        fields = ("id", "username", "email", "role", "is_active")


class UserViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAccountAdministrator]
    queryset = User.objects.select_related("student_profile", "teacher_profile").all()
    serializer_class = UserSerializer
    filter_backends = (DjangoFilterBackend, OrderingFilter)
    filterset_class = UserSetFilter


class TeacherSetFilter(FilterSet):
    username = filters.CharFilter(field_name="user__username", lookup_expr="icontains")
    topic = filters.NumberFilter(field_name="topics__id")
    group = filters.NumberFilter(field_name="teaching_groups__id")

    class Meta:
        model = Teacher
        fields = ("id", "user", "topic", "group")


class TeacherViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAccountAdministrator]
    queryset = (
        Teacher.objects.select_related("user")
        .prefetch_related("topics", "teaching_groups")
        .distinct()
    )
    serializer_class = TeacherSerializer
    filter_backends = (DjangoFilterBackend, OrderingFilter)
    filterset_class = TeacherSetFilter


class StudentSetFilter(FilterSet):
    username = filters.CharFilter(field_name="user__username", lookup_expr="icontains")
    group = filters.NumberFilter(field_name="groups__id")

    class Meta:
        model = Student
        fields = ("id", "user", "group")


class StudentViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAccountAdministrator]
    queryset = (
        Student.objects.select_related("user").prefetch_related("groups").distinct()
    )
    serializer_class = StudentSerializer
    filter_backends = (DjangoFilterBackend, OrderingFilter)
    filterset_class = StudentSetFilter

    @action(detail=False, methods=["post"], url_path="test-push", permission_classes=[IsAuthenticated])
    def test_push(self, request):
        from learning.tasks import send_user_push_task

        try:
            student = request.user.student_profile
        except Student.DoesNotExist:
            return Response(status=status.HTTP_403_FORBIDDEN)
        payload = {
            "head": "Test notification",
            "body": "Push notifications are working!",
        }
        send_user_push_task.delay(student.user_id, payload, 60)
        return Response({"detail": "Notification queued."}, status=status.HTTP_202_ACCEPTED)

    @action(detail=False, methods=["get"], url_path="me-assignments", permission_classes=[IsAuthenticated])
    def me_assignments(self, request):
        user = request.user
        try:
            student = user.student_profile
        except Student.DoesNotExist:
            return Response(
                {"detail": "Only students can access this endpoint."},
                status=status.HTTP_403_FORBIDDEN,
            )

        all_param = request.query_params.get("all", "false").lower() == "true"

        if all_param:
            # Все тесты студента
            schedule_entries = (
                GroupTopicSchedule.objects.select_related(
                    "group",
                    "teacher__user",
                    "topic",
                    "task",
                    "topic__subject",
                )
                .filter(
                    group__students=student,
                    group__is_active=True,
                    topic__is_active=True,
                    topic__subject__is_active=True,
                )
                .order_by("scheduled_for", "group__name", "teacher__user__username")
                .distinct()
            )
            # Попытки студента
            schedule_entries = self.paginate_queryset(schedule_entries)
            attempts = (
                Attempt.objects.select_related("schedule_entry")
                .filter(student=student, schedule_entry__in=schedule_entries)
                .order_by("-started_at")
            )
            attempts_by_schedule_entry_id = {}
            for attempt in attempts:
                attempts_by_schedule_entry_id.setdefault(
                    attempt.schedule_entry_id, attempt
                )

            items = []
            for entry in schedule_entries:
                attempt = attempts_by_schedule_entry_id.get(entry.id)
                # Количество правильных ответов
                correct_count = attempt.correct_count() if attempt else None
                # Количество вопрос
                total_questions = attempt.total_questions() if attempt else None
                # Сдан ли тест
                success = attempt.is_successful() if attempt else None
                items.append(
                    {
                        "date": entry.scheduled_for,
                        "schedule_entry_id": entry.id,
                        "group_id": entry.group_id,
                        "group_name": entry.group.name,
                        "teacher_id": entry.teacher_id,
                        "teacher_username": entry.teacher.user.username,
                        "subject_id": entry.topic.subject_id,
                        "subject_name": entry.topic.subject.name,
                        "topic_id": entry.topic_id,
                        "topic_title": entry.topic.title,
                        "task_id": entry.task_id,
                        "task_title": entry.task.title if entry.task else entry.topic.title,
                        "active_question_count": entry.task.questions.filter(is_active=True).count() if entry.task else 0,
                        "required_question_count": entry.task.questions_per_attempt if entry.task else Attempt.QUESTIONS_PER_ATTEMPT,
                        "passing_score": entry.task.passing_correct_answers if entry.task else 0,
                        "attempt_id": attempt.id if attempt else None,
                        "attempt_status": attempt.status if attempt else None,
                        "correct_count": correct_count,
                        "total_questions": total_questions,
                        "result_outcome": (
                            "success"
                            if success is True
                            else "fail"
                            if success is False
                            else None
                        ),
                    }
                )
            response = self.get_paginated_response(items)
            response.data.update(student=student.id, current_date=timezone.localdate(), time_zone=timezone.get_current_timezone_name())
            return response

        start_date_param = request.query_params.get("start_date")
        days_param = request.query_params.get("days", "7")
        start_date = (
            parse_date(start_date_param) if start_date_param else timezone.localdate()
        )
        if start_date is None:
            return Response(
                {"detail": "Query parameter 'start_date' must be YYYY-MM-DD."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            days = int(days_param)
        except (TypeError, ValueError):
            return Response(
                {"detail": "Query parameter 'days' must be an integer."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if days < 1 or days > 21:
            return Response(
                {"detail": "Query parameter 'days' must be between 1 and 21."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        end_date = start_date + timedelta(days=days - 1)
        schedule_entries = (
            GroupTopicSchedule.objects.select_related(
                "group",
                "teacher__user",
                "topic",
                "topic__subject",
                "task",
            )
            .annotate(
                active_question_count=Count(
                    "task__questions",
                    filter=Q(task__questions__is_active=True),
                    distinct=True,
                )
            )
            .filter(
                group__students=student,
                group__is_active=True,
                topic__is_active=True,
                task__is_active=True,
                topic__subject__is_active=True,
                scheduled_for__range=(start_date, end_date),
            )
            .order_by("scheduled_for", "group__name", "teacher__user__username")
            .distinct()
        )
        attempts = (
            Attempt.objects.select_related("schedule_entry")
            .filter(student=student, schedule_entry__in=schedule_entries)
            .order_by("-started_at")
        )
        attempts_by_schedule_entry_id = {}
        for attempt in attempts:
            attempts_by_schedule_entry_id.setdefault(attempt.schedule_entry_id, attempt)

        entries_by_date = {}
        for entry in schedule_entries:
            attempt = attempts_by_schedule_entry_id.get(entry.id)
            correct_count = attempt.correct_count() if attempt else None
            total_questions = attempt.total_questions() if attempt else None
            success = attempt.is_successful() if attempt else None
            entries_by_date.setdefault(entry.scheduled_for, []).append(
                {
                    "schedule_entry_id": entry.id,
                    "group_id": entry.group_id,
                    "group_name": entry.group.name,
                    "teacher_id": entry.teacher_id,
                    "teacher_username": entry.teacher.user.username,
                    "subject_id": entry.topic.subject_id,
                    "subject_name": entry.topic.subject.name,
                    "topic_id": entry.topic_id,
                    "topic_title": entry.topic.title,
                    "task_id": entry.task_id,
                    "task_title": entry.task.title if entry.task else entry.topic.title,
                    "passing_score": entry.task.passing_correct_answers if entry.task else 0,
                    "active_question_count": entry.active_question_count,
                    "required_question_count": (
                        entry.task.questions_per_attempt
                        if entry.task_id
                        else Attempt.QUESTIONS_PER_ATTEMPT
                    ),
                    "attempt_id": attempt.id if attempt else None,
                    "attempt_status": attempt.status if attempt else None,
                    "correct_count": correct_count,
                    "total_questions": total_questions,
                    "result_outcome": (
                        "success"
                        if success is True
                        else "fail"
                        if success is False
                        else None
                    ),
                }
            )

        payload = []
        for index in range(days):
            current_date = start_date + timedelta(days=index)
            payload.append(
                {
                    "date": current_date,
                    "items": entries_by_date.get(current_date, []),
                }
            )

        return Response(
            {
                "student": student.id,
                "start_date": start_date,
                "days": days,
                "results": payload,
                "current_date": timezone.localdate(),
                "time_zone": timezone.get_current_timezone_name(),
            },
            status=status.HTTP_200_OK,
        )


class PushSubscribeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = PushSubscriptionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        digest = register_subscription(request.user, serializer.validated_data)
        request.session["push_endpoint_hash"] = digest
        return Response({"ok": True})


class PushUnsubscribeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        revoke_session_subscription(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class VapidPublicKeyView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        from django.conf import settings

        return Response(
            {"public_key": settings.WEBPUSH_SETTINGS.get("VAPID_PUBLIC_KEY", "")}
        )


class PushTestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from learning.tasks import send_user_push_task
        send_user_push_task.delay(request.user.pk, {"title": "Test", "body": "Push notifications are working."}, 60)
        return Response({"ok": True}, status=status.HTTP_202_ACCEPTED)
