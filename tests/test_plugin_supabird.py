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

# Every request in this file is mocked; supabird.io is never contacted

import json
import logging
import os
from unittest import mock
from urllib.parse import urlparse

from helpers import AppriseURLTester
import pytest
import requests
from requests.structures import CaseInsensitiveDict

import apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.supabird import NotifySupaBird

# Disable logging for a cleaner testing output
logging.disable(logging.CRITICAL)

APIKEY = "sb_live_" + "a" * 40

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

UPLOAD_URL = "https://api.supabird.io/mcp/uploads/abc123"

# One answer that suits a saved draft, a new upload and a finished upload
DRAFT = json.dumps(
    {"id": "draft-1", "status": "ready", "upload_url": UPLOAD_URL}
)


def supabird_error(code, **extra):
    return json.dumps(
        dict({"error": code, "message": "Something failed."}, **extra)
    )


def response(status_code=200, content=None, headers=None):
    robj = mock.Mock()
    robj.status_code = status_code
    robj.content = json.dumps(content) if content is not None else ""
    robj.headers = CaseInsensitiveDict(headers or {})
    return robj


def plugin(url="supabird://" + APIKEY):
    obj = apprise.Apprise.instantiate(url, suppress_exceptions=False)
    obj.request_rate_per_sec = 0
    return obj


apprise_url_tests = (
    ("supabird://", {"instance": AppriseImproperlyConfigured}),
    ("supabird://:@/", {"instance": AppriseImproperlyConfigured}),
    ("supabird://short", {"instance": AppriseImproperlyConfigured}),
    (
        # Networks are passed along; SupaBird decides what it accepts
        "supabird://{}?networks=instagram,all".format(APIKEY),
        {
            "instance": NotifySupaBird,
            "requests_response_text": DRAFT,
        },
    ),
    (
        "supabird://{}?schedule=now".format(APIKEY),
        {"instance": AppriseImproperlyConfigured},
    ),
    (
        "supabird://{}".format(APIKEY),
        {
            "instance": NotifySupaBird,
            "requests_response_text": DRAFT,
            "privacy_url": "supabird://s...a/",
        },
    ),
    (
        "supabird://{}/My%20Brand".format(APIKEY),
        {
            "instance": NotifySupaBird,
            "requests_response_text": DRAFT,
            "privacy_url": "supabird://s...a/My%20Brand/",
        },
    ),
    (
        "supabird://{}?set=Studio&networks=x,linkedin".format(APIKEY),
        {
            "instance": NotifySupaBird,
            "requests_response_text": DRAFT,
            "privacy_url": "supabird://s...a/Studio/",
        },
    ),
    (
        # Several social sets
        "supabird://{}/Studio/My%20Brand".format(APIKEY),
        {
            "instance": NotifySupaBird,
            "requests_response_text": DRAFT,
            "privacy_url": "supabird://s...a/Studio/My%20Brand/",
        },
    ),
    (
        "supabird://{}?to=Studio,Personal".format(APIKEY),
        {
            "instance": NotifySupaBird,
            "requests_response_text": DRAFT,
        },
    ),
    (
        "supabird://?key={}&schedule=next_slot".format(APIKEY),
        {
            "instance": NotifySupaBird,
            "requests_response_text": DRAFT,
        },
    ),
    (
        "supabird://?apikey={}&schedule=off".format(APIKEY),
        {
            "instance": NotifySupaBird,
            "requests_response_text": "",
            # There is no upload address in an empty answer
            "attach_response": False,
        },
    ),
    (
        "supabird://{}".format(APIKEY),
        {
            "instance": NotifySupaBird,
            "response": False,
            "requests_response_code": requests.codes.unauthorized,
            "requests_response_text": supabird_error("invalid_api_key"),
        },
    ),
    (
        "supabird://{}".format(APIKEY),
        {
            "instance": NotifySupaBird,
            "response": False,
            "requests_response_code": 999,
            "requests_response_text": "[]",
        },
    ),
    (
        "supabird://{}".format(APIKEY),
        {
            "instance": NotifySupaBird,
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_supabird_urls():
    """NotifySupaBird() Apprise URLs."""

    with mock.patch("time.sleep"):
        AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_supabird_social_sets():
    """Social sets are kept whole, and survive a url() round trip."""

    for url, expected in (
        ("supabird://{}", []),
        ("supabird://{}/%20/", []),
        ("supabird://{}/A/My%20Brand", ["A", "My Brand"]),
        ("supabird://{}/A%2CB%2FC", ["A,B/C"]),
        # Each name is decoded only once
        ("supabird://{}/5%2520off/A%2BB", ["5%20off", "A+B"]),
        ("supabird://{}?set=5%2520off", ["5%20off"]),
        ("supabird://{}?to=A%2BB", ["A+B"]),
        ("supabird://{}/A?set=My%20Brand&to=C,D", ["A", "My Brand", "C", "D"]),
        # A repeated name is only used once, in the order first seen
        ("supabird://{}/B/A/B?set=A,C&to=C", ["B", "A", "C"]),
        ("supabird://?key={}", []),
        ("supabird://Studio/B?key={}", ["Studio", "B"]),
        ("supabird://Studio?apikey={}", ["Studio"]),
    ):
        obj = plugin(url.format(APIKEY))
        assert obj.apikey == APIKEY
        assert obj.targets == expected
        assert len(obj) == max(1, len(expected))

        again = plugin(obj.url())
        assert again.targets == expected
        assert again.url_identifier == obj.url_identifier

    # Text is split up
    assert NotifySupaBird(APIKEY, targets="A, My Brand, A").targets == [
        "A",
        "My Brand",
    ]


def test_plugin_supabird_networks():
    """Networks are kept once each, whatever their letter case."""

    assert NotifySupaBird(APIKEY, networks="X, linkedin, x").networks == [
        "x",
        "linkedin",
    ]
    assert plugin("supabird://" + APIKEY + "?networks=X,x").networks == ["x"]


@mock.patch("requests.post")
def test_plugin_supabird_each_social_set(mock_post):
    """Every social set gets its own draft."""

    mock_post.side_effect = [
        response(400, {"error": "social_set_not_found"}),
        response(201, {"id": "draft-1"}),
    ]

    # One failure does not stop the next social set
    assert plugin("supabird://" + APIKEY + "/A/B").send(body="Body") is False
    assert [
        json.loads(c[1]["data"])["social_set"]
        for c in mock_post.call_args_list
    ] == ["A", "B"]


@mock.patch("requests.post")
def test_plugin_supabird_draft(mock_post):
    """A notification is saved as a draft and nothing else."""

    mock_post.return_value = response(201, {"id": "draft-1"})

    assert plugin().notify(title="Title", body="Body") is True
    assert mock_post.call_count == 1

    args, kwargs = mock_post.call_args
    assert args[0] == "https://api.supabird.io/v1/drafts"
    assert kwargs["headers"]["Authorization"] == "Bearer " + APIKEY
    assert json.loads(kwargs["data"]) == {"text": "Title\r\nBody"}


@pytest.mark.parametrize("schedule", ["", "?schedule=off", "?schedule=OFF"])
@mock.patch("requests.post")
def test_plugin_supabird_never_schedules_by_default(mock_post, schedule):
    """Without ?schedule=next_slot no scheduling field is ever sent."""

    mock_post.return_value = response(201, {"id": "draft-1"})

    assert plugin("supabird://" + APIKEY + schedule).notify("Body") is True
    assert mock_post.call_args[0][0].endswith("/v1/drafts")
    payload = json.loads(mock_post.call_args[1]["data"])
    assert not {"next_slot", "post_now", "scheduled_at"} & set(payload)


def test_plugin_supabird_yaml_schedule():
    """YAML reads a bare off as False; it must still mean no scheduling."""

    assert NotifySupaBird(APIKEY, schedule=False).schedule == "off"

    with pytest.raises(AppriseImproperlyConfigured):
        NotifySupaBird(APIKEY, schedule=True)


@mock.patch("requests.post")
def test_plugin_supabird_schedule(mock_post):
    """?schedule=next_slot puts the post into the next free slot."""

    mock_post.return_value = response(
        201,
        {
            "id": "post-1",
            "scheduled_at": "2026-12-01T09:00:00.000Z",
            "warnings": ["not an object"],
            "cross_post": {
                "skipped": [{"network": "bluesky", "reason": "Too long"}],
                "warnings": [],
            },
        },
    )
    obj = plugin(
        "supabird://{}/Studio?schedule=next_slot&networks=X,bluesky".format(
            APIKEY
        )
    )

    with mock.patch.object(obj, "logger") as logger:
        assert obj.send(body="Body") is True
        logger.warning.assert_called_once_with(
            "SupaBird can not send this post to every network: %s.", "bluesky"
        )

    assert mock_post.call_args[0][0] == "https://api.supabird.io/v1/posts"
    assert json.loads(mock_post.call_args[1]["data"]) == {
        "text": "Body",
        "social_set": "Studio",
        "networks": ["x", "bluesky"],
        "next_slot": True,
    }


@mock.patch("requests.post")
def test_plugin_supabird_errors(mock_post):
    """Refusals are explained in the log."""

    obj = plugin()
    with mock.patch.object(obj, "logger") as logger:
        mock_post.return_value = response(402, {"error": "plan_required"})
        assert obj.send(body="Body") is False
        logger.warning.assert_called_with(
            "SupaBird: %s", "The SupaBird API needs a paid or trial account."
        )

    # An error we do not know of, or can not read, has no explanation
    for error in ("new_error", ["plan_required"], None):
        mock_post.return_value = response(400, {"error": error})
        with mock.patch.object(obj, "logger") as logger:
            assert obj.send(body="Body") is False
            assert logger.warning.call_count == 1


@pytest.mark.parametrize(
    "content", [None, b"", b"<html>", b"[]", b"null", b"[" * 100000]
)
@mock.patch("time.sleep")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_supabird_bad_replies(mock_post, mock_get, mock_sleep, content):
    """A reply that can not be read is judged by its status code."""

    reply = response()
    reply.content = content
    mock_post.return_value = reply
    mock_get.return_value = reply

    # The draft was saved
    reply.status_code = 201
    assert plugin().send(body="Body") is True

    # The draft was refused
    reply.status_code = 400
    assert plugin().send(body="Body") is False

    # There is no job to follow
    reply.status_code = 202
    assert plugin().send(body="Body") is False
    mock_get.assert_not_called()

    # The job did not say how it ended
    mock_post.return_value = response(202, {"job_id": "123"})
    reply.status_code = 200
    assert plugin().send(body="Body") is False


@mock.patch("time.sleep")
@mock.patch("requests.post")
def test_plugin_supabird_rate_limit(mock_post, mock_sleep):
    """A short Retry-After is waited out once."""

    limited = response(429, {"error": "rate_limited"}, {"Retry-After": "7"})

    mock_post.side_effect = [limited, response(201, {"id": "draft-1"})]
    assert plugin().send(body="Body") is True
    assert mock_post.call_count == 2
    mock_sleep.assert_called_once_with(7.0)

    # Still limited on the second attempt
    mock_post.reset_mock()
    mock_post.side_effect = [limited, limited]
    assert plugin().send(body="Body") is False
    assert mock_post.call_count == 2


@pytest.mark.parametrize(
    "headers", [{}, {"Retry-After": "soon"}, {"Retry-After": "3600"}]
)
@mock.patch("time.sleep")
@mock.patch("requests.post")
def test_plugin_supabird_rate_limit_give_up(mock_post, mock_sleep, headers):
    """A long or unreadable Retry-After is not waited for."""

    mock_post.return_value = response(429, {}, headers)
    assert plugin().send(body="Body") is False
    assert mock_post.call_count == 1
    mock_sleep.assert_not_called()


@mock.patch("time.sleep")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_supabird_job(mock_post, mock_get, mock_sleep):
    """A 202 answer is followed through its job."""

    mock_post.return_value = response(202, {"job_id": "123_abc"})

    mock_get.side_effect = [
        response(200, {"status": "running"}),
        response(
            200,
            {
                "status": "completed",
                "http_status": 201,
                "result": {"id": "post-1"},
            },
        ),
    ]
    assert plugin().send(body="Body") is True
    assert mock_post.call_count == 1
    assert mock_get.call_args[0][0] == (
        "https://api.supabird.io/v1/jobs/123_abc"
    )
    assert [c[0][0] for c in mock_sleep.call_args_list] == [2, 2]


@pytest.mark.parametrize(
    "job",
    [
        {"status": "failed", "http_status": 422, "error": "No good"},
        {"status": "failed", "error": {"error": "request_failed"}},
        {
            "status": "completed",
            "http_status": 409,
            "result": {"error": "no_free_slot"},
        },
        {"status": "failed", "http_status": "?", "result": []},
        {"status": "completed", "http_status": float("inf")},
        {"status": "completed", "http_status": "201"},
        {"status": "completed", "http_status": True},
        {"status": "completed", "http_status": 199},
        {"status": "completed", "http_status": 300},
    ],
)
@mock.patch("time.sleep")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_supabird_job_failed(mock_post, mock_get, mock_sleep, job):
    """A job that ends badly is a failed notification."""

    mock_post.return_value = response(202, {"job_id": "123"})
    mock_get.return_value = response(200, job)
    assert plugin().send(body="Body") is False


@mock.patch("time.sleep")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_supabird_job_without_code(mock_post, mock_get, mock_sleep):
    """A completed job is done, even when it holds no status code."""

    mock_post.return_value = response(202, {"job_id": "123"})
    mock_get.return_value = response(200, {"status": "completed"})
    assert plugin().send(body="Body") is True


@mock.patch("time.sleep")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_supabird_job_rate_limit(mock_post, mock_get, mock_sleep):
    """A rate limit ends our checks, and a retry follows the same job."""

    mock_post.return_value = response(202, {"job_id": "123"})
    limited = response(429, {}, {"Retry-After": "3600"})

    # We give up right away, however long we were asked to wait
    mock_get.return_value = limited
    assert plugin().notify(body="Body") is False
    assert mock_get.call_count == 1
    assert [c[0][0] for c in mock_sleep.call_args_list] == [2]

    # The retry finds the job completed and does not post again
    mock_post.reset_mock()
    mock_get.side_effect = [limited, response(200, {"status": "completed"})]
    apobj = apprise.Apprise()
    apobj.add("supabird://" + APIKEY + "?retry=1")
    assert apobj.notify(body="Body")
    assert mock_get.call_count == 3
    assert mock_post.call_count == 1


@mock.patch("time.sleep")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_supabird_job_unconfirmed(mock_post, mock_get, mock_sleep):
    """A job that can not be followed is not reported as delivered."""

    # No usable job id
    mock_post.return_value = response(202, {"job_id": "../../me"})
    assert plugin().send(body="Body") is False
    mock_get.assert_not_called()

    mock_post.return_value = response(202, {"job_id": "123"})

    # The job is gone
    mock_get.return_value = response(404, {"error": "not_found"})
    assert plugin().send(body="Body") is False

    # The connection fails
    mock_get.return_value = None
    mock_get.side_effect = requests.RequestException()
    assert plugin().send(body="Body") is False

    # It never finishes
    mock_get.side_effect = None
    mock_get.reset_mock()
    mock_get.return_value = response(200, {"status": "running"})
    assert plugin().send(body="Body") is False
    assert mock_get.call_count == NotifySupaBird.poll_attempts

    # The notification itself was only sent once each time
    assert all(c[0][0].endswith("/drafts") for c in mock_post.call_args_list)


@mock.patch("time.sleep")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_supabird_job_retry(mock_post, mock_get, mock_sleep):
    """A retry follows a running job instead of posting again."""

    aobj = apprise.Apprise()
    assert aobj.add("supabird://" + APIKEY + "?schedule=next_slot&retry=1")
    mock_post.return_value = response(202, {"job_id": "123"})

    # The job outlasts our first attempt
    running = response(200, {"status": "running"})
    mock_get.side_effect = [running] * NotifySupaBird.poll_attempts + [
        response(200, {"status": "completed", "http_status": 201})
    ]
    assert aobj.notify("Body")
    assert mock_post.call_count == 1

    # A job that failed left no post behind, so the retry starts over
    mock_post.reset_mock()
    mock_get.side_effect = [
        response(200, {"status": "failed", "http_status": 422}),
        response(200, {"status": "completed", "http_status": 201}),
    ]
    assert aobj.notify("Body")
    assert mock_post.call_count == 2


@mock.patch("time.sleep")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_supabird_attachments(mock_post, mock_get, mock_sleep):
    """Attachments are uploaded, then shared with each social set."""

    attach = apprise.AppriseAttachment(
        [
            os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
            os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        ]
    )
    sent = []

    def post(url, **kwargs):
        # Files are closed after the request, so look at them here
        files = kwargs.get("files") or []
        sent.append((url, [(f[0], f[1][0]) for f in files], kwargs))
        assert all(f[1][1].read(1) for f in files)
        return response(
            200 if files else 201,
            {"id": "id{}".format(len(sent)), "upload_url": UPLOAD_URL},
        )

    mock_post.side_effect = post
    mock_get.side_effect = [
        response(200, {"status": "pending"}),
        response(200, {"status": "ready"}),
        response(200, {"status": "ready"}),
    ]

    obj = plugin("supabird://" + APIKEY + "/A/B")
    assert obj.notify(body="Body", attach=attach) is True
    assert [urlparse(s[0]).path for s in sent] == [
        "/v1/media",
        "/mcp/uploads/abc123",
        "/v1/drafts",
    ] * 2

    # Both files are in the one upload, without our API key
    assert sent[1][1] == [
        ("images", "apprise-test.gif"),
        ("images", "apprise-test.png"),
    ]
    assert APIKEY not in str(sent[1][2]["headers"])

    # An upload is never shared by two posts
    assert json.loads(sent[2][2]["data"])["media_ids"] == ["id1"]
    assert json.loads(sent[5][2]["data"])["media_ids"] == ["id4"]


@mock.patch("time.sleep")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_supabird_attachment_close(mock_post, mock_get, mock_sleep):
    """A file that fails to close does not undo its upload."""

    mock_post.return_value = response(
        201, {"id": "m1", "upload_url": UPLOAD_URL}
    )
    mock_get.return_value = response(200, {"status": "ready"})

    handles = [mock.Mock(), mock.Mock()]
    for handle in handles:
        handle.close.side_effect = OSError()

    attach = list(
        apprise.AppriseAttachment(
            [
                os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
                os.path.join(TEST_VAR_DIR, "apprise-test.png"),
            ]
        )
    )
    with (
        mock.patch.object(attach[0], "open", return_value=handles[0]),
        mock.patch.object(attach[1], "open", return_value=handles[1]),
    ):
        assert plugin().send(body="Body", attach=attach) is True

    # Every file was closed
    assert all(handle.close.call_count == 1 for handle in handles)


@mock.patch("time.sleep")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_supabird_attachment_errors(mock_post, mock_get, mock_sleep):
    """Nothing is posted when an attachment can not be uploaded."""

    attach = apprise.AppriseAttachment(
        os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    )
    created = response(201, {"id": "m1", "upload_url": UPLOAD_URL})
    ready = response(200, {"status": "ready"})
    obj = plugin()

    def notify(posts, get=ready):
        # Returns how many requests were made for a failed notification
        mock_post.reset_mock()
        mock_post.side_effect = posts
        mock_get.return_value = get
        assert obj.notify(body="Body", attach=attach) is False
        assert not any(
            c[0][0].endswith("/drafts") for c in mock_post.call_args_list
        )
        return mock_post.call_count

    # No upload could be created
    assert notify([response(502, {"error": "upload_unavailable"})]) == 1

    # The upload failed
    assert notify([created, response(500, {})]) == 2
    assert notify([created, requests.RequestException()]) == 2

    # Our files were refused, or are never ready
    assert notify([created, response(200)], response(410, {})) == 2
    assert (
        notify([created, response(200)], response(200, {"status": "consumed"}))
        == 2
    )

    # The file is missing or can not be read
    with mock.patch("os.path.isfile", return_value=False):
        assert notify([created]) == 1

    with mock.patch("builtins.open", side_effect=OSError):
        assert notify([created]) == 1


@pytest.mark.parametrize(
    "content",
    [
        {},
        {"id": "../me", "upload_url": UPLOAD_URL},
        {"id": "m1", "upload_url": ["x"]},
        {"id": "m1", "upload_url": "http://api.supabird.io/x"},
        {"id": "m1", "upload_url": "https://localhost/x"},
        {"id": "m1", "upload_url": "https://api.supabird.io@localhost/x"},
        {"id": "m1", "upload_url": "https://api.supabird.io.localhost/x"},
    ],
)
@mock.patch("requests.post")
def test_plugin_supabird_upload_address(mock_post, content):
    """An upload address outside of SupaBird is refused."""

    mock_post.return_value = response(201, content)
    attach = apprise.AppriseAttachment(
        os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    )
    assert plugin().notify(body="Body", attach=attach) is False
    assert mock_post.call_count == 1


@pytest.mark.parametrize("redirect", [True, False])
@mock.patch("time.sleep")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_supabird_redirect(mock_post, mock_get, mock_sleep, redirect):
    """The redirect setting is used by every request, uploads included."""

    mock_post.return_value = response(
        201, {"id": "m1", "upload_url": UPLOAD_URL}
    )
    mock_get.return_value = response(200, {"status": "ready"})
    attach = apprise.AppriseAttachment(
        os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    )

    obj = plugin(
        "supabird://{}?redirect={}".format(APIKEY, "yes" if redirect else "no")
    )
    assert obj.notify(body="Body", attach=attach) is True

    calls = mock_post.call_args_list + mock_get.call_args_list
    assert len(calls) == 4
    assert all(c.kwargs["allow_redirects"] is redirect for c in calls)


@mock.patch("requests.post")
def test_plugin_supabird_privacy(mock_post):
    """The API key never reaches a warning."""

    obj = plugin()
    with mock.patch.object(obj, "logger") as logger:
        # The service repeats our key back to us
        mock_post.return_value = response(
            401, {"error": "invalid_api_key", "message": "Bad key " + APIKEY}
        )
        assert obj.send(body="Body") is False

        mock_post.side_effect = requests.RequestException("boom")
        assert obj.send(body="Body") is False

        assert logger.warning.call_count == 4
        assert APIKEY not in str(logger.warning.mock_calls)

    assert APIKEY not in obj.url(privacy=True)
