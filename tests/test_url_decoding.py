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
import inspect
from json import dumps
import re
from unittest import mock
from urllib.parse import quote

import pytest
import yaml

from apprise import Apprise, AppriseConfig
from apprise.config.base import ConfigBase
from apprise.manager_plugins import NotificationManager
from apprise.url import URLBase
from apprise.utils import parse
from apprise.utils.parse import URLDecodedStr, parse_qsd

# Grant access to our Notification Manager Singleton
N_MGR = NotificationManager()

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
    assert URLBase.unquote(value) == TEXT

    # It stays that way when it is trimmed, and ends up as plain text
    assert URLBase.unquote(URLDecodedStr(f" {TEXT}/").strip(" /")) == TEXT
    assert type(URLBase.unquote(value)) is str

    # Anything else is still decoded
    assert URLBase.unquote(TEXT) == "5 off"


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
    assert URLBase.unquote(results["qsd$"]["id"]) == TEXT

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
            ("mmost", "to"),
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
