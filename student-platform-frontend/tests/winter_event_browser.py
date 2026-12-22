"""Exercise winter screens and the real API on disposable fixtures. Run after npm run build."""
from datetime import timedelta
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
from wsgiref.simple_server import make_server, WSGIRequestHandler

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
ARTIFACTS = ROOT / ".runlogs" / "winter-review"
ARTIFACTS.mkdir(parents=True, exist_ok=True)


class QuietHandler(WSGIRequestHandler):
    def log_message(self, *args):
        pass


with TemporaryDirectory(prefix="winter-browser-") as temporary:
    os.environ.update(DJANGO_SETTINGS_MODULE="config.settings", DJANGO_ENV="test",
                      DJANGO_DB_NAME=str(Path(temporary)/"test.sqlite3"),
                      DJANGO_MEDIA_ROOT=str(Path(temporary)/"media"),
                      DJANGO_ALLOWED_HOSTS="127.0.0.1,localhost")
    import django
    django.setup()
    from django.core.management import call_command
    from django.core.wsgi import get_wsgi_application
    from django.contrib.staticfiles.handlers import StaticFilesHandler
    from django.utils import timezone
    from accounts.models import User, Teacher, Student
    from learning.models import Subject, Topic, Task, Question, Choice, Group, GroupStudent, GroupTeachingAssignment, GroupTopicSchedule, Attempt, AttemptQuestion, Answer
    from learning.event_models import WinterParticipant, WinterAttempt
    from learning.services import winter
    from playwright.sync_api import sync_playwright, expect

    call_command("migrate", verbosity=0, interactive=False)
    password = "Synthetic-Workspace-Test42!"
    teacher_user = User.objects.create_superuser(username="teacher_fixture", password=password, role="teacher", first_name="Александр", last_name="Соколов")
    teacher = Teacher.objects.create(user=teacher_user)
    subject = Subject.objects.create(name="Английский язык", owner=teacher_user)
    topic = Topic.objects.create(subject=subject, title="Грамматика")
    group = Group.objects.create(name="ПД-21", teacher=teacher)
    GroupTeachingAssignment.objects.create(group=group, teacher=teacher, subject=subject)
    students = []
    names = [("Анна","Иванова"), ("Илья","Петров"), ("Мария","Смирнова"), ("Алексей","Кузнецов"), ("Елена","Волкова"), ("Павел","Морозов"), ("Дарья","Новикова"), ("Никита","Орлов")]
    for i,(first,last) in enumerate(names):
        user = User.objects.create_user(username=f"student_fixture{i}", password=password, role="student", first_name=first, last_name=last)
        student,_ = Student.objects.get_or_create(user=user)
        GroupStudent.objects.create(group=group, student=student)
        students.append(student)
    today = timezone.localdate()
    entries = []
    titles = ["Present Simple","Present Continuous","Past Simple","Past Continuous","Future Simple","Present Perfect","Word formation","Reported speech","Conditionals","Articles","Adjectives and adverbs","Modal verbs","Passive voice","Relative clauses","Prepositions","Phrasal verbs","Indirect questions","Vocabulary review","Comparatives","Final review"]
    for i,title in enumerate(titles):
        task = Task.objects.create(topic=topic,title=title,questions_per_attempt=1,passing_correct_answers=1)
        question = Question.objects.create(topic=topic,task=task,text="Choose the correct sentence.",question_type="single_choice")
        correct = Choice.objects.create(question=question,text="She has finished her homework.",is_correct=True,order=1)
        Choice.objects.create(question=question,text="She have finished her homework.",is_correct=False,order=2)
        entry=GroupTopicSchedule.objects.create(group=group,teacher=teacher,topic=topic,task=task,scheduled_for=today-timedelta(days=20-i))
        entries.append(entry)
        # Exercise 8, 1, 20 and zero outstanding tasks, with genuinely passed historical attempts.
        for st,n in zip(students,[12,19,0,20,17,16,14,15]):
            if i>=n:continue
            a=Attempt.objects.create(student=st,topic=topic,task=task,schedule_entry=entry)
            aq=AttemptQuestion.objects.create(attempt=a,question=question,order=1)
            Answer.objects.create(attempt_question=aq,selected_choice_ids_snapshot=[correct.pk])
            a.status=Attempt.Status.COMPLETED;a.finished_at=timezone.now()-timedelta(days=1);a.save(update_fields=["status","finished_at"])
            Attempt.objects.filter(pk=a.pk).update(started_at=timezone.now()-timedelta(days=1,hours=1))
    # Current ordinary assignments make the portal screenshots representative.
    for title in ["Present Perfect — практика","Повторение пройденного материала"]:
        task=Task.objects.create(topic=topic,title=title,questions_per_attempt=1,passing_correct_answers=1)
        q=Question.objects.create(topic=topic,task=task,text="Choose the correct answer.",question_type="single_choice")
        Choice.objects.create(question=q,text="Correct",is_correct=True)
        GroupTopicSchedule.objects.create(group=group,teacher=teacher,topic=topic,task=task,scheduled_for=today)
    now=timezone.now()
    event=winter.create_event(teacher,dict(subject_id=subject.id,history_from=today-timedelta(days=20),history_to=today-timedelta(days=1),starts_at=now-timedelta(minutes=1),ends_at=now+timedelta(days=10),attempt_limit=3,groups=[dict(group_id=group.id,threshold=16)]))
    participants=[WinterParticipant.objects.get(student=st,event_group__event=event) for st in students]
    assert [winter.counts(p)["debt"] for p in participants[:4]] == [8,1,20,0]
    for o in participants[0].outcomes.exclude(original_state="passed")[:5]:
        a=winter.start_attempt(students[0],participants[0].id,o.id)
        answer=next(c["id"] for c in a.questions[0]["choices"] if c["is_correct"])
        assert winter.write_attempt(students[0],a.pk,{"0":[answer]},submit=True).is_success
    exhausted = participants[0].outcomes.exclude(original_state="passed").filter(restored_at__isnull=True).first()
    exhausted_title = exhausted.assignment.title
    for _ in range(3):
        a=winter.start_attempt(students[0],participants[0].id,exhausted.id)
        answer=next(c["id"] for c in a.questions[0]["choices"] if not c["is_correct"])
        assert not winter.write_attempt(students[0],a.pk,{"0":[answer]},submit=True).is_success
    for i in [4,5,6,7]:
        for o in participants[i].outcomes.exclude(original_state="passed"):
            a=winter.start_attempt(students[i],participants[i].id,o.id)
            answer=next(c["id"] for c in a.questions[0]["choices"] if c["is_correct"])
            winter.write_attempt(students[i],a.pk,{"0":[answer]},submit=True)
        winter.place_ornament(students[i],participants[i].id,i)
    historical_count=Attempt.objects.count()
    server=make_server("127.0.0.1",0,StaticFilesHandler(get_wsgi_application()),handler_class=QuietHandler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    base=f"http://127.0.0.1:{server.server_port}"
    errors=[];checks=[]
    def check(name, condition):
        assert condition,name
        checks.append(name)
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv("CHROME_EXECUTABLE") or None,headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        def login(user, size=(390,844), lang="ru"):
            c=browser.new_context(service_workers="block",locale="ru-RU" if lang=="ru" else "en-GB",viewport={"width":size[0],"height":size[1]},device_scale_factor=2)
            c.add_init_script(f"localStorage.setItem('student-platform-locale',{json.dumps(lang)})")
            c.request.get(base+"/api/auth/csrf/");csrf=next(x["value"] for x in c.cookies() if x["name"]=="csrftoken")
            r=c.request.post(base+"/api/auth/login/",data={"username":user.username,"password":password},headers={"X-CSRFToken":csrf})
            assert r.ok,r.text()
            pg=c.new_page();pg.set_default_timeout(8000);pg.on("pageerror",lambda e:errors.append(str(e)))
            return c,pg
        def screenshot(pg,name):
            pg.wait_for_timeout(180)
            pg.screenshot(path=str(ARTIFACTS/(name+".png")),animations="disabled")
            check(name+" document fits width",pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1"))
        def close_story(pg,lang="ru"):
            pg.get_by_role("button",name="Продолжить" if lang=="ru" else "Continue").click(timeout=10000)
        def fits_panel(pg):
            return pg.evaluate("""() => document.querySelector('.winter-actions').getBoundingClientRect().bottom <= document.querySelector('.workspace-sidebar').getBoundingClientRect().top+2""")
        def nav_fits(pg):
            return pg.evaluate("""() => [...document.querySelectorAll('.sidebar-link')].every(el=>{let r=el.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1})""")
        # 8 outstanding, 5 already restored. Actual portal and event, desktop and mobile.
        c,pg=login(students[0].user);pg.goto(base+"/student")
        pg.locator(".today-task-item").first.wait_for()
        guide=pg.locator("dialog.interface-guide")
        expect(guide).to_be_visible()
        expect(guide.locator("h3")).to_have_text("Задания")
        screenshot(pg,"00-student-guide")
        for label in ["Расписание","Результаты","Уведомления","Новогодний квест"]:
            guide.get_by_role("button",name="Далее").click()
            expect(guide.locator("h3")).to_have_text(label)
        screenshot(pg,"00-student-guide-event")
        guide.get_by_role("button",name="Готово").click()
        expect(guide).to_have_count(0)
        pg.reload()
        pg.get_by_role("link",name="Новогодний квест").wait_for()
        expect(guide).to_have_count(0)
        check("student guide persisted",not c.request.get(base+"/api/auth/me/").json()["guide_pending"])
        c2,pg2=login(students[0].user);pg2.goto(base+"/student")
        pg2.get_by_role("link",name="Новогодний квест").wait_for()
        expect(pg2.locator("dialog.interface-guide")).to_have_count(0)
        c2.close()
        screenshot(pg,"01-portal")
        pg.get_by_role("link",name="Новогодний квест").click()
        pg.locator(".winter-dialog").wait_for()
        screenshot(pg,"02-story")
        close_story(pg)
        expect(pg.locator(".winter-workhead>b")).to_have_text("5 из 8 деталей")
        expect(pg.locator(".winter-workfoot")).to_have_text("Осталось сдать 3 теста")
        expect(pg.locator(".winter-score-top>b")).to_have_text("Минимум для зачёта выполнен")
        screenshot(pg,"03-progress")
        check("390 progress fits above navigation",fits_panel(pg))
        pg.locator(".winter-quick button").nth(1).click()
        expect(pg.locator(".winter-task-row")).to_have_count(3)
        screenshot(pg,"04-debts")
        pg.get_by_role("button",name="Закрыть").click()
        pg.set_viewport_size({"width":1440,"height":900});screenshot(pg,"05-desktop-progress")
        pg.set_viewport_size({"width":390,"height":844});c.close()
        # One final debt: no "attempts exhausted" while the actual last fragment animates.
        c,pg=login(students[1].user,(320,640));pg.goto(base+"/student/event");close_story(pg)
        expect(pg.locator(".winter-workhead>b")).to_have_text("0 из 1 детали")
        screenshot(pg,"06-small-one-task")
        check("320 progress fits above navigation",fits_panel(pg))
        check("320 navigation fits",nav_fits(pg))
        pg.set_viewport_size({"width":390,"height":844})
        pg.get_by_role("button",name="Начать тест").click()
        pg.get_by_text("She has finished her homework.",exact=True).click()
        pg.get_by_role("button",name="Завершить тест").click()
        expect(pg.locator(".winter-workfoot")).to_have_text("Игрушка собрана",timeout=5000)
        check("last fragment never says no attempts left",pg.get_by_text("Попытки закончились",exact=True).count()==0)
        pg.locator(".winter-dialog").wait_for();close_story(pg)
        expect(pg.get_by_text("Игрушка собрана",exact=True)).to_be_visible()
        screenshot(pg,"07-tree")
        check("390 tree fits above navigation",fits_panel(pg))
        pg.get_by_role("button",name="Свободное место 1",exact=True).click()
        screenshot(pg,"08-tree-selected")
        pg.get_by_role("button",name="Повесить игрушку").click()
        expect(pg.get_by_text("Твоя игрушка на ёлке",exact=True)).to_be_visible()
        screenshot(pg,"09-tree-mounted")
        check("placement saved",c.request.get(base+f"/api/winter/student/{participants[1].id}/").json()["slot"]==0)
        c.close()
        # Maximum debt size and English version.
        c,pg=login(students[2].user,(390,844),"en");pg.goto(base+"/student")
        guide=pg.locator("dialog.interface-guide")
        expect(guide.locator("h3")).to_have_text("Assignments")
        for label in ["Schedule","Results","Notifications","Winter quest"]:
            guide.get_by_role("button",name="Next").click()
            expect(guide.locator("h3")).to_have_text(label)
        guide.get_by_role("button",name="Done").click()
        expect(guide).to_have_count(0)
        pg.goto(base+"/student/event")
        pg.locator(".winter-dialog").wait_for();screenshot(pg,"10-story-en");close_story(pg,"en")
        expect(pg.locator(".winter-workhead>b")).to_have_text("0 of 20 pieces")
        expect(pg.locator(".winter-workfoot")).to_have_text("20 tests left to pass")
        screenshot(pg,"11-progress-en")
        pg.set_viewport_size({"width":320,"height":640});screenshot(pg,"12-small-en")
        check("320 English navigation fits",nav_fits(pg))
        check("320 English progress fits",fits_panel(pg))
        c.close()
        # Zero debts get a gift and a tree without a fake restoration.
        c,pg=login(students[3].user);pg.goto(base+"/student/event")
        expect(pg.get_by_text("Неожиданный подарок",exact=True)).to_be_visible();screenshot(pg,"13-gift")
        close_story(pg);expect(pg.get_by_text("Игрушка собрана",exact=True)).to_be_visible()
        screenshot(pg,"14-gift-tree");c.close()
        # Teacher results, settings and preview, desktop/mobile.
        c,pg=login(teacher_user,(1440,900));pg.goto(base+"/")
        guide=pg.locator("dialog.interface-guide")
        expect(guide).to_be_visible()
        expect(guide.locator("h3")).to_have_text("Группы")
        for label in ["Материалы","Результаты","Аналитика"]:
            guide.get_by_role("button",name="Далее").click()
            expect(guide.locator("h3")).to_have_text(label)
        screenshot(pg,"00-teacher-guide")
        pg.set_viewport_size({"width":320,"height":640})
        screenshot(pg,"00-teacher-guide-mobile")
        guide.get_by_role("button",name="Назад").click()
        expect(guide.locator("h3")).to_have_text("Результаты")
        guide.get_by_role("button",name="Пропустить").click()
        expect(guide).to_have_count(0)
        check("teacher guide persisted after skip",not c.request.get(base+"/api/auth/me/").json()["guide_pending"])
        pg.set_viewport_size({"width":1440,"height":900})
        pg.get_by_role("link",name="Аналитика").click()
        expect(pg.get_by_role("heading",level=1)).to_have_text("Аналитика")
        pg.get_by_role("link",name="Новогодний квест").click()
        pg.get_by_text("Результаты группы",exact=True).wait_for()
        expect(guide).to_have_count(0)
        screenshot(pg,"15-teacher-results")
        pg.locator(".winter-student-link").filter(has_text="Илья").click()
        expect(pg.locator(".winter-completed summary")).to_be_visible()
        pg.locator(".winter-completed summary").click()
        expect(pg.locator(".winter-preview-group").first).to_be_visible()
        pg.get_by_role("button",name="Закрыть").click()
        pg.locator(".winter-student-link").filter(has_text="Анна").click()
        form=pg.locator(".winter-grant")
        expect(form).to_be_visible()
        expect(form.locator("select")).to_have_value(str(exhausted.id))
        expect(pg.locator(".winter-limit-reached")).to_have_text("· Попытки закончились")
        screenshot(pg,"18-grant-attempts")
        pg.set_viewport_size({"width":390,"height":844})
        screenshot(pg,"19-grant-mobile")
        form.get_by_label("Добавить попыток").fill("2")
        form.get_by_role("button",name="Добавить попытки").click()
        expect(pg.get_by_role("status").filter(has_text="Дополнительные попытки добавлены.")).to_be_visible()
        expect(pg.locator(".winter-preview-group").first).to_contain_text("3 / 5")
        expect(pg.locator(".winter-limit-reached")).to_have_count(0)
        granted=c.request.get(base+f"/api/winter/teacher/{event.id}/participants/{participants[0].id}/").json()
        check("teacher grant persisted",next(t for t in granted["tasks"] if t["id"]==exhausted.id)["extra_attempts"]==2)
        c3,pg3=login(students[0].user)
        pg3.goto(base+"/student/event");close_story(pg3)
        pg3.locator(".winter-quick button").nth(1).click()
        row=pg3.locator(".winter-task-row").filter(has_text=exhausted_title)
        expect(row).to_contain_text("3 / 5")
        row.get_by_role("button",name="Начать").click()
        expect(pg3.get_by_text("She has finished her homework.",exact=True)).to_be_visible()
        retry=c3.request.get(base+f"/api/winter/student/{participants[0].id}/").json()
        check("student can retry the exhausted task",next(t for t in retry["tasks"] if t["id"]==exhausted.id)["attempts"]==4)
        c3.close()
        pg.set_viewport_size({"width":1440,"height":900})
        pg.get_by_role("button",name="Закрыть").click()
        pg.get_by_role("button",name="Изменить срок").click()
        change=pg.locator(".winter-deadline-form")
        expect(change).to_be_visible()
        expect(change.locator("input")).to_have_value(timezone.localtime(event.ends_at).strftime("%Y-%m-%dT%H:%M"))
        screenshot(pg,"20-change-deadline")
        pg.set_viewport_size({"width":390,"height":844});screenshot(pg,"21-change-deadline-mobile")
        from datetime import datetime
        deadline=timezone.localtime(event.ends_at+timedelta(days=1)).replace(second=0,microsecond=0)
        change.locator("input").fill(deadline.strftime("%Y-%m-%dT%H:%M"))
        change.get_by_role("button",name="Сохранить срок").click()
        expect(pg.get_by_role("status").filter(has_text="Срок события изменён.")).to_be_visible()
        updated=c.request.get(base+f"/api/winter/teacher/{event.id}/").json()
        check("teacher deadline saved in configured time zone",datetime.fromisoformat(updated["ends_at"])==deadline)
        check("event remains active after extending",updated["phase"]=="active")
        pg.set_viewport_size({"width":1440,"height":900})
        pg.get_by_role("button",name="Создать событие").click()
        pg.locator(".winter-teacher-grid select").select_option(str(subject.id))
        pg.get_by_role("checkbox",name="ПД-21").check()
        pg.get_by_label("Число заданий для зачёта в группе ПД-21").fill("16")
        # The actual fixture period, not the default dates, for a valid preview.
        pg.locator(".winter-form-grid input[type=date]").nth(0).fill(str(today-timedelta(days=20)))
        pg.locator(".winter-form-grid input[type=date]").nth(1).fill(str(today-timedelta(days=1)))
        pg.get_by_role("button",name="Проверить настройки").click()
        pg.locator(".winter-preview-metrics").get_by_text("Несданных заданий").wait_for()
        screenshot(pg,"16-teacher-settings")
        pg.set_viewport_size({"width":390,"height":844});screenshot(pg,"17-teacher-mobile")
        check("teacher new form uses a separate review",pg.get_by_text("Проверка перед запуском",exact=True).is_visible())
        c.close();browser.close()
    check("regular attempt count unchanged",Attempt.objects.count()==historical_count)
    check("one final recovery recorded",WinterAttempt.objects.filter(outcome__participant=participants[1],is_success=True).count()==1)
    check("no JS errors",not errors)
    (ARTIFACTS/"report.json").write_text(json.dumps({"checks":checks,"errors":errors},ensure_ascii=False,indent=2))
    print(f"PASS: {len(checks)} checks; {len(errors)} JS errors")
    server.shutdown();thread.join(timeout=3);server.server_close()
