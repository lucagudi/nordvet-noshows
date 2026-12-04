import pytest

from nordvet.api import VetOneClient, VetOneError


class FakeResponse:
    def __init__(self, status_code, body=None, headers=None):
        self.status_code = status_code
        self._body = body or {}
        self.headers = headers or {}
        self.text = str(self._body)

    @property
    def ok(self):
        return self.status_code < 400

    def json(self):
        return self._body


class FakeSession:
    """Replays scripted responses and records each request."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self._responses.pop(0)


TOKEN = FakeResponse(200, {"access_token": "t1", "token_type": "Bearer"})


def make_client(responses):
    session = FakeSession(responses)
    sleeps = []
    client = VetOneClient("https://api.test", "id", "secret", session=session, sleep=sleeps.append)
    return client, session, sleeps


def test_follows_cursor_until_exhausted():
    client, session, _ = make_client([
        TOKEN,
        FakeResponse(200, {"data": [{"id": "a"}], "next_cursor": "c1"}),
        FakeResponse(200, {"data": [{"id": "b"}], "next_cursor": None}),
    ])

    pages = list(client.appointment_pages(date_from="2026-12-01", date_to="2026-12-02"))

    assert pages == [[{"id": "a"}], [{"id": "b"}]]
    last_params = session.calls[-1][2]["params"]
    assert last_params["cursor"] == "c1"
    assert last_params["from"] == "2026-12-01"
    assert last_params["include_deleted"] == "true"


def test_honours_retry_after_on_429():
    client, _, sleeps = make_client([
        TOKEN,
        FakeResponse(429, {"error": "rate limit"}, {"Retry-After": "7"}),
        FakeResponse(200, {"data": []}),
    ])

    assert client.clinics() == []
    assert sleeps == [7.0]


def test_retries_server_errors():
    client, _, sleeps = make_client([
        TOKEN,
        FakeResponse(500, {"error": "temporary error"}),
        FakeResponse(200, {"data": [{"id": "CL-1"}]}),
    ])

    assert client.clinics() == [{"id": "CL-1"}]
    assert len(sleeps) == 1


def test_reauthenticates_when_token_expires():
    client, session, _ = make_client([
        TOKEN,
        FakeResponse(401, {"error": "expired"}),
        FakeResponse(200, {"access_token": "t2"}),
        FakeResponse(200, {"data": []}),
    ])

    client.clinics()

    assert session.calls[-1][2]["headers"]["Authorization"] == "Bearer t2"


def test_client_errors_are_not_retried():
    client, _, _ = make_client([TOKEN, FakeResponse(400, {"error": "invalid limit"})])

    with pytest.raises(VetOneError, match="400"):
        client.clinics()


def test_gives_up_after_max_attempts():
    client, _, _ = make_client([TOKEN] + [FakeResponse(500)] * 6)

    with pytest.raises(VetOneError, match="failed after"):
        client.clinics()
