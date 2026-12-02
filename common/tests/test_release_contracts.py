"""Per-row HTTP boundary coverage plus a guard against uncatalogued v1 views."""
from django.core.cache import cache
from django.urls import URLResolver, get_resolver, resolve
from rest_framework.test import APITestCase

from common.release_contracts import CONTRACTS
from common.views import V1ViewMixin
from leaderboards.tests.board_helpers import make_world, student


class ReleaseContracts(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.world = make_world()
        cls.user = student("release-contract", cls.world["physics"])

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def assert_error(self, response):
        self.assertEqual(set(response.data), {"code", "message", "field_errors", "request_id"})
        self.assertIsInstance(response.data["field_errors"], dict)
        self.assertTrue(response.data["message"])
        self.assertEqual(response.data["request_id"], response["X-Request-ID"])

    def probe(self, row):
        url = "/api/v1/" + row.path
        callback = resolve(url).func
        view = getattr(callback, "cls", None) or callback.view_class
        self.assertTrue(issubclass(view, V1ViewMixin))
        self.assertTrue(callable(getattr(view, row.method.lower(), None)))
        request = getattr(self.client, row.method.lower())
        if not row.public:
            response = request(url, {}, format="json")
            self.assertEqual(response.status_code, 401)
            self.assert_error(response)
            self.client.credentials(HTTP_AUTHORIZATION="Bearer invalid-release-token")
            response = request(url, {}, format="json")
            self.assertEqual(response.status_code, 401)
            self.assert_error(response)
            self.client.credentials()
            self.client.force_authenticate(self.user)
        else:
            # Public registry/liveness endpoints deliberately ignore stale JWTs.
            self.client.credentials(HTTP_AUTHORIZATION="Bearer invalid-release-token")
        response = request(url, {}, format="json", HTTP_IDEMPOTENCY_KEY="release-probe")
        self.assertEqual(response.status_code, row.status, response.data)
        self.assertTrue(response["X-Request-ID"])
        if row.status >= 400:
            self.assert_error(response)
        else:
            self.assertIsInstance(response.data, dict)
            self.assertTrue(set(row.keys) <= set(response.data), response.data)
        # OPTIONS validates the advertised method independently of the URL spelling.
        self.client.force_authenticate(self.user)
        options = self.client.options(url)
        if options.status_code == 200:
            self.assertIn(row.method, options["Allow"])

    def test_every_shipped_v1_method_is_catalogued(self):
        expected = set()
        for row in CONTRACTS:
            callback = resolve("/api/v1/" + row.path).func
            expected.add((getattr(callback, "cls", None) or callback.view_class, row.method.lower()))
        actual = set()
        def walk(patterns, prefix=""):
            for pattern in patterns:
                path = prefix + str(pattern.pattern)
                if isinstance(pattern, URLResolver):
                    walk(pattern.url_patterns, path)
                elif path.startswith("api/v1/"):
                    view = getattr(pattern.callback, "cls", None) or getattr(pattern.callback, "view_class", None)
                    self.assertIsNotNone(view, path)
                    for method in ("get", "post", "put", "patch", "delete"):
                        if callable(getattr(view, method, None)):
                            actual.add((view, method))
        walk(get_resolver().url_patterns)
        self.assertEqual(actual, expected)


def contract_test(row):
    def test(self):
        self.probe(row)
    return test


for index, contract in enumerate(CONTRACTS):
    name = "test_%02d_%s_%s" % (index, contract.method.lower(), contract.path.replace("/", "_").replace("-", "_"))
    setattr(ReleaseContracts, name, contract_test(contract))
