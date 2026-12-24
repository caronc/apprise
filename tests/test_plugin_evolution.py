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

from json import loads
import logging
from timeit import default_timer
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, NotifyFormat
from apprise.conversion import MAX_LINK_DEPTH
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.evolution import NotifyEvolution

logging.disable(logging.CRITICAL)

# ---------------------------------------------------------------------------
# URL-based tests — exercised by AppriseURLTester
# ---------------------------------------------------------------------------

apprise_url_tests = (
    # No host — parse_url returns None
    (
        "evolution://",
        {
            "instance": None,
        },
    ),
    # No host, explicit empty credentials
    (
        "evolution://:@/",
        {
            "instance": None,
        },
    ),
    # Missing apikey (no user field)
    (
        "evolution://hostname/myinstance/5511999999999",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Missing instance (single path entry treated as instance; no phone left)
    (
        "evolution://myapikey@hostname/5511999999999",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Missing phone number
    (
        "evolution://myapikey@hostname/myinstance",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Invalid phone number
    (
        "evolution://myapikey@hostname/myinstance/notaphone",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Valid HTTP — minimal
    (
        "evolution://myapikey@hostname/myinstance/5511999999999",
        {
            "instance": NotifyEvolution,
            "privacy_url": (
                "evolution://m...y@hostname/myinstance/5511999999999"
            ),
        },
    ),
    # Valid HTTPS
    (
        "evolutions://myapikey@hostname/myinstance/5511999999999",
        {
            "instance": NotifyEvolution,
            "privacy_url": (
                "evolutions://m...y@hostname/myinstance/5511999999999"
            ),
        },
    ),
    # Custom port
    (
        "evolution://myapikey@hostname:8080/myinstance/5511999999999",
        {
            "instance": NotifyEvolution,
            "privacy_url": (
                "evolution://m...y@hostname:8080/myinstance/5511999999999"
            ),
        },
    ),
    # Multiple targets
    (
        "evolution://myapikey@hostname/myinstance/5511999999999/5521888888888",
        {
            "instance": NotifyEvolution,
        },
    ),
    # Target via ?to=
    (
        "evolution://myapikey@hostname/myinstance/5511999999999"
        "?to=5521888888888",
        {
            "instance": NotifyEvolution,
        },
    ),
    # Force HTTP error
    (
        "evolution://myapikey@hostname/myinstance/5511999999999",
        {
            "instance": NotifyEvolution,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    # Unknown HTTP response code
    (
        "evolution://myapikey@hostname/myinstance/5511999999999",
        {
            "instance": NotifyEvolution,
            "response": False,
            "requests_response_code": 999,
        },
    ),
    # Connection exceptions
    (
        "evolution://myapikey@hostname/myinstance/5511999999999",
        {
            "instance": NotifyEvolution,
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_evolution_urls():
    """NotifyEvolution() Apprise URLs."""
    AppriseURLTester(tests=apprise_url_tests).run_all()


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


def test_plugin_evolution_parse_url_no_path():
    """NotifyEvolution.parse_url() returns instance=None when path is empty."""
    result = NotifyEvolution.parse_url("evolution://key@host")
    assert result is not None
    assert result["instance"] is None


def test_plugin_evolution_edge_cases():
    """NotifyEvolution() direct instantiation edge cases."""

    # No apikey
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyEvolution(
            apikey=None, instance="inst", targets=["5511999999999"]
        )

    # Blank apikey
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyEvolution(
            apikey="   ", instance="inst", targets=["5511999999999"]
        )

    # No instance
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyEvolution(apikey="key", instance=None, targets=["5511999999999"])

    # No targets
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyEvolution(apikey="key", instance="inst", targets=[])

    # All targets invalid
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyEvolution(
            apikey="key", instance="inst", targets=["notaphone", "xx"]
        )


# ---------------------------------------------------------------------------
# send() payload and header verification
# ---------------------------------------------------------------------------


@mock.patch("requests.post")
def test_plugin_evolution_send(mock_post):
    """NotifyEvolution() verifies POST payload and headers."""

    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    obj = Apprise.instantiate(
        "evolution://MYAPIKEY@localhost:8080/myinstance/5511999999999"
    )
    assert isinstance(obj, NotifyEvolution)

    assert bool(obj.notify(body="Hello World", title="Test")) is True
    assert mock_post.call_count == 1

    # Verify URL
    call = mock_post.call_args
    assert "localhost:8080" in call[0][0]
    assert "/message/sendText/myinstance" in call[0][0]

    # Verify headers
    headers = call[1]["headers"]
    assert headers["apikey"] == "MYAPIKEY"
    assert headers["Content-Type"] == "application/json"

    # Verify payload
    payload = loads(call[1]["data"])
    assert payload["number"] == "5511999999999"
    assert "Hello World" in payload["text"]


@mock.patch("requests.post")
def test_plugin_evolution_multiple_targets(mock_post):
    """NotifyEvolution() sends one request per target."""

    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    obj = Apprise.instantiate(
        "evolution://key@host/inst/5511111111111/5522222222222/5533333333333"
    )
    assert isinstance(obj, NotifyEvolution)
    assert len(obj) == 3

    assert bool(obj.notify(body="msg")) is True
    assert mock_post.call_count == 3

    numbers = [loads(c[1]["data"])["number"] for c in mock_post.call_args_list]
    assert "5511111111111" in numbers
    assert "5522222222222" in numbers
    assert "5533333333333" in numbers


@mock.patch("requests.post")
def test_plugin_evolution_partial_failure(mock_post):
    """NotifyEvolution() returns False if any target fails."""

    r_ok = requests.Request()
    r_ok.status_code = requests.codes.ok
    r_ok.content = b""

    r_err = requests.Request()
    r_err.status_code = requests.codes.internal_server_error
    r_err.content = b"error"

    mock_post.side_effect = [r_ok, r_err]

    obj = Apprise.instantiate(
        "evolution://key@host/inst/5511111111111/5522222222222"
    )
    assert bool(obj.notify(body="msg")) is False
    assert mock_post.call_count == 2


@mock.patch("requests.post")
def test_plugin_evolution_title_in_body(mock_post):
    """NotifyEvolution() merges the title into the body via Apprise."""

    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    obj = Apprise.instantiate("evolution://key@host/inst/5511999999999")
    assert bool(obj.notify(body="body text", title="My Title")) is True

    payload = loads(mock_post.call_args[1]["data"])
    assert "My Title" in payload["text"]
    assert "body text" in payload["text"]


@mock.patch("requests.post")
def test_plugin_evolution_https(mock_post):
    """NotifyEvolution() uses HTTPS when evolutions:// schema is given."""

    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    obj = Apprise.instantiate(
        "evolutions://key@secure.host/inst/5511999999999"
    )
    assert isinstance(obj, NotifyEvolution)
    assert obj.secure is True

    assert bool(obj.notify(body="secure msg")) is True
    url = mock_post.call_args[0][0]
    assert url.startswith("https://")


@mock.patch("requests.post")
def test_plugin_evolution_html_to_markdown_hardening(mock_post):
    """Test edge cases in the CommonMark-to-WhatsApp dialect
    adaptation."""

    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok
    mock_post.return_value.content = b"{}"
    mock_post.return_value.text = "{}"

    def notify(body):
        """Send one HTML body through the configured Evolution plugin."""
        aobj = Apprise()
        assert aobj.add("evolutions://key@host/inst/5511999999999")
        assert (
            bool(aobj.notify(body=body, body_format=NotifyFormat.HTML)) is True
        )
        payload = loads(mock_post.call_args_list[-1][1]["data"])
        mock_post.reset_mock()
        return payload["text"]

    # Convert CommonMark emphasis to WhatsApp delimiters.
    assert notify("<b>hello</b> <i>world</i>") == "*hello* _world_"

    # Adjacent nested tags flatten to CommonMark italic around bold.
    assert notify("<b><i>x</i></b>") == "_*x*_"

    # Non-adjacent nesting and sibling spans are unaffected.
    assert notify("<b>bold <i>italic</i> still bold</b>") == (
        "*bold _italic_ still bold*"
    )
    # Adjacent bold tags retain their ambiguous middle markers as literals.
    assert notify("<b>A</b><b>B</b>") == "*A****B*"

    # Map inline and fenced code to WhatsApp's monospace syntax.
    assert notify("<code>inline</code>") == "```inline```"
    assert notify("<pre><code>block code</code></pre>") == (
        "```\nblock code\n```"
    )

    # Preserve link labels beside WhatsApp's auto-linked URL.
    assert (
        notify('<a href="https://example.com/x">click here</a>')
        == "click here (https://example.com/x)"
    )

    # Direct WhatsApp Markdown remains unchanged.
    aobj = Apprise()
    assert aobj.add("evolutions://key@host/inst/5511999999999")
    assert bool(aobj.notify(body="*already* whatsapp-bound markdown")) is True
    payload = loads(mock_post.call_args_list[-1][1]["data"])
    assert payload["text"] == "*already* whatsapp-bound markdown"
    mock_post.reset_mock()

    # Drop CommonMark escapes unsupported by WhatsApp.
    assert notify("<p>literal * asterisk</p>") == "literal * asterisk"

    f = NotifyEvolution._commonmark_to_whatsapp

    # Preserve unmatched backticks as literal text.
    assert f("text ``unterminated") == "text ``unterminated"

    # Collapse runs of three or more backticks without dropping spaces.
    # Three backticks collapse to two.
    assert f("`` code```here ``") == "``` code``here ```"
    # Longer backtick runs also collapse to two in one substitution.
    assert f("````` content```` end `````") == "``` content`` end ```"

    # Preserve an opener with no closer.
    assert f("****x") == "****x"

    # Preserve unmatched markers in a complete body.
    assert f("**unterminated") == "**unterminated"
    assert f("**") == "**"

    # User-provided Private Use text must not collide with placeholders.
    marker = chr(0xE000)
    attack = f"before {marker}0{marker} after"
    assert f(attack) == attack
    assert f(f"*bold* {attack}") == f"_bold_ {attack}"

    # Preserve an incomplete link as literal text.
    assert f("[text](<https://example.com/unterminated") == (
        "[text](<https://example.com/unterminated"
    )

    # Resolve CommonMark escapes inside WhatsApp link destinations.
    assert f("[click](<https://e/x\\>y>)") == "click (https://e/x>y)"

    # A link with no text at all -- the bare URL is kept on its own
    # rather than emitting a dangling " (url)".
    assert f("[](<https://example.com/x>)") == "https://example.com/x"

    # Convert a leading title heading to bold.
    assert f("# Heading\nbody") == "*Heading*\nbody"

    # A genuine heading appearing later in the body (e.g. from an HTML
    # <h2> elsewhere in the source, not just a merged title) also
    # converts -- headings are not limited to the first line.
    assert f("intro\n## Real heading\nmore text") == (
        "intro\n*Real heading*\nmore text"
    )

    # A "#"-prefixed line inside a fenced code block must stay literal.
    assert f("intro\n```\n# not a heading\ncode\n```\nend") == (
        "intro\n```\n# not a heading\ncode\n```\nend"
    )

    # Same for an inline code span.
    assert f("see `# not code` here") == "see ```# not code``` here"

    # A genuine heading appearing after a code span that has already
    # closed must still convert. The span cursor has to advance past
    # the already-finished span, instead of treating the heading as
    # still inside it.
    assert f("`code` end\n# Heading\nmore") == (
        "```code``` end\n*Heading*\nmore"
    )

    # The framework merges titles as headings, which WhatsApp renders bold.
    aobj = Apprise()
    assert aobj.add("evolutions://key@host/inst/5511999999999")
    assert (
        bool(
            aobj.notify(
                body="<b>hello</b>",
                title="My Title",
                body_format=NotifyFormat.HTML,
            )
        )
        is True
    )
    payload = loads(mock_post.call_args_list[-1][1]["data"])
    assert payload["text"] == "*My Title*\n*hello*"
    mock_post.reset_mock()

    # Title that reduces to an empty string after stripping leading heading
    # and list characters (html_to_markdown converts "  - " to "-").
    # The heading is skipped and the title field is cleared regardless.
    assert (
        bool(
            aobj.notify(
                body="<b>hello</b>",
                title="  - ",
                body_format=NotifyFormat.HTML,
            )
        )
        is True
    )
    payload = loads(mock_post.call_args_list[-1][1]["data"])
    assert payload["text"] == "*hello*"
    mock_post.reset_mock()


@mock.patch("requests.post")
def test_plugin_evolution_markdown_dialect_conversion(
    mock_post,
):
    """Declared Markdown gets WhatsApp dialect completion."""

    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok
    mock_post.return_value.content = b"{}"

    aobj = Apprise()
    assert aobj.add("evolution://key@host/inst/5511999999999")

    assert (
        bool(
            aobj.notify(
                body="*bold* [click here](<https://example.com/x>)",
                body_format=NotifyFormat.MARKDOWN,
            )
        )
        is True
    )
    payload = loads(mock_post.call_args_list[-1][1]["data"])
    assert payload["text"] == "_bold_ click here (https://example.com/x)"

    # Directly verify the hook leaves unsupported formats unchanged.
    inst = aobj[0]
    body = "*bold*"
    assert inst.dialect_convert(body, NotifyFormat.HTML) == body


def test_plugin_evolution_literal_backslash():
    """Only a backslash that escapes something is removed."""
    f = NotifyEvolution._commonmark_to_whatsapp

    # Escapes are removed, but a backslash that escapes nothing is kept
    assert f("5 \\* 3") == "5 * 3"
    assert f("# C:\\Temp\\") == "*C:\\Temp\\*"

    # A backslash at the end of a line only marks a line break
    assert f("a\\\nb") == "a\nb"


def test_plugin_evolution_bare_link_and_autolink_dialect():
    """Bare-paren links and standalone autolinks convert safely."""

    # Bare destinations convert without treating URL punctuation as emphasis.
    assert (
        NotifyEvolution._commonmark_to_whatsapp("[click here](https://a*b)")
        == "click here (https://a*b)"
    )

    # A destination containing whitespace remains literal.
    assert (
        NotifyEvolution._commonmark_to_whatsapp("[label](has space)")
        == "[label](has space)"
    )

    # An unfinished destination also remains literal.
    assert (
        NotifyEvolution._commonmark_to_whatsapp("[label](unterminated")
        == "[label](unterminated"
    )

    # WhatsApp autolinks the URL after its brackets are removed.
    assert (
        NotifyEvolution._commonmark_to_whatsapp("see <https://a*b> now")
        == "see https://a*b now"
    )

    # A "<" that never forms a valid scheme is passed through literally.
    assert NotifyEvolution._commonmark_to_whatsapp("a < b") == "a < b"

    # An unfinished autolink stays literal, including its inner ``*``.
    assert (
        NotifyEvolution._commonmark_to_whatsapp("see <https://a*b end")
        == "see <https://a*b end"
    )


def test_plugin_evolution_nested_angle_link():
    """Keep the outer link when a nested angle link is invalid."""

    # Retire only the invalid inner label so the outer link still converts.
    body = "[OUTER [INNER](<badstuff)](https://example.com)"
    assert NotifyEvolution._commonmark_to_whatsapp(body) == (
        "OUTER [INNER](<badstuff) (https://example.com)"
    )


def test_plugin_evolution_stray_bracket_retires_opener():
    """A "]" with no "(" must retire its "[" instead of leaving it
    pending for a later, unrelated link to reuse."""

    # No "(" ever follows the first "]", so "[label]" is not a link and
    # must not be spliced into the later, unrelated "](https://...)".
    body = "[label] and ](https://example.com) end"
    assert (
        NotifyEvolution._commonmark_to_whatsapp(body)
        == "[label] and ](https://example.com) end"
    )


@mock.patch("requests.post")
def test_plugin_evolution_overflow_split_code_fence(mock_post):
    """Ensure split code never leaves a dangling WhatsApp fence."""

    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok
    mock_post.return_value.content = b"{}"

    aobj = Apprise()
    assert aobj.add("evolutions://key@host/inst/5511999999999?overflow=split")

    content = "line.with.dots-and-dashes_under " * 2000
    assert (
        bool(
            aobj.notify(
                body=f"<pre>{content}</pre>", body_format=NotifyFormat.HTML
            )
        )
        is True
    )
    texts = [loads(c[1]["data"])["text"] for c in mock_post.call_args_list]
    assert len(texts) >= 2
    for text in texts:
        # Each delivered chunk must avoid an unmatched WhatsApp code fence.
        assert "```" not in text


def test_plugin_evolution_deeply_nested_links():
    """Deeply nested link labels convert quickly and keep their text."""
    depth = 20000
    body = "[" * depth + "x" + "](u)" * depth

    start = default_timer()
    result = NotifyEvolution._commonmark_to_whatsapp(body)
    assert default_timer() - start < 5

    # Only the outer labels become links; the rest stay as plain text
    assert result.count("](u)") == depth - MAX_LINK_DEPTH
