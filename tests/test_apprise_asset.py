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
from datetime import timezone, tzinfo
import logging
import sys
import threading
from zoneinfo import ZoneInfo

import pytest

from apprise import Apprise, AppriseAttachment, ContentLocation
from apprise.asset import AppriseAsset
from apprise.exception import (
    AppriseException,
    AppriseImproperlyConfigured,
    AppriseInvalidData,
)
from apprise.logger import LogCapture

logging.disable(logging.CRITICAL)

# Ensure we don't create .pyc files for these tests
sys.dont_write_bytecode = True


def test_timezone():
    "asset: timezone() testing"
    asset = AppriseAsset(timezone="utc")
    assert isinstance(asset.tzinfo, tzinfo)

    # Default (uses system value)
    asset = AppriseAsset(timezone=None)
    assert isinstance(asset.tzinfo, tzinfo)

    # Timezone can also already be a tzinfo object
    asset = AppriseAsset(timezone=timezone.utc)
    assert isinstance(asset.tzinfo, tzinfo)
    asset = AppriseAsset(timezone=ZoneInfo("America/Toronto"))
    assert isinstance(asset.tzinfo, tzinfo)

    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(timezone=object)

    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(timezone="invalid")

    # The private field cannot bypass the validated timezone argument.
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(_tzinfo=timezone.utc)


def test_language():
    "asset: language() testing"
    # None leaves the detection of the language up to Apprise
    assert AppriseAsset().language is None

    # Both the 2 and the 5 letter forms are accepted; a region is stored
    # upper case and the language lower case no matter how it arrives
    for entry in ("en", "EN", " en "):
        assert AppriseAsset(language=entry).language == "en"

    for entry in ("en-CA", "en_CA", "EN-ca", "en_ca"):
        assert AppriseAsset(language=entry).language == "en_CA"

    # A script or any other extra part is dropped, leaving the language
    assert AppriseAsset(language="zh-Hans").language == "zh"
    assert AppriseAsset(language="zh-Hans-CN").language == "zh"

    # Only the first entry of an Accept-Language styled value is used
    asset = AppriseAsset(language="en-US,en;q=0.9,de;q=0.5")
    assert asset.language == "en_US"

    # An empty value is the same as not providing one at all
    assert AppriseAsset(language="").language is None
    assert AppriseAsset(language="   ").language is None

    # Anything we can not make sense of is a configuration error
    for entry in ("garbage", "!", 42, {}, object()):
        with pytest.raises(AppriseImproperlyConfigured):
            AppriseAsset(language=entry)

    # The language is locked in once the asset is built; a new language
    # means a new asset
    with pytest.raises(AttributeError):
        AppriseAsset().language = "fr"

    # The private field cannot bypass the validated language argument.
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(_language="garbage")


def test_service_timeout():
    "asset: service_timeout() testing"

    # Default value is 60 seconds, defined directly on AppriseAsset
    asset = AppriseAsset()
    assert asset._service_timeout == 60.0

    # Accepts an int and stores it as a float
    asset = AppriseAsset(service_timeout=10)
    assert asset._service_timeout == 10.0
    assert isinstance(asset._service_timeout, float)

    # Accepts a float directly
    asset = AppriseAsset(service_timeout=12.5)
    assert asset._service_timeout == 12.5

    # 0 is valid -- it disables the timeout entirely
    asset = AppriseAsset(service_timeout=0)
    assert asset._service_timeout == 0.0

    # Negative values are rejected
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(service_timeout=-1)

    # Non-numeric types are rejected
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(service_timeout="invalid")

    # Booleans are rejected even though bool is technically an int subclass
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(service_timeout=True)

    # inf might look like a second way to spell "unbounded" (0 is the
    # documented one), but concurrent.futures.Future.result(timeout=
    # float("inf")) raises OverflowError on some platforms, silently
    # turning a successful notification into a reported FAILURE -- so
    # it's rejected outright, same as any other non-finite value.
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(service_timeout=float("inf"))

    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(service_timeout=float("-inf"))

    # NaN fails every ordering comparison, so it would otherwise slip
    # past a plain "< 0" check and silently disable the timeout as an
    # accidental side effect of its comparison semantics.
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(service_timeout=float("nan"))

    # A finite value longer than this platform can wait for fails every
    # notification the same way inf does, so it is rejected too.
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(service_timeout=1e308)

    # The longest wait this platform supports is still accepted
    asset = AppriseAsset(service_timeout=threading.TIMEOUT_MAX)
    assert asset._service_timeout == threading.TIMEOUT_MAX

    # The private field cannot bypass the validated public argument.
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(_service_timeout=99.0)


def test_payload_max_size():
    "asset: payload_max_size() testing"

    # Zero disables the cap by default.
    asset = AppriseAsset()
    assert asset._payload_max_size == 0

    # Accepts a positive int, turning the cap on
    asset = AppriseAsset(payload_max_size=500)
    assert asset._payload_max_size == 500

    # 0 is valid -- it is also the default, and disables the cap entirely
    asset = AppriseAsset(payload_max_size=0)
    assert asset._payload_max_size == 0

    # Negative values are rejected
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(payload_max_size=-1)

    # Non-int types are rejected -- a float character count makes no sense
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(payload_max_size=12.5)

    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(payload_max_size="invalid")

    # Booleans are rejected even though bool is technically an int subclass
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(payload_max_size=True)

    # The private field cannot bypass the validated public argument.
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(_payload_max_size=250)


def test_payload_buffer_threshold_and_min_buffer():
    "asset: payload_buffer_threshold() / payload_min_buffer() testing"

    # Defaults match the documented values.
    asset = AppriseAsset()
    assert asset._payload_buffer_threshold == 10
    assert asset._payload_min_buffer == 25

    # Public constructor arguments configure both settings.
    asset = AppriseAsset(payload_buffer_threshold=3, payload_min_buffer=5)
    assert asset._payload_buffer_threshold == 3
    assert asset._payload_min_buffer == 5

    # 0 is valid for both.
    asset = AppriseAsset(payload_buffer_threshold=0, payload_min_buffer=0)
    assert asset._payload_buffer_threshold == 0
    assert asset._payload_min_buffer == 0

    # Negative values are rejected.
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(payload_buffer_threshold=-1)

    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(payload_min_buffer=-1)

    # Non-int types are rejected.
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(payload_buffer_threshold=12.5)

    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(payload_min_buffer="invalid")

    # Booleans are rejected even though bool is technically an int subclass.
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(payload_buffer_threshold=True)

    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(payload_min_buffer=True)

    # Private fields cannot bypass the validated public arguments.
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(_payload_buffer_threshold=2)

    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(_payload_min_buffer=7)


def test_result_log_storage_sizes():
    """Result-log storage accepts non-negative byte limits."""
    asset = AppriseAsset()
    assert asset.result_log_memory_size == 0
    assert asset.result_log_disk_size == 0

    asset = AppriseAsset(
        result_log_memory_size=2048, result_log_disk_size=4096
    )
    assert asset.result_log_memory_size == 2048
    assert asset.result_log_disk_size == 4096

    for name in ("result_log_memory_size", "result_log_disk_size"):
        with pytest.raises(AppriseImproperlyConfigured):
            AppriseAsset(**{name: -1})
        for value in (True, 1.5, "1024"):
            with pytest.raises(AppriseImproperlyConfigured):
                AppriseAsset(**{name: value})
        with pytest.raises(AppriseImproperlyConfigured):
            AppriseAsset(**{"_{}".format(name): 1})


def test_secure_logging():
    """secure_logging is set once, when the asset is created."""
    assert AppriseAsset().secure_logging is True
    assert AppriseAsset(secure_logging=False).secure_logging is False

    # Only a bool is accepted
    for value in ("no", 0, 1.5):
        with pytest.raises(AppriseImproperlyConfigured):
            AppriseAsset(secure_logging=value)

    # The internal name can not be used to get around the check
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(_secure_logging=False)

    # It can not be changed afterwards
    asset = AppriseAsset()
    with pytest.raises(AttributeError):
        asset.secure_logging = False


def test_image_path_mask():
    """image_path_mask is set once, when the asset is created."""
    default = AppriseAsset().image_path_mask
    assert isinstance(default, str)

    # None keeps the default
    assert AppriseAsset(image_path_mask=None).image_path_mask == default

    # A custom mask, or False to turn local icons off
    asset = AppriseAsset(image_path_mask="/icons/{TYPE}-{XY}{EXTENSION}")
    assert asset.image_path_mask == "/icons/{TYPE}-{XY}{EXTENSION}"
    assert AppriseAsset(image_path_mask=False).image_path_mask is False

    # Anything else is refused
    for value in (True, 42, ["/icons"]):
        with pytest.raises(AppriseImproperlyConfigured):
            AppriseAsset(image_path_mask=value)

    # The internal name can not be used to get around the check
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(_image_path_mask="/tmp")

    # It can not be changed afterwards
    with pytest.raises(AttributeError):
        asset.image_path_mask = "/tmp"


def test_attach_url_lists():
    """The attachment allow and reject lists are set with the asset.

    - Unset: no download rules
    - A reject list alone allows every other address
    - An allow list alone allows only what it names
    """
    assert AppriseAsset().attach_url_filter is None

    asset = AppriseAsset(attach_reject_url="localhost*")
    assert asset.attach_url_filter.is_allowed("https://example.com/a.json")
    assert not asset.attach_url_filter.is_allowed("http://localhost/a.json")

    asset = AppriseAsset(attach_allow_url="example.com")
    assert asset.attach_url_filter.is_allowed("https://example.com/a.json")
    assert not asset.attach_url_filter.is_allowed("https://other.com/a")

    # The same lists are parsed once
    again = AppriseAsset(attach_allow_url="example.com")
    assert again.attach_url_filter is asset.attach_url_filter

    # Anything else is refused
    for kwargs in (
        {"attach_allow_url": 42},
        {"attach_reject_url": ["localhost"]},
        {"attach_reject_url": "*" * 9},
        {"_attach_url_filter": None},
    ):
        with pytest.raises(AppriseImproperlyConfigured):
            AppriseAsset(**kwargs)

    # It can not be changed afterwards
    with pytest.raises(AttributeError):
        asset.attach_url_filter = None


def test_clean_theme():
    """A theme must name a single folder."""
    assert AppriseAsset(theme="great.theme").theme == "great.theme"
    assert AppriseAsset(theme="  dark ").theme == "dark"
    assert AppriseAsset(theme="").theme == ""

    # Anything that could lead to another folder is refused
    for value in ("../../etc", "a/b", "a\\b", ".", "..", 42):
        with pytest.raises(AppriseImproperlyConfigured):
            AppriseAsset(theme=value)

    # The cleaner explains why, using an AppriseException
    with pytest.raises(AppriseInvalidData, match="folder name") as e:
        AppriseAsset.clean_theme("../../etc")
    assert isinstance(e.value, AppriseException)

    with pytest.raises(AppriseInvalidData, match="must be a string"):
        AppriseAsset.clean_theme(42)


def test_clean_default_extension():
    """An extension can not add folders to the icon file name."""
    assert AppriseAsset(default_extension=".jpeg").default_extension == (
        ".jpeg"
    )

    # Windows treats both separators alike, so both are refused
    for value in ("/../../etc/passwd", ".png\\..\\..\\win.ini", None):
        with pytest.raises(AppriseImproperlyConfigured):
            AppriseAsset(default_extension=value)

    # The cleaner explains why
    with pytest.raises(AppriseInvalidData, match="folder separator"):
        AppriseAsset.clean_default_extension("/../etc/passwd")

    with pytest.raises(AppriseInvalidData, match="must be a string"):
        AppriseAsset.clean_default_extension(None)


def test_enforce_payload_max_size():
    "asset: enforce_payload_max_size() testing"

    # Disabled (the default): nothing is ever trimmed.
    asset = AppriseAsset()
    title, body = asset.enforce_payload_max_size("T" * 100, "B" * 1000)
    assert title == "T" * 100
    assert body == "B" * 1000

    # Already within budget: left untouched.
    asset = AppriseAsset(payload_max_size=2000)
    title, body = asset.enforce_payload_max_size("T" * 100, "B" * 1000)
    assert title == "T" * 100
    assert body == "B" * 1000


def test_enforce_payload_max_size_absent_side():
    "asset: enforce_payload_max_size() never trims a missing side"

    asset = AppriseAsset(payload_max_size=20)

    # An empty title never competes with the body for room.
    title, body = asset.enforce_payload_max_size("", "B" * 1000)
    assert title == ""
    assert len(body) == 20

    # An empty body never competes with the title for room.
    title, body = asset.enforce_payload_max_size("T" * 1000, "")
    assert len(title) == 20
    assert body == ""


def test_enforce_payload_max_size_short_side_guaranteed():
    """asset: keep a short side whole when the other minimum fits"""

    # A short title stays whole; the body receives the remaining room.
    asset = AppriseAsset(payload_max_size=40)
    title, body = asset.enforce_payload_max_size("T" * 9, "B" * 1000)
    assert title == "T" * 9
    assert len(body) == 31

    # The same rule keeps a short body whole.
    title, body = asset.enforce_payload_max_size("T" * 40, "hi!")
    assert title == "T" * 37
    assert body == "hi!"

    # A title exactly at the buffer width still qualifies.
    title, body = asset.enforce_payload_max_size("T" * 10, "B" * 1000)
    assert title == "T" * 10
    assert len(body) == 30


def test_enforce_payload_max_size_guarantee_unaffordable():
    """asset: use proportional sharing when a guarantee cannot fit"""

    # Two long sides share the cap proportionally.
    asset = AppriseAsset(payload_max_size=20)
    title, body = asset.enforce_payload_max_size("T" * 20, "B" * 18)
    assert len(title) + len(body) == 20
    assert len(title) == 10
    assert len(body) == 10

    # The title is short, but the body minimum cannot fit beside it.
    tiny_asset = AppriseAsset(payload_max_size=11)
    title, body = tiny_asset.enforce_payload_max_size("T" * 10, "B" * 1000)
    assert len(title) + len(body) == 11
    assert len(title) == 1
    assert len(body) == 10

    # The mirrored short-body rule also falls back when space is tight.
    balanced_asset = AppriseAsset(payload_max_size=15)
    title, body = balanced_asset.enforce_payload_max_size("T" * 15, "B" * 10)
    assert len(title) + len(body) == 15
    assert len(title) == 9
    assert len(body) == 6


def test_enforce_payload_max_size_proportional_tier():
    "asset: enforce_payload_max_size() proportional split for two long sides"

    # Both sides are longer than the buffer, so title and body share the
    # cap in proportion to their original lengths.
    asset = AppriseAsset(payload_max_size=200)
    title, body = asset.enforce_payload_max_size("T" * 100, "B" * 1000)
    assert len(title) + len(body) == 200
    # The title receives 100/1100 of the budget, rounded down.
    assert len(title) == 18
    assert len(body) == 182

    # A title-heavy split keeps most of the budget for the title.
    heavy_asset = AppriseAsset(payload_max_size=50)
    title, body = heavy_asset.enforce_payload_max_size("T" * 100, "B" * 60)
    assert len(title) + len(body) == 50
    assert len(title) > len(body)

    # Keep one title character when a title longer than the buffer still
    # has its proportional share round down to zero.
    title, body = asset.enforce_payload_max_size("T" * 11, "B" * 2200)
    assert title == "T"
    assert len(body) == 199


def test_enforce_payload_max_size_configurable_tiers():
    "asset: payload_buffer_threshold / payload_min_buffer are tunable"

    # Public constructor arguments can override both settings.
    asset = AppriseAsset(
        payload_max_size=12,
        payload_buffer_threshold=3,
        payload_min_buffer=5,
    )
    assert asset._payload_buffer_threshold == 3
    assert asset._payload_min_buffer == 5

    # Both sides exceed the custom buffer threshold (3), so this falls
    # through to the proportional split.
    title, body = asset.enforce_payload_max_size("T" * 4, "B" * 20)
    assert len(title) == 2
    assert len(body) == 10

    # A title at or below the custom buffer threshold now qualifies for
    # the whole-and-guaranteed rule, using the custom (smaller) minimum.
    custom_asset = AppriseAsset(
        payload_max_size=12,
        payload_buffer_threshold=5,
        payload_min_buffer=3,
    )
    title, body = custom_asset.enforce_payload_max_size("T" * 4, "B" * 20)
    assert title == "T" * 4
    assert len(body) == 8


def test_asset_location():
    """The asset says where attachments and files named in URLs come from.

    - Unset is unrestricted; names are matched without regard to case
    - Attachments built from the asset follow it
    - Apprise(location=) and AppriseAttachment(location=) still work, but
      log a deprecation warning
    """
    assert AppriseAsset().location is None
    asset = AppriseAsset(location="Hosted")
    assert asset.location is ContentLocation.HOSTED

    # Anything that is not a location is refused
    for value in ("invalid", 42):
        with pytest.raises(AppriseImproperlyConfigured):
            AppriseAsset(location=value)

    with pytest.raises(AppriseImproperlyConfigured):
        Apprise(location="invalid")

    # Attachments follow it
    hosted = AppriseAsset(location=ContentLocation.HOSTED)
    assert AppriseAttachment(asset=hosted).location is ContentLocation.HOSTED

    # Remove the global test-suite log suppression for this check
    logging.disable(logging.NOTSET)
    try:
        with LogCapture(level=logging.DEPRECATE) as stream:
            attach = AppriseAttachment(
                asset=hosted, location=ContentLocation.LOCAL
            )
            manager = Apprise(location=ContentLocation.INACCESSIBLE)
            logs = stream.getvalue()

    finally:
        # Restore log suppression for the remainder of the test suite
        logging.disable(logging.CRITICAL)

    assert "AppriseAttachment(location=) is deprecated" in logs
    assert "Apprise(location=) is deprecated" in logs

    # Each override still applies
    assert attach.location is ContentLocation.LOCAL
    assert manager.location is ContentLocation.INACCESSIBLE
