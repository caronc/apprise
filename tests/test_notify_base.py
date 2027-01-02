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

import asyncio
from datetime import datetime, timedelta
import glob

# Disable logging for a cleaner testing output
import logging
import time
from timeit import default_timer

import pytest

from apprise import (
    AppriseAsset,
    AppriseAttachment,
    NotifyFormat,
    NotifyImageSize,
    NotifyType,
)
from apprise.common import OverflowMode
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins import NotifyBase

logging.disable(logging.CRITICAL)


def test_notify_base():
    """
    API: NotifyBase() object

    """

    # invalid types throw exceptions
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyBase(**{"format": "invalid"})

    # invalid types throw exceptions
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyBase(**{"overflow": "invalid"})

    # Bad port information
    nb = NotifyBase(port="invalid")
    assert nb.port is None

    nb = NotifyBase(port=10)
    assert nb.port == 10

    assert isinstance(nb.url(), str)
    assert str(nb) == nb.url()

    with pytest.raises(NotImplementedError):
        # Each sub-module is that inherits this as a parent is required to
        # over-ride this function. So direct calls to this throws a not
        # implemented error intentionally
        nb.send("test message")

    # Throttle overrides..
    nb = NotifyBase()
    nb.request_rate_per_sec = 0.0
    start_time = default_timer()
    nb.throttle()
    elapsed = default_timer() - start_time
    # Should be a very fast response time since we set it to zero but we'll
    # check for less then 500 to be fair as some testing systems may be slower
    # then other
    assert elapsed < 0.5

    # Concurrent calls should achieve the same response
    start_time = default_timer()
    nb.throttle()
    elapsed = default_timer() - start_time
    assert elapsed < 0.5

    nb = NotifyBase()
    nb.request_rate_per_sec = 1.0

    # Set our time to now
    start_time = default_timer()
    nb.throttle()
    elapsed = default_timer() - start_time
    # A first call to throttle (Without telling it a time previously ran) does
    # not block for any length of time; it just merely sets us up for
    # concurrent calls to block
    assert elapsed < 0.5

    # Concurrent calls could take up to the rate_per_sec though...
    start_time = default_timer()
    nb.throttle(last_io=datetime.now())
    elapsed = default_timer() - start_time
    assert elapsed > 0.48 and elapsed < 1.5

    nb = NotifyBase()
    nb.request_rate_per_sec = 1.0

    # Set our time to now
    start_time = default_timer()
    nb.throttle(last_io=datetime.now())
    elapsed = default_timer() - start_time
    # because we told it that we had already done a previous action (now)
    # the throttle holds out until the right time has passed
    assert elapsed > 0.48 and elapsed < 1.5

    # Concurrent calls could take up to the rate_per_sec though...
    start_time = default_timer()
    nb.throttle(last_io=datetime.now())
    elapsed = default_timer() - start_time
    assert elapsed > 0.48 and elapsed < 1.5

    nb = NotifyBase()
    start_time = default_timer()
    nb.request_rate_per_sec = 1.0
    # Force a time in the past
    nb.throttle(last_io=(datetime.now() - timedelta(seconds=20)))
    elapsed = default_timer() - start_time
    # Should be a very fast response time since we set it to zero but we'll
    # check for less then 500 to be fair as some testing systems may be slower
    # then other
    assert elapsed < 0.5

    # Force a throttle time
    start_time = default_timer()
    nb.throttle(wait=0.5)
    elapsed = default_timer() - start_time
    assert elapsed > 0.48 and elapsed < 1.5

    # our NotifyBase wasn't initialized with an ImageSize so this will fail
    assert nb.image_url(notify_type=NotifyType.INFO) is None
    assert nb.image_path(notify_type=NotifyType.INFO) is None
    assert nb.image_raw(notify_type=NotifyType.INFO) is None

    # Color handling
    assert nb.color(notify_type="invalid") == AppriseAsset.default_html_color
    assert isinstance(
        nb.color(notify_type=NotifyType.INFO, color_type=None), str
    )
    assert isinstance(
        nb.color(notify_type=NotifyType.INFO, color_type=int), int
    )
    assert isinstance(
        nb.color(notify_type=NotifyType.INFO, color_type=tuple), tuple
    )

    # Ascii Handling
    assert nb.ascii(notify_type="invalid") == AppriseAsset.default_ascii_chars
    assert nb.ascii(NotifyType.INFO) == "[i]"
    assert nb.ascii(NotifyType.SUCCESS) == "[+]"
    assert nb.ascii(NotifyType.WARNING) == "[~]"
    assert nb.ascii(NotifyType.FAILURE) == "[!]"

    # Create an object
    nb = NotifyBase()
    # Force an image size since the default doesn't have one
    nb.image_size = NotifyImageSize.XY_256

    # We'll get an object this time around
    assert nb.image_url(notify_type=NotifyType.INFO) is not None
    assert nb.image_path(notify_type=NotifyType.INFO) is not None
    assert nb.image_raw(notify_type=NotifyType.INFO) is not None

    # Static function testing
    assert (
        NotifyBase.escape_html("<content>'\t \n</content>")
        == "&lt;content&gt;&apos;&emsp;&nbsp;\n&lt;/content&gt;"
    )

    assert (
        NotifyBase.escape_html(
            "<content>'\t \n</content>", convert_new_lines=True
        )
        == "&lt;content&gt;&apos;&emsp;&nbsp;<br/>&lt;/content&gt;"
    )

    # Test invalid data
    assert NotifyBase.split_path(None) == []
    assert NotifyBase.split_path(object()) == []
    assert NotifyBase.split_path(42) == []

    assert NotifyBase.split_path(
        "/path/?name=Dr%20Disrespect", unquote=False
    ) == [
        "path",
        "?name=Dr%20Disrespect",
    ]

    assert NotifyBase.split_path(
        "/path/?name=Dr%20Disrespect", unquote=True
    ) == [
        "path",
        "?name=Dr Disrespect",
    ]

    # a slash found inside the path, if escaped properly will not be broken
    # by split_path while additional concatinated slashes are ignored
    # FYI: %2F = /
    assert NotifyBase.split_path(
        "/%2F///%2F%2F////%2F%2F%2F////", unquote=True
    ) == [
        "/",
        "//",
        "///",
    ]

    # Give nothing, get nothing
    assert NotifyBase.escape_html("") == ""
    assert NotifyBase.escape_html(None) == ""
    assert NotifyBase.escape_html(object()) == ""

    # Test quote
    assert NotifyBase.quote(" ") == "%20"
    assert NotifyBase.quote(None) == ""


# Older plugins people wrote themselves still call these
@pytest.mark.filterwarnings("ignore:URLBase:DeprecationWarning")
def test_notify_base_old_helpers():
    """The deprecated helpers still work the way they used to."""
    # Test invalid data
    assert NotifyBase.parse_list(None) == []
    assert NotifyBase.parse_list(object()) == []
    assert NotifyBase.parse_list(42) == []

    result = NotifyBase.parse_list(
        ",path,?name=Dr%20Disrespect", unquote=False
    )
    assert isinstance(result, list)
    assert len(result) == 2
    assert "path" in result
    assert "?name=Dr%20Disrespect" in result

    result = NotifyBase.parse_list(",path,?name=Dr%20Disrespect", unquote=True)
    assert isinstance(result, list)
    assert len(result) == 2
    assert "path" in result
    assert "?name=Dr Disrespect" in result

    # by parse_list while additional concatinated slashes are ignored
    # FYI: %2F = /
    # In this lit there are actually 4 entries, however parse_list
    # eliminates duplicates in addition to unquoting content by default
    result = NotifyBase.parse_list(
        ",%2F,%2F%2F, , , ,%2F%2F%2F, %2F", unquote=True
    )
    assert isinstance(result, list)
    assert len(result) == 3
    assert "/" in result
    assert "//" in result
    assert "///" in result

    # Phone number parsing
    assert NotifyBase.parse_phone_no(None) == []
    assert NotifyBase.parse_phone_no(object()) == []
    assert NotifyBase.parse_phone_no(42) == []

    result = NotifyBase.parse_phone_no(
        "+1-800-123-1234,(800) 123-4567", unquote=False
    )
    assert isinstance(result, list)
    assert len(result) == 2
    assert "+1-800-123-1234" in result
    assert "(800) 123-4567" in result

    # %2B == +
    result = NotifyBase.parse_phone_no(
        "%2B1-800-123-1234,%2B1%20800%20123%204567", unquote=True
    )
    assert isinstance(result, list)
    assert len(result) == 2
    assert "+1-800-123-1234" in result
    assert "+1 800 123 4567" in result

    # Text that was already decoded is not decoded again
    results = NotifyBase.parse_url("json://localhost?to=a%2520b,c")
    assert NotifyBase.parse_list(results["qsd"]["to"]) == ["a%20b", "c"]
    entries = NotifyBase.split_path("/a%2520b/c")
    assert NotifyBase.parse_list(entries) == ["a%20b", "c"]

    # Decoding
    assert NotifyBase.unquote("%20") == " "
    assert NotifyBase.unquote(None) == ""
    assert NotifyBase.unquote("a%252Bb", normalize=True) == "a%2Bb"


@pytest.mark.parametrize(
    "name, instead",
    [
        ("unquote", "url_decode"),
        ("parse_list", "parse_list"),
        ("parse_phone_no", "parse_phone_no"),
    ],
)
def test_notify_base_old_helper_notice(name, instead):
    """A plugin author is told what to use, and where to change it."""
    with pytest.warns(
        DeprecationWarning, match=rf"{name}\(\) is deprecated.+\.{instead}\(\)"
    ) as notices:
        getattr(NotifyBase, name)("15551234567")

    # The notice points at the line that made the call
    assert len(notices) == 1
    assert notices[0].filename == __file__


def test_notify_base_urls():
    """
    API: NotifyBase() URLs

    """

    # Test verify switch whih is used as part of the SSL Verification
    # by default all SSL sites are verified unless this flag is set to
    # something like 'No', 'False', 'Disabled', etc.  Boolean values are
    # pretty forgiving.
    results = NotifyBase.parse_url("https://localhost:8080/?verify=No")
    assert "verify" in results
    assert results["verify"] is False

    results = NotifyBase.parse_url("https://localhost:8080/?verify=Yes")
    assert "verify" in results
    assert results["verify"] is True

    # The default is to verify
    results = NotifyBase.parse_url("https://localhost:8080")
    assert "verify" in results
    assert results["verify"] is True

    # Password Handling

    # pass keyword over-rides default password
    results = NotifyBase.parse_url("https://user:pass@localhost")
    assert "password" in results
    assert results["password"] == "pass"

    # pass keyword over-rides default password
    results = NotifyBase.parse_url(
        "https://user:pass@localhost?pass=newpassword"
    )
    assert "password" in results
    assert results["password"] == "newpassword"

    # password keyword can also optionally be used
    results = NotifyBase.parse_url(
        "https://user:pass@localhost?password=passwd"
    )
    assert "password" in results
    assert results["password"] == "passwd"

    # pass= override password=
    # password keyword can also optionally be used
    results = NotifyBase.parse_url(
        "https://user:pass@localhost?pass=pw1&password=pw2"
    )
    assert "password" in results
    assert results["password"] == "pw1"

    # Options
    results = NotifyBase.parse_url("https://localhost?format=invalid")
    assert "format" not in results
    results = NotifyBase.parse_url("https://localhost?format=text")
    assert "format" in results
    assert results["format"] == "text"
    results = NotifyBase.parse_url("https://localhost?format=markdown")
    assert "format" in results
    assert results["format"] == "markdown"
    results = NotifyBase.parse_url("https://localhost?format=html")
    assert "format" in results
    assert results["format"] == "html"

    results = NotifyBase.parse_url("https://localhost?overflow=invalid")
    assert "overflow" not in results
    results = NotifyBase.parse_url("https://localhost?overflow=upstream")
    assert "overflow" in results
    assert results["overflow"] == "upstream"
    results = NotifyBase.parse_url("https://localhost?overflow=split")
    assert "overflow" in results
    assert results["overflow"] == "split"
    results = NotifyBase.parse_url("https://localhost?overflow=truncate")
    assert "overflow" in results
    assert results["overflow"] == "truncate"

    # User Handling

    # user keyword over-rides default password
    results = NotifyBase.parse_url("https://user:pass@localhost")
    assert "user" in results
    assert results["user"] == "user"

    # user keyword over-rides default password
    results = NotifyBase.parse_url("https://user:pass@localhost?user=newuser")
    assert "user" in results
    assert results["user"] == "newuser"

    # user= and pass= are decoded once, like a user and password in front of
    # the host.  Decoded twice, the password 5%20off would become "5 off".
    for url in (
        "https://m%2541e:5%2520off@localhost",
        "https://localhost?user=m%2541e&pass=5%2520off",
        "https://localhost?user=m%2541e&password=5%2520off",
    ):
        obj = NotifyBase(**NotifyBase.parse_url(url))
        assert obj.user == "m%41e"
        assert obj.password == "5%20off"

    # Test invalid urls
    assert NotifyBase.parse_url("https://:@/") is None
    assert NotifyBase.parse_url("http://:@") is None
    assert NotifyBase.parse_url("http://@") is None
    assert NotifyBase.parse_url("http:///") is None
    assert NotifyBase.parse_url("http://:test/") is None
    assert NotifyBase.parse_url("http://pass:test/") is None


def test_notify_base_runtime_deps():
    """NotifyBase.runtime_deps() returns an empty tuple by default."""

    assert NotifyBase.runtime_deps() == ()
    assert isinstance(NotifyBase.runtime_deps(), tuple)


def test_notify_base_dialect_convert_default_noop():
    """The default dialect hook leaves content unchanged.

    Framework conversion only calls plugin overrides, so test the base hook
    directly.
    """

    class PlainNotification(NotifyBase):
        protocol = "plain"

        def notify(self, *args, **kwargs):
            return True

        def url(self, **kwargs):
            return "plain://"

    instance = PlainNotification(host="localhost")
    body = "**not markdown-converted**"
    assert instance.dialect_convert(body) == body
    assert instance.dialect_convert(body, NotifyFormat.MARKDOWN) == body
    assert (
        instance.dialect_convert(body, NotifyFormat.HTML, "extra", flag=True)
        == body
    )


def test_notify_base_notify_type_normalization():
    """A direct plugin notify() call normalizes a recognized string
    notify_type into a real NotifyType, exactly like format= and overflow=
    already do for their own values.
    """

    class RecordingNotification(NotifyBase):
        protocol = "recording"

        # Exercise the same notify_type.value path used by
        # AppriseAsset.image_url()/image_path().
        image_size = NotifyImageSize.XY_256

        received = []

        def send(self, body, title="", notify_type=NotifyType.INFO, **kwargs):
            self.received.append(notify_type)
            # Raises AttributeError if notify_type is still a bare string
            # instead of a real NotifyType.
            self.image_url(notify_type=notify_type)
            return True

        def url(self, **kwargs):
            return "recording://"

    instance = RecordingNotification(host="localhost")

    # A raw string is normalized to the matching NotifyType member.
    instance.received.clear()
    assert instance.notify(body="hi", notify_type="warning") is True
    assert instance.received == [NotifyType.WARNING]
    assert isinstance(instance.received[0], NotifyType)

    # An actual NotifyType instance passes through unchanged.
    instance.received.clear()
    assert instance.notify(body="hi", notify_type=NotifyType.FAILURE) is True
    assert instance.received == [NotifyType.FAILURE]

    # The same normalization applies to async_notify().
    instance.received.clear()
    assert (
        asyncio.run(instance.async_notify(body="hi", notify_type="success"))
        is True
    )
    assert instance.received == [NotifyType.SUCCESS]


def test_notify_base_notify_type_unrecognized_string_passthrough():
    """An unrecognized notify_type string is left exactly as provided,"""

    class ToleratingNotification(NotifyBase):
        protocol = "tolerating"

        received = []

        def send(self, body, title="", notify_type=NotifyType.INFO, **kwargs):
            # No notify_type.value access here -- mirrors a plugin like
            # Notifico that only ever compares notify_type by equality.
            self.received.append(notify_type)
            return True

    instance = ToleratingNotification(host="localhost")

    instance.received.clear()
    assert instance.notify(body="hi", notify_type="not-a-type") is True
    assert instance.received == ["not-a-type"]
    assert not isinstance(instance.received[0], NotifyType)


def test_notify_base_enable_disable():
    """NotifyBase.enable() and disable() toggle the enabled flag."""

    class ToggleNotification(NotifyBase):
        protocol = "toggle"

        def notify(self, *args, **kwargs):
            return True

        def url(self, **kwargs):
            return "toggle://"

    # Starts enabled
    assert ToggleNotification.enabled is True

    # disable() sets it False
    ToggleNotification.disable()
    assert ToggleNotification.enabled is False

    # enable() restores it
    ToggleNotification.enable()
    assert ToggleNotification.enabled is True

    # Calling disable() twice is idempotent
    ToggleNotification.disable()
    ToggleNotification.disable()
    assert ToggleNotification.enabled is False

    # Calling enable() twice is idempotent
    ToggleNotification.enable()
    ToggleNotification.enable()
    assert ToggleNotification.enabled is True

    # Changes are on the class, not on instances
    instance = ToggleNotification(host="localhost")
    ToggleNotification.disable()
    assert instance.enabled is False
    ToggleNotification.enable()
    assert instance.enabled is True


def test_notify_base_runtime_deps_override():
    """Subclasses can override runtime_deps() to declare their dependencies."""

    class DepFreePlugin(NotifyBase):
        protocol = "depfree"

        def notify(self, *args, **kwargs):
            return True

        def url(self, **kwargs):
            return "depfree://"

    class SingleDepPlugin(NotifyBase):
        protocol = "singledep"

        def notify(self, *args, **kwargs):
            return True

        def url(self, **kwargs):
            return "singledep://"

        @staticmethod
        def runtime_deps():
            return ("fakelibA",)

    class MultiDepPlugin(NotifyBase):
        protocol = "multidep"

        def notify(self, *args, **kwargs):
            return True

        def url(self, **kwargs):
            return "multidep://"

        @staticmethod
        def runtime_deps():
            return ("fakelibA", "fakelibB")

    # No override -> inherits the empty tuple from NotifyBase
    assert DepFreePlugin.runtime_deps() == ()

    # Single-dep override
    assert SingleDepPlugin.runtime_deps() == ("fakelibA",)

    # Multi-dep override preserves order
    deps = MultiDepPlugin.runtime_deps()
    assert deps == ("fakelibA", "fakelibB")
    assert deps[0] == "fakelibA"
    assert deps[1] == "fakelibB"


def test_notify_base_flush_store_noop_when_unused(tmpdir):
    """flush_store() is a silent no-op when self.store was never
    accessed -- it must not create a PersistentStore (or its on-disk
    directory structure) just to immediately flush nothing."""
    asset = AppriseAsset(storage_path=str(tmpdir))
    obj = NotifyBase(asset=asset)

    # Nothing touched .store yet -- flush_store() must not crash, and
    # must not create any on-disk content for this service.
    obj.flush_store()

    assert len(tmpdir.listdir()) == 0


def test_notify_base_flush_store_writes_pending_auto_mode_changes(tmpdir):
    """Write pending automatic-store changes before the process exits.

    Normally these changes remain cached until the store is collected. An
    immediate process exit must flush them first.
    """
    asset = AppriseAsset(storage_path=str(tmpdir))
    obj = NotifyBase(asset=asset)

    # Accessing .store alone already creates its namespace directory
    # structure (independent of whether anything is written), so the
    # cache file itself -- not "any file at all" -- is what actually
    # indicates a flush occurred.
    cache_glob = str(tmpdir.join("**", "*.psdata"))

    obj.store.set("token", "abc123")

    # AUTO mode: the cached change has not been written to disk yet.
    assert glob.glob(cache_glob, recursive=True) == []

    obj.flush_store()

    # The cache file now exists, and the value survives a fresh
    # PersistentStore instance reading from the same path/namespace.
    assert glob.glob(cache_glob, recursive=True) != []
    assert obj.store.get("token") == "abc123"


def test_notify_base_async_notify_preserves_send_order():
    """async_notify() dispatches each plugin's split pieces in order."""

    call_order = []

    class OrderedNotification(NotifyBase):
        protocol = "ordered"
        body_maxlen = 10
        title_maxlen = 0

        def send(self, body, title="", notify_type=None, **kwargs):
            # Delay the first piece so concurrent dispatch would reorder it.
            time.sleep(0.05 if kwargs.get("index") == 0 else 0)
            call_order.append(kwargs.get("index"))
            return True

        def url(self, **kwargs):
            return "ordered://"

    instance = OrderedNotification(host="localhost")

    # 50 characters split at a 10-character limit produces 5 pieces.
    body = "0123456789" * 5
    result = asyncio.run(
        instance.async_notify(body=body, overflow=OverflowMode.SPLIT)
    )
    assert result is True
    assert call_order == [0, 1, 2, 3, 4]


def test_notify_base_parse_url_options():
    """Common query options are read only when a query string exists."""
    # Nothing to read, so the results come back unchanged
    results = {"schema": "json"}
    assert NotifyBase.parse_url_options(results) == {"schema": "json"}

    # Each supported option is lifted out of the query string
    results = NotifyBase.parse_url_options(
        {
            "qsd": {
                "format": "HTML",
                "overflow": "split",
                "emojis": "yes",
                "tz": "UTC",
                "store": "no",
                "retry": "2",
                "wait": "1.5",
                "optional": "yes",
            }
        }
    )
    assert results["format"] == "html"
    assert results["overflow"] == "split"
    assert results["emojis"] is True
    assert results["tz"] == "UTC"
    assert results["store"] == "no"
    assert results["retry"] == "2"
    assert results["wait"] == "1.5"
    assert results["optional"] is True


def test_split_overflow_sends_no_empty_message():
    """A whitespace run longer than the limit adds no empty piece."""
    obj = NotifyBase(overflow="split")
    obj.body_maxlen = 160
    for fmt in (NotifyFormat.TEXT, NotifyFormat.MARKDOWN):
        chunks = obj._apply_overflow(
            body="A" * 10 + "\n" * 400 + "B",
            body_format=fmt,
            # Keep the format given instead of the default of plain text
            body_passthrough=False,
        )
        assert [c["body"] for c in chunks] == ["A" * 10, "B"]


@pytest.mark.parametrize(
    "blank", ["<br/>", "&nbsp;", "<br />\r\n", "<BR>&emsp; &nbsp;"]
)
def test_split_overflow_blank_html(blank):
    """A long run of HTML blanks is not sent as its own message."""
    obj = NotifyBase(overflow="split")
    obj.body_maxlen = 160
    chunks = obj._apply_overflow(
        body=f"A{blank * 200}B",
        body_format=NotifyFormat.HTML,
        body_passthrough=False,
    )

    # The blanks beside the text stay; none are left on their own
    bodies = [c["body"] for c in chunks]
    assert len(bodies) == 2
    assert bodies[0].startswith(f"A{blank}")
    assert bodies[1].endswith("B")

    # Nothing but the blanks was added or lost
    for token in ("<br/>", "<br />", "<BR>", "&nbsp;", "&emsp;"):
        bodies = [body.replace(token, "") for body in bodies]
    assert [body.strip() for body in bodies] == ["A", "B"]

    # Plain text may hold the same characters, where they are not blank
    chunks = obj._apply_overflow(
        body=f"A{blank * 200}B",
        body_format=NotifyFormat.TEXT,
        body_passthrough=False,
    )
    assert len(chunks) > 2


@pytest.mark.parametrize(
    "fmt", [NotifyFormat.TEXT, NotifyFormat.MARKDOWN, NotifyFormat.HTML]
)
def test_split_overflow_title_fits(fmt):
    """A title sharing the limit is not joined to a full-size piece."""

    class SharedLimit(NotifyBase):
        """A service that counts the title as part of the body."""

        body_maxlen = 160
        overflow_amalgamate_title = True
        overflow_display_title_once = True

    # The spaces fill all of the room left beside the title
    chunks = SharedLimit(overflow="split")._apply_overflow(
        body=" " * 200 + "B" * 300,
        title="T" * 50,
        body_format=fmt,
        body_passthrough=False,
    )

    # The title is sent on its own, and every message fits
    assert chunks[0] == {"title": "T" * 50, "body": ""}
    assert all(len(c["title"]) + len(c["body"]) <= 160 for c in chunks)
    assert all(c["body"] for c in chunks[1:])
    assert sum(c["body"].count("B") for c in chunks) == 300


def test_split_overflow_only_blanks():
    """A body with nothing to show is still sent once, as it was given."""
    obj = NotifyBase(overflow="split")
    obj.body_maxlen = 160
    chunks = obj._apply_overflow(
        body="<br/>" * 200,
        body_format=NotifyFormat.HTML,
        body_passthrough=False,
    )
    assert [c["body"] for c in chunks] == ["<br/>" * 32]


def test_split_overflow_title_only():
    """A title that fills the message is not followed by a blank one."""

    class SharedLimit(NotifyBase):
        """A service that counts the title as part of the body."""

        body_maxlen = 160
        overflow_amalgamate_title = True

    chunks = SharedLimit(overflow="split")._apply_overflow(
        body="<br/>" * 200,
        title="T" * 160,
        body_format=NotifyFormat.HTML,
        body_passthrough=False,
    )
    assert chunks == [{"title": "T" * 160, "body": ""}]


def test_split_overflow_single_no_counter():
    """A single message keeps its whole title and has no counter."""
    obj = NotifyBase(overflow="split")
    obj.body_maxlen = 160
    chunks = obj._apply_overflow(
        body="A" + "<br/>" * 200,
        title="T" * obj.title_maxlen,
        body_format=NotifyFormat.HTML,
        body_passthrough=False,
    )
    assert [c["title"] for c in chunks] == ["T" * obj.title_maxlen]


def test_split_overflow_uppercase_entity():
    """An entity in the wrong letter case is shown, so it is kept."""
    obj = NotifyBase(overflow="split")
    obj.body_maxlen = 160
    chunks = obj._apply_overflow(
        body="&NBSP;" * 100,
        body_format=NotifyFormat.HTML,
        body_passthrough=False,
    )
    assert "".join(c["body"] for c in chunks) == "&NBSP;" * 100


def test_split_dialect_empty():
    """Markup that converts to nothing is not sent as its own message."""

    class NoComments(NotifyBase):
        """A service that does not accept HTML comments."""

        body_maxlen = 160

        def dialect_convert(self, body, *args, **kwargs):
            """Remove the comments."""
            return body.replace("<!-- x -->", "")

    obj = NoComments(overflow="split")
    for body, expected in (
        ("A" * 160 + "<!-- x -->" * 40 + "B", ["A" * 160, "B"]),
        # Nothing to show at all is still sent once
        ("<!-- x -->" * 40, [""]),
    ):
        calls = list(
            obj._build_send_calls(
                body=body,
                body_format=NotifyFormat.HTML,
                body_passthrough=False,
            )
        )
        assert [c["body"] for c in calls] == expected
        assert [c["total"] for c in calls] == [len(expected)] * len(expected)

    # A repeated title is counted over the messages that are left
    calls = obj._build_send_calls(
        body="A" * 160 + "<!-- x -->" * 40 + "B",
        title="Title",
        body_format=NotifyFormat.HTML,
        body_passthrough=False,
    )
    assert [(c["title"], c["body"]) for c in calls] == [
        ("Title [1/2]", "A" * 160),
        ("Title [2/2]", "B"),
    ]

    # Content with no declared format is relayed, less the space at a cut
    calls = obj._build_send_calls(body="<!-- x -->" * 32)
    sent = "".join(c["body"] for c in calls)
    assert sent.replace(" ", "") == "<!--x-->" * 32


def test_split_passthrough_html_blanks():
    """Blanks are relayed when no source format was declared."""
    obj = NotifyBase(overflow="split", format="html")
    obj.body_maxlen = 160
    calls = obj._build_send_calls(body="A" * 160 + "<br/>" * 64 + "B")
    assert "".join(c["body"] for c in calls).count("<br/>") == 64


@pytest.mark.parametrize("title_size", [0, 50, 160])
def test_split_dialect_conversions(title_size):
    """A piece is converted once to check it and once to send it."""
    converted = []

    class Recorded(NotifyBase):
        """A service that counts the title as part of the body."""

        body_maxlen = 160
        overflow_amalgamate_title = True
        overflow_display_title_once = True

        def dialect_convert(self, body, *args, **kwargs):
            """Record each conversion."""
            converted.append(body)
            return body

    text = " ".join(f"word{i}" for i in range(200))
    calls = Recorded(overflow="split")._build_send_calls(
        body=text,
        title="T" * title_size,
        body_format=NotifyFormat.TEXT,
        body_passthrough=False,
    )
    bodies = [c["body"] for c in calls if c["body"]]
    assert " ".join(bodies) == text
    assert all(1 <= converted.count(body) <= 2 for body in bodies)


def test_split_dialect_literal_tag():
    """A tag shown as plain text is not mistaken for a blank."""

    class PlainText(NotifyBase):
        """A service that is sent HTML as plain text."""

        body_maxlen = 20

        def dialect_convert(self, body, *args, **kwargs):
            """Make the text longer and decode it."""
            return body.replace("A", "AA").replace("&lt;", "<")

    calls = PlainText(overflow="split")._build_send_calls(
        body="A" * 10 + "&lt;br/>",
        body_format=NotifyFormat.HTML,
        body_passthrough=False,
    )
    assert [c["body"] for c in calls] == ["A" * 20, "<br/>"]


def test_split_dialect_blank():
    """Text that grows when converted leaves no blank message behind."""

    class Escaped(NotifyBase):
        """A service that escapes ampersands."""

        body_maxlen = 160
        attachment_support = True

        def dialect_convert(self, body, *args, **kwargs):
            """Escape the text for the service."""
            return body.replace("&", "&amp;")

    # The spaces fill a message of their own once the text has grown
    calls = list(
        Escaped(overflow="split")._build_send_calls(
            body=" " * 159 + "&",
            title="Title",
            attach=AppriseAttachment(__file__),
            body_format=NotifyFormat.TEXT,
            body_passthrough=False,
        )
    )

    # The title and the attachment travel with the message that is left
    assert [c["body"] for c in calls] == ["&amp;"]
    assert calls[0]["title"] == "Title"
    assert calls[0]["attach"]
    assert calls[0]["total"] == 1
