# BSD 2-Clause License
#
# Apprise - Push Notification Library.
# Copyright (c) 2026, Chris Caron <lead2gold@gmail.com>
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
# 1. Redistributions of source code must retain the above copyright notice,
#    this list of conditions and the following disclaimer.
#
# 2. Redistributions in binary form must reproduce the above copyright notice,
#    this list of conditions and the following disclaimer in the documentation
#    and/or other materials provided with the distribution.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
# LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
# CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
# SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
# INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
# CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
# ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.

# Disable logging for a cleaner testing output
from json import loads
import logging
from unittest import mock
from urllib.parse import urlparse

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.adafruitio import AdafruitIOMode, NotifyAdafruitIO

logging.disable(logging.CRITICAL)

# A URL that writes to a single feed
URL = "adafruitio://sample:aio_Demo123@home.it-alerts"

# Our Testing URLs
apprise_url_tests = (
    (
        "adafruitio://",
        {
            # No username, key or feed
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "adafruitio://feed",
        {
            # No username or key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "adafruitio://sample@feed",
        {
            # No key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "adafruitio://..:aio_Demo123@feed",
        {
            # Invalid username
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "adafruitio://sample:aio%0ADemo@feed",
        {
            # Invalid key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@feed?mode=invalid",
        {
            # Invalid mode
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@feed:8080",
        {
            # A port is not supported
            "instance": None,
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@feed:0",
        {
            # Zero is still a port
            "instance": None,
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@",
        {
            # No feed to notify
            "instance": NotifyAdafruitIO,
            "notify_response": False,
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@../bad%2Fkey",
        {
            # Only invalid feeds
            "instance": NotifyAdafruitIO,
            "notify_response": False,
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@feed",
        {
            "instance": NotifyAdafruitIO,
            "privacy_url": "adafruitio://sample:a...3@feed/",
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@feed/lab.alerts",
        {
            # More than one feed
            "instance": NotifyAdafruitIO,
            "privacy_url": "adafruitio://sample:a...3@feed/lab.alerts/",
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@feed?to=second,third",
        {
            "instance": NotifyAdafruitIO,
            "privacy_url": "adafruitio://sample:a...3@feed/second/third/",
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@feed?paid=yes",
        {
            "instance": NotifyAdafruitIO,
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@feed?mode=severity",
        {
            "instance": NotifyAdafruitIO,
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@feed",
        {
            "instance": NotifyAdafruitIO,
            # A created response is also a success
            "requests_response_code": requests.codes.created,
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@feed",
        {
            "instance": NotifyAdafruitIO,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@feed",
        {
            "instance": NotifyAdafruitIO,
            # Rate limited
            "response": False,
            "requests_response_code": requests.codes.too_many_requests,
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@feed",
        {
            "instance": NotifyAdafruitIO,
            # The value was refused
            "response": False,
            "requests_response_code": requests.codes.unprocessable_entity,
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@feed",
        {
            "instance": NotifyAdafruitIO,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "adafruitio://sample:aio_Demo123@feed",
        {
            "instance": NotifyAdafruitIO,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


@pytest.fixture
def post():
    """Accept every request without reaching the network."""
    with mock.patch("requests.post") as mock_post:
        mock_post.return_value = requests.Response()
        mock_post.return_value.status_code = requests.codes.ok
        yield mock_post


def values(post):
    """Return the value written by each request."""
    return [loads(c.kwargs["data"])["value"] for c in post.call_args_list]


def test_plugin_adafruitio_urls():
    """NotifyAdafruitIO() Apprise URLs."""
    AppriseURLTester(tests=apprise_url_tests).run_all()


@pytest.mark.parametrize(
    ("options", "expected"),
    [("", "Home: Ready"), ("?mode=severity", "success")],
)
def test_plugin_adafruitio_send(post, options, expected):
    """The request holds the value and the key."""
    app = Apprise()
    assert app.add(URL + options)
    assert app.notify(
        title="Home", body="Ready", notify_type=NotifyType.SUCCESS
    )

    assert post.call_count == 1
    url = urlparse(post.call_args.args[0])
    assert url.scheme == "https"
    assert url.hostname == "io.adafruit.com"
    assert url.path == "/api/v2/sample/feeds/home.it-alerts/data"
    assert post.call_args.kwargs["headers"]["X-AIO-Key"] == "aio_Demo123"
    assert values(post) == [expected]


def test_plugin_adafruitio_title_or_body(post):
    """The separator only appears between a title and a body."""
    obj = Apprise.instantiate(URL)
    assert obj.notify(body="Ready")
    assert obj.notify(body=" ", title="Home")
    assert values(post) == ["Ready", "Home"]


@pytest.mark.parametrize("level", list(NotifyType))
def test_plugin_adafruitio_severity(post, level):
    """Severity mode never writes the message text."""
    obj = Apprise.instantiate(URL + "?mode=severity")
    assert obj.notify(body="details", title="subject", notify_type=level)
    assert values(post) == [level.value]


def test_plugin_adafruitio_severity_split(post):
    """A long message writes its severity once to each feed."""
    obj = Apprise.instantiate(
        "adafruitio://sample:aio_Demo123@one/two?mode=severity&overflow=split"
    )
    assert obj.notify(body="details " * 1000, title="subject")
    assert values(post) == ["info", "info"]

    # A failure is still reported
    post.reset_mock()
    post.return_value.status_code = requests.codes.internal_server_error
    assert not obj.notify(body="details " * 1000, title="subject")
    assert post.call_count == 2


def test_plugin_adafruitio_mode(post):
    """A blank mode is the default and letter case is ignored."""
    assert Apprise.instantiate(URL + "?mode=").mode == AdafruitIOMode.TEXT
    assert (
        Apprise.instantiate(URL + "?mode=Severity").mode
        == AdafruitIOMode.SEVERITY
    )


@pytest.mark.parametrize(
    ("options", "paid", "wait"),
    [
        ("", False, 2.0),
        ("?paid=", False, 2.0),
        ("?paid=no", False, 2.0),
        ("?paid=yes", True, 1.0),
    ],
)
def test_plugin_adafruitio_paid(mocker, options, paid, wait):
    """A paid account waits less between requests."""
    # The test suite turns throttling off for every plugin; undo that here
    # so the real setting is read
    mocker.stopall()

    # The setting is kept after a url() round trip
    obj = Apprise.instantiate(URL + options)
    for entry in (obj, Apprise.instantiate(obj.url())):
        assert entry.paid is paid
        assert entry.request_rate_per_sec == wait


@pytest.mark.parametrize(
    ("paid", "expected"),
    [
        (None, False),
        (False, False),
        (True, True),
        ("no", False),
        ("0", False),
        ("yes", True),
    ],
)
def test_plugin_adafruitio_paid_text(paid, expected):
    """The paid option may also be given as text."""
    obj = NotifyAdafruitIO(
        user="sample", password="aio_Demo123", targets="feed", paid=paid
    )
    assert obj.paid is expected


def test_plugin_adafruitio_request_options(post):
    """The verify and redirect options reach the request."""
    for flag in (True, False):
        option = "yes" if flag else "no"
        obj = Apprise.instantiate(f"{URL}?verify={option}&redirect={option}")
        assert obj.notify(body="Ready")
        assert post.call_args.kwargs["verify"] is flag
        assert post.call_args.kwargs["allow_redirects"] is flag


def test_plugin_adafruitio_overflow(post):
    """Long text is only cut when asked to, and is measured in bytes."""
    body = "\u00e9 " * 1000

    # Relayed as is; a feed without history accepts 512KB
    assert Apprise.instantiate(URL).notify(body=body, title="Home")
    assert values(post) == [f"Home: {body}".rstrip()]

    # Shortened to fit
    post.reset_mock()
    obj = Apprise.instantiate(URL + "?overflow=truncate")
    assert obj.notify(body=body, title="Home")
    assert len(values(post)) == 1
    assert len(values(post)[0].encode("utf-8")) <= 1024

    # Sent in pieces
    post.reset_mock()
    obj = Apprise.instantiate(URL + "?overflow=split")
    assert obj.notify(body=body, title="Home")
    assert len(values(post)) > 1
    assert all(len(v.encode("utf-8")) <= 1024 for v in values(post))
    assert sum(v.count("\u00e9") for v in values(post)) == 1000


@pytest.mark.parametrize("overflow", ["split", "truncate"])
@pytest.mark.parametrize("char", ["a", "\u00e9", "\u65e5", "\U0001f600"])
def test_plugin_adafruitio_separator_fits(post, overflow, char):
    """The separator between the title and body counts toward the limit."""
    obj = Apprise.instantiate(f"{URL}?overflow={overflow}")
    for title_len in (1, 100, 248, 250, 300):
        for body_len in (772, 774, 776, 1022, 1024, 3000):
            assert obj.notify(title=char * title_len, body=char * body_len)

    assert max(len(v.encode("utf-8")) for v in values(post)) <= 1024


@pytest.mark.parametrize("overflow", ["split", "truncate"])
def test_plugin_adafruitio_body_only_limit(post, overflow):
    """A body without a title may use the whole limit."""
    obj = Apprise.instantiate(f"{URL}?overflow={overflow}")
    assert obj.notify(body="a" * 1024)
    assert values(post) == ["a" * 1024]

    # One more character no longer fits
    post.reset_mock()
    assert obj.notify(body="a" * 1025)
    expected = ["a" * 1024, "a"] if overflow == "split" else ["a" * 1024]
    assert values(post) == expected


def test_plugin_adafruitio_value_refused(post, caplog):
    """A refused value mentions that it may be too large."""
    post.return_value.status_code = requests.codes.unprocessable_entity
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.WARNING):
            assert not Apprise.instantiate(URL).notify(body="Ready")

    finally:
        logging.disable(logging.CRITICAL)

    assert "too large" in caplog.text


def test_plugin_adafruitio_to_feeds():
    """Feeds given with ?to= keep their order and are decoded once."""
    obj = Apprise.instantiate(URL + "?to=zeta,alpha,lab%252Eone")
    again = Apprise.instantiate(obj.url())
    for entry in (obj, again):
        assert entry.targets == ["home.it-alerts", "zeta", "alpha"]
        assert entry.invalid_targets == ["lab%2Eone"]


def test_plugin_adafruitio_repeated_feeds(post):
    """A feed listed more than once is written to once."""
    obj = Apprise.instantiate(
        "adafruitio://sample:aio_Demo123@one/two/one?to=two,three"
    )
    assert obj.targets == ["one", "two", "three"]
    assert len(obj) == 3
    assert obj.notify(body="Ready")
    assert post.call_count == 3

    # A Python list behaves the same way
    obj = NotifyAdafruitIO(
        user="sample", password="aio_Demo123", targets=["one", "one"]
    )
    assert obj.targets == ["one"]


def test_plugin_adafruitio_invalid_feeds_kept(post):
    """Refused feeds stay refused after a url() round trip."""
    obj = Apprise.instantiate(
        "adafruitio://sample:aio_Demo123@../good/a.b.c/bad%3Fkey"
    )
    again = Apprise.instantiate(obj.url())
    for entry in (obj, again):
        assert entry.targets == ["good"]
        assert entry.invalid_targets == ["..", "a.b.c", "bad?key"]

    # Only the valid feed is contacted
    assert again.notify(body="Ready")
    assert post.call_count == 1


def test_plugin_adafruitio_key_not_logged(post, caplog):
    """The key never appears in a warning or an error."""
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.WARNING):
            # A key that is refused
            with pytest.raises(AppriseImproperlyConfigured) as error:
                NotifyAdafruitIO(user="sample", password="aio Secret")
            assert "Secret" not in str(error.value)

            # A failure that repeats the key back
            post.side_effect = requests.Timeout("aio_Demo123")
            assert not Apprise.instantiate(URL).notify(body="Ready")

    finally:
        logging.disable(logging.CRITICAL)

    assert caplog.text
    assert "Secret" not in caplog.text
    assert "aio_Demo123" not in caplog.text
