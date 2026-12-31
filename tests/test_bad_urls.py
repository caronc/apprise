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


from json import dumps
import logging
from unittest import mock

from helpers.rest import assert_damaged_urls_refused
import pytest

from apprise import Apprise, AppriseAsset, AppriseAttachment, AppriseConfig
from apprise.config.base import ConfigBase
from apprise.manager_plugins import NotificationManager
from apprise.utils.parse import is_valid_text, parse_url

# Grant access to our Notification Manager Singleton
N_MGR = NotificationManager()

# URLs that no service can load
BAD_URLS = [
    # Half of a Telegram token
    "tgram://123456789:",
    "tgram://123456789:/",
    "tgram://123456789:?",
    # A byte that is not valid text, as a terminal hands it over
    "json://localhost/\udcff",
    "tgram://123456789:abcdefg_hijklmnop/\udcff",
    "json://user:p\udcffw@localhost",
    # Half of an emoji, as JSON and YAML can hold it
    "json://localhost/\ud83d",
    "https://localhost/\ud83d",
]

# Text that does not even begin like a URL
NOT_URLS = ["\ud83d://localhost", "\ud83d"]


@pytest.mark.parametrize(
    "url",
    [
        "json://localhost",
        "json://user:pass@localhost:8080/a/b",
        "tgram://123456789:abcdefg_hijklmnop/12345",
        "tgram://user@123456789:abcdefg_hijklmnop/12345/",
        # The address a service gives out
        "https://discord.com/api/webhooks/{}/{}".format("0" * 10, "B" * 40),
        "https://hooks.slack.com/services/T1JJ3T3L2/A1BRTD4JD/"
        "TIiajkdnlazkcOXrIdevi7FQ",
    ],
)
def test_empty_options_ignored(url):
    """A ? that no options follow changes nothing."""
    expected = Apprise.instantiate(url).url()
    for ending in ("?", "? ", "?&", "?="):
        assert Apprise.instantiate(url + ending).url() == expected


@pytest.mark.parametrize("path", ["", "/", "/a", "/a/"])
def test_empty_options_keep_path(path):
    """The path is read the same with and without an empty ending."""
    expected = parse_url(f"http://localhost{path}")
    assert parse_url(f"http://localhost{path}?") == expected
    assert parse_url(f"http://localhost{path}? ") == expected


def test_question_mark_in_value_kept():
    """A ? that is part of a value is never taken for an empty ending."""
    obj = Apprise.instantiate("json://localhost/?user=me&pass=secret?")
    assert obj.password == "secret?"

    # The same goes for one that is encoded
    obj = Apprise.instantiate("json://me:secret%3F@localhost/token%3F?")
    assert obj.password == "secret?"
    assert "/token%3F" in obj.url()


def test_invalid_text():
    """Text that can not be written as UTF-8 is never read as a URL."""
    assert is_valid_text("json://localhost/\u00e9/\U0001f600")
    assert not is_valid_text("json://localhost/\udcff")
    assert parse_url("http://localhost/\udcff") is None

    # The login has to be valid text too
    assert parse_url("http://user:p\udcffw@localhost") is None
    assert parse_url("http://u\udcffr@localhost") is None

    # The options are left for each service to judge
    results = parse_url("http://localhost/?key=\udcff")
    assert results["qsd"] == {"key": "\udcff"}

    # Encoded bytes are always valid text
    assert parse_url("http://localhost/%FF")["host"] == "localhost"


@pytest.mark.parametrize("url", BAD_URLS + NOT_URLS, ids=ascii)
def test_bad_url_refused(url):
    """A bad URL is refused, and the ones around it still load."""
    assert Apprise.instantiate(url) is None

    aobj = Apprise()
    assert aobj.add(["json://one", url, "json://two"]) is False
    assert len(aobj) == 2


@pytest.mark.parametrize("url", BAD_URLS, ids=ascii)
def test_bad_url_in_config(url):
    """A bad URL in a configuration does not cost the others."""
    for config_format, content in (
        ("text", f"json://one\n{url}\njson://two\n"),
        # Written with escapes, as YAML files hold these characters
        (
            "yaml",
            "urls:\n  - json://one\n  - {}\n  - json://two\n".format(
                dumps(url)
            ),
        ),
    ):
        services, _ = ConfigBase.config_parse(
            content, config_format=config_format
        )
        assert [s.host for s in services] == ["one", "two"]


@pytest.mark.parametrize("schema", sorted(N_MGR.schemas()))
def test_damaged_url_every_schema(schema):
    """No service raises when its URL is damaged."""
    for url in (
        f"{schema}://",
        f"{schema}://user:pass@localhost:8080/a/b/?to=c&format=text",
        f"{schema}://123456789:token/a@b/#c/+15551234567?mode=x",
    ):
        assert_damaged_urls_refused(url)


def test_bad_password_option():
    """A password that can not be written as a URL is always refused."""
    bad = "json://localhost/?user=me&pass=\udcff"
    fields = {
        "schema": "json",
        "host": "localhost",
        "user": "me",
        "password": "\udcff",
    }

    # The rest still load, and can all be written as URLs
    aobj = Apprise()
    assert aobj.add(["json://one", bad, fields, "json://two"]) is False
    assert len(aobj.urls()) == 2

    for config_format, content in (
        ("text", f"json://one\n{bad}\njson://two\n"),
        # The password is an option of its own here
        (
            "yaml",
            "urls:\n  - json://one\n  - json://localhost:\n"
            '      user: me\n      pass: "\\udcff"\n  - json://two\n',
        ),
    ):
        services, _ = ConfigBase.config_parse(
            content, config_format=config_format
        )
        assert [s.host for s in services] == ["one", "two"]

    # An option that the service does not use changes nothing
    assert Apprise.instantiate("json://localhost/?unused=\udcff").url()


def test_plugin_parser_error_contained():
    """A plugin that raises only loses its own URL."""
    aobj = Apprise()
    with mock.patch.object(
        N_MGR["xml"], "parse_url", side_effect=TypeError("broken")
    ):
        assert (
            aobj.add(["json://one", "xml://localhost", "json://two"]) is False
        )
    assert len(aobj) == 2

    # The other plugins are still asked about a service's own address; the
    # one that raises is always asked first
    url = "https://discord.com/api/webhooks/{}/{}".format("0" * 10, "B" * 40)
    order = [N_MGR["json"], N_MGR["discord"]]
    with (
        mock.patch.object(N_MGR, "plugins", return_value=order),
        mock.patch.object(
            N_MGR["json"], "parse_native_url", side_effect=TypeError("broken")
        ) as broken,
    ):
        assert isinstance(Apprise.instantiate(url), N_MGR["discord"])
    broken.assert_called_once_with(url)


@pytest.mark.parametrize("secure_logging", [True, False])
@pytest.mark.parametrize(
    "schema, parser, url",
    [
        ("xml", "parse_url", "xml://localhost/s3cr3t"),
        ("json", "parse_native_url", "https://example.com/s3cr3t"),
    ],
    ids=["url", "native"],
)
def test_plugin_parser_error_secret(
    caplog, schema, parser, url, secure_logging
):
    """An error that quotes the URL is hidden while secure logging is on."""
    asset = AppriseAsset(secure_logging=secure_logging)
    disabled = logging.root.manager.disable
    logging.disable(logging.NOTSET)
    try:
        with (
            caplog.at_level(1, logger="apprise"),
            mock.patch.object(
                N_MGR[schema], parser, side_effect=ValueError("bad s3cr3t")
            ),
        ):
            assert Apprise.instantiate(url, asset=asset) is None

    finally:
        logging.disable(disabled)

    # The type of the error is enough to know that something went wrong
    assert "URL Exception: " in caplog.text
    assert ("s3cr3t" in caplog.text) is not secure_logging
    assert ("URL Exception: ValueError" in caplog.text) is secure_logging


def test_bad_attachment_and_config_paths(tmpdir):
    """Attachments and configurations refuse text they can not read."""
    for path in ("/tmp/\udcff.txt", "file:///tmp/\udcff.txt"):
        assert AppriseAttachment.instantiate(path) is None
        assert AppriseConfig.instantiate(path) is None

    # A bad include is skipped, and the rest of the file still loads
    config = tmpdir.join("apprise.yml")
    config.write(
        'include:\n  - "\\udcff.yml"\nurls:\n  - json://one\n  - json://two\n'
    )
    aobj = Apprise()
    aobj.add(AppriseConfig(paths=str(config), recursion=1))
    assert len(aobj) == 2
