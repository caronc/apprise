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
from datetime import datetime, timedelta, timezone
from json import dumps, loads
import logging
import os
from unittest import mock
from urllib.parse import urlparse

from helpers import AppriseURLTester
import pytest
import requests

from apprise import (
    Apprise,
    AppriseAttachment,
    AppriseConfig,
    NotifyFormat,
    NotifyType,
)
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.base import _delivery_memo, _delivery_tracker
from apprise.plugins.vikunja import NotifyVikunja, VikunjaMode

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# A Vikunja API token
TOKEN = "tk_0123456789abcdef"

# A task as Vikunja returns it once created
OK_TASK = dumps({"id": 77, "title": "x"}).encode("utf-8")

# Our Testing URLs
apprise_url_tests = (
    (
        "vikunja://",
        {
            # No API token
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "vikunjas://short/1",
        {
            # An API token that is too short
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "vikunja://%20@localhost/1",
        {
            # An invalid API token
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"vikunjas://{TOKEN}",
        {
            # Neither a project nor a task
            "instance": NotifyVikunja,
            "notify_response": False,
        },
    ),
    (
        f"vikunjas://{TOKEN}/%23",
        {
            # A # with no project name after it
            "instance": NotifyVikunja,
            "notify_response": False,
            "privacy_url": "vikunjas://t...f/%23",
        },
    ),
    (
        f"vikunjas://{TOKEN}/1?mode=invalid",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"vikunjas://{TOKEN}/1?mode=private",
        {
            # Our own server needs a token in front of its host
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"vikunjas://{TOKEN}@-invalid-/1",
        {
            # Our own server needs a valid host
            "instance": None,
        },
    ),
    (
        f"vikunja://{TOKEN}@localhost/1?priority=invalid",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"vikunja://{TOKEN}@localhost/1?due=soon",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"vikunja://{TOKEN}@localhost/1?remind=30s",
        {
            # Reminders less than a minute away never go off
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"vikunjas://{TOKEN}/#1",
        {
            # A project on Vikunja Cloud
            "instance": NotifyVikunja,
            "requests_response_text": OK_TASK,
            # Our expected url(privacy=True) startswith() response
            "privacy_url": "vikunjas://t...f/%231",
        },
    ),
    (
        f"vikunja://{TOKEN}/42",
        {
            # A task on Vikunja Cloud, always reached over https
            "instance": NotifyVikunja,
            "requests_response_text": OK_TASK,
            "privacy_url": "vikunjas://t...f/42",
        },
    ),
    (
        f"vikunjas://{TOKEN}@vikunja.example.com/1?mode=cloud",
        {
            # The host is not used by Vikunja Cloud
            "instance": NotifyVikunja,
            "requests_response_text": OK_TASK,
            "privacy_url": "vikunjas://t...f/1",
        },
    ),
    (
        f"vikunja://{TOKEN}@localhost:3456/%231/42",
        {
            # A project and a task on a server of our own
            "instance": NotifyVikunja,
            "requests_response_text": OK_TASK,
            "privacy_url": "vikunja://t...f@localhost:3456/%231/42",
        },
    ),
    (
        f"vikunja://{TOKEN}@localhost/%231?assignees=bob",
        {
            # The mocked user search finds nobody to assign
            "instance": NotifyVikunja,
            "requests_response_text": OK_TASK,
            "response": False,
        },
    ),
    (
        f"vikunjas://{TOKEN}@vikunja.example.com/%231"
        "?priority=urgent&due=2h&remind=1h,90&labels=alerts&color=no",
        {
            # Every option
            "instance": NotifyVikunja,
            "requests_response_text": OK_TASK,
            "privacy_url": "vikunjas://t...f@vikunja.example.com/%231",
        },
    ),
    (
        f"vikunjas://vikunja.example.com?token={TOKEN}&to=%231,42",
        {
            # Everything given as arguments
            "instance": NotifyVikunja,
            "requests_response_text": OK_TASK,
            "privacy_url": "vikunjas://t...f@vikunja.example.com/%231/42",
        },
    ),
    (
        f"vikunja://{TOKEN}@localhost/%231",
        {
            "instance": NotifyVikunja,
            # Throw a bizzare code forcing us to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        f"vikunja://{TOKEN}@localhost/42",
        {
            "instance": NotifyVikunja,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        f"vikunja://{TOKEN}@localhost/1",
        {
            "instance": NotifyVikunja,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def _mk_resp(content=OK_TASK, code=requests.codes.created):
    """Return a mocked Vikunja response."""
    r = mock.Mock()
    r.status_code = code
    r.content = content if isinstance(content, bytes) else dumps(content)
    return r


def _when(value):
    """Return the datetime a Vikunja UTC timestamp names."""
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=timezone.utc
    )


def _paths(mocked):
    """Return the API path of every call made to ``mocked``."""
    return [urlparse(c[0][0]).path for c in mocked.call_args_list]


def test_plugin_vikunja_urls():
    """Run the shared URL tests against Vikunja."""
    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_vikunja_options():
    """Options are checked, kept and written back to the URL."""
    obj = NotifyVikunja(
        token=TOKEN,
        host="localhost",
        targets=["#Home/Work", " 42 ", "Inbox"],
        priority=3,
        due=" 1 D ",
        remind=["90", " 2h "],
        labels="Server Alerts, [ops]",
        assignees=["@bob", "Jane Doe"],
        color="no",
    )
    assert obj.mode == VikunjaMode.PRIVATE
    assert obj.targets == [
        ("project", "Home/Work"),
        ("task", 42),
        ("project", "Inbox"),
    ]
    assert obj.priority == 3
    assert obj.due == "1d"
    assert obj.remind == ["90m", "2h"]
    assert obj.labels == ["Server Alerts", "[ops]"]
    assert obj.assignees == ["bob", "Jane Doe"]
    assert obj.color_by_type is False
    assert len(obj) == 3

    # A round trip keeps everything, including a slash in the project
    result = NotifyVikunja.parse_url(obj.url())
    obj2 = NotifyVikunja(**result)
    assert obj2.url() == obj.url()
    assert obj2.url_identifier == obj.url_identifier
    assert obj2.targets == obj.targets
    assert obj2.labels == obj.labels
    assert obj2.assignees == obj.assignees
    assert "/%23Home%2FWork/42/%23Inbox?" in obj.url()

    # Lists (even nested ones, as YAML can give) are read entry by entry
    listed = NotifyVikunja(token=TOKEN, targets=[["#A [x]; y", 42], "7,#B"])
    assert listed.targets == [
        ("project", "A [x]; y"),
        ("task", 42),
        ("task", 7),
        ("project", "B"),
    ]
    assert "priority=high" in obj.url()

    # Names, abbreviations and numbers all pick a priority
    for value, expected in (
        ("now", 5),
        ("DO NOW", 5),
        ("do-now", 5),
        ("Urgent", 4),
        ("u", 4),
        ("HIGH", 3),
        ("Medium", 2),
        ("low", 1),
        ("1", 1),
    ):
        assert (
            NotifyVikunja(token=TOKEN, targets="1", priority=value).priority
            == expected
        )

    # Blank options are the same as leaving them out
    obj = NotifyVikunja(
        token=TOKEN, targets="1", priority=" ", due="", color=None
    )
    assert obj.priority is None
    assert obj.due is None
    assert obj.color_by_type is True
    assert "priority=" not in obj.url()

    # Without any targets there is still one notification to count
    assert len(NotifyVikunja(token=TOKEN)) == 1

    # Bad values are refused
    for kwargs in (
        {"priority": "0"},
        {"priority": 6},
        {"due": "0"},
        {"due": "10000m"},
        {"due": "1y"},
        {"due": "inf"},
        {"remind": "59s"},
        {"remind": "1h,nope"},
        # A long run of spaces is turned down quickly
        {"due": "1" + " " * 100000 + "x"},
    ):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyVikunja(token=TOKEN, **dict({"targets": "1"}, **kwargs))

    # A token holding a space is refused
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyVikunja(token="tk_abc defghij", targets="1")


def test_plugin_vikunja_modes():
    """The mode follows the URL unless it is set."""
    # Without a host we use Vikunja Cloud
    obj = Apprise.instantiate(f"vikunja://{TOKEN}/Home")
    assert obj.mode == VikunjaMode.CLOUD
    assert obj.token == TOKEN
    assert not obj.host

    # A token in front of a host means our own server
    obj = Apprise.instantiate(f"vikunjas://{TOKEN}@localhost/Home")
    assert obj.mode == VikunjaMode.PRIVATE
    assert obj.host == "localhost"

    # Abbreviations work too
    obj = Apprise.instantiate(f"vikunjas://{TOKEN}@localhost/Home?mode=C")
    assert obj.mode == VikunjaMode.CLOUD

    # The same token on Vikunja Cloud and on our own server are
    # different connections
    cloud = NotifyVikunja(token=TOKEN, targets="1", mode="cloud")
    private = NotifyVikunja(token=TOKEN, targets="1", host="localhost")
    assert cloud.url_identifier != private.url_identifier

    # The port is part of our own server's identity
    assert (
        NotifyVikunja(
            token=TOKEN, targets="1", host="localhost", port=3456
        ).url_identifier
        != private.url_identifier
    )

    # Our targets are not part of the identity
    assert (
        NotifyVikunja(token=TOKEN, targets="#2", mode="cloud").url_identifier
        == cloud.url_identifier
    )

    # Our own server needs a host
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyVikunja(token=TOKEN, targets="1", mode="private")

    # An unknown mode is refused
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyVikunja(token=TOKEN, targets="1", mode="")


def test_plugin_vikunja_options_only():
    """A URL can be built from options alone, in a URL or in YAML."""
    for url, mode, host, port in (
        (f"vikunjas://?token={TOKEN}&to=%23Home,42", "cloud", None, None),
        (
            f"vikunjas://?token={TOKEN}&host=vikunja.example.com"
            "&port=3456&to=%23Home,42",
            "private",
            "vikunja.example.com",
            3456,
        ),
        (
            f"vikunjas://{TOKEN}?host=vikunja.example.com&to=%23Home,42",
            "private",
            "vikunja.example.com",
            None,
        ),
    ):
        obj = Apprise.instantiate(url)
        assert obj.token == TOKEN, url
        assert (obj.mode, obj.host or None, obj.port) == (mode, host, port)
        assert obj.targets == [("project", "Home"), ("task", 42)]

        # It is written back in the usual form
        assert Apprise.instantiate(obj.url()).url() == obj.url()

    # The same in YAML, with targets as a string or a list
    config = AppriseConfig()
    assert config.add_config(
        f"""
        urls:
          - vikunjas://:
              - token: {TOKEN}
                to: "#Home Chores, 42"
                assign: Jane Doe
          - vikunjas://:
              - token: {TOKEN}
                host: vikunja.example.com
                port: 3456
                to:
                  - "#Home"
                  - 42
        """,
        format="yaml",
    )
    cloud, private = config.services()
    assert cloud.mode == VikunjaMode.CLOUD
    assert cloud.targets == [("project", "Home Chores"), ("task", 42)]
    assert cloud.assignees == ["Jane Doe"]
    assert private.mode == VikunjaMode.PRIVATE
    assert (private.host, private.port) == ("vikunja.example.com", 3456)
    assert private.targets == [("project", "Home"), ("task", 42)]


def test_plugin_vikunja_targets():
    """A # marks a project and a number on its own is a task."""
    for path, expected in (
        ("#Home", [("project", "Home")]),
        ("%23Home%20Chores", [("project", "Home Chores")]),
        ("#34", [("project", "34")]),
        ("%2334", [("project", "34")]),
        ("34", [("task", 34)]),
        ("Home", [("project", "Home")]),
        ("%23Home%2FWork", [("project", "Home/Work")]),
        ("%23Home%20%5BWork%5D%3B%20x", [("project", "Home [Work]; x")]),
        ("034", [("project", "034")]),
        (
            "%23Home/42/Inbox/%235",
            [
                ("project", "Home"),
                ("task", 42),
                ("project", "Inbox"),
                ("project", "5"),
            ],
        ),
    ):
        obj = Apprise.instantiate(f"vikunjas://{TOKEN}@localhost/{path}")
        assert obj.targets == expected, path

        # A round trip keeps the same projects and tasks
        obj2 = Apprise.instantiate(obj.url())
        assert obj2.targets == expected, path

    # Targets can be given with ?to= as well, separated by commas
    obj = Apprise.instantiate(
        f"vikunjas://{TOKEN}@localhost/42?to=%23Home%20Chores,7,%23"
    )
    assert obj.targets == [
        ("task", 42),
        ("project", "Home Chores"),
        ("task", 7),
    ]
    assert obj.invalid_targets == ["#"]

    # An invalid target is kept, so it is not lost in a round trip
    assert "/42/%23Home%20Chores/7/%23?" in obj.url()
    assert Apprise.instantiate(obj.url()).invalid_targets == ["#"]

    # Spaces typed as they are work as well as %20
    obj = Apprise.instantiate(
        f"vikunjas://{TOKEN}@localhost/#Home Chores/42"
        "?assign=Jane Doe,@bob&labels=Server Alerts"
    )
    assert obj.targets == [("project", "Home Chores"), ("task", 42)]
    assert obj.assignees == ["Jane Doe", "bob"]
    assert obj.labels == ["Server Alerts"]

    # A project really named #Inbox survives a round trip
    obj = NotifyVikunja(token=TOKEN, host="localhost", targets="##Inbox")
    assert obj.targets == [("project", "#Inbox")]
    assert NotifyVikunja(**NotifyVikunja.parse_url(obj.url())).targets == [
        ("project", "#Inbox")
    ]


def test_plugin_vikunja_fields():
    """Each value of the URL is read into one field only."""
    obj = Apprise.instantiate(
        f"vikunjas://{TOKEN}@vikunja.example.com:8443/42/%23Home"
    )
    fields = obj.url_fields()
    assert fields["token"] == TOKEN
    assert fields["host"] == "vikunja.example.com"
    assert fields["targets"] == ["42", "#Home"]
    assert not fields.get("user")

    # Vikunja Cloud has no host of its own to show
    fields = Apprise.instantiate(f"vikunjas://{TOKEN}/%23Home").url_fields()
    assert fields["token"] == TOKEN
    assert fields["targets"] == ["#Home"]
    assert not fields.get("host")


@mock.patch("requests.put")
def test_plugin_vikunja_cloud(mock_put):
    """Vikunja Cloud is reached over https at its own address."""
    mock_put.return_value = _mk_resp()

    obj = Apprise.instantiate(f"vikunja://{TOKEN}/#5")
    assert obj.notify(body="b", title="t")

    url = urlparse(mock_put.call_args[0][0])
    assert url.scheme == "https"
    assert url.hostname == "app.vikunja.cloud"
    assert url.path == "/api/v1/projects/5/tasks"


@mock.patch("requests.put")
def test_plugin_vikunja_new_task(mock_put):
    """A project gets a new task carrying every option."""
    mock_put.return_value = _mk_resp()

    aobj = Apprise()
    assert aobj.add(
        f"vikunjas://{TOKEN}@vikunja.example.com/#5?due=1d&remind=30,2h"
    )

    before = datetime.now(timezone.utc).replace(microsecond=0)
    assert aobj.notify(
        title="Disk & <space>",
        body="The *disk* is _full_",
        body_format=NotifyFormat.TEXT,
        notify_type=NotifyType.FAILURE,
    )
    after = datetime.now(timezone.utc)

    assert mock_put.call_count == 1
    url = mock_put.call_args[0][0]
    assert urlparse(url).hostname == "vikunja.example.com"
    assert urlparse(url).path == "/api/v1/projects/5/tasks"

    headers = mock_put.call_args[1]["headers"]
    assert headers["Authorization"] == f"Bearer {TOKEN}"
    assert headers["Content-Type"] == "application/json"

    payload = loads(mock_put.call_args[1]["data"])

    # The title is plain text and the description is HTML
    assert payload["title"] == "Disk & <space>"
    assert payload["description"] == "The&nbsp;*disk*&nbsp;is&nbsp;_full_"

    # A failure is urgent and colored to match
    assert payload["priority"] == 4
    assert payload["hex_color"] == aobj[0].color(NotifyType.FAILURE)[1:]

    # The due date and reminders are measured from now
    due = _when(payload["due_date"])
    assert before + timedelta(days=1) <= due <= after + timedelta(days=1)
    reminders = [_when(x["reminder"]) for x in payload["reminders"]]
    assert len(reminders) == 2
    assert (
        before + timedelta(minutes=30)
        <= reminders[0]
        <= after + timedelta(minutes=30)
    )
    assert (
        before + timedelta(hours=2)
        <= reminders[1]
        <= after + timedelta(hours=2)
    )


@mock.patch("requests.put")
def test_plugin_vikunja_task_defaults(mock_put):
    """Priority and color follow the message type unless set."""
    mock_put.return_value = _mk_resp()

    obj = NotifyVikunja(token=TOKEN, host="localhost", targets="#1")
    for notify_type, priority in (
        (NotifyType.INFO, 1),
        (NotifyType.SUCCESS, 1),
        (NotifyType.WARNING, 3),
        (NotifyType.FAILURE, 4),
    ):
        mock_put.reset_mock()
        assert obj.send(body="b", title="t", notify_type=notify_type)
        payload = loads(mock_put.call_args[1]["data"])
        assert payload["priority"] == priority
        assert payload["hex_color"] == obj.color(notify_type)[1:]
        assert "due_date" not in payload
        assert "reminders" not in payload

    # A set priority wins, and color can be switched off
    obj = NotifyVikunja(
        token=TOKEN,
        host="localhost",
        targets="#1",
        priority="now",
        color=False,
    )
    mock_put.reset_mock()
    assert obj.send(body="b", title="t", notify_type=NotifyType.INFO)
    payload = loads(mock_put.call_args[1]["data"])
    assert payload["priority"] == 5
    assert "hex_color" not in payload


@mock.patch("requests.put")
def test_plugin_vikunja_task_title(mock_put):
    """A message without a title uses its first line as the task title."""
    mock_put.return_value = _mk_resp()

    aobj = Apprise()
    assert aobj.add(f"vikunja://{TOKEN}@localhost/#1")

    assert aobj.notify(
        body="\n  First line  \nSecond line", body_format=NotifyFormat.TEXT
    )
    payload = loads(mock_put.call_args[1]["data"])
    assert payload["title"] == "First line"
    assert "Second&nbsp;line" in payload["description"]

    # A body with no text at all falls back to our app description
    obj = NotifyVikunja(token=TOKEN, host="localhost", targets="#1")
    assert obj.send(body="<p></p>")
    payload = loads(mock_put.call_args[1]["data"])
    assert payload["title"] == obj.app_desc

    # A long first line is cut to fit
    assert obj.send(body="a" * 500)
    payload = loads(mock_put.call_args[1]["data"])
    assert payload["title"] == "a" * obj.title_maxlen

    # A created task must come back with its ID
    for content in (b"{}", b"[]", b"garbage"):
        mock_put.return_value = _mk_resp(content)
        assert obj.send(body="b") is False


@mock.patch("requests.get")
@mock.patch("requests.put")
def test_plugin_vikunja_task_comment(mock_put, mock_get):
    """A task gets a comment each time; task options are not used."""
    mock_put.return_value = _mk_resp({"id": 9})

    aobj = Apprise()
    assert aobj.add(
        f"vikunja://{TOKEN}@localhost/42?labels=ignored&assignees=ignored"
    )

    for _ in range(2):
        assert aobj.notify(
            title="A & <b>", body="**bold**", body_format=NotifyFormat.MARKDOWN
        )

    # The same task received both; no label or user was looked up
    assert mock_get.call_count == 0
    assert _paths(mock_put) == ["/api/v1/tasks/42/comments"] * 2

    payload = loads(mock_put.call_args[1]["data"])
    # The title is escaped and leads the HTML body
    assert payload["comment"].startswith(
        "<p><strong>A &amp; &lt;b&gt;</strong></p>"
    )
    assert "<strong>bold</strong>" in payload["comment"]

    # Without a title the comment is the body alone
    obj = NotifyVikunja(token=TOKEN, host="localhost", targets=42)
    assert obj.send(body="<p>hello</p>")
    payload = loads(mock_put.call_args[1]["data"])
    assert payload["comment"] == "<p>hello</p>"


@mock.patch("requests.put")
def test_plugin_vikunja_missing_task(mock_put):
    """A task that does not exist fails the send."""
    mock_put.return_value = _mk_resp(
        {"code": 4002, "message": "This task does not exist"},
        requests.codes.not_found,
    )

    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    obj = NotifyVikunja(token=TOKEN, host="localhost", targets="999")
    assert obj.send(body="b", attach=AppriseAttachment(path)) is False

    # Nothing was uploaded to the missing task
    assert _paths(mock_put) == ["/api/v1/tasks/999/comments"]


def test_plugin_vikunja_update_options():
    """The update mode can be abbreviated and is written back."""
    for value, expected in (
        (None, "comment"),
        (" ", "comment"),
        ("C", "comment"),
        ("a", "append"),
        ("Time", "timestamp"),
        ("r", "replace"),
    ):
        obj = NotifyVikunja(token=TOKEN, targets="42", update=value)
        assert obj.update == expected

        # Only a mode other than the default is written to the URL
        assert ("update=" in obj.url()) is (expected != "comment")
        assert Apprise.instantiate(obj.url()).update == expected

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyVikunja(token=TOKEN, targets="42", update="invalid")


@mock.patch("requests.get")
@mock.patch("requests.post")
@mock.patch("requests.put")
def test_plugin_vikunja_update_description(mock_put, mock_post, mock_get):
    """Append, timestamp and replace edit the task and keep the rest."""
    # The task as it is now; everything but what we change is sent back
    task = {
        "id": 42,
        "title": "Old title",
        "description": "Old text",
        "done": True,
        "priority": 3,
    }
    mock_get.return_value = _mk_resp(task, requests.codes.ok)
    mock_post.return_value = _mk_resp(task, requests.codes.ok)
    mock_put.return_value = _mk_resp()

    def saved():
        # The task we last saved
        assert _paths(mock_post)[-1] == "/api/v1/tasks/42"
        return loads(mock_post.call_args[1]["data"])

    # Plain text starts a paragraph of its own below what is there
    obj = NotifyVikunja(token=TOKEN, targets="42", update="append")
    assert obj.send(body="New text")
    assert _paths(mock_get) == ["/api/v1/tasks/42"]
    assert saved() == dict(task, description="Old text<p>New text</p>")

    # A title leads the message in bold; the task's title is left alone
    assert obj.send(body="<p>New text</p>", title="Disk & <full>")
    assert saved() == dict(
        task,
        description="Old text<p><strong>Disk &amp; &lt;full&gt;</strong>"
        "</p><p>New text</p>",
    )

    # The time goes above the message, in our timezone
    obj = NotifyVikunja(token=TOKEN, targets="42", update="timestamp")
    with mock.patch("apprise.plugins.vikunja.datetime") as mock_datetime:
        mock_datetime.now.return_value = datetime(2026, 12, 4, 10, 57, 5)
        assert obj.send(body="New text")

    mock_datetime.now.assert_called_once_with(obj.tzinfo)
    assert saved()["description"] == (
        "Old text<p><strong>2026-12-04 10:57:05:</strong></p><p>New text</p>"
    )

    # Replace swaps in the title and the description it was given
    obj = NotifyVikunja(token=TOKEN, targets="42", update="replace")
    assert obj.send(body="<p>New text</p>", title="New title")
    assert saved() == dict(
        task, title="New title", description="<p>New text</p>"
    )

    # Without a title (or a body) that part is kept
    assert obj.send(body="<p>New text</p>")
    assert saved()["title"] == "Old title"
    assert obj.send(body="", title="New title")
    assert saved()["description"] == "Old text"

    # A message with only attachments leaves the task as it is
    mock_get.reset_mock()
    mock_post.reset_mock()
    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    assert obj.send(body="", attach=AppriseAttachment(path))
    assert mock_get.call_count == 0
    assert mock_post.call_count == 0

    # A project still gets a new task of its own
    obj = NotifyVikunja(token=TOKEN, targets="#5", update="append")
    assert obj.send(body="b", title="t")
    assert _paths(mock_put)[-1] == "/api/v1/projects/5/tasks"
    assert mock_get.call_count == 0


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_vikunja_update_errors(mock_post, mock_get):
    """A task that can not be read or saved fails the send."""
    obj = NotifyVikunja(token=TOKEN, targets="42", update="append")
    mock_post.return_value = _mk_resp({}, requests.codes.ok)

    # The task does not exist, or the reply can not be used
    for response in (
        _mk_resp({"message": "This task does not exist"}, 404),
        _mk_resp([], requests.codes.ok),
    ):
        mock_get.return_value = response
        assert obj.send(body="b") is False

    assert mock_post.call_count == 0

    # The task is read, but saving it fails
    mock_get.return_value = _mk_resp({"id": 42}, requests.codes.ok)
    mock_post.return_value = _mk_resp({}, requests.codes.forbidden)
    assert obj.send(body="b") is False

    # A retry does not edit the task twice
    mock_post.return_value = _mk_resp({}, requests.codes.ok)
    mock_post.reset_mock()
    tracker_token = _delivery_tracker.set(set())
    memo_token = _delivery_memo.set({})
    try:
        assert obj.send(body="b") is True
        assert obj.send(body="b") is True

    finally:
        _delivery_tracker.reset(tracker_token)
        _delivery_memo.reset(memo_token)

    assert mock_post.call_count == 1


@mock.patch("requests.get")
@mock.patch("requests.put")
def test_plugin_vikunja_many_targets(mock_put, mock_get):
    """Every target is notified, and one failing does not stop the rest."""
    mock_put.return_value = _mk_resp()
    mock_get.return_value = _mk_resp(
        [{"id": 11, "title": "Home"}], requests.codes.ok
    )

    obj = Apprise.instantiate(f"vikunjas://{TOKEN}@localhost/#Home/42/#5")
    assert len(obj) == 3
    assert obj.send(body="b", title="t")
    assert _paths(mock_put) == [
        "/api/v1/projects/11/tasks",
        "/api/v1/tasks/42/comments",
        "/api/v1/projects/5/tasks",
    ]

    # The task comment fails, yet the projects still get their tasks
    mock_put.reset_mock()
    mock_put.side_effect = lambda url, *args, **kwargs: (
        _mk_resp({}, requests.codes.not_found)
        if url.endswith("/comments")
        else _mk_resp()
    )
    assert obj.send(body="b", title="t") is False
    assert mock_put.call_count == 3


@mock.patch("requests.put")
def test_plugin_vikunja_many_targets_retry(mock_put):
    """A retry only notifies the targets that did not get the message."""
    attempts = {"comment": 0}

    def put(url, *args, **kwargs):
        # The comment fails the first time only
        if url.endswith("/comments"):
            attempts["comment"] += 1
            if attempts["comment"] == 1:
                return _mk_resp({}, requests.codes.internal_server_error)

        return _mk_resp()

    mock_put.side_effect = put
    obj = NotifyVikunja(token=TOKEN, host="localhost", targets=["#5", "42"])

    tracker_token = _delivery_tracker.set(set())
    memo_token = _delivery_memo.set({})
    try:
        assert obj.send(body="b", title="t") is False
        assert obj.send(body="b", title="t") is True

    finally:
        _delivery_tracker.reset(tracker_token)
        _delivery_memo.reset(memo_token)

    # One task was created; the comment was tried twice
    assert _paths(mock_put) == [
        "/api/v1/projects/5/tasks",
        "/api/v1/tasks/42/comments",
        "/api/v1/tasks/42/comments",
    ]


def test_plugin_vikunja_no_targets():
    """Nothing is sent without a project or task."""
    obj = NotifyVikunja(token=TOKEN, targets="#")
    assert obj.targets == []
    assert obj.send(body="b") is False


@mock.patch("requests.get")
@mock.patch("requests.put")
def test_plugin_vikunja_project_name(mock_put, mock_get):
    """A project is found by its name or identifier and cached."""
    mock_put.return_value = _mk_resp()

    # The search also returns projects that only contain our name
    mock_get.return_value = _mk_resp(
        [
            {"id": 10, "title": "Home Chores Old", "identifier": "HCO"},
            "garbage",
            {"id": 11, "title": "HOME CHORES", "identifier": None},
            {"id": 12, "title": "Other", "identifier": "home chores"},
        ],
        requests.codes.ok,
    )

    obj = Apprise.instantiate(f"vikunjas://{TOKEN}/%23home%20chores")
    assert obj.send(body="b", title="t")

    # The title wins over the identifier, ignoring case
    assert mock_get.call_count == 1
    assert mock_get.call_args[1]["params"] == {"s": "home chores"}
    assert _paths(mock_get) == ["/api/v1/projects"]
    assert _paths(mock_put) == ["/api/v1/projects/11/tasks"]

    # The project ID is cached, so the next send does not search again
    mock_get.reset_mock()
    assert obj.send(body="b", title="t")
    assert mock_get.call_count == 0

    # The short project identifier works too
    obj = NotifyVikunja(token=TOKEN, targets="#hco")
    assert obj.send(body="b", title="t")
    assert urlparse(mock_put.call_args[0][0]).path == (
        "/api/v1/projects/10/tasks"
    )

    # A project ID is used as it is, without a search
    mock_get.reset_mock()
    obj = NotifyVikunja(token=TOKEN, targets="#5")
    assert obj.send(body="b", title="t")
    assert mock_get.call_count == 0
    assert urlparse(mock_put.call_args[0][0]).path == (
        "/api/v1/projects/5/tasks"
    )


@mock.patch("requests.get")
@mock.patch("requests.put")
def test_plugin_vikunja_project_errors(mock_put, mock_get):
    """A project that can not be found fails the send."""
    obj = NotifyVikunja(token=TOKEN, targets="#Missing")

    # The search fails
    mock_get.return_value = _mk_resp({}, requests.codes.forbidden)
    assert obj.send(body="b", title="t") is False

    # Nothing matches our name
    for content in ([{"id": 3, "title": "Missing Things"}], {}):
        mock_get.return_value = _mk_resp(content, requests.codes.ok)
        assert obj.send(body="b", title="t") is False

    assert mock_put.call_count == 0

    # The project is found, but was deleted before the task was made
    mock_get.return_value = _mk_resp(
        [{"id": 3, "title": "missing"}], requests.codes.ok
    )
    mock_put.return_value = _mk_resp({}, requests.codes.not_found)
    assert obj.send(body="b", title="t") is False

    # So it is searched for again next time
    mock_get.reset_mock()
    mock_put.return_value = _mk_resp()
    assert obj.send(body="b", title="t")
    assert mock_get.call_count == 1


@mock.patch("requests.get")
@mock.patch("requests.post")
@mock.patch("requests.put")
def test_plugin_vikunja_refused_lookup(mock_put, mock_post, mock_get):
    """A token that may not look things up is not asked again for a while,
    and only the debug log mentions it."""
    mock_put.return_value = _mk_resp()
    mock_post.return_value = _mk_resp({"assignees": []})

    # Vikunja answers 401 when the token lacks the permission
    mock_get.return_value = _mk_resp(
        {"message": "Unauthorized"}, requests.codes.unauthorized
    )

    obj = NotifyVikunja(token=TOKEN, targets="#Home")
    with mock.patch.object(obj.logger, "warning") as warning:
        # A project name can not be turned into its ID
        assert obj.send(body="b", title="t") is False
        assert obj.store.get("project_denied") is True

        # The refusal is remembered, so the next send does not ask again
        assert obj.send(body="b", title="t") is False

    assert mock_get.call_count == 1
    assert mock_put.call_count == 0
    assert not warning.called

    # A project ID needs no lookup.  Labels and users that can not be
    # looked up are left off, but a user ID is passed on as it is.
    obj = NotifyVikunja(
        token=TOKEN,
        targets="#5",
        labels="alerts",
        assignees="jane,jane@example.com,12",
    )
    mock_get.reset_mock()
    with mock.patch.object(obj.logger, "warning") as warning:
        assert obj.send(body="b", title="t")
        assert obj.send(body="b", title="t")

    assert not warning.called

    # Each kind of lookup was refused once, then remembered on its own
    assert _paths(mock_get) == [
        "/api/v1/labels",
        "/api/v1/projects/5/projectusers",
    ]
    assert obj.store.get("label_denied") is True
    assert obj.store.get("user_denied") is True

    # Both tasks were made and given only the user ID
    assert _paths(mock_put) == ["/api/v1/projects/5/tasks"] * 2
    assert _paths(mock_post) == ["/api/v1/tasks/77/assignees/bulk"] * 2
    assert loads(mock_post.call_args[1]["data"]) == {"assignees": [{"id": 12}]}

    # The refusal is kept for as long as any other lookup
    obj.store.clear("label_denied")
    with mock.patch.object(obj.store, "set") as store_set:
        obj.send(body="b", title="t")

    assert store_set.call_args[1]["expires"] == 60 * 60 * 6


@mock.patch("requests.put")
def test_plugin_vikunja_error_message(mock_put):
    """Vikunja's own error message is used when it gives one."""
    obj = NotifyVikunja(token=TOKEN, host="localhost", targets="#1")

    for content in (
        {"code": 4001, "message": "The task title cannot be empty."},
        {"message": ""},
        [],
        b"not json",
    ):
        mock_put.return_value = _mk_resp(content, requests.codes.bad_request)
        with mock.patch.object(obj.logger, "warning") as warning:
            assert obj.send(body="b") is False

        if isinstance(content, dict) and content["message"]:
            assert content["message"] in warning.call_args_list[0][0]


@mock.patch("requests.get")
@mock.patch("requests.post")
@mock.patch("requests.put")
def test_plugin_vikunja_labels(mock_put, mock_post, mock_get):
    """Labels are found by name, created when missing and cached."""

    def put(url, *args, **kwargs):
        # A new label or a new task
        return (
            _mk_resp({"id": 30, "title": "new"})
            if urlparse(url).path == "/api/v1/labels"
            else _mk_resp()
        )

    mock_put.side_effect = put
    mock_post.return_value = _mk_resp({"labels": []})

    # The search also returns labels that only contain our name
    mock_get.return_value = _mk_resp(
        [
            {"id": 10, "title": "Alerts-old"},
            "garbage",
            {"id": 11, "title": "ALERTS"},
        ],
        requests.codes.ok,
    )

    obj = NotifyVikunja(
        token=TOKEN, host="localhost", targets="#1", labels="alerts"
    )
    assert obj.send(body="b", title="t")

    # One search, then one task and one label update
    assert mock_get.call_count == 1
    assert mock_get.call_args[1]["params"] == {"s": "alerts"}
    assert mock_put.call_count == 1
    assert _paths(mock_post) == ["/api/v1/tasks/77/labels/bulk"]
    assert loads(mock_post.call_args[1]["data"]) == {"labels": [{"id": 11}]}

    # The label ID is cached, so the next send does not search again
    mock_get.reset_mock()
    assert obj.send(body="b", title="t")
    assert mock_get.call_count == 0

    # A label that does not exist yet is created
    mock_get.return_value = _mk_resp([], requests.codes.ok)
    mock_put.reset_mock()
    mock_post.reset_mock()
    obj = NotifyVikunja(
        token=TOKEN, host="localhost", targets="#1", labels="new"
    )
    assert obj.send(body="b", title="t")
    assert loads(mock_put.call_args_list[0][1]["data"]) == {"title": "new"}
    assert loads(mock_post.call_args[1]["data"]) == {"labels": [{"id": 30}]}


@mock.patch("requests.get")
@mock.patch("requests.post")
@mock.patch("requests.put")
def test_plugin_vikunja_label_errors(mock_put, mock_post, mock_get):
    """A label that can not be made or added fails the send."""
    obj = NotifyVikunja(
        token=TOKEN, host="localhost", targets="#1", labels="alerts"
    )

    # The search fails, so the task is made without the label
    mock_get.return_value = _mk_resp({}, requests.codes.forbidden)
    mock_put.return_value = _mk_resp()
    assert obj.send(body="b", title="t")
    assert mock_put.call_count == 1
    assert mock_post.call_count == 0

    # A refusal other than 401 is not remembered
    assert obj.store.get("label_denied") is None

    # The label is missing and can not be created
    mock_get.return_value = _mk_resp({}, requests.codes.ok)
    for response in (
        _mk_resp({}, requests.codes.forbidden),
        _mk_resp([], requests.codes.created),
    ):
        mock_put.reset_mock()
        mock_put.return_value = response
        assert obj.send(body="b", title="t") is False
        assert mock_put.call_count == 1

    # The label is found, but adding it to the task fails
    mock_get.return_value = _mk_resp(
        [{"id": 11, "title": "alerts"}], requests.codes.ok
    )
    mock_put.return_value = _mk_resp()
    mock_post.return_value = _mk_resp({}, requests.codes.bad_request)
    assert obj.send(body="b", title="t") is False

    # The label may have been deleted, so it is searched for again
    mock_get.reset_mock()
    mock_post.return_value = _mk_resp({"labels": []})
    assert obj.send(body="b", title="t")
    assert mock_get.call_count == 1


@mock.patch("requests.get")
@mock.patch("requests.post")
@mock.patch("requests.put")
def test_plugin_vikunja_retry(mock_put, mock_post, mock_get):
    """A retry finishes the task it created instead of making another."""
    # One entry that matches both the label and the user searches
    mock_get.return_value = _mk_resp(
        [{"id": 11, "title": "alerts", "username": "bob"}], requests.codes.ok
    )
    mock_put.return_value = _mk_resp()
    mock_post.side_effect = (
        _mk_resp({"labels": []}),
        _mk_resp({}, requests.codes.internal_server_error),
        _mk_resp({"assignees": []}),
    )

    obj = NotifyVikunja(
        token=TOKEN,
        host="localhost",
        targets="#1",
        labels="alerts",
        assignees="bob",
    )

    # Retries turn on delivery marks and remembered values together
    tracker_token = _delivery_tracker.set(set())
    memo_token = _delivery_memo.set({})
    try:
        # The task is created and labelled, but not assigned
        assert obj.send(body="b", title="t") is False

        # The retry only assigns it
        assert obj.send(body="b", title="t") is True

        # Nothing is left to do on a third attempt
        assert obj.send(body="b", title="t") is True

    finally:
        _delivery_tracker.reset(tracker_token)
        _delivery_memo.reset(memo_token)

    # One task was made and labelled once; assigning was tried twice
    assert mock_put.call_count == 1
    assert _paths(mock_post) == [
        "/api/v1/tasks/77/labels/bulk",
        "/api/v1/tasks/77/assignees/bulk",
        "/api/v1/tasks/77/assignees/bulk",
    ]


@mock.patch("requests.get")
@mock.patch("requests.post")
@mock.patch("requests.put")
def test_plugin_vikunja_assignees(mock_put, mock_post, mock_get):
    """Assignees are matched by username, full name or email, and the
    project's users are listed once and cached."""

    def get(url, *args, **kwargs):
        if kwargs.get("params"):
            # Searching for an email shows it only when it matched exactly
            return _mk_resp(
                [
                    {"id": 9, "username": "kimberly", "email": ""},
                    {"id": 8, "username": "kim", "email": "Kim@Example.com"},
                ],
                requests.codes.ok,
            )

        # Everyone who can see the project, with their emails hidden
        return _mk_resp(
            [
                {"id": 5, "username": "alicex", "name": "Alice", "email": ""},
                "garbage",
                {"id": 6, "username": "ALICE", "name": None},
                {"id": 7, "username": "jdoe", "name": "Jane Doe"},
            ],
            requests.codes.ok,
        )

    mock_get.side_effect = get
    mock_put.return_value = _mk_resp()
    mock_post.return_value = _mk_resp({"assignees": []})

    # ?assign= is a short form of ?assignees=
    obj = Apprise.instantiate(
        f"vikunjas://{TOKEN}@localhost/#1"
        "?assignees=kim@example.com,42&assign=@alice,jane%20doe"
    )
    assert obj.assignees == ["kim@example.com", "42", "alice", "jane doe"]

    # Everyone is written back as ?assignees=, full names intact
    assert "assign=" not in obj.url()
    assert Apprise.instantiate(obj.url()).assignees == obj.assignees
    assert obj.send(body="b", title="t")

    # The project's users were listed once, and the email searched alone
    assert _paths(mock_get) == ["/api/v1/projects/1/projectusers"] * 2
    assert mock_get.call_args_list[0][1]["params"] is None
    assert mock_get.call_args_list[1][1]["params"] == {"s": "kim@example.com"}

    # The username wins over the full name, ignoring case, and a number
    # nobody goes by is passed on as a user ID
    assert _paths(mock_post) == ["/api/v1/tasks/77/assignees/bulk"]
    assert loads(mock_post.call_args[1]["data"]) == {
        "assignees": [{"id": 8}, {"id": 42}, {"id": 6}, {"id": 7}]
    }

    # Everything is cached, so the next send does not look anyone up
    mock_get.reset_mock()
    assert obj.send(body="b", title="t")
    assert mock_get.call_count == 0


@mock.patch("requests.get")
@mock.patch("requests.post")
@mock.patch("requests.put")
def test_plugin_vikunja_assignee_errors(mock_put, mock_post, mock_get):
    """A user that is not found or can not be assigned fails the send."""
    obj = NotifyVikunja(
        token=TOKEN, host="localhost", targets="#1", assignees="bob"
    )
    mock_put.return_value = _mk_resp()

    # The list can not be fetched, so bob is left off the new task
    mock_get.return_value = _mk_resp({}, requests.codes.forbidden)
    assert obj.send(body="b", title="t")
    assert mock_put.call_count == 1
    assert mock_post.call_count == 0

    # Nobody called bob can see the project, so no task is created
    mock_put.reset_mock()
    mock_get.return_value = _mk_resp(
        [{"id": 3, "username": "bobby"}], requests.codes.ok
    )
    assert obj.send(body="b", title="t") is False
    assert mock_put.call_count == 0

    # bob was just given access; the list is fetched again and bob is
    # found, but the assignment fails
    mock_get.reset_mock()
    mock_get.return_value = _mk_resp(
        [{"id": 3, "username": "bob"}], requests.codes.ok
    )
    mock_post.return_value = _mk_resp({}, requests.codes.forbidden)
    assert obj.send(body="b", title="t") is False
    assert mock_get.call_count == 1

    # Access may have been lost, so the list is fetched again
    mock_get.reset_mock()
    mock_post.return_value = _mk_resp({"assignees": []})
    assert obj.send(body="b", title="t")
    assert mock_get.call_count == 1

    # An email nobody has, or that is not shown, is not found either
    obj = NotifyVikunja(
        token=TOKEN, host="localhost", targets="#1", assignees="b@example.com"
    )
    mock_get.return_value = _mk_resp(
        [{"id": 3, "username": "bob", "email": ""}], requests.codes.ok
    )
    assert obj.send(body="b", title="t") is False


@mock.patch("requests.put")
def test_plugin_vikunja_attachments(mock_put):
    """Each attachment is uploaded to the task it belongs to."""
    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    attach = AppriseAttachment([path, path])

    mock_put.side_effect = lambda url, *args, **kwargs: (
        _mk_resp({"errors": None, "success": [{"id": 1}]}, requests.codes.ok)
        if url.endswith("/attachments")
        else _mk_resp()
    )

    # A new task and an existing one
    obj = NotifyVikunja(token=TOKEN, host="localhost", targets=["#1", "42"])
    assert obj.send(body="b", title="t", attach=attach)

    assert _paths(mock_put) == [
        "/api/v1/projects/1/tasks",
        "/api/v1/tasks/77/attachments",
        "/api/v1/tasks/77/attachments",
        "/api/v1/tasks/42/comments",
        "/api/v1/tasks/42/attachments",
        "/api/v1/tasks/42/attachments",
    ]

    # Files are sent as a multipart upload
    kwargs = mock_put.call_args[1]
    assert kwargs["data"] is None
    assert "Content-Type" not in kwargs["headers"]
    name, handle, mimetype = kwargs["files"]["files"]
    assert name == "apprise-test.gif"
    assert mimetype == "image/gif"
    assert handle.closed

    # An attachment without a name still gets one
    mock_put.reset_mock()
    with mock.patch(
        "apprise.attachment.base.AttachBase.name",
        new_callable=mock.PropertyMock,
        return_value=None,
    ):
        assert obj.send(body="b", attach=AppriseAttachment(path))

    assert mock_put.call_args[1]["files"]["files"][0] == "file001.dat"

    # A message with only attachments uploads them without a comment,
    # since Vikunja refuses an empty one
    mock_put.reset_mock()
    obj = NotifyVikunja(token=TOKEN, host="localhost", targets="42")
    assert obj.send(body="", attach=AppriseAttachment(path))
    assert _paths(mock_put) == ["/api/v1/tasks/42/attachments"]


@mock.patch("requests.put")
def test_plugin_vikunja_attachment_errors(mock_put):
    """A file that can not be read or is refused fails the send."""
    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    attach = AppriseAttachment(path)
    obj = NotifyVikunja(token=TOKEN, host="localhost", targets="42")

    def uploads():
        # Every upload request that was made
        return [
            c
            for c in mock_put.call_args_list
            if c[0][0].endswith("/attachments")
        ]

    mock_put.return_value = _mk_resp({"id": 1})

    # The file can not be accessed
    with mock.patch("os.path.isfile", return_value=False):
        assert obj.send(body="b", attach=attach) is False

    # The file can not be opened
    with mock.patch("builtins.open", side_effect=OSError):
        assert obj.send(body="b", attach=attach) is False

    assert not uploads()

    # Vikunja refuses the upload outright
    for code in (requests.codes.forbidden, 999):
        mock_put.return_value = _mk_resp({}, code)
        assert obj.send(body="b", attach=attach) is False

    # Vikunja answers 200 but lists the file as refused
    for errors in (
        [{"code": 4002, "message": "The file is too big."}],
        ["The file is too big."],
    ):
        mock_put.return_value = _mk_resp(
            {"errors": errors, "success": None}, requests.codes.ok
        )
        assert obj.send(body="b", attach=attach) is False

    # The connection fails
    mock_put.side_effect = requests.RequestException("boom")
    assert obj.send(body="b", attach=attach) is False


@mock.patch("requests.put")
def test_plugin_vikunja_attachment_retry(mock_put):
    """A retry only uploads the files that did not make it."""
    gif = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    png = os.path.join(TEST_VAR_DIR, "apprise-test.png")
    attach = AppriseAttachment([gif, png])

    responses = {"png": 0}

    def put(url, *args, **kwargs):
        # The png upload fails the first time only
        files = kwargs.get("files")
        if files and files["files"][0].endswith(".png"):
            responses["png"] += 1
            if responses["png"] == 1:
                return _mk_resp({}, requests.codes.internal_server_error)

        return _mk_resp({"id": 1})

    mock_put.side_effect = put
    obj = NotifyVikunja(token=TOKEN, host="localhost", targets="42")

    tracker_token = _delivery_tracker.set(set())
    memo_token = _delivery_memo.set({})
    try:
        assert obj.send(body="b", attach=attach) is False
        assert obj.send(body="b", attach=attach) is True

    finally:
        _delivery_tracker.reset(tracker_token)
        _delivery_memo.reset(memo_token)

    # One comment, one gif and two tries at the png
    names = [
        c[1]["files"]["files"][0] if c[1].get("files") else "comment"
        for c in mock_put.call_args_list
    ]
    assert names == [
        "comment",
        "apprise-test.gif",
        "apprise-test.png",
        "apprise-test.png",
    ]


def test_plugin_vikunja_throttle_by_mode(mocker):
    """Vikunja Cloud is paced while our own server is not."""
    # The test suite turns throttling off for every plugin; undo that here
    # so the real setting is read
    mocker.stopall()

    # Vikunja Cloud waits between requests
    obj = Apprise.instantiate(f"vikunjas://{TOKEN}/1")
    assert obj.request_rate_per_sec == 0.6

    # Our own server does not
    obj = Apprise.instantiate(f"vikunjas://{TOKEN}@localhost/1")
    assert obj.request_rate_per_sec == 0.0
