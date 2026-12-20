from rest_framework.test import APITestCase, APIClient

from accounts.models import INTERFACE_GUIDE_VERSION, User


class InterfaceGuideTests(APITestCase):
    def setUp(self):
        self.student = User.objects.create_user(username="guide_student", role=User.Role.STUDENT)
        self.teacher = User.objects.create_user(username="guide_teacher", role=User.Role.TEACHER)

    def test_claim_is_once_per_account_for_both_roles(self):
        for user in (self.student, self.teacher):
            client = APIClient()
            client.force_authenticate(user)
            self.assertTrue(client.get("/api/auth/me/").data["guide_pending"])
            self.assertEqual(client.post("/api/auth/interface-guide/").data, {"show": True})
            user.refresh_from_db()
            self.assertEqual(user.interface_guide_version, INTERFACE_GUIDE_VERSION)
            another_browser = APIClient()
            another_browser.force_authenticate(user)
            self.assertFalse(another_browser.get("/api/auth/me/").data["guide_pending"])
            self.assertEqual(another_browser.post("/api/auth/interface-guide/").data, {"show": False})

    def test_cannot_claim_for_another_account_or_future_version(self):
        self.client.force_authenticate(self.student)
        response = self.client.post("/api/auth/interface-guide/",
                                    {"user_id": self.teacher.pk, "version": 999}, format="json")
        self.assertEqual(response.data, {"show": True})
        self.teacher.refresh_from_db()
        self.student.refresh_from_db()
        self.assertEqual(self.teacher.interface_guide_version, 0)
        self.assertEqual(self.student.interface_guide_version, INTERFACE_GUIDE_VERSION)

    def test_unauthenticated_cannot_claim(self):
        self.assertEqual(self.client.post("/api/auth/interface-guide/").status_code, 403)
