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


from __future__ import annotations

import ast
from copy import deepcopy
import inspect
from json import dumps
from pathlib import Path
import pickle
import re
from unittest import mock
from urllib.parse import quote

from helpers.rest import assert_decoded_once, assert_written_encoded
import pytest
import yaml

from apprise import Apprise, AppriseConfig, plugins
from apprise.attachment.http import AttachHTTP
from apprise.config.base import ConfigBase
from apprise.config.file import ConfigFile
from apprise.config.http import ConfigHTTP
from apprise.manager_plugins import NotificationManager
from apprise.plugins.base import NotifyBase
from apprise.url import PrivacyMode, URLBase
from apprise.utils import parse
from apprise.utils.parse import (
    URLDecodedStr,
    parse_qsd,
    url_decode,
)

# Grant access to our Notification Manager Singleton
N_MGR = NotificationManager()

# Where our plugins are
PLUGINS = Path(plugins.__file__).parent

# A link whose percent-encoding matters
LINK = "https://example.com/a%2Fb?q=50%25+off"

# Text that would change if it was decoded, and how it is written in a URL
TEXT = "5%20off"
ENCODED = quote(TEXT, safe="")


@pytest.mark.parametrize(
    "schema, param, key",
    [
        ("bark", "click", "click"),
        ("discord", "href", "href"),
        ("discord", "url", "href"),
        ("dot", "link", "link"),
        ("firehydrant", "click", "click"),
        ("fluxer", "href", "href"),
        ("fluxer", "url", "href"),
        ("hook2push", "click", "click"),
        ("ilert", "click", "click"),
        ("incidentio", "click", "click"),
        ("kakaotalk", "link", "link"),
        ("lauther", "click", "click"),
        ("macosx", "click", "click"),
        ("nowlark", "url", "click"),
        ("ntfy", "click", "click"),
        ("opsimate", "click", "click"),
        ("pagerduty", "click", "click"),
        ("pover", "url", "supplemental_url"),
        ("revolt", "url", "link"),
        ("wirepusher", "action", "action"),
        ("wirepusher", "click", "action"),
        ("wpush", "url", "click_url"),
        ("youlmk", "url", "link"),
    ],
)
def test_links_decoded_once(schema, param, key):
    """The link of a notification keeps its own percent-encoding."""
    url = f"{schema}://user:pass@localhost/a/b/?{param}={quote(LINK, safe='')}"
    assert N_MGR[schema].parse_url(url)[key] == LINK


def test_link_round_trip():
    """The link is the same after the URL is written and read again."""
    url = f"ntfy://localhost/topic?click={quote(LINK, safe='')}"
    obj = Apprise.instantiate(url)
    assert obj.click == LINK
    assert Apprise.instantiate(obj.url()).click == LINK


@pytest.mark.parametrize(
    "url, attribute",
    [
        ("clicksend://user@15551234567?key={}", "password"),
        ("telesign://user:pass@15551234567?key={}", "password"),
        ("discord://1234/abcd?botname={}", "user"),
        ("fluxer://" + "0" * 24 + "/" + "B" * 64 + "?botname={}", "user"),
        ("fluxer://" + "0" * 24 + "/" + "B" * 64 + "?name={}", "user"),
        ("mmost://localhost/token?botname={}", "user"),
        ("mmost://localhost/token?team={}&mode=bot", "user"),
        ("matrix://localhost/room?token={}", "password"),
    ],
)
def test_login_options_decoded_once(url, attribute):
    """A login given under another option name is decoded once."""
    obj = Apprise.instantiate(url.format(ENCODED))
    assert getattr(obj, attribute) == TEXT


def test_decoded_text():
    """Decoded text is not decoded again, unlike the rest of a URL."""
    value = parse_qsd(f"key= {ENCODED} ")["qsd"]["key"]
    assert value == TEXT
    assert url_decode(value) == TEXT

    # It stays that way when it is trimmed
    assert url_decode(URLDecodedStr(f" {TEXT}/").strip(" /")) == TEXT

    # Decoding a second time is harmless
    assert url_decode(url_decode(ENCODED)) == TEXT

    # Anything else is still decoded
    assert url_decode(TEXT) == "5 off"


@pytest.mark.parametrize("layout", ["child", "sibling", "list"])
def test_yaml_login_kept_as_written(layout):
    """A URL is decoded, but settings written below it are not."""
    login = {"user": "a%40b", "password": "%20%20"}
    url = "json://localhost?user=x&pass=y&:value=1%2C2"
    entry = {
        "child": {url: login},
        "sibling": {url: None, **login},
        "list": {url: [login]},
    }[layout]

    # JSON is valid YAML
    services, _ = ConfigBase.config_parse_yaml(dumps({"urls": [entry]}))
    assert len(services) == 1
    assert services[0].user == "a%40b"
    assert services[0].password == "%20%20"

    # The URL itself is decoded
    assert services[0].payload_extras == {"value": "1,2"}

    # The login is the same after the URL is written and read again
    obj = Apprise.instantiate(services[0].url())
    assert (obj.user, obj.password) == ("a%40b", "%20%20")


@pytest.mark.parametrize(
    "url, setting, attribute, expected",
    [
        # An option, a token, a recipient, a path, a header and a payload entry
        ("ntfy://localhost/topic", "click", "click", TEXT),
        ("ntfy://localhost/topic", "token", "token", TEXT),
        ("spush://token123", "to", "topics", [TEXT]),
        ("json://localhost", "fullpath", "fullpath", TEXT),
        ("json://localhost", "+X-Key", "headers", {"X-Key": TEXT}),
        ("json://localhost", ":key", "payload_extras", {"key": TEXT}),
    ],
)
def test_yaml_settings_kept_as_written(url, setting, attribute, expected):
    """No setting written below a URL is decoded, whatever its kind."""
    content = dumps({"urls": [{url: {setting: TEXT}}]})
    services, _ = ConfigBase.config_parse_yaml(content)
    assert len(services) == 1
    assert getattr(services[0], attribute) == expected


def test_yaml_pass_alias_and_url_login():
    """pass: is kept as written, and a login in the URL is decoded."""
    services, _ = ConfigBase.config_parse_yaml("""
urls:
  - json://localhost:
      user: me
      pass: "%20%20"
  - json://me:%20%20@localhost
  - json://localhost?user=me&pass=5%2520off
""")
    assert [s.password for s in services] == ["%20%20", "  ", TEXT]


def test_text_config_is_decoded():
    """A text configuration only holds URLs, so it is decoded."""
    services, _ = ConfigBase.config_parse_text(
        f"json://me:%20%20@localhost\njson://localhost?user=me&pass={ENCODED}"
    )
    assert [s.password for s in services] == ["  ", TEXT]


def test_yaml_template_value_kept():
    """A template variable used below a URL is not decoded either."""
    config = AppriseConfig()
    assert config.add_config(
        """
template:
  - PW
urls:
  - json://localhost:
      user: me
      password: "${PW}"
""",
        format="yaml",
    )
    aobj = Apprise()
    aobj.add(config)

    service = next(aobj.find(template={"PW": TEXT}))
    assert (service.user, service.password) == ("me", TEXT)

    # So is one used as an option of a URL, or given as pass:
    for entry in (
        "json://localhost?pass=${PW}",
        "json://localhost:\n      pass: '${PW}'",
    ):
        config = AppriseConfig()
        assert config.add_config(
            f"template:\n  - PW\nurls:\n  - {entry}\n", format="yaml"
        )
        aobj = Apprise()
        aobj.add(config)
        assert next(aobj.find(template={"PW": TEXT})).password == TEXT


@pytest.mark.parametrize(
    "url",
    [
        "discord://1234/abcd",
        "slack://T1JJ3T3L2/A1BRTD4JD/TIiajkdnlazkcevi7FQ/#general",
        "tgram://123456789:abcdefg_hijklmnop/12315544",
        "workflow://host:443/workflow1a/signature/",
    ],
)
def test_saved_template_address(url, tmpdir):
    """A template address loads even when it was saved encoded twice."""
    path = tmpdir.mkdir("a b").join("my template.json")
    path.write("{}")
    address = f"file://{quote(str(path))}"

    # As it is written now, and as earlier versions wrote it
    once = quote(address, safe="")
    for value in (once, quote(once, safe="")):
        obj = Apprise.instantiate(f"{url}?template={value}")
        assert obj.template[0].path == str(path)

        # It is still found after the URL is written and read again
        obj = Apprise.instantiate(obj.url())
        assert obj.template[0].path == str(path)


@pytest.mark.parametrize(
    "url, value, user, password",
    [
        # The value fills the whole login and host
        ("json://${A}", f"me:{TEXT}@localhost", "me", TEXT),
        ("json://${A}", f"{TEXT}@localhost", TEXT, None),
        # The value fills the user, or the user and password
        ("json://${A}@localhost", TEXT, TEXT, None),
        ("json://${A}@localhost", f"me:{TEXT}", "me", TEXT),
        ("json://localhost?user=${A}", f"me:{TEXT}", "me", TEXT),
        # The value fills the password, or only a part of it
        ("json://me:${A}@localhost", TEXT, "me", TEXT),
        ("json://me:a%20${A}@localhost", TEXT, "me", f"a {TEXT}"),
    ],
)
def test_template_login_kept(url, value, user, password):
    """A template variable in the login of a URL is kept as supplied."""
    config = AppriseConfig()
    assert config.add_config(
        f"template:\n  - A\nurls:\n  - {url}\n", format="yaml"
    )
    aobj = Apprise()
    aobj.add(config)

    service = next(aobj.find(template={"A": value}))
    assert service.host == "localhost"
    assert (service.user, service.password) == (user, password)

    # The login is the same after the URL is written and read again
    obj = Apprise.instantiate(service.url())
    assert (obj.user, obj.password) == (user, password)


def unmasked_lines(code):
    """Return the line numbers where url() skips url_kwargs().

    It looks for a set of names built by hand, such as {f"+{k}": v ...}.
    """

    def prefixed(key):
        """Return True when a name is a symbol followed by a variable."""
        # Find the text the name starts with
        if isinstance(key, ast.JoinedStr):
            # f"+{name}"
            text = key.values[0]

        elif isinstance(key, ast.BinOp):
            # "+" + name
            text = key.left

        elif isinstance(key, ast.Call) and isinstance(key.func, ast.Attribute):
            # "+{}".format(name)
            text = key.func.value

        else:
            # Built some other way, such as k.value
            return False

        # It has to start with a symbol
        text = getattr(text, "value", None)
        return isinstance(text, str) and text[:1] in tuple("$!*~@^+-:")

    # Only url() is checked, since names built elsewhere are not shown
    return [
        entry.lineno
        for function in ast.walk(ast.parse(code))
        if isinstance(function, ast.FunctionDef) and function.name == "url"
        for entry in ast.walk(function)
        if isinstance(entry, ast.DictComp) and prefixed(entry.key)
    ]


def test_custom_values_use_url_kwargs():
    """Every plugin masks its custom values through url_kwargs()."""
    found = {}
    for path in {inspect.getsourcefile(p) for p in N_MGR.plugins()}:
        with open(path, encoding="utf-8") as source:
            lines = unmasked_lines(source.read())

        if lines:
            found[path] = lines

    assert not found


@pytest.mark.parametrize(
    "key", ['f"+{k}"', 'f"${k}"', '"-{}".format(k)', '":" + k']
)
def test_custom_values_by_hand_found(key):
    """Building the names by hand is noticed, whatever the symbol."""
    code = "def url(self):\n    return {%s: v for k, v in self.a.items()}"
    assert unmasked_lines(code % key) == [2]

    # Names without a symbol are fine
    assert not unmasked_lines(code % "k.value")
    assert not unmasked_lines(code % "str(k)")


def test_new_prefix_supported():
    """A prefix added to our table is decoded and masked like the others."""
    tokens = {
        **parse.QSD_CUSTOM_TOKENS,
        "qsd$": re.compile(r"^\$(?P<key>.*)\s*"),
    }
    with (
        mock.patch.object(parse, "QSD_CUSTOM_TOKENS", tokens),
        mock.patch.object(parse, "QSD_FULL_MODE_KEYS", tuple(tokens)),
    ):
        results = parse.parse_url(f"json://localhost?$id={ENCODED}")

    assert results["qsd$"] == {"id": TEXT}
    assert url_decode(results["qsd$"]["id"]) == TEXT

    # Its values are masked by the same rules
    obj = Apprise.instantiate("json://localhost")
    values = {"id": "abcd", "mode": "fast"}
    assert obj.url_kwargs("$", values, privacy=True) == {
        "$id": "****",
        "$mode": "fast",
    }


def test_custom_names_decoded_once():
    """The name of a custom value is decoded once, like its value."""
    obj = Apprise.instantiate(
        "json://localhost?"
        + "&".join(
            f"{quote(prefix, safe='')}{ENCODED}={ENCODED}" for prefix in "+-:"
        )
    )
    for service in (obj, Apprise.instantiate(obj.url())):
        assert service.headers == {TEXT: TEXT}
        assert service.params == {TEXT: TEXT}
        assert service.payload_extras == {TEXT: TEXT}


@pytest.mark.parametrize(
    "url",
    [
        "discord://1234/abcd?botname=x&:k=v",
        "json://localhost?user=a&pass=b&%2BX-A=c&:k=d&-p=e&method=PUT",
        "spush://token/topic?to=a,b&links=c",
    ],
)
def test_url_fields_plain_text(url):
    """The fields of a URL only hold normal strings."""
    obj = Apprise.instantiate(url)
    for fields in (obj.url_fields(), obj.url_fields(privacy=True)):
        # Anything but an exact str is refused here
        assert yaml.safe_load(yaml.safe_dump(fields)) == fields


# The options url() writes encoded twice:
#  - the schema, the option, and the name parse_url() stores it under
#  - the characters url() does not quote
SAVED_OPTIONS = [
    ("bark", "key", "encryption_key", ""),
    ("echonotify", "secret", "secret", ""),
    ("exotel", "apikey", "apikey", ""),
    ("mailto", "pgppub", "pgp_key", ":\\/"),
    ("mailto", "pgpprv", "pgp_privkey", ":\\/"),
    ("pushward", "key", "encryption_key", ""),
    ("spush", "topic_auth_token", "topic_auth_token", ""),
    ("vapid", "key", "key", ""),
    ("wirepusher", "password", "password", ""),
    ("wirepusher", "pass", "password", ""),
]


@pytest.mark.parametrize("schema, param, key, safe", SAVED_OPTIONS)
@pytest.mark.parametrize(
    "value", ["left right", " left right ", "a+w/d=", TEXT, "50%ab off"]
)
def test_saved_options_restored(schema, param, key, safe, value):
    """An option url() encodes twice is read back exactly as it was."""
    saved = quote(quote(value, safe=safe), safe="")
    results = N_MGR[schema].parse_url(f"{schema}://localhost?{param}={saved}")
    assert results[key] == value


@pytest.mark.parametrize("schema, param, key, safe", SAVED_OPTIONS)
@pytest.mark.parametrize("value", ["left right", "a+w/d=", "50%ab off"])
def test_typed_options_kept(schema, param, key, safe, value):
    """The same option typed by hand only has to be encoded once."""
    typed = quote(value, safe="")
    results = N_MGR[schema].parse_url(f"{schema}://localhost?{param}={typed}")
    assert results[key] == value


@pytest.mark.parametrize(
    "url, param, key",
    [
        ("amqp://localhost", "to", "targets"),
        ("apprise://localhost/token", "tags", "tags"),
        ("ircs://localhost", "to", "targets"),
        ("opush://token", "to", "targets"),
        ("sendgrid://key:me@example.com", "to", "targets"),
        ("sendgrid://key:me@example.com", "cc", "cc"),
        ("sendgrid://key:me@example.com", "bcc", "bcc"),
        ("xmpps://me:pass@localhost", "to", "targets"),
    ],
)
def test_lists_decoded_once(url, param, key):
    """Each entry of a list is decoded once too."""
    schema = url.split(":", 1)[0]
    entries = quote(f"abc,{TEXT}", safe="")
    results = N_MGR[schema].parse_url(f"{url}?{param}={entries}")
    assert {"abc", TEXT} <= set(results[key])


def test_amqp_address_kept():
    """RabbitMQ needs the names in an AMQP 1.0 address to be encoded."""
    address = "/exchanges/amq.direct/my-routing_key%2F123"
    results = N_MGR["amqp"].parse_url(
        f"amqp://localhost?version=1.0&to={quote(address)}"
    )
    assert results["targets"] == [address]


def test_saved_mattermost_targets_restored():
    """url() encodes some entries of ?to= twice; they are read back."""
    targets = ["#general", "50%25"]
    obj = N_MGR["mmost"](token="a" * 24, host="localhost", targets=targets)
    assert "to=%23general%2C50%252525&" in f"{obj.url()}&"

    # The URL does not change if it is read and written again
    again = Apprise.instantiate(obj.url())
    assert again.targets == obj.targets
    assert again.url() == obj.url()


@pytest.mark.parametrize("value", [" left right ", "a+w/d=", TEXT])
def test_options_round_trip(value):
    """A password or key path is the same after a URL is written and read."""
    pytest.importorskip("cryptography")
    obj = N_MGR["wirepusher"](targets="abc123", wp_type="x", password=value)
    assert Apprise.instantiate(obj.url()).password == value

    obj = Apprise.instantiate("mailto://user:pass@example.com")
    obj.pgp_key = obj.pgp_privkey = value
    again = Apprise.instantiate(obj.url())
    assert (again.pgp_key, again.pgp_privkey) == (value, value)


@pytest.mark.parametrize(
    "url, prefix",
    [
        ("goalert://localhost/token?{}", "%2B"),
        ("ifttt://webhook@event?{}", "%2B"),
        ("pagerduty://integration@api?{}", "%2B"),
        ("pagertree://int_" + "a" * 10 + "?{}", "-"),
        ("pinglet://abc123@hostname/acme/deploys?{}", "%2B"),
    ],
)
def test_custom_values_masked(url, prefix):
    """A + or - value is hidden when it looks like a secret."""
    obj = Apprise.instantiate(
        url.format(f"{prefix}api_key=hunter2&{prefix}mode=fast")
    )
    private = obj.url(privacy=True)
    assert "hunter2" not in private
    assert "mode=fast" in private

    # Nothing is lost from the real URL
    assert "api_key=hunter2" in obj.url()


@pytest.mark.parametrize(
    "url",
    [
        "discord://1234/abcd?{}",
        "mailgun://user@localhost.localdomain/" + "a" * 32 + "-bbbbbbbb-c?{}",
        "msg91://" + "t" * 20 + "@" + "a" * 23 + "/15551234567?{}",
        "notifly://apikey/workflow/sub1?{}",
        "pagertree://int_" + "a" * 10 + "?{}",
        "pinglet://abc123@hostname/acme/deploys?{}",
        "slack://T1JJ3T3L2/A1BRTD4JD/TIiajkdnlazkcevi7FQ/#general?{}",
        "sparkpost://user@localhost.localdomain/" + "a" * 32 + "?{}",
        "tgram://123456789:abcdefg_hijklmnop/12315544?{}",
        "workflow://host:443/workflow1a/signature/?{}",
    ],
)
def test_template_values_masked(url):
    """A template value is hidden when it looks like a secret."""
    obj = Apprise.instantiate(
        url.replace("#", "%23").format(":api_key=hunter2&:mode=fast")
    )
    private = obj.url(privacy=True)
    assert "hunter2" not in private
    assert "api_key=" in private

    # A simple value is still readable
    assert "mode=fast" in private

    # Nothing is lost from the real URL
    assert "api_key=hunter2" in obj.url()


@pytest.mark.parametrize(
    "url",
    [
        "discord://1234/abcd",
        "slack://T1JJ3T3L2/A1BRTD4JD/TIiajkdnlazkcevi7FQ/#general",
        "tgram://123456789:abcdefg_hijklmnop/12315544",
        "workflow://host:443/workflow1a/signature/",
    ],
)
def test_template_address_masked(url):
    """The login of a template address is hidden in a private URL."""
    address = "https://alice:mypass@localhost/a.json?token=mytoken"
    obj = Apprise.instantiate(f"{url}?template={quote(address, safe='')}")

    private = obj.url(privacy=True)
    assert "mypass" not in private
    assert "mytoken" not in private

    # The full URL still holds them
    assert "mypass" in obj.url()
    assert "mytoken" in obj.url()


# The options that may be decoded again:
#  - url() encodes them twice, or did in an older release
#  - Home Assistant splits ?to= on a slash, so a slash that belongs to a
#    target is encoded twice
DECODED_AGAIN = {
    *((N_MGR[schema], param) for schema, param, _, _ in SAVED_OPTIONS),
    *(
        (N_MGR[schema], param)
        for schema, param in (
            ("deltachat", "pgppub"),
            ("deltachat", "pgpprv"),
            ("exotel", "key"),
            ("discord", "template"),
            ("guilded", "template"),
            ("hassio", "to"),
            ("slack", "template"),
            ("workflows", "template"),
        )
    ),
}


def collect_text(value):
    """Returns every string found in the results of parse_url()."""
    if isinstance(value, str):
        return [value.lower()]

    if isinstance(value, dict):
        # The query string is only what the plugin was given to read
        value = [v for k, v in value.items() if not k.startswith("qsd")]

    elif not isinstance(value, (list, tuple, set)):
        return []

    return [text for entry in value for text in collect_text(entry)]


def test_every_option_decoded_once():
    """No option of any service is decoded a second time."""
    failed = set()
    for schema in N_MGR.schemas():
        plugin = N_MGR[schema]
        for param in {*plugin.template_args, "to"}:
            if (plugin, param) in DECODED_AGAIN:
                continue

            # ab%41cd turns into abAcd if it is decoded again
            results = plugin.parse_url(
                f"{schema}://localhost/a/b/c?{param}=ab%2541cd"
            )
            if "abacd" in "\n".join(collect_text(results)):
                failed.add(f"{schema}://?{param}=")

    assert not failed


def test_split_path_decoded_once():
    """A path is decoded once, whether or not it was decoded already."""
    assert URLBase.split_path(f"/a/{ENCODED}") == ["a", TEXT]
    assert URLBase.split_path(URLDecodedStr(f"/a/{TEXT}")) == ["a", TEXT]
    assert URLBase.split_path(ENCODED, unquote=False) == [ENCODED]


def test_parsed_url_is_decoded():
    """The host, user and password are decoded, while the path is not."""
    url = f"json://{ENCODED}:{ENCODED}@{ENCODED}/a%2Fb/c"
    results = URLBase.parse_url(url, verify_host=False)
    for key in ("host", "user", "password"):
        assert results[key] == TEXT
        assert url_decode(results[key]) == TEXT

    # The slash inside the first entry does not split it
    assert results["fullpath"] == "/a%2Fb/c"
    assert URLBase.split_path(results["fullpath"]) == ["a/b", "c"]

    # The URL is still one that can be read again
    assert URLBase.parse_url(results["url"], verify_host=False) == {
        **results,
        "qsd": {},
    }

    # The utility only decodes when asked
    assert parse.parse_url(url, verify_host=False)["user"] == ENCODED


def test_password_ahead_of_user_option():
    """A password moved aside by ?user= is decoded once."""
    results = URLBase.parse_url(f"json://{ENCODED}@localhost?user=me")
    obj = URLBase(**results)
    assert obj.user == "me"
    assert obj.password == TEXT

    # A host that is really a token makes no difference
    results = URLBase.parse_url(
        f"json://{ENCODED}@tok_en!x?user=me", verify_host=False
    )
    assert results["password"] == TEXT


@pytest.mark.parametrize(
    "url",
    [
        "apprise://localhost/{}/token12345",
        "goalert://localhost/{}/ab12cd34-ab12-4c5d-8e9f-0123456789ab",
        "gotify://localhost/{}/" + "A" * 15,
        "mmost://localhost/{}/" + "a" * 24,
        "notica://localhost/{}/abc123",
        "pinglet://abc123@localhost/{}/acme/deploys",
    ],
)
def test_server_path_decoded_once(url):
    """The path a server is hosted under is decoded once."""
    for text in (TEXT, "a b"):
        obj = Apprise.instantiate(url.format(quote(text)))
        for service in (obj, Apprise.instantiate(obj.url())):
            assert service.fullpath.strip("/") == text


@mock.patch("requests.post")
def test_server_path_encoded_when_sent(mock_post):
    """The server is sent the same path that was typed in the URL."""
    mock_post.return_value = mock.Mock(status_code=200, content=b"")
    for url in (
        "apprise://localhost/{}/token12345",
        "fluxer://localhost/{}/" + "0" * 24 + "/" + "B" * 64,
        "goalert://localhost/{}/ab12cd34-ab12-4c5d-8e9f-0123456789ab",
        "gotify://localhost/{}/" + "A" * 15,
        "hassio://localhost/?token=long.lived.token&prefix=/{}",
        "hassio://localhost/?token=long.lived.token&prefix=/{}&to=notify.a",
        "mmost://localhost/{}/" + "a" * 24,
        "mmost://team@localhost/{}/" + "a" * 24 + "?mode=bot&to=%2Bchannel",
        "notica://localhost/{}/abc123",
        "pinglet://abc123@localhost/{}/acme/deploys",
        "revolt://localhost/" + "b" * 64 + "/" + "0" * 26 + "?path=/{}/",
    ):
        # Text that looks encoded, and symbols that a URL gives a meaning to
        for path in (ENCODED, "a%3Fb%23c", "%7Bname%7D", "a%20b"):
            obj = Apprise.instantiate(url.format(path))
            assert obj.notify(body="test")
            assert f"/{path}/" in mock_post.call_args[0][0]


def test_list_of_decoded_text():
    """Only the entries that are not decoded yet are decoded."""
    entries = parse.parse_list([URLDecodedStr(f"{TEXT},b"), "c%20d"])
    assert [url_decode(x) for x in entries] == [TEXT, "b", "c d"]


def test_decoded_text_copied():
    """Decoded text stays protected when it is copied."""
    results = N_MGR["json"].parse_url(f"json://me:{ENCODED}@localhost")
    for copied in (deepcopy(results), pickle.loads(pickle.dumps(results))):
        assert Apprise.instantiate(copied).password == TEXT


def test_encoded_bot_token():
    """A bot token may have encoded digits, the same as any other text."""
    for schema in ("bale", "tgram", "zalo"):
        token = "123456789:" + "a" * 35
        url = f"{schema}://12345678%39:{'a' * 35}/12315544"
        results = N_MGR[schema].parse_url(url)
        assert token in (results.get("token"), results.get("bot_token"))


def test_url_assembly_encodes_decoded_text():
    """Decoded text is encoded again, and anything else is left alone."""
    login = "p@ss:w/rd"
    url = parse.url_assembly(
        schema="json",
        user=URLDecodedStr("me+you"),
        password=URLDecodedStr(login),
        host=URLDecodedStr("[::1]"),
        port=80,
        fullpath="/a%20b",
    )
    assert url == "json://me+you:p%40ss%3Aw%2Frd@[::1]:80/a%20b"
    assert URLBase.parse_url(url)["password"] == login

    # A colon is not mistaken for the start of a port
    assert (
        parse.url_assembly(schema="json", host=URLDecodedStr("a:b"))
        == "json://a%3Ab"
    )

    # A normal string is expected to be encoded already
    assert (
        parse.url_assembly(schema="json", user="a%20b", host="localhost")
        == "json://a%20b@localhost"
    )


def test_plugins_leave_decoding_to_the_parser():
    """No plugin decodes a value that parse_url() already decoded."""
    failed = []
    for path in sorted(PLUGINS.glob("**/*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue

            # Text such as NotifyJSON.parse_list or url_decode
            name = ast.unparse(node.func)
            old = re.search(r"\.(unquote|parse_list|parse_phone_no)$", name)
            again = (
                name == "url_decode"
                # normalize= is for options that are encoded twice
                and not node.keywords
                and re.fullmatch(
                    r"results(\[|\.get\()'(host|user|password|qsd)'.*",
                    ast.unparse(node.args[0]),
                )
            )
            if old or again:
                failed.append(f"{path.name}: {ast.unparse(node)}")

    assert not failed


@pytest.mark.parametrize("decode, reason", [(0, "not read"), (2, "twice")])
def test_decoding_mistakes_found(decode, reason):
    """The shared URL tester notices a value decoded wrongly."""

    class Mistake(NotifyBase):
        @staticmethod
        def parse_url(url):
            results = NotifyBase.parse_url(url, verify_host=False)
            value = re.search(r"key=([^&]*)", url).group(1)
            for _ in range(decode):
                value = parse.unquote(value)

            results["key"] = value
            return results

    with pytest.raises(AssertionError, match=reason):
        assert_decoded_once(Mistake, "json://localhost?key=abc")


def test_path_and_refusal_mistakes_found():
    """The shared URL tester checks the path, and what is refused."""

    class Rebuilt(NotifyBase):
        @staticmethod
        def parse_url(url):
            results = NotifyBase.parse_url(url)
            if results:
                entries = NotifyBase.split_path(results["fullpath"])
                results["fullpath"] = "/".join(entries)

            return results

    with pytest.raises(AssertionError, match="twice"):
        assert_decoded_once(Rebuilt, "json://localhost/abc")

    class Refused(NotifyBase):
        @staticmethod
        def parse_url(url):
            if "%" in url:
                return None

            results = NotifyBase.parse_url(url)
            results["key"] = results["qsd"]["key"]
            return results

    with pytest.raises(AssertionError, match="not read"):
        assert_decoded_once(Refused, "json://localhost?key=abc")


def test_writing_mistakes_found():
    """The shared URL tester notices a value url() does not encode."""

    class Raw(NotifyBase):
        def url(self, *args, **kwargs):
            return f"json://{self.user}@localhost"

        @property
        def url_identifier(self):
            return self.user

    with (
        mock.patch.object(
            Apprise,
            "instantiate",
            lambda url: Raw(**NotifyBase.parse_url(url)),
        ),
        pytest.raises(AssertionError, match="Encode each value"),
    ):
        assert_written_encoded("json://user@localhost")


@pytest.mark.parametrize(
    "url, attribute, expected",
    [
        ("sfr://a%40b%2Fc:pass@space/0612345678", "user", "a@b/c"),
        ("freemobile://a%40b%23c@pass", "user", "a@b#c"),
        ("46elks://user:pass@My%2FApp%23/+15551234567", "source", "My/App#"),
        ("voipms://pass:a%23b@example.com/15551234567", "email", None),
        ("pushdeer://a%40b/" + "a" * 32, "host", "a@b"),
        ("blink1://ab%2Fcd", "serial", None),
        ("rocket://localhost/#a?webhook=a/b@c", "webhook", "a/b@c"),
        (
            "ntfy://topic?attach=http://localhost/a&filename=b%2F",
            "filename",
            "a",
        ),
    ],
)
def test_written_value_read_back(url, attribute, expected):
    """A value with a reserved character survives url()."""
    obj = Apprise.instantiate(url)
    if expected is None:
        # The plugin tidies or refuses this one, but never writes it raw
        assert obj is None or "#" not in obj.url()
        return

    assert getattr(obj, attribute) == expected
    again = Apprise.instantiate(obj.url())
    assert getattr(again, attribute) == expected
    assert again.url() == obj.url()


@pytest.mark.parametrize(
    "targets, expected",
    [("a/b", ["a", "b"]), ("a%2Fb/c", ["a/b", "c"])],
)
def test_slash_between_targets_kept(targets, expected):
    """Only a slash inside of a target is encoded, not one between two."""
    obj = Apprise.instantiate(f"pbul://{'a' * 32}/{targets}")
    assert list(obj.targets) == expected
    assert f"/{targets}/?" in obj.url()


@pytest.mark.parametrize(
    "entries, expected",
    [([], "/"), (["a", "b"], "/a/b/"), (["a/", "/", "b/c"], "/a/b/c/")],
)
def test_join_path(entries, expected):
    """Path entries are joined without an empty one."""
    path = URLBase.join_path(entries)
    assert path == expected
    assert isinstance(path, URLDecodedStr)


class Demo(NotifyBase):
    """A plugin to put URLs together with."""

    protocol = "demo"
    secure_protocol = ("demos", "demosecure")


@pytest.mark.parametrize(
    "kwargs, expected",
    [
        # Everything is taken from the plugin
        ({}, "demos://a%40b:p%2Fw@localhost:8080/"),
        # The first target takes the place of a missing host
        (
            {"user": "", "host": "", "targets": ["a@b", "c"]},
            "demos://a%40b/c/",
        ),
        ({"user": "", "host": ""}, "demos://"),
        # Our login and port only go with our own host
        ({"host": "token"}, "demos://token/"),
        ({"user": "me", "host": "token"}, "demos://me@token/"),
        (
            {"user": "me", "password": "x", "host": "h", "port": 1},
            "demos://me:x@h:1/",
        ),
        # A port is always written, and does not have to be a number
        ({"port": 443}, "demos://a%40b:p%2Fw@localhost:443/"),
        ({"host": "123", "port": "a/b"}, "demos://123:a%2Fb/"),
        # Numbers can be used as they are
        (
            {"user": 1, "password": 2, "host": 3, "targets": [4, 0]},
            "demos://1:2@3/4/0/",
        ),
        ({"host": "h", "targets": 5}, "demos://h/5/"),
        # A path keeps its slashes, and a target does not
        (
            {"user": "", "path": "a//b", "targets": "c/d"},
            "demos://localhost:8080/a/b/c%2Fd/",
        ),
        # What targets often start with is easy to read
        (
            {
                "user": "",
                "targets": ["#a#b", "@c", "+1", "x-y:z", "(!)", "", None],
            },
            "demos://localhost:8080/#a%23b/@c/+1/x-y:z/(!)/",
        ),
        ({"schema": "other", "user": ""}, "other://localhost:8080/"),
        # An IPv6 address keeps its colons
        ({"host": "[::1]"}, "demos://[::1]/"),
        ({"host": "a@b/c:d"}, "demos://a%40b%2Fc%3Ad/"),
    ],
)
def test_construct_url(kwargs, expected):
    """A URL is put together from what is given, and what the plugin holds."""
    obj = Demo(
        schema="demos", user="a@b", password="p/w", host="localhost", port=8080
    )
    url = obj.construct_url(params={"key": "a&b"}, **kwargs)
    base, _, query = url.partition("?")
    assert base == expected

    # Our own options are joined by the common ones
    assert query.startswith("key=a%26b&")
    assert "overflow=upstream" in query


def test_construct_url_privacy():
    """The password is hidden, and a hidden value stays readable."""
    obj = Demo(schema="demo", user="me", password="secret", host="localhost")
    url = obj.construct_url(targets=["****", "a...b"], privacy=True)
    assert url.startswith("demo://me:****@localhost/****/a...b/?")


def test_target_privacy():
    """Targets are only hidden if a plugin says they are secret."""
    obj = Demo(schema="demo", host="localhost")
    options = {"targets": ["secret", 1234], "privacy": True}
    assert "localhost/secret/1234/?" in obj.construct_url(**options)

    options["target_privacy"] = PrivacyMode.Outer
    assert "localhost/s...t/1...4/?" in obj.construct_url(**options)

    options["privacy"] = False
    assert "localhost/secret/1234/?" in obj.construct_url(**options)


def test_password_privacy():
    """A plugin can choose to show part of a password."""
    obj = Demo(schema="demo", user="me", password="secret", host="localhost")
    url = obj.construct_url(password_privacy=PrivacyMode.Outer, privacy=True)
    assert url.startswith("demo://me:s...t@localhost/?")

    # Without a policy, there is nothing to hide
    url = obj.construct_url(password_privacy=None, privacy=True)
    assert url.startswith("demo://me:secret@localhost/?")


@pytest.mark.parametrize("port", ["", ":0", ":443", ":80", ":8080"])
def test_port_kept(port):
    """A port is in the URL only if there was one."""
    for schema in ("jsons", "json", "xml", "form", "gotifys"):
        url = f"{schema}://user:pass@localhost{port}/token"
        obj = Apprise.instantiate(url)
        assert f"@localhost{port}/" in obj.url()

    # The same goes for every other kind of URL
    where = {"host": "localhost", "port": port[1:] or None}
    assert f"//localhost{port}/" in URLBase(schema="http", **where).url()
    for kind in (AttachHTTP, ConfigHTTP):
        assert f"//localhost{port}/" in kind(**where).url()


@pytest.mark.parametrize("login", ["user:@", "user@", "user:pass@", ""])
def test_login_kept(login):
    """A login is written the way it was typed."""
    obj = Apprise.instantiate(f"json://{login}localhost/")
    assert obj.url().startswith(f"json://{login}localhost/")


def test_empty_password_loads_again():
    """Nextcloud Talk needs a password, which may be empty."""
    obj = Apprise.instantiate("nctalk://user:@localhost/room")
    assert Apprise.instantiate(obj.url()).url() == obj.url()


def test_bluesky_without_password():
    """The server does not take the place of a missing password."""
    obj = Apprise.instantiate("bluesky://user@/")
    assert obj.url().startswith("bsky://user@/?")


@pytest.mark.parametrize("entity", ["route", "other", "a/b", ""])
def test_splunk_entity_kept(entity):
    """An entity ID is kept, even one that is the same as the routing key."""
    obj = Apprise.instantiate(f"splunk://route@abc123/{entity}")
    assert Apprise.instantiate(obj.url()).entity_id == obj.entity_id


def test_ntfy_filename_without_name():
    """A filename that is only a folder is left out."""
    results = N_MGR["ntfy"].parse_url(
        "ntfy://localhost/topic/?attach=a%20b&filename=folder/"
    )
    assert results["filename"] is None


@pytest.mark.parametrize("port", ["", ":5222", ":8080"])
def test_xmpp_port_kept(port):
    """XMPP keeps a port only if there was one."""
    pytest.importorskip("slixmpp")
    obj = Apprise.instantiate(f"xmpps://user:pass@localhost{port}/token")
    assert f"@localhost{port}/" in obj.url()


@pytest.mark.parametrize(
    "url",
    ["irc://irc.libera.chat:6667/#a", "ircs://irc.efnet.org:6697/#a"],
)
def test_irc_port_keeps_security(url):
    """A port that was typed keeps the security of the connection too."""
    obj = Apprise.instantiate(url)
    again = Apprise.instantiate(obj.url())
    assert (again.port, again.secure) == (obj.port, obj.secure)
    assert again.auth_mode == obj.auth_mode


def test_leading_hash_read_by_plugin():
    """A plugin reads a # in front of a target on its own as well."""
    results = NotifyBase.parse_url("demo://localhost/#a/b")
    assert URLBase.split_path(results["fullpath"]) == ["#a", "b"]


@pytest.mark.parametrize("port", ["", ":8443"])
def test_rocketchat_webhook_with_port(port):
    """A webhook is found with or without a port after the host."""
    obj = Apprise.instantiate(f"rockets://web/token@localhost{port}/@user/")
    assert obj.webhook == "web/token"
    assert Apprise.instantiate(obj.url()).url() == obj.url()


def test_irc_channel_key():
    """A channel key reads back the same."""
    obj = Apprise.instantiate("irc://localhost/#chan:pa%2Fss")
    assert obj.channels == {"chan": "pa/ss"}
    assert Apprise.instantiate(obj.url()).channels == obj.channels


@pytest.mark.parametrize(
    "fullpath, expected",
    [
        ("/hook", "/hook"),
        ("/hook/", "/hook/"),
        ("hook", "/hook"),
        ("/a,b/c", "/a,b/c"),
        ("/a%2Fb/c d", "/a%2Fb/c%20d"),
    ],
)
def test_construct_url_fullpath(fullpath, expected):
    """A path that is still encoded is written as it is."""
    obj = URLBase(schema="http", host="localhost")
    url = obj.construct_url(fullpath=fullpath)
    assert url == f"http://localhost{expected}"

    # A target is always apart from the path
    url = obj.construct_url(fullpath=fullpath, targets="t")
    assert url == f"http://localhost{expected.rstrip('/')}/t/"


@pytest.mark.parametrize("kind", [ConfigHTTP, AttachHTTP])
@pytest.mark.parametrize(
    "address",
    ["localhost/config.yaml", "localhost/get/key/", "[::1]:8080/a", "[::1]/"],
)
def test_web_address_kept(kind, address):
    """A config or attachment keeps its address, and loads again."""
    obj = kind(**kind.parse_url(f"https://{address}"))
    assert obj.url().split("?")[0] == f"https://{address}"
    assert kind(**kind.parse_url(obj.url())).url() == obj.url()


@pytest.mark.parametrize("kind", [ConfigHTTP, ConfigFile])
def test_config_format_kept(kind):
    """The format of a config loads again."""
    where = {"host": "localhost"} if kind is ConfigHTTP else {"path": "/a"}
    obj = kind(format="yaml", **where)
    assert "format=yaml" in obj.url()
    assert kind(**kind.parse_url(obj.url())).config_format == "yaml"


def test_hidden_values_are_readable():
    """What is hidden is never written as %2A%2A%2A%2A."""
    options = "?+X-Token=abc&+X-Mode=fast"
    obj = Apprise.instantiate(f"json://user:pass@localhost/{options}")
    url = obj.url(privacy=True)
    assert "user:****@" in url
    assert "X-Token=****" in url

    results = AttachHTTP.parse_url(f"https://localhost/a{options}&token=abc")
    url = AttachHTTP(**results).url(privacy=True)
    assert "X-Token=****" in url
    assert "&token=****" in url


def test_url_without_options():
    """A question mark is only written ahead of an option."""
    obj = URLBase(schema="http", host="localhost")
    assert obj.construct_url() == "http://localhost/"
