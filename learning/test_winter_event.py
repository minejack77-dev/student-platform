from datetime import timedelta
from unittest.mock import patch
from django.utils import timezone
from rest_framework.test import APITestCase
from accounts.models import User, Teacher, Student, teacher_learning_permissions
from learning.models import Subject, Topic, Task, Question, Choice, Group, GroupTeachingAssignment, GroupTopicSchedule, Attempt, AttemptQuestion, Answer
from learning.event_models import WinterEvent, WinterAttempt, WinterOutcome, WinterParticipant
from learning.services import winter as w


class WinterEventTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher_user = User.objects.create_user(username="winter_teacher", role="teacher")
        cls.teacher_user.user_permissions.add(*teacher_learning_permissions())
        cls.teacher = Teacher.objects.create(user=cls.teacher_user)
        cls.other_user = User.objects.create_user(username="winter_other", role="teacher")
        cls.other_user.user_permissions.add(*teacher_learning_permissions())
        cls.other = Teacher.objects.create(user=cls.other_user)
        cls.subject = Subject.objects.create(name="English")
        cls.topic = Topic.objects.create(subject=cls.subject, title="Grammar")
        cls.task = Task.objects.create(topic=cls.topic, title="Passive", questions_per_attempt=1, passing_correct_answers=1)
        q = Question.objects.create(topic=cls.topic, task=cls.task, text="Select the correct form", question_type="single_choice")
        cls.correct = Choice.objects.create(question=q, text="Correct", is_correct=True, order=1)
        cls.wrong = Choice.objects.create(question=q, text="Wrong", is_correct=False, order=2)
        cls.group = Group.objects.create(name="Winter 21", teacher=cls.teacher)
        GroupTeachingAssignment.objects.create(group=cls.group, teacher=cls.teacher, subject=cls.subject)
        cls.students = [Student.objects.create(user=User.objects.create_user(username=f"winter_student{i}")) for i in range(4)]
        cls.group.students.add(*cls.students[:3])
        today = timezone.localdate()
        cls.entries = [GroupTopicSchedule.objects.create(group=cls.group, teacher=cls.teacher,
            topic=cls.topic, task=cls.task, scheduled_for=today-timedelta(days=d)) for d in (3,2,1)]
        # Completed historical pass and failed attempt, plus unfinished and missed.
        def historical(student, entry, answer):
            a = Attempt.objects.create(student=student, topic=cls.topic, task=cls.task, schedule_entry=entry)
            aq = AttemptQuestion.objects.create(attempt=a, question=q, order=1)
            if answer is not None:
                Answer.objects.create(attempt_question=aq, selected_choice_ids_snapshot=[answer.pk])
                a.status = Attempt.Status.COMPLETED
                a.finished_at = timezone.now()-timedelta(minutes=5)
                a.save(update_fields=["status","finished_at"])
            # Historical start time is before the event cutoff.
            Attempt.objects.filter(pk=a.pk).update(started_at=timezone.now()-timedelta(days=1))
            return a.pk
        cls.pass_ids = [historical(cls.students[0], e, cls.correct) for e in cls.entries]
        cls.fail_id = historical(cls.students[1], cls.entries[0], cls.wrong)
        cls.incomplete_id = historical(cls.students[1], cls.entries[1], None)

    def payload(self, limit=2):
        now = timezone.now()
        return {"subject_id": self.subject.pk, "history_from": str(self.entries[0].scheduled_for),
            "history_to": str(self.entries[-1].scheduled_for), "starts_at": (now-timedelta(minutes=1)).isoformat(),
            "ends_at": (now+timedelta(days=5)).isoformat(), "attempt_limit": limit,
            "groups": [{"group_id":self.group.pk,"threshold":2}]}

    def launch(self, limit=2):
        self.client.force_authenticate(self.teacher_user)
        self.assertEqual(self.client.get("/api/winter/options/").status_code, 200)
        preview = self.client.post("/api/winter/teacher/preview/", self.payload(limit), format="json")
        self.assertEqual(preview.status_code,200,preview.data)
        self.assertEqual(preview.data["groups"][0]["debts"],6)
        response = self.client.post("/api/winter/teacher/", self.payload(limit), format="json")
        self.assertEqual(response.status_code,201,response.data)
        self.assertEqual(response.data["phase"],"active")
        return response.data["id"]

    def participant(self, student):
        self.client.force_authenticate(student.user)
        response = self.client.get("/api/winter/student/")
        self.assertEqual(response.status_code,200,response.data)
        p = response.data["participations"][0]
        return self.client.get(f"/api/winter/student/{p['id']}/").data

    def start(self,p,task):
        return self.client.post(f"/api/winter/student/{p['id']}/tasks/{task['id']}/start/",{},format="json")

    def submit(self,a,choice):
        return self.client.post(f"/api/winter/attempts/{a['id']}/submit/",{"answers":{"0":[choice.pk]}},format="json")

    def test_full_event_and_preserved_history(self):
        eid = self.launch()
        p0 = self.participant(self.students[0])
        self.assertEqual(p0["debt"],0)
        self.assertEqual(p0["score"],3)
        result = self.client.post(f"/api/winter/student/{p0['id']}/place/",{"slot":0},format="json")
        self.assertEqual(result.status_code,200,result.data)
        p = self.participant(self.students[1])
        self.assertEqual([t["original_state"] for t in p["tasks"]],["failed","incomplete","missed"])
        self.assertEqual(self.client.post(f"/api/winter/student/{p['id']}/place/",{"slot":1},format="json").status_code,400)
        for task in p["tasks"]:
            a = self.start(p,task)
            self.assertEqual(a.status_code,200,a.data)
            self.assertNotIn("is_correct",a.data["questions"][0]["choices"][0])
            self.assertEqual(self.start(p,task).data["id"],a.data["id"])
            self.assertEqual(self.submit(a.data,self.correct).status_code,200)
            self.assertEqual(self.submit(a.data,self.correct).status_code,200)
            self.assertEqual(self.start(p,task).status_code,400)
        p = self.participant(self.students[1])
        self.assertEqual(p["score"],3)
        self.assertEqual(p["restored"],3)
        self.assertEqual(self.client.post(f"/api/winter/student/{p['id']}/place/",{"slot":0},format="json").status_code,400)
        self.assertEqual(self.client.post(f"/api/winter/student/{p['id']}/place/",{"slot":1},format="json").status_code,200)
        self.assertEqual(Attempt.objects.count(),5)
        self.assertFalse(Attempt.objects.get(pk=self.fail_id).is_success)
        self.assertEqual(Attempt.objects.get(pk=self.incomplete_id).status,"in_progress")
        self.client.force_authenticate(self.teacher_user)
        detail = self.client.get(f"/api/winter/teacher/{eid}/").data
        self.assertEqual(detail["groups"][0]["rows"][1]["score"],3)
        self.assertEqual(self.client.get(f"/api/winter/teacher/{eid}/export/").status_code,200)

    def test_limit_and_access(self):
        eid = self.launch(1)
        p = self.participant(self.students[1])
        a = self.start(p,p["tasks"][0]).data
        self.assertFalse(self.submit(a,self.wrong).data["success"])
        self.assertEqual(self.start(p,p["tasks"][0]).status_code,400)
        self.client.force_authenticate(self.students[3].user)
        self.assertEqual(self.client.get(f"/api/winter/student/{p['id']}/").status_code,404)
        self.assertEqual(self.client.get(f"/api/winter/attempts/{a['id']}/").status_code,404)
        self.client.force_authenticate(self.other_user)
        self.assertEqual(self.client.get(f"/api/winter/teacher/{eid}/").status_code,404)
        self.assertEqual(self.client.post("/api/winter/teacher/preview/",self.payload(),format="json").status_code,403)

    def test_closed_event_and_snapshot_thresholds(self):
        eid = self.launch()
        p = self.participant(self.students[2])
        self.task.passing_correct_answers=1
        self.task.questions_per_attempt=2
        self.task.save()
        a = self.start(p,p["tasks"][0]).data
        self.assertEqual(len(a["questions"]),1)
        self.assertEqual(a["passing_threshold"],1)
        WinterEvent.objects.filter(pk=eid).update(ends_at=timezone.now()-timedelta(seconds=1))
        self.assertEqual(self.submit(a,self.correct).status_code,400)
        self.assertEqual(self.start(p,p["tasks"][1]).status_code,400)
        self.assertEqual(WinterAttempt.objects.get(pk=a["id"]).finished_at,None)
