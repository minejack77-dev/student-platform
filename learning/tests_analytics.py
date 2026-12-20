from datetime import timedelta
from django.utils import timezone
from rest_framework.test import APITestCase
from accounts.models import Student, Teacher, User
from learning.models import (Answer, Attempt, AttemptQuestion, Choice, Group, GroupTeachingAssignment,
                             GroupTopicSchedule, MatchingPair, Question, Subject, Task, Topic)
from learning.services.snapshots import capture_question


class TeacherAnalyticsTests(APITestCase):
    def setUp(self):
        self.owner = self.teacher("owner")
        self.assigned = self.teacher("assigned")
        self.outsider = self.teacher("outsider")
        self.student = self.learner("student")
        self.missing = self.learner("without_attempt")
        self.private = self.learner("private_student")
        self.group = Group.objects.create(name="Group A", teacher=self.owner)
        self.group.students.add(self.student, self.missing)
        self.other = Group.objects.create(name="Other group", teacher=self.outsider)
        self.other.students.add(self.private)
        self.subject = Subject.objects.create(name="Language", owner=self.owner.user)
        self.topic = Topic.objects.create(subject=self.subject, title="Grammar")
        self.task = Task.objects.create(topic=self.topic, title="Tenses", questions_per_attempt=1, passing_correct_answers=1)
        self.second = Task.objects.create(topic=self.topic, title="Vocabulary", questions_per_attempt=1, passing_correct_answers=1)
        self.question = self.make_question(self.task)
        self.question2 = self.make_question(self.second)
        GroupTeachingAssignment.objects.create(group=self.group, teacher=self.assigned, subject=self.subject)
        self.yesterday = timezone.localdate()-timedelta(days=1)
        self.today = timezone.localdate()
        self.old = self.schedule(self.group, self.owner, self.task, self.yesterday)
        self.own = self.schedule(self.group, self.assigned, self.task, self.today)
        self.new = self.schedule(self.group, self.assigned, self.second, self.today)
        self.hidden = self.schedule(self.other, self.outsider, self.task, self.today)
        self.client.force_authenticate(self.owner.user)

    def teacher(self, name):
        return Teacher.objects.create(user=User.objects.create_user(username=name, role=User.Role.TEACHER))
    def learner(self, name):
        return Student.objects.create(user=User.objects.create_user(username=name))
    def schedule(self, group, teacher, task, date):
        return GroupTopicSchedule.objects.create(group=group, teacher=teacher, topic=task.topic, task=task, scheduled_for=date)
    def make_question(self, task):
        q = Question.objects.create(task=task, text="Choose <b>the answer</b>", question_type=Question.QuestionType.SINGLE_CHOICE)
        Choice.objects.create(question=q,text="A",is_correct=True,order=1)
        Choice.objects.create(question=q,text="B",is_correct=False,order=2)
        return q
    def attempt(self, schedule, student, question, *, correct=True, blank=False, completed=True, legacy=False):
        a = Attempt.objects.create(student=student, task=schedule.task, topic=schedule.topic, schedule_entry=schedule)
        snap = capture_question(question,legacy=legacy)
        aq = AttemptQuestion.objects.create(attempt=a,question=question,content_snapshot=snap,order=1)
        if question.question_type == Question.QuestionType.MATCHING:
            pairs = list(question.matching_pairs.all())
            answer = Answer.objects.create(attempt_question=aq,selected_matching_pairs={} if blank else {str(p.pk): p.pk for p in pairs})
        else:
            choice = question.choices.get(is_correct=correct)
            answer = Answer.objects.create(attempt_question=aq,selected_choice_ids_snapshot=[] if blank else [choice.pk])
        if completed:
            a.status=Attempt.Status.COMPLETED
            a.finished_at=timezone.now()
            a.save()
        return a, aq, answer
    def report(self, **filters):
        r=self.client.get("/api/analytics/report/", filters)
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def test_combined_filters_and_separate_outcomes(self):
        self.attempt(self.old,self.student,self.question,correct=False)
        self.attempt(self.own,self.student,self.question,blank=True)
        self.attempt(self.new,self.student,self.question2,completed=False)
        self.attempt(self.hidden,self.private,self.question)
        d=self.report(group=self.group.pk,subject=self.subject.pk,task=self.task.pk)
        self.assertEqual(d["summary"]["scheduled"],2)
        self.assertEqual(d["summary"]["completed"],2)
        self.assertEqual((d["summary"]["correct"],d["summary"]["incorrect"],d["summary"]["unanswered"]), (0,1,1))
        self.assertEqual(d["summary"]["answered"],1)
        self.assertEqual(d["summary"]["accuracy"],0)
        self.assertEqual(d["summary"]["estimated_no_attempt"],1)
        self.assertEqual(d["questions"][0]["presented"],2)
        self.assertEqual(d["questions"][0]["choices"][1]["selected"],1)
        self.assertEqual(self.report(date_from=str(self.today),date_to=str(self.today))["summary"]["scheduled"],2)
        self.assertEqual(self.report(task=self.second.pk)["summary"]["in_progress"],1)
        self.assertEqual(self.report(task=self.second.pk)["summary"]["presented"],0)
        self.assertEqual(self.report(subject=self.subject.pk)["summary"]["attempts"],3)
        self.assertEqual(self.report(group=self.other.pk)["summary"]["scheduled"],0)

    def test_permissions_on_options_and_reports(self):
        self.attempt(self.hidden,self.private,self.question)
        self.attempt(self.old,self.student,self.question)
        self.attempt(self.own,self.student,self.question)
        opts=self.client.get("/api/analytics/options/").data["combinations"]
        self.assertEqual({o["group"] for o in opts},{self.group.pk})
        self.client.force_authenticate(self.assigned.user)
        self.assertEqual(self.report()["summary"]["scheduled"],2)
        self.assertEqual(self.report()["summary"]["completed"],1)
        self.assertNotIn("private_student",str(self.report()))
        self.client.force_authenticate(self.outsider.user)
        self.assertEqual(self.report()["summary"]["scheduled"],1)
        self.assertEqual({o["group"] for o in self.client.get("/api/analytics/options/").data["combinations"]},{self.other.pk})
        self.client.force_authenticate(self.student.user)
        for url in ("/api/analytics/report/","/api/analytics/options/"):
            self.assertEqual(self.client.get(url).status_code,403)
        self.client.force_authenticate(None)
        self.assertIn(self.client.get("/api/analytics/report/").status_code,(401,403))

    def test_versions_legacy_saved_pass_and_no_regrading(self):
        a,aq,_=self.attempt(self.old,self.student,self.question,legacy=True)
        # Preserve historical stored outcome even when it contradicts current threshold.
        Attempt.objects.filter(pk=a.pk).update(is_success=False)
        self.question.text="Edited content"
        self.question.save()
        self.attempt(self.own,self.student,self.question,correct=True)
        result=self.report(task=self.task.pk)
        self.assertEqual(result["summary"]["legacy_completed"],1)
        self.assertEqual((result["summary"]["passed"],result["summary"]["failed"]),(1,1))
        self.assertEqual(len(result["questions"]),2)
        self.assertEqual({r["text"] for r in result["questions"]},{"Choose the answer","Edited content"})
        self.assertEqual({r["verified"] for r in result["questions"]},{True,False})
        a.refresh_from_db(); self.assertFalse(a.is_success)

    def test_attention_counts_unique_learners_not_repeated_observations(self):
        for i in range(5):
            st=self.learner(f"sample{i}")
            self.group.students.add(st)
            self.attempt(self.old,st,self.question,correct=False)
            self.attempt(self.own,st,self.question,correct=False)
        q=self.report(task=self.task.pk)["questions"][0]
        self.assertEqual((q["answered"],q["students_answered"]),(10,5))
        self.assertTrue(q["attention"])
        self.assertTrue(self.report(task=self.task.pk)["topics"][0]["attention"])

    def test_matching_detailed_pairs_and_invalid_dates(self):
        q=Question.objects.create(task=self.second,text="Match",question_type=Question.QuestionType.MATCHING)
        MatchingPair.objects.create(question=q,left_content="a",right_content="b",order=1)
        MatchingPair.objects.create(question=q,left_content="c",right_content="d",order=2)
        self.attempt(self.new,self.student,q)
        result=self.report(task=self.second.pk)
        self.assertEqual(result["questions"][0]["pairs"][0]["correct"],1)
        self.assertEqual(result["summary"]["correct"],1)
        self.assertEqual(self.client.get("/api/analytics/report/", {"date_from":str(self.today),"date_to":str(self.yesterday)}).status_code,400)
        self.assertEqual(self.client.get("/api/analytics/report/",{"task":"bad"}).status_code,400)

    def test_multiple_choice_selections_and_ungraded(self):
        q=Question.objects.create(task=self.second,text="Multiple",question_type=Question.QuestionType.MULTIPLE_CHOICE)
        c1=Choice.objects.create(question=q,text="A",is_correct=True,order=1)
        c2=Choice.objects.create(question=q,text="B",is_correct=True,order=2)
        Choice.objects.create(question=q,text="C",is_correct=False,order=3)
        a=Attempt.objects.create(student=self.student, task=self.second, topic=self.topic, schedule_entry=self.new)
        aq=AttemptQuestion.objects.create(attempt=a,question=q,order=1)
        ans=Answer.objects.create(attempt_question=aq,selected_choice_ids_snapshot=[c1.pk,c2.pk])
        a.status=Attempt.Status.COMPLETED;a.finished_at=timezone.now();a.save()
        r=self.report(task=self.second.pk)["questions"][0]
        self.assertEqual(r["correct"],1)
        self.assertEqual(sum(c["selected"] for c in r["choices"]),2)
        Answer.objects.filter(pk=ans.pk).update(is_correct=None)
        r=self.report(task=self.second.pk)["questions"][0]
        self.assertEqual((r["ungraded"],r["answered"],r["accuracy"]),(1,0,None))

    def test_no_future_or_today_missed_no_answer_excluded(self):
        self.schedule(self.group,self.owner,self.second,self.today+timedelta(days=1))
        r=self.report()
        self.assertEqual(r["summary"]["estimated_no_attempt"],2)
        self.assertEqual(r["summary"]["past_schedules"],1)
        self.assertIsNone(r["summary"]["accuracy"])
        self.assertEqual(r["questions"],[])
        self.assertEqual(self.client.post("/api/analytics/report/",{}).status_code,403)
