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
from json import dumps, loads
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, NotifyFormat
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.taskade import NotifyTaskade

logging.disable(logging.CRITICAL)

# A made up personal access token; never a real one
TOKEN = "tskdp_" + "a1B2c3D4" * 4

# What Taskade answers when it created a task
TASK_CREATED = {"ok": True, "item": [{"id": "task-1", "text": "Title"}]}

# What Taskade answers when it set a note
NOTE_SET = {"ok": True, "item": {"type": "text/plain", "value": "Body"}}

# Our Testing URLs
apprise_url_tests = (
    (
        "taskade://",
        {
            # No token specified
            "instance": TypeError,
        },
    ),
    (
        "taskade://:@/",
        {
            "instance": TypeError,
        },
    ),
    (
        # A token that is too short
        "taskade://abc/project1",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        # No project; nowhere to send to
        f"taskade://{TOKEN}",
        {
            "instance": NotifyTaskade,
            "notify_response": False,
        },
    ),
    (
        # An invalid project only
        f"taskade://{TOKEN}/bad%21id",
        {
            "instance": NotifyTaskade,
            "notify_response": False,
        },
    ),
    (
        f"taskade://{TOKEN}/project1",
        {
            "instance": NotifyTaskade,
            "requests_response_text": TASK_CREATED,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "taskade://t...4/project1/",
        },
    ),
    (
        # Several projects, one of them from ?to=
        f"taskade://{TOKEN}/project1/project2?to=project3",
        {
            "instance": NotifyTaskade,
            "requests_response_text": TASK_CREATED,
            "privacy_url": "taskade://t...4/project1/project2/project3/",
        },
    ),
    (
        # Our token provided as a query argument
        f"taskade://project1?token={TOKEN}",
        {
            "instance": NotifyTaskade,
            "requests_response_text": TASK_CREATED,
            "privacy_url": "taskade://t...4/project1/",
        },
    ),
    (
        # Our token and project both provided as query arguments
        f"taskade://?token={TOKEN}&to=project1",
        {
            "instance": NotifyTaskade,
            "requests_response_text": TASK_CREATED,
            "privacy_url": "taskade://t...4/project1/",
        },
    ),
    (
        f"taskade://{TOKEN}/project1",
        {
            "instance": NotifyTaskade,
            # A success without the new task in it
            "requests_response_text": {"ok": True},
            "notify_response": False,
        },
    ),
    (
        f"taskade://{TOKEN}/project1",
        {
            "instance": NotifyTaskade,
            # A success that is not JSON
            "requests_response_text": "<html/>",
            "notify_response": False,
        },
    ),
    (
        f"taskade://{TOKEN}/project1",
        {
            "instance": NotifyTaskade,
            # Throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        f"taskade://{TOKEN}/project1",
        {
            "instance": NotifyTaskade,
            # Taskade explains what went wrong
            "response": False,
            "requests_response_code": requests.codes.not_found,
            "requests_response_text": {
                "ok": False,
                "code": "NOT_FOUND",
                "message": "Not Found",
                "statusMessage": "Not Found",
            },
        },
    ),
    (
        f"taskade://{TOKEN}/project1",
        {
            "instance": NotifyTaskade,
            # Too many requests
            "response": False,
            "requests_response_code": requests.codes.too_many_requests,
        },
    ),
    (
        f"taskade://{TOKEN}/project1",
        {
            "instance": NotifyTaskade,
            # Throws a series of i/o exceptions with this flag set and tests
            # that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_taskade_urls():
    """NotifyTaskade() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def _response(status_code, content):
    """Return a mocked requests response."""
    response = mock.Mock()
    response.status_code = status_code
    response.content = dumps(content).encode("utf-8")
    return response


@mock.patch("requests.put")
@mock.patch("requests.post")
def test_plugin_taskade_send(mock_post, mock_put):
    """NotifyTaskade() turns a notification into a task and its note."""

    mock_post.return_value = _response(requests.codes.ok, TASK_CREATED)
    mock_put.return_value = _response(requests.codes.ok, NOTE_SET)

    obj = Apprise.instantiate(f"taskade://{TOKEN}/project1")
    assert isinstance(obj, NotifyTaskade)
    assert len(obj) == 1

    # The title is the task and the body is its note; a note is one line
    assert obj.notify(title="Backup failed", body="Disk full.\n\nOn nas.")

    assert mock_post.call_count == 1
    url = mock_post.call_args[0][0]
    assert url == "https://www.taskade.com/api/v1/projects/project1/tasks/"
    headers = mock_post.call_args[1]["headers"]
    assert headers["Authorization"] == f"Bearer {TOKEN}"
    assert loads(mock_post.call_args[1]["data"]) == {
        "tasks": [
            {
                "contentType": "text/plain",
                "content": "Backup failed",
                "placement": "beforeend",
            }
        ]
    }

    assert mock_put.call_count == 1
    url = mock_put.call_args[0][0]
    assert url == (
        "https://www.taskade.com/api/v1/projects/project1/tasks/task-1/note"
    )
    assert loads(mock_put.call_args[1]["data"]) == {
        "type": "text/plain",
        "value": "Disk full. On nas.",
    }

    # Without a title, the first line of the body is the task
    mock_post.reset_mock()
    mock_put.reset_mock()
    assert obj.notify(body="Backup failed\nDisk full.\nOn nas.")
    assert (
        loads(mock_post.call_args[1]["data"])["tasks"][0]["content"]
        == "Backup failed"
    )
    assert loads(mock_put.call_args[1]["data"])["value"] == (
        "Disk full. On nas."
    )

    # A message of one line needs no note
    mock_post.reset_mock()
    mock_put.reset_mock()
    assert obj.notify(body="Backup failed")
    assert mock_post.call_count == 1
    assert mock_put.call_count == 0

    # The same goes for a title without a body
    mock_post.reset_mock()
    assert obj.send(body="", title="Backup failed")
    assert mock_post.call_count == 1
    assert mock_put.call_count == 0

    # A task is kept to the length Taskade allows; the rest of it starts
    # the note
    mock_post.reset_mock()
    mock_put.reset_mock()
    assert obj.send(body="", title="a" * 2001 + "bc")
    content = loads(mock_post.call_args[1]["data"])["tasks"][0]["content"]
    assert content == "a" * NotifyTaskade.title_maxlen
    assert loads(mock_put.call_args[1]["data"])["value"] == "abc"

    # The same goes for the first line of a body without a title
    mock_post.reset_mock()
    mock_put.reset_mock()
    assert obj.send(body="b" * 2001 + "cd\nNext line.")
    content = loads(mock_post.call_args[1]["data"])["tasks"][0]["content"]
    assert content == "b" * NotifyTaskade.title_maxlen
    assert loads(mock_put.call_args[1]["data"])["value"] == "bcd Next line."

    # Nothing to write
    mock_post.reset_mock()
    assert obj.send(body=" \n ", title="") is False
    assert mock_post.call_count == 0


@mock.patch("requests.put")
@mock.patch("requests.post")
def test_plugin_taskade_formats(mock_post, mock_put):
    """NotifyTaskade() sends Markdown as Markdown and the rest as text."""

    mock_post.return_value = _response(requests.codes.ok, TASK_CREATED)
    mock_put.return_value = _response(requests.codes.ok, NOTE_SET)

    def sent(url, **kwargs):
        """Notify through url; return the task and the note sent."""
        mock_post.reset_mock()
        mock_put.reset_mock()
        aobj = Apprise()
        assert aobj.add(url)
        assert aobj.notify(**kwargs)
        task = loads(mock_post.call_args[1]["data"])["tasks"][0]
        note = loads(mock_put.call_args[1]["data"])
        return task, note

    url = f"taskade://{TOKEN}/project1"

    # Markdown keeps its inline styles, and a heading becomes bold so it
    # can not turn the whole joined note into a heading
    task, note = sent(
        url,
        title="A & <b>",
        body="# Disk full\nRun *cleanup* on `nas`.",
        body_format=NotifyFormat.MARKDOWN,
    )
    # The title is plain text, so it is sent as it was written
    assert task == {
        "contentType": "text/plain",
        "content": "A & <b>",
        "placement": "beforeend",
    }
    assert note == {
        "type": "text/markdown",
        "value": "**Disk full** Run *cleanup* on `nas`.",
    }

    # Without a title, the first line of Markdown is a Markdown task
    task, note = sent(
        url,
        body="## Disk full\nRun *cleanup*.",
        body_format=NotifyFormat.MARKDOWN,
    )
    assert task["contentType"] == "text/markdown"
    assert task["content"] == "**Disk full**"
    assert note == {"type": "text/markdown", "value": "Run *cleanup*."}

    # Text stays text, with its characters untouched
    task, note = sent(
        url,
        title="Title",
        body="_a_ . ! * # <b>",
        body_format=NotifyFormat.TEXT,
    )
    assert task["contentType"] == "text/plain"
    assert note == {"type": "text/plain", "value": "_a_ . ! * # <b>"}

    # HTML is not a Taskade format, so it becomes plain text
    task, note = sent(
        url,
        title="Title",
        body="<b>Disk</b> full",
        body_format=NotifyFormat.HTML,
    )
    assert note["type"] == "text/plain"
    assert "<b>" not in note["value"]

    # ?format=markdown wins over text input, which is escaped so it shows
    # as it was typed
    task, note = sent(
        f"{url}?format=markdown",
        title="Title",
        body="a*b",
        body_format=NotifyFormat.TEXT,
    )
    assert note == {"type": "text/markdown", "value": "a\\*b"}

    # A body with no declared format is relayed untouched as text
    task, note = sent(url, title="Title", body="# Disk full")
    assert note == {"type": "text/plain", "value": "# Disk full"}


@mock.patch("requests.put")
@mock.patch("requests.post")
def test_plugin_taskade_note_failure(mock_post, mock_put):
    """NotifyTaskade() reports a note that was refused, and a retry does not
    create the task again."""

    mock_post.return_value = _response(requests.codes.ok, TASK_CREATED)
    mock_put.side_effect = (
        _response(
            requests.codes.bad_request,
            {
                "ok": False,
                "code": "BAD_REQUEST",
                "message": "Value must not have new lines.",
                "statusMessage": "Bad Request",
            },
        ),
        _response(requests.codes.ok, NOTE_SET),
    )

    obj = Apprise.instantiate(f"taskade://{TOKEN}/project1")
    assert obj.notify(title="Title", body="Body") is False
    assert mock_post.call_count == 1
    assert mock_put.call_count == 1

    # With a retry, the second attempt only sends the note again
    mock_post.reset_mock()
    mock_put.reset_mock()
    mock_put.side_effect = (
        _response(requests.codes.bad_request, {"ok": False}),
        _response(requests.codes.ok, NOTE_SET),
    )
    with mock.patch("apprise.plugins.base.time.sleep"):
        aobj = Apprise()
        assert aobj.add(f"taskade://{TOKEN}/project1?retry=1&wait=0")
        assert aobj.notify(title="Title", body="Body")

    assert mock_post.call_count == 1
    assert mock_put.call_count == 2


@mock.patch("requests.put")
@mock.patch("requests.post")
def test_plugin_taskade_retry_skips_delivered(mock_post, mock_put):
    """NotifyTaskade() does not send to a project again on a retry once it
    accepted the message."""

    mock_post.return_value = _response(requests.codes.ok, TASK_CREATED)
    mock_put.side_effect = (
        # project1 takes its note, project2 refuses it once
        _response(requests.codes.ok, NOTE_SET),
        _response(requests.codes.service_unavailable, {"ok": False}),
        _response(requests.codes.ok, NOTE_SET),
    )

    with mock.patch("apprise.plugins.base.time.sleep"):
        aobj = Apprise()
        assert aobj.add(f"taskade://{TOKEN}/project1/project2?retry=1&wait=0")
        assert aobj.notify(title="Title", body="Body")

    # One task in each project, and one note again for project2 only
    assert [c[0][0].split("/")[6] for c in mock_post.call_args_list] == [
        "project1",
        "project2",
    ]
    assert [c[0][0].split("/")[6] for c in mock_put.call_args_list] == [
        "project1",
        "project2",
        "project2",
    ]


def test_plugin_taskade_init():
    """NotifyTaskade() targets and round trips."""

    # A token of the wrong type
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyTaskade(token=None)

    # Invalid projects are dropped, but kept in the URL
    obj = NotifyTaskade(token=TOKEN, targets=["project1", "bad!id", "p_2-x"])
    assert obj.targets == ["p_2-x", "project1"]
    assert obj.invalid_targets == ["bad!id"]
    assert len(obj) == 2
    assert obj.url_identifier == ("taskade", TOKEN)

    obj2 = Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyTaskade)
    assert obj2.token == TOKEN
    assert obj2.targets == obj.targets
    assert obj2.invalid_targets == obj.invalid_targets
    assert obj2.url_id() == obj.url_id()

    # The token is masked in a private URL
    assert TOKEN not in obj.url(privacy=True)

    # A project given twice gets one task
    obj = Apprise.instantiate(f"taskade://{TOKEN}/project1?to=project1")
    assert obj.targets == ["project1"]
    assert len(obj) == 1

    # No projects still counts as one notification
    assert len(NotifyTaskade(token=TOKEN)) == 1
