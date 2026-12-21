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
from unittest import mock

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

DRAFT = json.dumps({"id": "draft-1", "status": "unscheduled"})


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
        "supabird://{}?networks=myspace".format(APIKEY),
        {"instance": AppriseImproperlyConfigured},
    ),
    (
        # Instagram needs a picture or video, which is not supported
        "supabird://{}?networks=instagram".format(APIKEY),
        {"instance": AppriseImproperlyConfigured},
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

    AppriseURLTester(tests=apprise_url_tests).run_all()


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
            "SupaBird %s: %s", "bluesky", "Too long"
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
            "The SupaBird API needs a paid or trial account."
        )

        mock_post.return_value = response(
            409,
            {
                "error": "social_set_required",
                "social_sets": [{"name": "Studio"}, "Personal"],
            },
        )
        assert obj.send(body="Body") is False
        assert logger.warning.call_args[0][1] == (" (yours: Studio, Personal)")

        # No list of sets was provided
        mock_post.return_value = response(
            409, {"error": "social_set_required"}
        )
        assert obj.send(body="Body") is False
        assert logger.warning.call_args[0][1] == ""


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
        response(429, {}, {"Retry-After": "5"}),
        response(429, {}),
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
    assert [c[0][0] for c in mock_sleep.call_args_list] == [2, 2, 5, 2]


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
    assert mock_get.call_count == NotifySupaBird.job_poll_attempts

    # The notification itself was only sent once each time
    assert all(c[0][0].endswith("/drafts") for c in mock_post.call_args_list)


@mock.patch("requests.post")
def test_plugin_supabird_privacy(mock_post):
    """The API key never reaches the log."""

    obj = plugin()
    with mock.patch.object(obj, "logger") as logger:
        mock_post.return_value = response(401, {"error": "invalid_api_key"})
        assert obj.send(body="Body") is False

        mock_post.side_effect = requests.RequestException("boom")
        assert obj.send(body="Body") is False

        assert APIKEY not in str(logger.mock_calls)

    assert APIKEY not in obj.url(privacy=True)
