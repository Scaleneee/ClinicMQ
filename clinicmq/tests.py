from django.core.exceptions import PermissionDenied
from django.test import Client, RequestFactory, SimpleTestCase, TestCase
from django.views import defaults


class ErrorPageTests(TestCase):
    """The styled error pages Django renders by template name (templates/400.html etc.)."""

    def assert_error_page(self, response, status, *texts):
        self.assertEqual(response.status_code, status)
        body = response.content.decode()
        for text in ("ClinicMQ", "Back", "Go to home", *texts):
            self.assertIn(text, body)
        self.assertNotIn("cmqDrawer", body)  # no navbar on error pages

    def test_404(self):
        self.assert_error_page(self.client.get("/no-such-page/"), 404, ">404<", "Page not found")

    def test_403_shows_the_reason(self):
        request = RequestFactory().get("/")
        response = defaults.permission_denied(request, PermissionDenied("Only admins can void bills."))
        self.assert_error_page(response, 403, ">403<", "You don't have access to this page",
                               "Only admins can void bills.")

    def test_403_without_a_reason(self):
        response = defaults.permission_denied(RequestFactory().get("/"), PermissionDenied())
        self.assert_error_page(response, 403, "You don't have access")
        self.assertNotIn("cmq-error-reason", response.content.decode())

    def test_500_and_400(self):
        request = RequestFactory().get("/")
        self.assert_error_page(defaults.server_error(request), 500, ">500<", "Something went wrong")
        self.assert_error_page(defaults.bad_request(request, Exception()), 400, ">400<",
                               "Something was wrong with that request")

    def test_expired_form_shows_page_expired(self):
        response = Client(enforce_csrf_checks=True).post("/accounts/login/", {"username": "x"})
        self.assert_error_page(response, 403, "This page has expired", "Nothing was saved")


class LoadingCoverTests(SimpleTestCase):
    def test_every_page_has_the_loading_cover(self):
        page = self.client.get("/")
        self.assertContains(page, 'id="cmqLoading"')
        self.assertContains(page, "js/loading.js")

    def test_live_screens_warn_when_the_connection_is_lost(self):
        page = self.client.get("/")
        self.assertContains(page, 'id="cmqLiveLost"')
        self.assertContains(page, "Connection lost. Retrying")
        self.assertContains(page, "js/live_status.js")
        self.assertContains(page, '"timeout": 10000')  # a hanging refresh counts as failed

