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

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.lametric import NotifyLametric

logging.disable(logging.CRITICAL)

# a test UUID we can use
UUID4 = "8b799edf-6f98-4d3a-9be7-2862fb4e5752"

# Our Testing URLs
apprise_url_tests = (
    (
        "lametric://",
        {
            # No APIKey or App ID specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "lametric://:@/",
        {
            # No APIKey or App ID specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "lametric://{}/".format(
            "com.lametric.941c51dff3135bd87aa72db9d855dd50"
        ),
        {
            # No APIKey specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"lametric://root:{UUID4}@192.168.0.5:8080/",
        {
            # Everything is okay; this would be picked up in Device Mode
            # We're using a default port and enforcing a special user
            "instance": NotifyLametric,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "lametric://root:8...2@192.168.0.5:8080/",
        },
    ),
    (
        f"lametric://{UUID4}@192.168.0.4:8000/",
        {
            # Everything is okay; this would be picked up in Device Mode
            # Port is enforced
            "instance": NotifyLametric,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "lametric://8...2@192.168.0.4:8000/",
        },
    ),
    (
        f"lametric://{UUID4}@192.168.0.5/",
        {
            # Everything is okay; this would be picked up in Device Mode
            "instance": NotifyLametric,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "lametric://8...2@192.168.0.5/",
        },
    ),
    (
        f"lametrics://{UUID4}@192.168.0.6/?mode=device",
        {
            # Everything is okay; Device mode forced
            "instance": NotifyLametric,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "lametrics://8...2@192.168.0.6/",
        },
    ),
    # Support Native URL (with Access Token Argument)
    (
        "https://developer.lametric.com/api/v1/dev/widget/update/"
        "com.lametric.ABCD123/1?token={}==".format("D" * 88),
        {
            # Everything is okay; Device mode forced
            "instance": NotifyLametric,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "lametric://D...%3D@A...3/1/",
        },
    ),
    (
        # Only the official LaMetric host is treated as a native URL
        "https://example.com/api/v1/dev/widget/update/"
        "com.lametric.ABCD123/1?token={}==".format("D" * 88),
        {
            "instance": None,
        },
    ),
    (
        "lametric://192.168.2.8/?mode=device&apikey=abc123",
        {
            # Everything is okay; Device mode forced
            "instance": NotifyLametric,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "lametric://a...3@192.168.2.8/",
        },
    ),
    (
        "lametrics://{}==@com.lametric.941c51dff3135bd87aa72db9d855dd50/"
        "?mode=cloud&app_ver=2".format("A" * 88),
        {
            # Everything is okay; Cloud mode forced
            # We gracefully strip off the com.lametric. part as well
            # We also set an application version of 2
            "instance": NotifyLametric,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "lametric://A...%3D@9...0/",
        },
    ),
    (
        "lametrics://{}==@com.lametric.941c51dff3135bd87aa72db9d855dd50/"
        "?app_ver=invalid".format("A" * 88),
        {
            # We set invalid app version
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # our lametric object initialized via argument
    (
        "lametric://?app=com.lametric.941c51dff3135bd87aa72db9d855dd50&token={}=="
        "&mode=cloud".format("B" * 88),
        {
            # Everything is okay; Cloud mode forced
            "instance": NotifyLametric,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "lametric://B...%3D@9...0/",
        },
    ),
    (
        "lametrics://{}==@abcd/?mode=cloud&sound=knock&icon_type=info"
        "&priority=critical&cycles=10".format("C" * 88),
        {
            # Cloud mode forced, sound, icon_type, and priority not supported
            # with cloud mode so warnings are created
            "instance": NotifyLametric,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "lametric://C...%3D@a...d/",
        },
    ),
    (
        f"lametrics://{UUID4}@192.168.0.7/?mode=invalid",
        {
            # Invalid Mode
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"lametrics://{UUID4}@192.168.0.6/?sound=alarm1",
        {
            # Device mode with sound set to alarm1
            "instance": NotifyLametric,
        },
    ),
    (
        f"lametrics://{UUID4}@192.168.0.7/?sound=bike",
        {
            # Device mode with sound set to bicycle using alias
            "instance": NotifyLametric,
            # Bike is an alias,
            "url_matches": r"sound=bicycle",
        },
    ),
    (
        f"lametrics://{UUID4}@192.168.0.8/?sound=invalid!",
        {
            # Invalid sounds just produce warnings... object still loads
            "instance": NotifyLametric,
        },
    ),
    (
        f"lametrics://{UUID4}@192.168.0.9/?icon_type=alert",
        {
            # Icon Type Changed
            "instance": NotifyLametric,
            # icon=alert exists somewhere on our generated URL
            "url_matches": r"icon_type=alert",
        },
    ),
    (
        f"lametrics://{UUID4}@192.168.0.10/?icon_type=invalid",
        {
            # Invalid icon types just produce warnings... object still loads
            "instance": NotifyLametric,
        },
    ),
    (
        f"lametric://{UUID4}@192.168.1.1/?priority=warning",
        {
            # Priority changed
            "instance": NotifyLametric,
        },
    ),
    (
        f"lametrics://{UUID4}@192.168.1.2/?priority=invalid",
        {
            # Invalid priority just produce warnings... object still loads
            "instance": NotifyLametric,
        },
    ),
    (
        f"lametric://{UUID4}@192.168.1.2/?icon=230",
        {
            # Our custom icon by it's ID
            "instance": NotifyLametric,
        },
    ),
    (
        f"lametrics://{UUID4}@192.168.1.2/?icon=#230",
        {
            # Our custom icon by it's ID; the hashtag at the front is ignored
            "instance": NotifyLametric,
        },
    ),
    (
        f"lametric://{UUID4}@192.168.1.2/?icon=Heart",
        {
            # Our custom icon; the hashtag at the front is ignored
            "instance": NotifyLametric,
        },
    ),
    (
        f"lametric://{UUID4}@192.168.1.2/?icon=#",
        {
            # a hashtag and nothing else
            "instance": NotifyLametric,
        },
    ),
    (
        f"lametric://{UUID4}@192.168.1.2/?icon=#%20%20%20",
        {
            # a hashtag and some spaces
            "instance": NotifyLametric,
        },
    ),
    (
        f"lametric://{UUID4}@192.168.1.3/?cycles=2",
        {
            # Cycles changed
            "instance": NotifyLametric,
        },
    ),
    (
        f"lametric://{UUID4}@192.168.1.4/?cycles=-1",
        {
            # Cycles changed (out of range)
            "instance": NotifyLametric,
        },
    ),
    (
        f"lametrics://{UUID4}@192.168.1.5/?cycles=invalid",
        {
            # Invalid priority just produce warnings... object still loads
            "instance": NotifyLametric,
        },
    ),
    (
        f"lametric://{UUID4}@example.com/",
        {
            "instance": NotifyLametric,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "lametric://8...2@example.com/",
        },
    ),
    (
        f"lametrics://{UUID4}@example.ca/",
        {
            "instance": NotifyLametric,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "lametrics://8...2@example.ca/",
        },
    ),
    (
        f"lametrics://{UUID4}@example.net/",
        {
            "instance": NotifyLametric,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_lametric_urls():
    """NotifyLametric() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_lametric_edge_cases():
    """NotifyLametric() Edge Cases."""
    # Initializes the plugin with an invalid API Key
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyLametric(apikey=None, mode="device")

    # Initializes the plugin with an invalid Client Secret
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyLametric(client_id="valid", secret=None, mode="cloud")


@mock.patch("requests.post")
def test_plugin_lametric_cloud_access_token(mock_post):
    """NotifyLametric() Cloud mode sends the app access token."""

    response = requests.Request()
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    token = "{}==".format("A" * 88)
    obj = Apprise.instantiate(
        "lametrics://{}@com.lametric.941c51dff3135bd87aa72db9d855dd50/"
        "?mode=cloud".format(token)
    )
    assert isinstance(obj, NotifyLametric)
    assert obj.notify(body="body")
    assert mock_post.call_count == 1
    assert (
        mock_post.call_args[0][0]
        == "https://developer.lametric.com/api/v1/dev/widget/update/"
        "com.lametric.941c51dff3135bd87aa72db9d855dd50/1"
    )
    assert mock_post.call_args[1]["headers"]["X-Access-Token"] == token
    assert mock_post.call_args[1]["auth"] is None


@pytest.mark.parametrize(
    "url, user",
    (
        # No user of its own: the device's default one
        (
            "lametric://8b799edf-6f98-4d3a-9be7-2862fb4e5752@192.168.1.2/",
            "dev",
        ),
        # A user of its own
        (
            "lametric://root:8b799edf-6f98-4d3a-9be7-2862fb4e5752@192.168.1.2/",
            "root",
        ),
    ),
)
@mock.patch("requests.post")
def test_plugin_lametric_device_signs_in_with_its_api_key(
    mock_post, url, user
):
    """Use the selected user and API key for device authentication."""
    response = requests.Request()
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    obj = Apprise.instantiate(url)
    assert isinstance(obj, NotifyLametric)
    written = obj.url()
    assert obj.notify(body="body")

    assert mock_post.call_count == 1
    assert mock_post.call_args[1]["auth"] == (
        user,
        "8b799edf-6f98-4d3a-9be7-2862fb4e5752",
    )
    assert obj.url() == written


@mock.patch("requests.post")
def test_plugin_lametric_device_built_from_its_api_key(mock_post):
    """A device created from its API key (not a URL) signs in with that key."""
    response = requests.Request()
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    obj = NotifyLametric(
        apikey="8b799edf-6f98-4d3a-9be7-2862fb4e5752",
        host="192.168.1.2",
        user="root",
        mode="device",
    )
    assert obj.notify(body="body")
    assert mock_post.call_args[1]["auth"] == (
        "root",
        "8b799edf-6f98-4d3a-9be7-2862fb4e5752",
    )
    assert obj.url().startswith(
        "lametric://root:8b799edf-6f98-4d3a-9be7-2862fb4e5752@192.168.1.2"
    )


def test_plugin_lametric_default_user_identifier():
    """No user and the default user name the same device login."""
    apikey = "8b799edf-6f98-4d3a-9be7-2862fb4e5752"
    bare = Apprise.instantiate(f"lametric://{apikey}@192.168.1.2/")
    named = Apprise.instantiate(f"lametric://dev:{apikey}@192.168.1.2/")
    other = Apprise.instantiate(f"lametric://root:{apikey}@192.168.1.2/")

    assert bare.url_identifier == named.url_identifier
    assert bare.url_identifier != other.url_identifier


@mock.patch("requests.post")
def test_plugin_lametric_cycles_zero(mock_post):
    """cycles=0 keeps the message on the screen until it is dismissed."""
    response = requests.Request()
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    obj = Apprise.instantiate(f"lametric://{UUID4}@192.168.1.2/?cycles=0")
    assert isinstance(obj, NotifyLametric)
    assert obj.notify(body="body")

    payload = loads(mock_post.call_args[1]["data"])
    assert payload["model"]["cycles"] == 0

    # The setting is kept when the URL is rebuilt
    assert "cycles=0" in obj.url()
    assert Apprise.instantiate(obj.url()).cycles == 0


@pytest.mark.parametrize(
    ("sound", "category", "sound_id"),
    [
        # A full name is not taken for a longer one that starts with it
        ("alarm1", "alarms", "alarm1"),
        ("a1", "alarms", "alarm1"),
        ("dog", "notifications", "dog"),
        ("dog1", "notifications", "dog"),
        ("lose", "notifications", "lose1"),
        ("notification", "notifications", "notification"),
        ("win", "notifications", "win"),
        ("WIN1", "notifications", "win"),
        # These two could not be played at all
        ("thunder", "notifications", "thunder"),
        ("positive6", "notifications", "positive6"),
        # Other names and shortened ones work as before
        ("alarm13", "alarms", "alarm13"),
        ("alarm", "alarms", "alarm13"),
        ("bike", "notifications", "bicycle"),
        ("wind", "notifications", "wind"),
    ],
)
@mock.patch("requests.post")
def test_plugin_lametric_sound_names(mock_post, sound, category, sound_id):
    """The sound that was named is played, also after a URL rebuild."""
    response = requests.Request()
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    obj = Apprise.instantiate(f"lametric://{UUID4}@192.168.1.2/?sound={sound}")
    for service in (obj, Apprise.instantiate(obj.url())):
        assert service.notify(body="body")
        payload = loads(mock_post.call_args[1]["data"])
        assert payload["model"]["sound"]["category"] == category
        assert payload["model"]["sound"]["id"] == sound_id


def test_plugin_lametric_unknown_sound():
    """A name that matches no sound leaves the sound out."""
    obj = Apprise.instantiate(f"lametric://{UUID4}@192.168.1.2/?sound=invalid")
    assert isinstance(obj, NotifyLametric)
    assert obj.sound is None
    assert "sound=" not in obj.url()
