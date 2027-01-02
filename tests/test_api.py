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
import concurrent.futures
from importlib.util import find_spec
import inspect
from inspect import cleandoc

# Disable logging for a cleaner testing output
import logging
from os.path import dirname, join
import pickle
import re
import sys
import threading
from typing import ClassVar
from unittest import mock

from helpers import OuterEventLoop
import pytest
import requests

from apprise import (
    LOGGER_NAME,
    NOTIFY_FORMATS,
    Apprise,
    AppriseAsset,
    AppriseAttachment,
    AppriseResultStatus,
    ContentLocation,
    NotificationManager,
    NotifyBase,
    NotifyFormat,
    NotifyImageSize,
    NotifyType,
    PersistentStoreMode,
    PrivacyMode,
    URLBase,
    __version__,
    plugins,
)
from apprise.exception import AppriseImproperlyConfigured
from apprise.locale import LazyTranslation, gettext_lazy as _
from apprise.logger import LogCapture
from apprise.plugins.base import RequirementsSpec
from apprise.utils.parse import parse_list
from apprise.utils.pathfilter import PathRuleKind

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = join(dirname(__file__), "var")

# Grant access to our Notification Manager Singleton
N_MGR = NotificationManager()


def test_apprise_object():
    """
    API: Apprise() object

    """

    def do_notify(service, *args, **kwargs):
        return service.notify(*args, **kwargs)

    apprise_test(do_notify)


def test_apprise_async():
    """
    API: Apprise() object asynchronous methods

    """
    with OuterEventLoop() as loop:

        def do_notify(service, *args, **kwargs):
            return loop.run_until_complete(
                service.async_notify(*args, **kwargs)
            )

        apprise_test(do_notify)


def apprise_test(do_notify):
    """Exercise the core Apprise container and notification behavior."""
    a = Apprise()

    # no items
    assert len(a) == 0

    # Apprise object can also be directly tested with 'if' keyword
    # No entries results in a False response
    assert not a

    # Create an Asset object
    asset = AppriseAsset(theme="default")

    # We can load the device using our asset
    a = Apprise(asset=asset)

    # We can load our services up front as well
    services = [
        "json://myhost",
        "kodi://kodi.server.local",
    ]

    a = Apprise(services=services)

    # 2 services loaded
    assert len(a) == 2

    # Apprise object can also be directly tested with 'if' keyword
    # At least one entry results in a True response
    assert a

    # We can retrieve our URLs this way:
    assert len(a.urls()) == 2

    # We can add another service
    assert (
        a.add(
            "mmosts://mattermost.server.local/3ccdd113474722377935511fc85d3dd4"
        )
        is True
    )
    assert len(a) == 3

    # Try adding nothing but delimiters
    assert a.add(",, ,, , , , ,") is False

    # The number of services added doesn't change
    assert len(a) == 3

    # We can pop an object off of our stack by it's indexed value:
    obj = a.pop(0)
    assert isinstance(obj, NotifyBase) is True
    assert len(a) == 2

    # We can retrieve elements from our list too by reference:
    assert isinstance(a[0].url(), str) is True

    # We can iterate over our list too:
    count = 0
    for o in a:
        assert isinstance(o.url(), str) is True
        count += 1
    # verify that we did indeed iterate over each element
    assert len(a) == count

    # We can empty our set
    a.clear()
    assert len(a) == 0

    # An invalid schema
    assert a.add("this is not a parseable url at all") is False
    assert len(a) == 0

    # An unsupported schema
    assert a.add("invalid://we.just.do.not.support.this.plugin.type") is False
    assert len(a) == 0

    # A poorly formatted URL
    assert a.add("json://user:@@@:bad?no.good") is False
    assert len(a) == 0

    # Add a service with our asset we created earlier
    assert (
        a.add(
            "mmosts://mattermost.server.local/"
            "3ccdd113474722377935511fc85d3dd4",
            asset=asset,
        )
        is True
    )

    # Clear our service listings again
    a.clear()
    assert len(a) == 0

    # No services to notify
    assert bool(do_notify(a, title="my title", body="my body")) is False

    # More Variations of Multiple Adding of URLs
    a = Apprise()
    assert a.add(services)
    assert len(a) == 2
    a.clear()

    assert a.add("ntfys://user:pass@host/test, json://localhost")
    assert len(a) == 2
    a.clear()

    assert a.add(["ntfys://user:pass@host/test", "json://localhost"])
    assert len(a) == 2
    a.clear()

    assert a.add(("ntfys://user:pass@host/test", "json://localhost"))
    assert len(a) == 2
    a.clear()

    assert a.add({"ntfys://user:pass@host/test", "json://localhost"})
    assert len(a) == 2
    a.clear()

    # Pass a list entry containing 1 string with 2 elements in it
    # Mimic Home-Assistant core-2024.2.1 Issue:
    #   - https://github.com/home-assistant/core/issues/110242
    #
    # In this case, the first one will load, but not the second entry
    # This is by design; but captured here to illustrate the issue
    assert a.add(["ntfys://user:pass@host/test, json://localhost"])
    assert len(a) == 1
    assert a[0].url().startswith("ntfys://")
    a.clear()

    # Following thorugh with the problem of providing a list containing
    # an entry with 2 URLs in it... while the ntfys parsed okay above,
    # the same can't be said for other combinations.  It's important
    # to always keep strings separately
    assert a.add(["mailto://user:pass@example.com, json://localhost"]) is False
    assert len(a) == 0

    # Showing that the URLs were valid on their own:
    assert a.add(*["mailto://user:pass@example.com, json://localhost"])
    assert len(a) == 2
    assert a[0].url().startswith("mailto://")
    assert a[1].url().startswith("json://")
    a.clear()

    class BadNotification(NotifyBase):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)

            # We fail whenever we're initialized
            raise TypeError()

        @staticmethod
        def parse_url(url, *args, **kwargs):
            # always parseable
            return NotifyBase.parse_url(url, verify_host=False)

    class GoodNotification(NotifyBase):
        def __init__(self, **kwargs):
            super().__init__(notify_format=NotifyFormat.HTML, **kwargs)

        def send(self, **kwargs):
            # Pretend everything is okay
            return True

        @staticmethod
        def parse_url(url, *args, **kwargs):
            # always parseable
            return NotifyBase.parse_url(url, verify_host=False)

    # Store our bad notification in our schema map
    N_MGR["bad"] = BadNotification

    # Store our good notification in our schema map
    N_MGR["good"] = GoodNotification

    # Just to explain what is happening here, we would have parsed the
    # url properly but failed when we went to go and create an instance
    # of it.
    assert a.add("bad://localhost") is False
    assert len(a) == 0

    # We'll fail because we've got nothing to notify
    assert bool(do_notify(a, title="my title", body="my body")) is False

    # Clear our service listings again
    a.clear()

    assert a.add("good://localhost") is True
    assert len(a) == 1

    # Bad Notification Types are not accepted
    assert (
        bool(do_notify(a, title="my title", body="my body", notify_type="bad"))
        is False
    )

    # Notifications of string type are accepted
    assert (
        bool(
            do_notify(
                a, title="my title", body="my body", notify_type="warning"
            )
        )
        is True
    )

    # Notifications of string type are accepted
    assert (
        bool(
            do_notify(
                a, title="my title", body="my body", notify_type="warning"
            )
        )
        is True
    )

    # Notifications of string type are accepted
    assert (
        bool(
            do_notify(
                a, title="my title", body="my body", notify_type="warning"
            )
        )
        is True
    )

    # Notifications where notify_type is of the NotifyType object is the
    # preferred choice
    assert (
        bool(
            do_notify(
                a,
                title="my title",
                body="my body",
                notify_type=NotifyType.WARNING,
            )
        )
        is True
    )

    # No Title/Body combo's
    assert bool(do_notify(a, title=None, body=None)) is False
    assert bool(do_notify(a, title="", body=None)) is False
    assert bool(do_notify(a, title=None, body="")) is False

    assert bool(do_notify(a, title=5, body=b"bytes")) is False
    assert bool(do_notify(a, title=b"bytes", body=10)) is False
    assert bool(do_notify(a, title=object(), body=b"bytes")) is False
    assert bool(do_notify(a, title=b"bytes", body=object())) is False

    # A Body must be present
    assert bool(do_notify(a, title="present", body=None)) is False

    # Other combinations work fine
    assert bool(do_notify(a, title=None, body="present")) is True
    assert bool(do_notify(a, title="present", body="present")) is True

    # Send Attachment with success
    attach = join(TEST_VAR_DIR, "apprise-test.gif")
    assert (
        bool(
            do_notify(
                a,
                body="body",
                title="test",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is True
    )

    # Send the attachment as an AppriseAttachment object
    assert (
        bool(
            do_notify(
                a,
                body="body",
                title="test",
                notify_type=NotifyType.INFO,
                attach=AppriseAttachment(attach),
            )
        )
        is True
    )

    # test a invalid attachment
    assert (
        bool(
            do_notify(
                a,
                body="body",
                title="test",
                notify_type=NotifyType.INFO,
                attach="invalid://",
            )
        )
        is False
    )

    # Repeat the same tests above...
    # however do it by directly accessing the object; this grants the similar
    # results:
    assert (
        bool(
            do_notify(
                a[0],
                body="body",
                title="test",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is True
    )

    # Send the attachment as an AppriseAttachment object
    assert (
        bool(
            do_notify(
                a[0],
                body="body",
                title="test",
                notify_type=NotifyType.INFO,
                attach=AppriseAttachment(attach),
            )
        )
        is True
    )

    # test a invalid attachment
    assert (
        bool(
            do_notify(
                a[0],
                body="body",
                title="test",
                notify_type=NotifyType.INFO,
                attach="invalid://",
            )
        )
        is False
    )

    class ThrowNotification(NotifyBase):
        def notify(self, **kwargs):
            # Pretend everything is okay
            raise TypeError()

        async def async_notify(self, **kwargs):
            # Pretend everything is okay (async)
            raise TypeError()

    class RuntimeNotification(NotifyBase):
        def notify(self, **kwargs):
            # Pretend everything is okay
            raise RuntimeError()

        async def async_notify(self, **kwargs):
            # Pretend everything is okay (async)
            raise TypeError()

    class FailNotification(NotifyBase):
        def notify(self, **kwargs):
            # Pretend everything is okay
            return False

        async def async_notify(self, **kwargs):
            # Pretend everything is okay (async)
            raise TypeError()

    # Store our bad notification in our schema map
    N_MGR["throw"] = ThrowNotification

    # Store our good notification in our schema map
    N_MGR["fail"] = FailNotification

    # Store our good notification in our schema map
    N_MGR["runtime"] = RuntimeNotification

    for async_mode in (True, False):
        # Create an Asset object
        asset = AppriseAsset(theme="default", async_mode=async_mode)

        # We can load the device using our asset
        a = Apprise(asset=asset)

        assert a.add("runtime://localhost") is True
        assert a.add("throw://localhost") is True
        assert a.add("fail://localhost") is True
        assert len(a) == 3

        # Test when our notify both throws an exception and or just
        # simply returns False
        assert bool(do_notify(a, title="present", body="present")) is False

    # Create a Notification that throws an unexected exception
    class ThrowInstantiateNotification(NotifyBase):
        def __init__(self, **kwargs):
            # Pretend everything is okay
            raise TypeError()

    N_MGR.unload_modules()
    N_MGR["throw"] = ThrowInstantiateNotification

    # Store our good notification in our schema map
    N_MGR["good"] = GoodNotification

    # Reset our object
    a.clear()
    assert len(a) == 0

    # Test our socket details
    # rto = Socket Read Timeout
    # cto = Socket Connect Timeout
    plugin = a.instantiate("good://localhost?rto=5.1&cto=10")
    assert isinstance(plugin, NotifyBase)
    assert plugin.socket_connect_timeout == pytest.approx(10.0)
    assert plugin.socket_read_timeout == pytest.approx(5.1)

    plugin = a.instantiate("good://localhost?rto=invalid&cto=invalid")
    assert isinstance(plugin, NotifyBase)
    assert plugin.socket_connect_timeout == URLBase.socket_connect_timeout
    assert plugin.socket_read_timeout == URLBase.socket_read_timeout

    # Timeouts must be above zero and no longer than this platform can wait
    # for; anything else keeps the default
    for value in ("0", "-1", "nan", "inf", "1e308"):
        plugin = a.instantiate(f"good://localhost?rto={value}&cto={value}")
        assert plugin.socket_connect_timeout == URLBase.socket_connect_timeout
        assert plugin.socket_read_timeout == URLBase.socket_read_timeout

    # The longest wait this platform supports is still accepted
    plugin = a.instantiate(
        f"good://localhost?rto={threading.TIMEOUT_MAX!r}"
        f"&cto={threading.TIMEOUT_MAX!r}"
    )
    assert plugin.socket_connect_timeout == threading.TIMEOUT_MAX
    assert plugin.socket_read_timeout == threading.TIMEOUT_MAX

    # Reset our object
    a.clear()
    assert len(a) == 0

    with pytest.raises(ValueError):
        # Encoding error
        AppriseAsset(encoding="ascii", storage_salt="ボールト")

    with pytest.raises(ValueError):
        # Not a valid storage salt (must be str or bytes)
        AppriseAsset(storage_salt=42)

    # Set our cache to be off
    plugin = a.instantiate("good://localhost?store=no", asset=asset)
    assert isinstance(plugin, NotifyBase)
    # The identifier still works; turning storage off only stops anything
    # being written to disk for it
    assert plugin.url_id(lazy=False)
    assert plugin.store.mode is PersistentStoreMode.MEMORY
    # Verify our cache is disabled
    assert "store=no" in plugin.url()

    with pytest.raises(ValueError):
        # idlen must be greater then 0
        AppriseAsset(storage_idlen=-1)

    # Create a larger idlen
    asset = AppriseAsset(storage_idlen=32)
    plugin = a.instantiate("good://localhost", asset=asset)
    assert len(plugin.url_id()) == 32

    # Instantiate a bad object
    plugin = a.instantiate(object, tag="bad_object")
    assert plugin is None

    # Instantiate a good object
    plugin = a.instantiate("good://localhost", tag="good")
    assert isinstance(plugin, NotifyBase)

    # Test simple tagging inside of the object
    assert "good" in plugin
    assert "bad" not in plugin

    # Tag checks ignore case
    assert "GOOD" in plugin
    assert ["bad", "Good"] in plugin

    # the in (__contains__ override) is based on or'ed content; so although
    # 'bad' isn't tagged as being in the plugin, 'good' is, so the return
    # value of this is True
    assert ["bad", "good"] in plugin
    assert {"bad", "good"} in plugin
    assert ("bad", "good") in plugin

    # We an add already substatiated instances into our Apprise object
    a.add(plugin)
    assert len(a) == 1

    # We can add entries as a list too (to add more then one)
    a.add([plugin, plugin, plugin])
    assert len(a) == 4

    # Reset our object again
    a.clear()
    with pytest.raises(TypeError):
        a.instantiate("throw://localhost", suppress_exceptions=False)

    assert len(a) == 0

    assert a.instantiate("throw://localhost", suppress_exceptions=True) is None
    assert len(a) == 0

    #
    # We rince and repeat the same tests as above, however we do them
    # using the dict version
    #

    # Reset our object
    a.clear()
    assert len(a) == 0

    # Instantiate a good object
    plugin = a.instantiate({"schema": "good", "host": "localhost"}, tag="good")
    assert isinstance(plugin, NotifyBase)

    # Test simple tagging inside of the object
    assert "good" in plugin
    assert "bad" not in plugin

    # the in (__contains__ override) is based on or'ed content; so although
    # 'bad' isn't tagged as being in the plugin, 'good' is, so the return
    # value of this is True
    assert ["bad", "good"] in plugin
    assert {"bad", "good"} in plugin
    assert ("bad", "good") in plugin

    # We an add already substatiated instances into our Apprise object
    a.add(plugin)
    assert len(a) == 1

    # We can add entries as a list too (to add more then one)
    a.add([plugin, plugin, plugin])
    assert len(a) == 4

    # Reset our object again
    a.clear()
    with pytest.raises(TypeError):
        a.instantiate(
            {"schema": "throw", "host": "localhost"}, suppress_exceptions=False
        )

    assert len(a) == 0

    assert (
        a.instantiate(
            {"schema": "throw", "host": "localhost"}, suppress_exceptions=True
        )
        is None
    )
    assert len(a) == 0


def test_apprise_pretty_print():
    """
    API: Apprise() Pretty Print tests

    """
    # Privacy Print
    # PrivacyMode.Secret always returns the same thing to avoid guessing
    assert (
        URLBase.pprint(None, privacy=True, mode=PrivacyMode.Secret) == "****"
    )
    assert URLBase.pprint(42, privacy=True, mode=PrivacyMode.Secret) == "****"
    assert (
        URLBase.pprint(object, privacy=True, mode=PrivacyMode.Secret) == "****"
    )
    assert URLBase.pprint("", privacy=True, mode=PrivacyMode.Secret) == "****"
    assert URLBase.pprint("a", privacy=True, mode=PrivacyMode.Secret) == "****"
    assert (
        URLBase.pprint("ab", privacy=True, mode=PrivacyMode.Secret) == "****"
    )
    assert (
        URLBase.pprint("abcdefghijk", privacy=True, mode=PrivacyMode.Secret)
        == "****"
    )

    # PrivacyMode.Outer
    assert URLBase.pprint(None, privacy=True, mode=PrivacyMode.Outer) == ""
    assert URLBase.pprint(42, privacy=True, mode=PrivacyMode.Outer) == ""
    assert URLBase.pprint(object, privacy=True, mode=PrivacyMode.Outer) == ""
    assert URLBase.pprint("", privacy=True, mode=PrivacyMode.Outer) == ""
    assert URLBase.pprint("a", privacy=True, mode=PrivacyMode.Outer) == "a...a"
    assert (
        URLBase.pprint("ab", privacy=True, mode=PrivacyMode.Outer) == "a...b"
    )
    assert (
        URLBase.pprint("abcdefghijk", privacy=True, mode=PrivacyMode.Outer)
        == "a...k"
    )

    # PrivacyMode.Tail
    assert URLBase.pprint(None, privacy=True, mode=PrivacyMode.Tail) == ""
    assert URLBase.pprint(42, privacy=True, mode=PrivacyMode.Tail) == ""
    assert URLBase.pprint(object, privacy=True, mode=PrivacyMode.Tail) == ""
    assert URLBase.pprint("", privacy=True, mode=PrivacyMode.Tail) == ""
    assert URLBase.pprint("a", privacy=True, mode=PrivacyMode.Tail) == "...a"
    assert URLBase.pprint("ab", privacy=True, mode=PrivacyMode.Tail) == "...ab"
    assert (
        URLBase.pprint("abcdefghijk", privacy=True, mode=PrivacyMode.Tail)
        == "...hijk"
    )

    # Quoting settings
    assert URLBase.pprint(" ", privacy=False, safe="") == "%20"
    assert URLBase.pprint(" ", privacy=False, quote=False, safe="") == " "


@mock.patch("requests.request")
def test_apprise_tagging(mock_request):
    """
    API: Apprise() object tagging functionality

    """

    def do_notify(service, *args, **kwargs):
        return service.notify(*args, **kwargs)

    apprise_tagging_test(mock_request, do_notify)


@mock.patch("requests.request")
def test_apprise_tagging_async(mock_request):
    """
    API: Apprise() object tagging functionality asynchronous methods

    """
    with OuterEventLoop() as loop:

        def do_notify(service, *args, **kwargs):
            return loop.run_until_complete(
                service.async_notify(*args, **kwargs)
            )

        apprise_tagging_test(mock_request, do_notify)


def apprise_tagging_test(mock_request, do_notify):
    """Exercise tag filtering and grouped notification behavior."""
    # A request
    robj = mock.Mock()
    robj.raw = mock.Mock()
    # Allow raw.read() calls
    robj.raw.read.return_value = ""
    robj.text = ""
    robj.content = ""
    mock_request.return_value = robj

    # Simulate a successful notification
    mock_request.return_value.status_code = requests.codes.ok

    # Create our object
    a = Apprise()

    # An invalid addition can't add the tag
    assert a.add("averyinvalidschema://localhost", tag="uhoh") is False
    assert (
        a.add(
            {"schema": "averyinvalidschema", "host": "localhost"}, tag="uhoh"
        )
        is False
    )

    # Add entry and assign it to a tag called 'awesome'
    assert a.add("json://localhost/path1/", tag="awesome") is True
    assert (
        a.add(
            {"schema": "json", "host": "localhost", "fullpath": "/path1/"},
            tag="awesome",
        )
        is True
    )

    # Add another notification and assign it to a tag called 'awesome'
    # and another tag called 'local'
    assert a.add("json://localhost/path2/", tag=["mmost", "awesome"]) is True

    # notify the awesome tag; this would notify both services behind the
    # scenes
    assert (
        bool(do_notify(a, title="my title", body="my body", tag="awesome"))
        is True
    )

    # notify all of the tags
    assert (
        bool(
            do_notify(
                a, title="my title", body="my body", tag=["awesome", "mmost"]
            )
        )
        is True
    )

    # When we query against our loaded notifications for a tag that simply
    # isn't assigned to anything, we return NOMATCH.  NOMATCH (different
    # then FAILURE) tells us that we litterally had nothing to query.  We
    # didn't fail... but we also didn't do anything...
    assert (
        do_notify(a, title="my title", body="my body", tag="missing").status
        == AppriseResultStatus.NOMATCH
    )

    # Now to test the ability to and and/or notifications
    a = Apprise()

    # Add a tag by tuple
    assert a.add("json://localhost/tagA/", tag=("TagA",)) is True
    # Add 2 tags by string
    assert a.add("json://localhost/tagAB/", tag="TagA, TagB") is True
    # Add a tag using a set
    assert a.add("json://localhost/tagB/", tag={"TagB"}) is True
    # Add a tag by string (again)
    assert a.add("json://localhost/tagC/", tag="TagC") is True
    # Add 2 tags using a list
    assert a.add("json://localhost/tagCD/", tag=["TagC", "TagD"]) is True
    # Add a tag by string (again)
    assert a.add("json://localhost/tagD/", tag="TagD") is True
    # add a tag set by set (again)
    assert (
        a.add("json://localhost/tagCDE/", tag={"TagC", "TagD", "TagE"}) is True
    )

    # Expression: TagC and TagD
    # Matches the following only:
    #   - json://localhost/tagCD/
    #   - json://localhost/tagCDE/
    assert (
        bool(
            do_notify(
                a,
                title="my title",
                body="my body",
                tag=[("TagC", "TagD")],
            )
        )
        is True
    )

    # Expression: (TagY and TagZ) or TagX
    # Matches nothing, NOMATCH is returned in this case
    assert (
        do_notify(
            a, title="my title", body="my body", tag=[("TagY", "TagZ"), "TagX"]
        ).status
        == AppriseResultStatus.NOMATCH
    )

    # Expression: (TagY and TagZ) or TagA
    # Matches the following only:
    #   - json://localhost/tagAB/
    assert (
        bool(
            do_notify(
                a,
                title="my title",
                body="my body",
                tag=[("TagY", "TagZ"), "TagA"],
            )
        )
        is True
    )

    # Expression: (TagE and TagD) or TagB
    # Matches the following only:
    #   - json://localhost/tagCDE/
    #   - json://localhost/tagAB/
    #   - json://localhost/tagB/
    assert (
        bool(
            do_notify(
                a,
                title="my title",
                body="my body",
                tag=[("TagE", "TagD"), "TagB"],
            )
        )
        is True
    )

    # Garbage Entries in tag field just get stripped out. the below
    # is the same as notifying no tags at all. Since we have not added
    # any entries that do not have tags (that we can match against)
    # we fail.  NOMATCH is returned as a way of letting us know that we
    # had Notifications to notify, but since none of them matched our tag
    # none were notified.
    assert (
        do_notify(
            a,
            title="my title",
            body="my body",
            tag=[
                (object,),
            ],
        ).status
        == AppriseResultStatus.NOMATCH
    )


def test_apprise_schemas():
    """
    API: Apprise().schema() tests

    """
    # Clear loaded modules
    a = Apprise()

    # no items
    assert len(a) == 0

    class TextNotification(NotifyBase):
        # set our default notification format
        notify_format = NotifyFormat.TEXT

        # Garbage Protocol Entries
        protocol = None

        secure_protocol = (None, object)

    class HtmlNotification(NotifyBase):
        protocol = ("html", "htm")

        secure_protocol = ("htmls", "htms")

    class MarkDownNotification(NotifyBase):
        protocol = "markdown"

        secure_protocol = "markdowns"

    schemas = URLBase.schemas(TextNotification)
    assert isinstance(schemas, set) is True
    # We didn't define a protocol or secure protocol
    assert len(schemas) == 0

    # Store our notifications into our schema map
    N_MGR["text"] = TextNotification
    N_MGR["html"] = HtmlNotification
    N_MGR["markdown"] = MarkDownNotification

    schemas = URLBase.schemas(TextNotification)
    assert isinstance(schemas, set) is True
    # We didn't define a protocol or secure protocol one
    # but one got assigned in he above N_MGR call
    assert len(schemas) == 1
    assert "text" in schemas

    schemas = URLBase.schemas(HtmlNotification)
    assert isinstance(schemas, set) is True
    assert len(schemas) == 4
    assert "html" in schemas
    assert "htm" in schemas
    assert "htmls" in schemas
    assert "htms" in schemas

    # Invalid entries do not disrupt schema calls
    for garbage in (object(), None, 42):
        schemas = URLBase.schemas(garbage)
        assert isinstance(schemas, set) is True
        assert len(schemas) == 0


def test_apprise_urlbase_object():
    """
    API: Apprise() URLBase object testing

    """
    results = URLBase.parse_url("https://localhost/path/?cto=3.0&verify=no")
    assert results.get("user") is None
    assert results.get("password") is None
    assert results.get("path") == "/path/"
    assert results.get("secure") is True
    assert results.get("verify") is False
    base = URLBase(**results)
    assert base.request_timeout == (3.0, 4.0)
    assert base.request_auth is None
    assert base.request_url == "https://localhost/path/"
    assert base.url().startswith("https://localhost/")

    results = URLBase.parse_url(
        "http://user:pass@localhost:34/path/here?rto=3.0&verify=yes"
    )
    assert results.get("user") == "user"
    assert results.get("password") == "pass"
    assert results.get("fullpath") == "/path/here"
    assert results.get("secure") is False
    assert results.get("verify") is True
    base = URLBase(**results)
    assert base.request_timeout == (4.0, 3.0)
    assert base.request_auth == ("user", "pass")
    assert base.request_url == "http://localhost:34/path/here"
    assert base.url().startswith("http://user:pass@localhost:34/path/here")

    results = URLBase.parse_url("http://user@127.0.0.1/path/")
    assert results.get("user") == "user"
    assert results.get("password") is None
    assert results.get("fullpath") == "/path/"
    assert results.get("secure") is False
    assert results.get("verify") is True
    base = URLBase(**results)
    assert base.request_timeout == (4.0, 4.0)
    assert base.request_auth == ("user", "")
    assert base.request_url == "http://127.0.0.1/path/"
    assert base.url().startswith("http://user@127.0.0.1/path/")

    # A password with no user is valid Basic auth (RFC 7617)
    results = URLBase.parse_url("http://:pass@127.0.0.1/path/")
    base = URLBase(**results)
    assert base.request_auth == ("", "pass")
    assert base.url().startswith("http://:pass@127.0.0.1/path/")
    assert "pass" not in base.url(privacy=True)

    # The older way to write a login still works
    with pytest.warns(DeprecationWarning, match="url_auth"):
        assert base.url_auth() == ":pass@"
    with pytest.warns(DeprecationWarning, match="url_auth"):
        assert "pass" not in base.url_auth(privacy=True)
    base = URLBase(**URLBase.parse_url("http://user@localhost/"))
    with pytest.warns(DeprecationWarning, match="url_auth"):
        assert base.url_auth() == "user@"

    # redirect= defaults to True (follows redirects, matching requests default)
    results = URLBase.parse_url("https://localhost/path/?redirect=yes")
    assert results.get("redirect") is True
    base = URLBase(**results)
    assert base.redirects is True
    # redirect=yes is the default, so it must not appear in url() output
    assert "redirect" not in base.url()

    # redirect=no disables redirect following and round-trips in the URL
    results = URLBase.parse_url(
        "http://user:pass@localhost:34/path/here?redirect=no"
    )
    assert results.get("redirect") is False
    base = URLBase(**results)
    assert base.redirects is False
    assert "redirect=no" in base.url()

    # redirect is absent from results when not specified -- URLBase inherits
    # the global default from the asset (default asset has http_redirects=True)
    results = URLBase.parse_url("http://user@127.0.0.1/path/")
    assert "redirect" not in results
    base = URLBase(**results)
    assert base.redirects is True
    assert "redirect" not in base.url()

    # AppriseAsset(http_redirects=False) flows through to every plugin when the
    # URL does not specify redirect=
    from apprise import AppriseAsset

    asset_no_redirect = AppriseAsset(http_redirects=False)
    results = URLBase.parse_url("http://user@127.0.0.1/path/")
    assert "redirect" not in results
    base = URLBase(**results, asset=asset_no_redirect)
    assert base.redirects is False  # inherited the asset global
    # redirects matches the asset default -- no override to serialise
    assert "redirect" not in base.url()

    # URL-level redirect=yes overrides asset http_redirects=False; the
    # override must be preserved in url() so the round-trip is idempotent
    results = URLBase.parse_url("http://user@127.0.0.1/path/?redirect=yes")
    assert results.get("redirect") is True
    base = URLBase(**results, asset=asset_no_redirect)
    assert base.redirects is True  # URL wins over asset
    assert "redirect=yes" in base.url()  # differs from asset default, emitted

    # YAML config path: redirect= provided in the results dict directly
    # (not via qsd) -- exercises the elif "redirect" in results branch in
    # post_process_parse_url_results()
    results = URLBase.parse_url("http://user@127.0.0.1/path/")
    assert "redirect" not in results
    results["redirect"] = "no"
    URLBase.post_process_parse_url_results(results)
    assert results.get("redirect") is False

    results["redirect"] = "yes"
    URLBase.post_process_parse_url_results(results)
    assert results.get("redirect") is True

    # URL_TOKEN_ALIASES: 'pass' in top-level results is normalized to
    # 'password' by post_process_parse_url_results (covers the YAML config
    # path where a flat dict is passed rather than a parsed URL string)
    results = URLBase.parse_url("http://user@127.0.0.1/path/")
    results["pass"] = "secret"
    URLBase.post_process_parse_url_results(results)
    assert results.get("password") == "secret"
    assert "pass" not in results

    # URL_TOKEN_ALIASES: canonical 'password' wins when already set to a
    # real value -- 'pass' in top-level results must not overwrite an
    # explicitly provided URL-path password; a WARNING is logged so the
    # operator knows the alias was present but dropped (no values logged)
    results = URLBase.parse_url("http://user:realpass@127.0.0.1/path/")
    results["pass"] = "shouldnotwin"
    with mock.patch("apprise.url.logger") as mock_log:
        URLBase.post_process_parse_url_results(results)
        mock_log.warning.assert_called_once()
        call_args = mock_log.warning.call_args[0]
        # alias and canonical key names appear; actual values must not
        assert "pass" in call_args[1]
        assert "password" in call_args[2]
    assert results.get("password") == "realpass"
    assert "pass" not in results

    # URL_TOKEN_ALIASES: qsd 'pass=' overrides the URL-path password because
    # query-string parameters always take the highest priority
    results = URLBase.parse_url(
        "http://user:shouldnotwin@127.0.0.1/path/?pass=realpass"
    )
    URLBase.post_process_parse_url_results(results)
    assert results.get("password") == "realpass"
    assert "pass" not in results

    # URL_TOKEN_ALIASES: 'pass' in qsd is also normalized to 'password'
    results = URLBase.parse_url("http://user@127.0.0.1/path/?pass=qsecret")
    URLBase.post_process_parse_url_results(results)
    assert results.get("password") == "qsecret"

    # Generic initialization
    base = URLBase(**{"schema": ""})
    assert base.request_timeout == (4.0, 4.0)
    assert base.request_auth is None
    assert base.request_url == "http:///"
    assert base.url().startswith("http:///")

    base = URLBase()
    assert base.request_timeout == (4.0, 4.0)
    assert base.request_auth is None
    assert base.request_url == "http:///"
    assert base.url().startswith("http:///")

    # URLBase.__len__ defaults to 1; subclasses that support multiple
    # targets override this to return the actual count.
    assert len(base) == 1

    # Invalid asset type -- a non-AppriseAsset value must be silently ignored
    # and a debug log must tell the caller what happened.  The instance must
    # still receive a valid default AppriseAsset so nothing downstream breaks.
    with mock.patch("apprise.url.logger") as mock_log:
        base = URLBase(asset="not-an-asset")
        mock_log.debug.assert_called_once()
        call_args = mock_log.debug.call_args[0]
        # The type name appears in the message so the caller can identify it
        assert "str" in call_args[1]

    assert isinstance(base.asset, AppriseAsset)


def test_apprise_urlbase_simple_results():
    """A simple parse without a password still applies the query string."""
    from apprise.utils.parse import parse_url

    # A simple parse leaves out the user and password entries entirely
    results = parse_url("custom://host?x=1", verify_host=False, simple=True)
    assert "password" not in results

    # No password and no user= override
    URLBase.post_process_parse_url_results(results)
    assert results["verify"] is True
    assert "password" not in results

    # A user= override with no password to fall back to
    results = parse_url(
        "custom://host?user=bob&verify=no", verify_host=False, simple=True
    )
    URLBase.post_process_parse_url_results(results)
    assert results["user"] == "bob"
    assert results["password"] is None
    assert results["verify"] is False

    # The original user becomes the password when user= replaces it
    results = parse_url(
        "custom://secret@host?user=bob", verify_host=False, simple=True
    )
    URLBase.post_process_parse_url_results(results)
    assert results["user"] == "bob"
    assert results["password"] == "secret"


def test_apprise_unique_id():
    """
    API: Apprise() Input Formats tests

    """

    # Default testing
    obj1 = Apprise.instantiate("json://user@127.0.0.1/path")
    obj2 = Apprise.instantiate("json://user@127.0.0.1/path/?arg=")

    assert obj1.url_identifier == obj2.url_identifier
    assert obj1.url_id() == obj2.url_id()
    # Second call leverages lazy reference (so it's much faster
    assert obj1.url_id() == obj2.url_id()
    # Disable Lazy Setting
    assert obj1.url_id(lazy=False) == obj2.url_id(lazy=False)

    # A variation such as providing a password or altering the path makes the
    # url_id() different:
    obj2 = Apprise.instantiate("json://user@127.0.0.1/path2/?arg=")  # path
    assert obj1.url_id() != obj2.url_id()
    obj2 = Apprise.instantiate(
        "jsons://user@127.0.0.1/path/?arg="
    )  # secure flag
    assert obj1.url_id() != obj2.url_id()
    obj2 = Apprise.instantiate("json://user2@127.0.0.1/path/?arg=")  # user
    assert obj1.url_id() != obj2.url_id()
    obj2 = Apprise.instantiate("json://user@127.0.0.1:8080/path/?arg=")  # port
    assert obj1.url_id() != obj2.url_id()
    obj2 = Apprise.instantiate(
        "json://user:pass@127.0.0.1/path/?arg="
    )  # password
    assert obj1.url_id() != obj2.url_id()

    # Leverage salt setting
    asset = AppriseAsset(storage_salt="abcd")

    obj2 = Apprise.instantiate("json://user@127.0.0.1/path/", asset=asset)
    assert obj1.url_id(lazy=False) != obj2.url_id(lazy=False)

    asset = AppriseAsset(storage_salt=b"abcd")
    # same salt value produces a match again
    obj1 = Apprise.instantiate("json://user@127.0.0.1/path/", asset=asset)
    assert obj1.url_id() == obj2.url_id()

    # We'll add a good notification to our list
    class TesNoURLID(NotifyBase):
        """This class is just sets a use case where we don't return a
        url_identifier."""

        # we'll use this as a key to make our service easier to find
        # in the next part of the testing
        service_name = "nourl"

        _url_identifier = False

        def send(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

        @staticmethod
        def parse_url(url):
            return NotifyBase.parse_url(url, verify_host=False)

        @property
        def url_identifier(self):
            """No URL Identifier."""
            return self._url_identifier

    N_MGR["nourl"] = TesNoURLID

    # setting URL Identifier to False disables the generator
    url = "nourl://"
    obj = Apprise.instantiate(url)
    # No generation takes place
    assert obj.url_id() is None

    #
    # Dictionary Testing
    #
    obj._url_identifier = {
        "abc": "123",
        "def": b"\0",
        "hij": 42,
        "klm": object,
    }
    # call uses cached value (from above)
    assert obj.url_id() is None
    # Tests dictionary key generation
    assert obj.url_id(lazy=False) is not None

    # List/Set/Tuple Testing
    #
    obj1 = Apprise.instantiate(url)
    obj1._url_identifier = ["123", b"\0", 42, object]
    # Tests dictionary key generation
    assert obj1.url_id() is not None

    obj2 = Apprise.instantiate(url)
    obj2._url_identifier = ("123", b"\0", 42, object)
    assert obj2.url_id() is not None
    assert obj1.url_id() == obj2.url_id()

    obj3 = Apprise.instantiate(url)
    obj3._url_identifier = {"123", b"\0", 42, object}
    assert obj3.url_id() is not None

    obj = Apprise.instantiate(url)
    obj._url_identifier = b"test"
    assert obj.url_id() is not None

    obj = Apprise.instantiate(url)
    obj._url_identifier = "test"
    assert obj.url_id() is not None

    # Testing Garbage
    for x in (31, object, 43.1):
        obj = Apprise.instantiate(url)
        obj._url_identifier = x
        assert obj.url_id() is not None


def test_apprise_notify_formats():
    """
    API: Apprise() Input Formats tests

    """
    # Need to set async_mode=False to call notify() instead of async_notify().
    asset = AppriseAsset(async_mode=False)

    a = Apprise(asset=asset)

    # no items
    assert len(a) == 0

    class TextNotification(NotifyBase):
        # set our default notification format
        notify_format = NotifyFormat.TEXT

        def __init__(self, **kwargs):
            super().__init__(**kwargs)

        def notify(self, **kwargs):
            # Pretend everything is okay
            return True

    class HtmlNotification(NotifyBase):
        # set our default notification format
        notify_format = NotifyFormat.HTML

        def __init__(self, **kwargs):
            super().__init__(**kwargs)

        def notify(self, **kwargs):
            # Pretend everything is okay
            return True

    class MarkDownNotification(NotifyBase):
        # set our default notification format
        notify_format = NotifyFormat.MARKDOWN

        def __init__(self, **kwargs):
            super().__init__(**kwargs)

        def notify(self, **kwargs):
            # Pretend everything is okay
            return True

    # Store our notifications into our schema map
    N_MGR["text"] = TextNotification
    N_MGR["html"] = HtmlNotification
    N_MGR["markdown"] = MarkDownNotification

    # Test Markdown; the above calls the markdown because our good://
    # defined plugin above was defined to default to HTML which triggers
    # a markdown to take place if the body_format specified on the notify
    # call
    assert a.add("html://localhost") is True
    assert a.add("html://another.server") is True
    assert a.add("html://and.another") is True
    assert a.add("text://localhost") is True
    assert a.add("text://another.server") is True
    assert a.add("text://and.another") is True
    assert a.add("markdown://localhost") is True
    assert a.add("markdown://another.server") is True
    assert a.add("markdown://and.another") is True

    assert len(a) == 9

    assert (
        bool(
            a.notify(
                title="markdown",
                body="## Testing Markdown",
                body_format=NotifyFormat.MARKDOWN,
            )
        )
        is True
    )

    assert (
        bool(
            a.notify(
                title="text",
                body="Testing Text",
                body_format=NotifyFormat.TEXT,
            )
        )
        is True
    )

    assert (
        bool(
            a.notify(
                title="html", body="<b>HTML</b>", body_format=NotifyFormat.HTML
            )
        )
        is True
    )


def test_apprise_multi_format_resolution(caplog):
    """
    API: multi-format notify_format resolution

    """
    # Older pytest versions may leave logging disabled after set_level().
    # Override that state only when needed, then restore it below.
    caplog.set_level(logging.DEBUG, logger=LOGGER_NAME)
    manual_override = not logging.getLogger(LOGGER_NAME).isEnabledFor(
        logging.DEBUG
    )
    if manual_override:
        logging.disable(logging.NOTSET)

    try:

        class SingleFormatNotification(NotifyBase):
            """Test plugin that resolves to one fixed format."""

            # Single-format plugins always use their declared format.
            notify_format = NotifyFormat.HTML

            def send(self, body, title="", notify_type=None, **kwargs):
                """Accept the prepared body without doing network work."""
                return True

        class MultiFormatNotification(NotifyBase):
            """Test plugin that can render either HTML or Markdown."""

            # Declares more than one supported format, index[0] is default
            notify_format = (NotifyFormat.HTML, NotifyFormat.MARKDOWN)

            received = []

            def send(self, body, title="", notify_type=None, **kwargs):
                """Record fallback sends with no format-specific hook."""
                self.received.append(("send", body))
                return True

            def send_markdown(
                self, body, title="", notify_type=None, **kwargs
            ):
                """Record Markdown-specific dispatch."""
                self.received.append(("send_markdown", body))
                return True

        # Single-format plugin: _formats()/resolve_format() resolve to the
        # one declared format no matter what is passed in.
        single = SingleFormatNotification(host="localhost")
        assert single._formats() == (NotifyFormat.HTML,)
        assert single.resolve_format(None) == NotifyFormat.HTML
        assert single.resolve_format(NotifyFormat.TEXT) == NotifyFormat.HTML
        assert (
            single.resolve_format(NotifyFormat.MARKDOWN) == NotifyFormat.HTML
        )

        # A plain string is accepted
        assert single.resolve_format("text") == NotifyFormat.HTML

        # Multi-format plugin, no override, no matching input: default wins
        multi = MultiFormatNotification(host="localhost")
        assert multi._formats() == (NotifyFormat.HTML, NotifyFormat.MARKDOWN)
        assert multi.resolve_format(None) == NotifyFormat.HTML
        assert multi.resolve_format(NotifyFormat.TEXT) == NotifyFormat.HTML

        # Multi-format plugin, no override, input aligns to a declared format
        assert (
            multi.resolve_format(NotifyFormat.MARKDOWN)
            == NotifyFormat.MARKDOWN
        )

        # A plain string is supported
        resolved = multi.resolve_format("markdown")
        assert resolved == NotifyFormat.MARKDOWN
        assert isinstance(resolved, NotifyFormat)

        # Multi-format plugin, explicit ?format= override in the declared set
        multi_override = MultiFormatNotification(
            host="localhost", format="markdown"
        )
        assert multi_override._format_override == NotifyFormat.MARKDOWN
        assert multi_override.resolve_format(NotifyFormat.HTML) == (
            NotifyFormat.MARKDOWN
        )

        # Multi-format plugin, ?format= override NOT in the declared set falls
        # back through to input alignment, then default, with a debug message.
        multi_bad_override = MultiFormatNotification(
            host="localhost", format="text"
        )
        assert multi_bad_override._format_override == NotifyFormat.TEXT
        caplog.clear()
        assert multi_bad_override.resolve_format(NotifyFormat.MARKDOWN) == (
            NotifyFormat.MARKDOWN
        )
        assert "does not support format" in caplog.text
        assert "DEBUG" in caplog.text

        # No declared source format: same fallback, but silent -- matches
        # the historical no-noise conversion behavior.
        caplog.clear()
        assert multi_bad_override.resolve_format(None) == NotifyFormat.HTML
        assert "does not support format" not in caplog.text

        # send_{type}() dispatch: send_markdown() defined, used when resolved
        multi.received.clear()
        assert (
            multi.notify(body="# hi", body_format=NotifyFormat.MARKDOWN)
            is True
        )
        assert multi.received == [("send_markdown", "# hi")]

        # send_{type}() dispatch: no send_html() defined, falls back to send()
        multi.received.clear()
        assert multi.notify(body="hi", body_format=NotifyFormat.HTML) is True
        assert multi.received == [("send", "hi")]
    finally:
        if manual_override:
            logging.disable(logging.CRITICAL)


def test_apprise_multi_format_conversion_cache():
    """
    API: multi-format resolution reuses one converted body per resolved
    target, same as the existing single-format conversion cache.

    """
    asset = AppriseAsset(async_mode=False)
    a = Apprise(asset=asset)

    class HtmlOnlyNotification(NotifyBase):
        """Test plugin that resolves to HTML."""

        notify_format = NotifyFormat.HTML

        def send(self, body, title="", notify_type=None, **kwargs):
            """Accept the prepared body without doing network work."""
            return True

    class MultiFormatNotification(NotifyBase):
        """Test plugin that also resolves to HTML by default."""

        # Resolves to HTML by default, same target as HtmlOnlyNotification
        notify_format = (NotifyFormat.HTML, NotifyFormat.MARKDOWN)

        def send(self, body, title="", notify_type=None, **kwargs):
            """Accept the prepared body without doing network work."""
            return True

    N_MGR["htmlonly"] = HtmlOnlyNotification
    N_MGR["multi"] = MultiFormatNotification

    assert a.add("htmlonly://localhost") is True
    assert a.add("multi://localhost") is True
    assert len(a) == 2

    with mock.patch(
        "apprise.apprise.convert_between",
        side_effect=lambda *a, **k: "converted",
    ) as mock_convert:
        assert (
            bool(a.notify(body="hello", body_format=NotifyFormat.TEXT)) is True
        )
        # Both services resolve to HTML; the body should only be converted
        # once and reused, exactly like the single-format cache today.
        assert mock_convert.call_count == 1


def test_apprise_payload_max_size_enforced_before_conversion():
    """API: Apply the payload cap before conversion and title merging."""
    asset = AppriseAsset(async_mode=False, payload_max_size=20)
    a = Apprise(asset=asset)

    class TitlelessNotification(NotifyBase):
        """Test plugin with no native title field."""

        title_maxlen = 0

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)
            self.sent = []

        def send(self, body, title="", notify_type=None, **kwargs):
            """Record what would have gone out over the wire."""
            self.sent.append((title, body))
            return True

    N_MGR["titleless"] = TitlelessNotification

    obj = TitlelessNotification(host="localhost", asset=asset)
    assert a.add(obj) is True

    title = "T" * 100
    body = "B" * 1000

    with mock.patch(
        "apprise.apprise.convert_between",
        side_effect=lambda src, dst, content: content,
    ) as mock_convert:
        assert bool(a.notify(title=title, body=body)) is True

        # Conversion only receives content that already fits the input cap.
        for call in mock_convert.call_args_list:
            assert len(call.kwargs["content"]) <= 20

    # Title markup may add a few characters after the input cap is applied.
    assert len(obj.sent) == 1
    delivered_title, delivered_body = obj.sent[0]
    assert delivered_title == ""
    assert len(delivered_body) < 30


def test_apprise_payload_max_size_not_reapplied_after_conversion():
    """API: Cap source text once without truncating converted markup."""

    class HTMLNotification(NotifyBase):
        """Test plugin whose declared format is HTML."""

        notify_format = NotifyFormat.HTML
        title_maxlen = 0

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)
            self.sent = []

        def send(self, body, title="", notify_type=None, **kwargs):
            """Record what would have gone out over the wire."""
            self.sent.append((title, body))
            return True

    N_MGR["htmltest"] = HTMLNotification

    # The five-character source fits, although its HTML conversion is longer.
    asset = AppriseAsset(async_mode=False, payload_max_size=5)
    a = Apprise(asset=asset)
    obj = HTMLNotification(host="localhost", asset=asset)
    assert a.add(obj) is True

    result = a.notify(
        title="", body="**x**", body_format=NotifyFormat.MARKDOWN
    )
    assert bool(result) is True

    assert len(obj.sent) == 1
    _, delivered_body = obj.sent[0]
    assert delivered_body == "<p><strong>x</strong></p>"

    # Direct plugin calls still enforce the cap because no earlier step did.
    obj.sent.clear()
    assert obj.notify(title="", body="B" * 100) is True
    assert len(obj.sent) == 1
    _, direct_body = obj.sent[0]
    assert len(direct_body) <= 5

    # The old public keyword is ignored, so direct callers cannot use it to
    # bypass the cap.
    obj.sent.clear()
    assert obj.notify(title="", body="B" * 100, payload_precapped=True) is True
    assert len(obj.sent) == 1
    _, guessed_kwarg_body = obj.sent[0]
    assert len(guessed_kwarg_body) <= 5


def test_apprise_payload_max_size_uses_service_asset_limit():
    """API: Apply each service's asset cap before conversion.

    The service limit still applies when the top-level asset has no cap.
    """

    class TitlelessNotification(NotifyBase):
        """Test plugin with no native title field."""

        title_maxlen = 0

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)
            self.sent = []

        def send(self, body, title="", notify_type=None, **kwargs):
            """Record what would have gone out over the wire."""
            self.sent.append((title, body))
            return True

    N_MGR["titleless"] = TitlelessNotification

    # The top-level asset used by Apprise() itself has the cap disabled.
    global_asset = AppriseAsset(async_mode=False, payload_max_size=0)
    a = Apprise(asset=global_asset)

    # Give this service a separate asset with its own cap.
    service_asset = AppriseAsset(async_mode=False, payload_max_size=20)
    obj = TitlelessNotification(host="localhost", asset=service_asset)
    assert a.add(obj) is True

    title = "T" * 100
    body = "B" * 1000

    with mock.patch(
        "apprise.apprise.convert_between",
        side_effect=lambda src, dst, content: content,
    ) as mock_convert:
        assert bool(a.notify(title=title, body=body)) is True

        # Conversion receives content trimmed to the service's own cap.
        for call in mock_convert.call_args_list:
            assert len(call.kwargs["content"]) <= 20

    assert len(obj.sent) == 1
    delivered_title, delivered_body = obj.sent[0]
    assert len(delivered_title) + len(delivered_body) < 30


def test_apprise_payload_max_size_cache_key_includes_buffer_settings():
    """API: Services with different payload settings use separate caches."""

    class TitlelessNotification(NotifyBase):
        """Test plugin with no native title field."""

        title_maxlen = 0

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)
            self.sent = []

        def send(self, body, title="", notify_type=None, **kwargs):
            """Record what would have gone out over the wire."""
            self.sent.append((title, body))
            return True

    N_MGR["titleless"] = TitlelessNotification

    global_asset = AppriseAsset(async_mode=False)
    a = Apprise(asset=global_asset)

    # The second service disables the short-side rule.
    asset1 = AppriseAsset(async_mode=False, payload_max_size=35)
    obj1 = TitlelessNotification(host="host1", asset=asset1)
    assert a.add(obj1) is True

    asset2 = AppriseAsset(
        async_mode=False, payload_max_size=35, payload_buffer_threshold=0
    )
    obj2 = TitlelessNotification(host="host2", asset=asset2)
    assert a.add(obj2) is True

    title = "T" * 9
    body = "B" * 33

    with mock.patch(
        "apprise.apprise.convert_between",
        side_effect=lambda src, dst, content: content,
    ):
        assert bool(a.notify(title=title, body=body)) is True

    assert len(obj1.sent) == 1
    assert len(obj2.sent) == 1

    # With no title field, the different allocations appear in each body.
    delivered1 = obj1.sent[0][1]
    delivered2 = obj2.sent[0][1]
    assert delivered1 != delivered2


def test_apprise_payload_trim_warning(caplog):
    """API: Log a warning only when a service cap trims the input."""
    # Older pytest versions may leave logging disabled after set_level().
    # Override that state only when needed, then restore it below.
    caplog.set_level(logging.WARNING, logger=LOGGER_NAME)
    manual_override = not logging.getLogger(LOGGER_NAME).isEnabledFor(
        logging.WARNING
    )
    if manual_override:
        logging.disable(logging.NOTSET)

    try:

        class PlainNotification(NotifyBase):
            title_maxlen = 10

            def send(self, body, title="", notify_type=None, **kwargs):
                return True

        N_MGR["plain"] = PlainNotification

        asset = AppriseAsset(async_mode=False, payload_max_size=5)
        a = Apprise(asset=asset)
        obj = PlainNotification(host="localhost", asset=asset)
        assert a.add(obj) is True

        caplog.clear()
        assert bool(a.notify(title="", body="x" * 100)) is True
        assert "payload_max_size" in caplog.text

        # A body that already fits the cap logs no warning at all.
        caplog.clear()
        assert bool(a.notify(title="", body="x")) is True
        assert "payload_max_size" not in caplog.text
    finally:
        if manual_override:
            logging.disable(logging.CRITICAL)


def test_apprise_multi_format_details():
    """
    API: Apprise() Details reflect a plugin's real supported formats

    """

    class SingleFormatNotification(NotifyBase):
        """Test plugin whose public details should stay broad."""

        service_name = "Single Format Testing"
        protocol = "singlefmt"
        notify_format = NotifyFormat.HTML

        templates = ("{schema}://{host}",)

        def send(self, body, title="", notify_type=None, **kwargs):
            """Accept the prepared body without doing network work."""
            return True

    class MultiFormatNotification(NotifyBase):
        """Test plugin whose public details expose supported formats."""

        service_name = "Multi Format Testing"
        protocol = "multifmtdetails"
        # Declaration order matters: markdown is the default (index[0])
        notify_format = (NotifyFormat.MARKDOWN, NotifyFormat.HTML)

        templates = ("{schema}://{host}",)

        def send(self, body, title="", notify_type=None, **kwargs):
            """Accept the prepared body without doing network work."""
            return True

    # values/default remain broad for every plugin so consumers that only
    # know those fields keep seeing the standard Apprise ?format= choices.
    # The additive `supported` field carries the narrower native subset.
    single_details = plugins.details(SingleFormatNotification)
    assert single_details["args"]["format"]["values"] == NOTIFY_FORMATS
    assert single_details["args"]["format"]["default"] == "html"
    # `supported` names the subset this plugin actually renders natively:
    # one entry for a single-format plugin.
    assert single_details["args"]["format"]["supported"] == ["html"]

    multi_details = plugins.details(MultiFormatNotification)
    assert multi_details["args"]["format"]["values"] == NOTIFY_FORMATS
    assert multi_details["args"]["format"]["default"] == "markdown"
    # Declaration order preserved, not alphabetically re-sorted
    assert multi_details["args"]["format"]["supported"] == [
        "markdown",
        "html",
    ]

    class NoFormatArgNotification(SingleFormatNotification):
        """Test plugin that defines its own arguments without ?format=."""

        protocol = "noformatarg"
        template_args = {}

    # A plugin without a ?format= argument still has its details read
    no_format_details = plugins.details(NoFormatArgNotification)
    assert "format" not in no_format_details["args"]


def test_apprise_asset(tmpdir):
    """
    API: AppriseAsset() object

    """
    a = AppriseAsset(theme="light")
    # Default theme
    assert a.theme == "light"

    # Invalid kw handling
    with pytest.raises(AttributeError):
        AppriseAsset(invalid_kw="value")

    a = AppriseAsset(
        theme="dark",
        image_path_mask="/{THEME}/{TYPE}-{XY}{EXTENSION}",
        image_url_mask="http://localhost/{THEME}/{TYPE}-{XY}{EXTENSION}",
    )

    a.default_html_color = "#abcabc"

    assert a.color("invalid", tuple) == (171, 202, 188)
    assert a.color(NotifyType.INFO, tuple) == (58, 163, 227)

    assert a.color("invalid", int) == 11258556
    assert a.color(NotifyType.INFO, int) == 3843043

    assert a.color("invalid", None) == "#abcabc"
    assert a.color(NotifyType.INFO, None) == "#3AA3E3"
    # None is the default
    assert a.color(NotifyType.INFO) == "#3AA3E3"

    # Invalid Type
    with pytest.raises(ValueError):
        # The exception we expect since dict is not supported
        a.color(NotifyType.INFO, dict)

    # Test our ASCII mappings
    assert a.ascii("invalid") == "[?]"
    assert a.ascii(NotifyType.INFO) == "[i]"
    assert a.ascii(NotifyType.SUCCESS) == "[+]"
    assert a.ascii(NotifyType.WARNING) == "[~]"
    assert a.ascii(NotifyType.FAILURE) == "[!]"

    # Invalid Type
    with pytest.raises(ValueError):
        # The exception we expect since dict is not supported
        a.color(NotifyType.INFO, dict)

    assert (
        a.image_url(NotifyType.INFO, NotifyImageSize.XY_128)
        == "http://localhost/dark/info-128x128.png"
    )

    # Default image size
    assert (
        a.image_url(NotifyType.INFO)
        == "http://localhost/dark/info-256x256.png"
    )

    assert (
        a.image_path(NotifyType.INFO, NotifyImageSize.XY_256, must_exist=False)
        == "/dark/info-256x256.png"
    )

    # This path doesn't exist so image_raw will fail (since we just
    # randompyl picked it for testing)
    assert a.image_raw(NotifyType.INFO, NotifyImageSize.XY_256) is None

    assert (
        a.image_path(NotifyType.INFO, NotifyImageSize.XY_256, must_exist=True)
        is None
    )

    # Create a new object (with our default settings)
    a = AppriseAsset()

    # Our default configuration can access our file
    assert (
        a.image_path(NotifyType.INFO, NotifyImageSize.XY_256, must_exist=True)
        is not None
    )

    assert a.image_raw(NotifyType.INFO, NotifyImageSize.XY_256) is not None

    # Create a temporary directory
    sub = tmpdir.mkdir("great.theme")

    # Write a file
    sub.join(
        f"{NotifyType.INFO.value}-{NotifyImageSize.XY_256.value}.png"
    ).write("the content doesn't matter for testing.")

    # Create an asset that will reference our file we just created
    a = AppriseAsset(
        theme="great.theme",
        image_path_mask=(
            f"{dirname(sub.strpath)}/{{THEME}}/{{TYPE}}-{{XY}}.png"
        ),
    )

    # We'll be able to read file we just created
    assert a.image_raw(NotifyType.INFO, NotifyImageSize.XY_256) is not None

    # We can retrieve the filename at this point even with must_exist set
    # to True
    assert (
        a.image_path(NotifyType.INFO, NotifyImageSize.XY_256, must_exist=True)
        is not None
    )

    # Test case where we can't access the image file
    with mock.patch("builtins.open", side_effect=OSError()):
        assert a.image_raw(NotifyType.INFO, NotifyImageSize.XY_256) is None

    # Our content is retrivable again
    assert a.image_raw(NotifyType.INFO, NotifyImageSize.XY_256) is not None

    # Disable all image references
    a = AppriseAsset(image_path_mask=False, image_url_mask=False)

    # We always return none in these calls now
    assert a.image_raw(NotifyType.INFO, NotifyImageSize.XY_256) is None
    assert a.image_url(NotifyType.INFO, NotifyImageSize.XY_256) is None
    assert (
        a.image_path(NotifyType.INFO, NotifyImageSize.XY_256, must_exist=False)
        is None
    )
    assert (
        a.image_path(NotifyType.INFO, NotifyImageSize.XY_256, must_exist=True)
        is None
    )

    # Test our default extension out
    a = AppriseAsset(
        image_path_mask="/{THEME}/{TYPE}-{XY}{EXTENSION}",
        image_url_mask="http://localhost/{THEME}/{TYPE}-{XY}{EXTENSION}",
        default_extension=".jpeg",
    )
    assert (
        a.image_path(NotifyType.INFO, NotifyImageSize.XY_256, must_exist=False)
        == "/default/info-256x256.jpeg"
    )

    assert (
        a.image_url(NotifyType.INFO, NotifyImageSize.XY_256)
        == "http://localhost/default/info-256x256.jpeg"
    )

    # extension support
    assert (
        a.image_path(
            NotifyType.INFO,
            NotifyImageSize.XY_128,
            must_exist=False,
            extension=".ico",
        )
        == "/default/info-128x128.ico"
    )

    assert (
        a.image_url(NotifyType.INFO, NotifyImageSize.XY_256, extension=".test")
        == "http://localhost/default/info-256x256.test"
    )

    # Use an empty folder of our own; the plugin loader imports (and runs)
    # every .py file it finds in the paths it is given
    plugin_path = str(tmpdir.mkdir("plugins"))
    a = AppriseAsset(plugin_paths=(plugin_path,))
    assert a.plugin_paths == (plugin_path,)


def test_apprise_disabled_plugins():
    """
    API: Apprise() Disabled Plugin States

    """
    # Ensure there are no other drives loaded
    N_MGR.unload_modules(disable_native=True)
    assert len(N_MGR) == 0

    class TestDisabled01Notification(NotifyBase):
        """This class is used to test a pre-disabled state."""

        # Just flat out disable our service
        enabled = False

        # we'll use this as a key to make our service easier to find
        # in the next part of the testing
        service_name = "na01"

        def notify(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["na01"] = TestDisabled01Notification

    class TestDisabled02Notification(NotifyBase):
        """This class is used to test a post-disabled state."""

        # we'll use this as a key to make our service easier to find
        # in the next part of the testing
        service_name = "na02"

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

            # enable state changes **AFTER** we initialize
            self.enabled = False

        def notify(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["na02"] = TestDisabled02Notification

    # Create our Apprise instance
    a = Apprise()

    result = a.details(lang="ca-en", show_disabled=True)
    assert isinstance(result, dict)
    assert "schemas" in result
    assert len(result["schemas"]) == 2

    # our na01 is disabled right from the get-go
    entry = next(
        (x for x in result["schemas"] if x["service_name"] == "na01"), None
    )
    assert entry is not None
    assert entry["enabled"] is False

    plugin = a.instantiate("na01://localhost")
    # Object is just flat out disabled... nothing is instatiated
    assert plugin is None

    # our na02 isn't however until it's initialized; as a result
    # it get's returned in our result set
    entry = next(
        (x for x in result["schemas"] if x["service_name"] == "na02"), None
    )
    assert entry is not None
    assert entry["enabled"] is True

    plugin = a.instantiate("na02://localhost")
    # Object isn't disabled until the __init__() call.  But this is still
    # enough to not instantiate the object:
    assert plugin is None

    # If we choose to filter our disabled, we can't unfortunately filter those
    # that go disabled after instantiation, but we do filter out any that are
    # already known to not be enabled:
    result = a.details(lang="ca-en", show_disabled=False)
    assert isinstance(result, dict)
    assert "schemas" in result
    assert len(result["schemas"]) == 1

    # We'll add a good notification to our list
    class TesEnabled01Notification(NotifyBase):
        """This class is just a simple enabled one."""

        # we'll use this as a key to make our service easier to find
        # in the next part of the testing
        service_name = "good"

        def send(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["good"] = TesEnabled01Notification

    # The last thing we'll simulate is a case where the plugin is just
    # disabled at a later time long into it's life.  this is just to allow
    # administrators to stop the flow of their notifications for their own
    # given reasons.
    plugin = a.instantiate("good://localhost")
    assert isinstance(plugin, NotifyBase)

    # we'll toggle our state
    plugin.enabled = False

    # As a result, we can now no longer send a notification:
    assert bool(plugin.notify("My Message")) is False

    # As just a proof of how you can toggle the state back:
    plugin.enabled = True

    # our notifications will go okay now
    assert bool(plugin.notify("My Message")) is True

    # Restore our modules
    N_MGR.unload_modules()


def test_apprise_details():
    """
    API: Apprise() Details

    """

    # This is a made up class that is just used to verify
    class TestDetailNotification(NotifyBase):
        """This class is used to test various configurations supported."""

        # Minimum requirements for a plugin to produce details
        service_name = "Detail Testing"

        # The default simple (insecure) protocol (used by NotifyMail)
        protocol = "details"

        # Set test_bool flag
        always_true = True
        always_false = False

        # Define object templates
        templates = (
            "{schema}://{host}",
            "{schema}://{host}:{port}",
            "{schema}://{user}@{host}:{port}",
            "{schema}://{user}:{pass}@{host}:{port}",
        )

        # Define our tokens; these are the minimum tokens required required to
        # be passed into this function (as arguments). The syntax appends any
        # previously defined in the base package and builds onto them
        template_tokens = dict(
            NotifyBase.template_tokens,
            **{
                "notype": {
                    # name is a minimum requirement
                    "name": _("no type"),
                },
                "regex_test01": {
                    "name": _("RegexTest"),
                    "type": "string",
                    "regex": r"^[A-Z0-9]$",
                },
                "regex_test02": {
                    "name": _("RegexTest"),
                    # Support regex options too
                    "regex": (r"^[A-Z0-9]$", "i"),
                },
                "regex_test03": {
                    "name": _("RegexTest"),
                    # Support regex option without a second option
                    "regex": r"^[A-Z0-9]$",
                },
                "regex_test04": {
                    # this entry would just end up getting removed
                    "regex": None,
                },
                # List without delimiters (causes defaults to kick in)
                "mylistA": {
                    "name": "fruit",
                    "type": "list:string",
                },
                # A list with a delimiter list
                "mylistB": {
                    "name": "softdrinks",
                    "type": "list:string",
                    "delim": ["|", "-"],
                },
            },
        )

        template_args = dict(
            NotifyBase.template_args,
            **{
                # Test _exist_if logic
                "test_exists_if_01": {
                    "name": "Always False",
                    "type": "bool",
                    # Provide a default
                    "default": False,
                    # Base the existance of this key/value entry on the lookup
                    # of this class value at runtime. Hence:
                    #     if not NotifyObject.always_false
                    #         del this_entry
                    #
                    "_exists_if": "always_false",
                },
                # Test _exist_if logic
                "test_exists_if_02": {
                    "name": "Always True",
                    "type": "bool",
                    # Provide a default
                    "default": False,
                    # Base the existance of this key/value entry on the lookup
                    # of this class value at runtime. Hence:
                    #     if not NotifyObject.always_true
                    #         del this_entry
                    #
                    "_exists_if": "always_true",
                },
                # alias_of testing
                "test_alias_of": {"alias_of": "mylistB", "delim": ("-", " ")},
            },
        )

        def send(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    # Store our good detail notification in our schema map
    N_MGR["details"] = TestDetailNotification

    # This is a made up class that is just used to verify
    class TestReq01Notification(NotifyBase):
        """This class is used to test various requirement configurations."""

        # Set some requirements
        requirements: ClassVar[RequirementsSpec] = {
            "packages_required": [
                "cryptography <= 3.4",
                "ultrasync",
            ],
            "packages_recommended": "django",
        }

        def send(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["req01"] = TestReq01Notification

    # This is a made up class that is just used to verify
    class TestReq02Notification(NotifyBase):
        """This class is used to test various requirement configurations."""

        # Just not enabled at all
        enabled = False

        # Set some requirements
        requirements: ClassVar[RequirementsSpec] = {
            # None and/or [] is implied, but jsut to show that the code won't
            # crash if explicitly set this way:
            "packages_required": None,
            "packages_recommended": [
                "cryptography <= 3.4",
            ],
        }

        def send(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["req02"] = TestReq02Notification

    # This is a made up class that is just used to verify
    class TestReq03Notification(NotifyBase):
        """This class is used to test various requirement configurations."""

        # Set some requirements
        requirements: ClassVar[RequirementsSpec] = {
            # We can over-ride the default details assigned to our plugin if
            # specified
            "details": _("some specified requirement details"),
            # We can set a string value as well (it does not have to be a list)
            "packages_recommended": "cryptography <= 3.4",
        }

        def send(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["req03"] = TestReq03Notification

    # This is a made up class that is just used to verify
    class TestReq04Notification(NotifyBase):
        """This class is used to test a case where our requirements is fixed to
        a None."""

        # This is the same as saying there are no requirements
        requirements = None

        def send(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["req04"] = TestReq04Notification

    # This is a made up class that is just used to verify
    class TestReq05Notification(NotifyBase):
        """This class is used to test a case where only packages_recommended is
        identified."""

        requirements: ClassVar[RequirementsSpec] = {
            # We can set a string value as well (it does not have to be a list)
            "packages_recommended": "cryptography <= 3.4"
        }

        def send(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["req05"] = TestReq05Notification

    # Create our Apprise instance
    a = Apprise()

    # Dictionary response
    result = a.details()
    assert isinstance(result, dict)

    # Test different variations of our call
    result = a.details(lang="ca-fr")
    assert isinstance(result, dict)
    for entry in result["schemas"]:
        # Verify our key does not exist because we did not ask for it
        assert "enabled" not in entry
        assert "requirements" not in entry

    result = a.details(lang="us-en", show_requirements=True)
    assert isinstance(result, dict)
    for entry in result["schemas"]:
        # Verify our key does not exist because we did not ask for it
        assert "enabled" not in entry

        # Requirements are set for display
        assert "requirements" in entry
        assert "details" in entry["requirements"]
        assert "packages_required" in entry["requirements"]
        assert "packages_recommended" in entry["requirements"]
        assert isinstance(
            entry["requirements"]["details"], (str, LazyTranslation)
        )
        assert isinstance(entry["requirements"]["packages_required"], list)
        assert isinstance(entry["requirements"]["packages_recommended"], list)

    result = a.details(lang="ca-en", show_disabled=True)
    assert isinstance(result, dict)
    for entry in result["schemas"]:
        # Verify that our plugin state is available to us
        assert "enabled" in entry
        assert isinstance(entry["enabled"], bool)

        # Verify our key does not exist because we did not ask for it
        assert "requirements" not in entry

    result = a.details(
        lang="ca-fr", show_requirements=True, show_disabled=True
    )
    assert isinstance(result, dict)
    for entry in result["schemas"]:
        # Plugin States are set for display
        assert "enabled" in entry
        assert isinstance(entry["enabled"], bool)

        # Requirements are set for display
        assert "requirements" in entry
        assert "details" in entry["requirements"]
        assert "packages_required" in entry["requirements"]
        assert "packages_recommended" in entry["requirements"]
        assert isinstance(
            entry["requirements"]["details"], (str, LazyTranslation)
        )
        assert isinstance(entry["requirements"]["packages_required"], list)
        assert isinstance(entry["requirements"]["packages_recommended"], list)


def test_apprise_details_plugin_verification():
    """
    API: Apprise() Details Plugin Verification

    """
    # Prepare our object
    a = Apprise()

    # Details object
    details = a.details()

    # Dictionary response
    assert isinstance(details, dict)

    # Details object with language defined:
    details = a.details(lang="en")

    # Dictionary response
    assert isinstance(details, dict)

    # Details object with unsupported language:
    details = a.details(lang="xx")

    # Dictionary response
    assert isinstance(details, dict)

    # Apprise version
    assert "version" in details
    assert details.get("version") == __version__

    # Defined schemas identify each plugin
    assert "schemas" in details
    assert isinstance(details.get("schemas"), list)

    # We have an entry per defined plugin
    assert "asset" in details
    assert isinstance(details.get("asset"), dict)
    assert "app_id" in details["asset"]
    assert "app_desc" in details["asset"]
    assert "default_extension" in details["asset"]
    assert "theme" in details["asset"]
    assert "image_path_mask" in details["asset"]
    assert "image_url_mask" in details["asset"]
    assert "image_url_logo" in details["asset"]

    # Valid Type Regular Expression Checker
    # Case Sensitive and MUST match the following:
    is_valid_type_re = re.compile(
        r"((choice|list):)?(string|bool|int|float|email)"
    )

    # match tokens found in templates so we can cross reference them back
    # to see if they have a matching argument
    template_token_re = re.compile(r"{([^}]+)}[^{]*?(?=$|{)")

    # Define acceptable map_to arguments that can be tied in with the
    # kwargs function definitions.
    valid_kwargs = {
        # General Parameters
        "user",
        "password",
        "port",
        "host",
        "schema",
        "fullpath",
        # NotifyBase parameters:
        "tz",
        "format",
        "overflow",
        "emojis",
        "retry",
        "wait",
        "optional",
        # URLBase parameters:
        "verify",
        "redirect",
        "cto",
        "rto",
        "store",
    }

    # Valid Schema Entries:
    valid_schema_keys = (
        "name",
        "private",
        "required",
        "type",
        "values",
        # The subset of `values` this specific plugin actually renders
        # natively; only meaningfully narrower than `values` for a
        # multi-format plugin. See NotifyBase.resolve_format().
        "supported",
        "min",
        "max",
        "regex",
        "default",
        "list",
        "delim",
        "prefix",
        "map_to",
        "alias_of",
        "group",
    )
    for entry in details["schemas"]:
        # Track the map_to entries (if specified); We need to make sure that
        # these properly map back
        map_to_entries = set()

        # Track the alias_of entries
        map_to_aliases = set()

        # A Service Name MUST be defined
        assert "service_name" in entry
        assert isinstance(entry["service_name"], (str, LazyTranslation))

        # Acquire our protocols
        protocols = parse_list(entry["protocols"], entry["secure_protocols"])

        # At least one schema/protocol MUST be defined
        assert len(protocols) > 0

        # our details
        assert "details" in entry
        assert isinstance(entry["details"], dict)

        # All schema details should include args
        for section in ["kwargs", "args", "tokens"]:
            assert section in entry["details"]
            assert isinstance(entry["details"][section], dict)

            for key, arg in entry["details"][section].items():
                # Validate keys (case-sensitive)
                assert len([k for k in arg if k not in valid_schema_keys]) == 0

                # Test our argument
                assert isinstance(arg, dict)

                if "alias_of" not in arg:
                    # Minimum requirement of an argument
                    assert "name" in arg
                    assert isinstance(arg["name"], str)

                    assert "type" in arg
                    assert isinstance(arg["type"], str)
                    assert is_valid_type_re.match(arg["type"]) is not None

                    if "min" in arg:
                        assert arg["type"].endswith("float") or arg[
                            "type"
                        ].endswith("int")
                        assert isinstance(arg["min"], (int, float))

                        if "max" in arg:
                            # If a min and max was specified, at least check
                            # to confirm the min is less then the max
                            assert arg["min"] < arg["max"]

                    if "max" in arg:
                        assert arg["type"].endswith("float") or arg[
                            "type"
                        ].endswith("int")
                        assert isinstance(arg["max"], (int, float))

                    if "private" in arg:
                        assert isinstance(arg["private"], bool)

                    if "required" in arg:
                        assert isinstance(arg["required"], bool)

                    if "prefix" in arg:
                        assert isinstance(arg["prefix"], str)
                        if section == "kwargs":
                            # The only acceptable prefix types for kwargs
                            assert arg["prefix"] in (":", "+", "-")

                    else:
                        # kwargs requires that the 'prefix' is defined
                        assert section != "kwargs"

                    if "map_to" in arg:
                        # must be a string
                        assert isinstance(arg["map_to"], str)
                        # Track our map_to object
                        map_to_entries.add(arg["map_to"])

                    else:
                        map_to_entries.add(key)

                    # Some verification
                    if arg["type"].startswith("choice"):
                        # choice:bool is redundant and should be swapped to
                        # just bool
                        assert not arg["type"].endswith("bool")

                        # Choices require that a values list is provided
                        assert "values" in arg
                        assert isinstance(
                            arg["values"], (list, tuple, frozenset, set)
                        )
                        assert len(arg["values"]) > 0

                        # Test default
                        if "default" in arg:
                            # if a default is provided on a choice object,
                            # it better be in the list of values
                            assert arg["default"] in arg["values"]

                    if arg["type"].startswith("bool"):
                        # Boolean choices are less restrictive but require a
                        # default value
                        assert "default" in arg
                        assert isinstance(arg["default"], bool)

                    if "regex" in arg:
                        # Regex must ALWAYS be in the format (regex, option)
                        assert isinstance(arg["regex"], (tuple, list))
                        assert len(arg["regex"]) == 2
                        assert isinstance(arg["regex"][0], str)
                        assert arg["regex"][1] is None or isinstance(
                            arg["regex"][1], str
                        )

                        # Compile the regular expression to verify that it is
                        # valid
                        try:
                            re.compile(arg["regex"][0])

                        except Exception as e:
                            # Treat any compilation failure as invalid.
                            pytest.fail(
                                "{} is an invalid regex ({}: {})".format(
                                    arg["regex"][0], type(e).__name__, e
                                )
                            )

                        # Regex should always start and/or end with ^/$
                        assert (
                            re.match(r"^\^.+?$", arg["regex"][0]) is not None
                        )
                        assert (
                            re.match(r"^.+?\$$", arg["regex"][0]) is not None
                        )

                    if arg["type"].startswith("list"):
                        # Delimiters MUST be defined
                        assert "delim" in arg
                        assert isinstance(arg["delim"], (list, tuple))
                        assert len(arg["delim"]) > 0

                else:  # alias_of is in the object
                    # Ensure we're not already in the tokens section
                    # The alias_of object has no value here
                    assert section != "tokens"

                    # Privacy is always set, and follows what it stands for
                    alias_keys = set(arg) - {"private"}
                    assert isinstance(arg["private"], bool)

                    # must be a string
                    assert isinstance(arg["alias_of"], (str, list, tuple, set))

                    aliases = (
                        [arg["alias_of"]]
                        if isinstance(arg["alias_of"], str)
                        else arg["alias_of"]
                    )

                    for alias_of in aliases:
                        # Track our alias_of object
                        map_to_aliases.add(alias_of)

                        # We can't be an alias_of ourselves
                        if key == alias_of:
                            # This is acceptable as long as we exist in the
                            # tokens table because that is truely what we map
                            # back to
                            assert key in entry["details"]["tokens"]

                        else:
                            # Throw the problem into an assert tag for
                            # debugging purposes... the mapping is not
                            # acceptable
                            assert key != alias_of

                        # alias_of always references back to tokens
                        assert (
                            alias_of in entry["details"]["tokens"]
                            or alias_of in entry["details"]["args"]
                        )

                        # A private target makes its alias private too
                        target = entry["details"]["tokens"].get(
                            alias_of, entry["details"]["args"].get(alias_of)
                        )
                        if target["private"]:
                            assert arg["private"] is True

                        # Find a list directive in our tokens
                        t_match = (
                            entry["details"]["tokens"]
                            .get(alias_of, {})
                            .get("type", "")
                            .startswith("list")
                        )

                        a_match = (
                            entry["details"]["args"]
                            .get(alias_of, {})
                            .get("type", "")
                            .startswith("list")
                        )

                        if not (t_match or a_match):
                            # Ensure the only token we have is the alias_of
                            # hence record should look like as example):
                            # {
                            #    'token': {
                            #      'alias_of': 'apitoken',
                            #    },
                            # }
                            #
                            # Or if it can represent more then one entry; in
                            # this case, one must define a name (to define
                            # grouping).
                            # {
                            #    'token': {
                            #      'name': 'Tokens',
                            #      'alias_of': ('apitoken', 'webtoken'),
                            #    },
                            # }
                            if isinstance(arg["alias_of"], str):
                                assert alias_keys == {"alias_of"}
                            else:  # is tuple,list, or set
                                assert alias_keys == {"alias_of", "name"}
                                # Must have a name defined to define grouping
                                assert "name" in entry["details"][section][key]

                        else:
                            # We're a list, we allow up to 2 variables
                            # Obviously we have the alias_of entry; that's why
                            # were at this part of the code.  But we can
                            # additionally provide a 'delim' over-ride.
                            assert alias_keys <= {"alias_of", "delim"}
                            if "delim" in alias_keys:
                                # Verify that it is in fact the 'delim' tag
                                assert (
                                    "delim" in entry["details"][section][key]
                                )
                                # If we do have a delim value set, it must be
                                # of a list/set/tuple type
                                assert isinstance(
                                    entry["details"][section][key]["delim"],
                                    (tuple, set, list),
                                )

        spec = inspect.getfullargspec(N_MGR._schema_map[protocols[0]].__init__)

        function_args = (
            (set(parse_list(spec.varkw)) - {"kwargs"})
            | (set(spec.args) - {"self"})
            | valid_kwargs
        )

        # Iterate over our map_to_entries and make sure that everything
        # maps to a function argument
        for arg in map_to_entries:
            if arg not in function_args:
                # This print statement just makes the error easier to
                # troubleshoot
                raise AssertionError(
                    "{}.__init__() expects a {}=None entry according to "
                    "template configuration".format(
                        N_MGR._schema_map[protocols[0]].__name__, arg
                    )
                )

        # Iterate over all of the function arguments and make sure that
        # it maps back to a key
        function_args -= valid_kwargs
        for arg in function_args:
            if arg not in map_to_entries:
                err = N_MGR._schema_map[protocols[0]].__name__.__init__(arg)
                raise AssertionError(
                    f"{err} found but not defined in the template "
                    "configuration"
                )

        # Iterate over our map_to_aliases and make sure they were defined in
        # either the as a token or arg
        for arg in map_to_aliases:
            assert arg in set(entry["details"]["args"].keys()) | set(
                entry["details"]["tokens"].keys()
            )

        # Template verification
        assert "templates" in entry["details"]
        assert isinstance(entry["details"]["templates"], (set, tuple, list))

        # Iterate over our templates and parse our arguments
        for template in entry["details"]["templates"]:
            # Ensure we've properly opened and closed all of our tokens
            assert template.count("{") == template.count("}")

            expected_tokens = template.count("}")
            args = template_token_re.findall(template)
            assert expected_tokens == len(args)

            # Build a cross reference set of our current defined objects
            defined_tokens = set()
            for key, arg in entry["details"]["tokens"].items():
                defined_tokens.add(key)
                if "alias_of" in arg:
                    defined_tokens.add(arg["alias_of"])

            # We want to make sure all of our defined tokens have been
            # accounted for in at least one defined template
            for arg in args:
                assert arg in set(entry["details"]["args"].keys()) | set(
                    entry["details"]["tokens"].keys()
                )

                # The reverse of the above; make sure that each entry defined
                # in the template_tokens is accounted for in at least one of
                # the defined templates
                assert arg in defined_tokens


def test_apprise_details_message_limits():
    """
    API: Apprise() Details Message Limits

    Every schema reports its fixed message length limits so callers can
    split or truncate before sending. A limit that depends on the
    configured URL is reported as None instead of a wrong fixed value.
    """

    details = Apprise().details(show_disabled=True)

    for entry in details["schemas"]:
        for key in ("body_maxlen", "title_maxlen"):
            assert key in entry
            assert entry[key] is None or isinstance(entry[key], int)
        assert isinstance(entry["maxlen_in_bytes"], bool)
        assert isinstance(entry["overflow_amalgamate_title"], bool)

    by_name = {
        str(entry["service_name"]): entry for entry in details["schemas"]
    }

    # A service with fixed limits reports them as declared
    assert by_name["Telegram"]["body_maxlen"] == 4096
    assert by_name["Telegram"]["title_maxlen"] == 0
    assert by_name["Telegram"]["maxlen_in_bytes"] is False

    # Slack's body limit depends on how the message is sent, so no
    # single fixed value can be reported for the service as a whole
    assert by_name["Slack"]["body_maxlen"] is None


def test_apprise_details_plugin_raw_template_tokens():
    """Require an explicit type in every raw plugin template token.

    Sanitizing supplies a missing ``string`` default, so this checks the raw
    declarations first.
    """

    # Use the same valid token types as the plugin verification test.
    is_valid_type_re = re.compile(
        r"((choice|list):)?(string|bool|int|float|email)"
    )

    for plugin in N_MGR.plugins():
        label = plugin.__name__

        for section_name, raw in (
            ("template_tokens", plugin.template_tokens),
            ("template_args", plugin.template_args),
        ):
            for key, token in raw.items():
                # alias_of entries are intentionally type-free; skip them
                if "alias_of" in token:
                    continue

                assert "type" in token, (
                    f"{label}.{section_name}[{key!r}] is missing a"
                    " 'type' field. Every non-alias token must declare"
                    " its type explicitly -- _sanitize_token silently"
                    " fills in 'string' and the omission goes"
                    " undetected by the post-processed details() checks."
                )

                assert isinstance(token["type"], str) and (
                    is_valid_type_re.match(token["type"]) is not None
                ), (
                    f"{label}.{section_name}[{key!r}]['type'] ="
                    f" {token['type']!r} is not a valid type string."
                    " Expected one of: string, bool, int, float,"
                    " choice:string, list:string, etc."
                )


def test_apprise_details_field_labels():
    """Every field has a readable label for forms to show."""
    for plugin in N_MGR.plugins(include_disabled=True):
        for section_name in (
            "template_tokens",
            "template_args",
            "template_kwargs",
        ):
            for key, token in getattr(plugin, section_name).items():
                # An alias takes its label from the field it points to
                if "alias_of" in token:
                    continue

                label = token["name"]
                where = f"{plugin.__name__}.{section_name}[{key!r}]"

                # Anything else would still turn into text, such as "None"
                assert isinstance(label, (str, LazyTranslation)), (
                    f"{where} label is not text"
                )

                # Check the English source, whatever language is active
                name = label if isinstance(label, str) else label.text
                assert name, f"{where} label is empty"

                # Stray spaces make a second copy of the same translation
                assert name == name.strip(), f"{where} has stray spaces"

                # The raw key tells the user nothing about the field
                assert name != key, f"{where} uses its key as its label"


def test_apprise_details_email_token_types():
    """Ensure URL email fields declare their token type as ``email``.

    Code that builds URLs from this metadata must leave ``@`` unescaped.
    Add fields only after confirming that behavior in the plugin's ``url()``
    method; a field name alone is not enough.
    """
    # (plugin class name, template_tokens key)
    expected_email_tokens = {
        ("NotifyACS", "from_email"),
        ("NotifyACS", "target_email"),
        ("NotifySES", "from_email"),
        ("NotifyPostmark", "from_email"),
        ("NotifyPostmark", "target_email"),
        ("NotifyResend", "from_addr"),
        ("NotifyResend", "target_email"),
        ("NotifySequenzy", "from_addr"),
        ("NotifySequenzy", "target_email"),
        ("NotifyMailerSend", "from_email"),
        ("NotifyMailerSend", "target_email"),
        ("NotifyGroundmail", "from_addr"),
        ("NotifyGroundmail", "target_email"),
        ("NotifyOffice365", "target_email"),
        ("NotifyOctopush", "api_login"),
        ("NotifyThreema", "target_email"),
        ("NotifyBrevo", "from_email"),
        ("NotifyBrevo", "target_email"),
        ("NotifySendGrid", "from_email"),
        ("NotifySendGrid", "target_email"),
        ("NotifyMailgun", "target_email"),
        ("NotifyOneSignal", "target_email"),
        ("NotifyPingram", "target_email"),
        ("NotifyPushBullet", "target_email"),
        ("NotifySendPulse", "target_email"),
        ("NotifySlack", "target_email"),
        ("NotifyTwist", "email"),
        ("NotifyVapid", "subscriber"),
        ("NotifyVoipms", "email"),
        ("NotifyZulip", "target_user"),
    }

    plugins_by_name = {plugin.__name__: plugin for plugin in N_MGR.plugins()}
    found = set()
    for plugin_name, token_key in expected_email_tokens:
        assert plugin_name in plugins_by_name, (
            f"{plugin_name} was not found -- has it been renamed/removed?"
            " Update expected_email_tokens to match."
        )
        plugin = plugins_by_name[plugin_name]
        assert token_key in plugin.template_tokens, (
            f"{plugin_name}.template_tokens no longer defines"
            f" {token_key!r} -- update expected_email_tokens to match."
        )
        assert plugin.template_tokens[token_key]["type"] == "email", (
            f"{plugin_name}.template_tokens[{token_key!r}]['type'] must"
            " stay 'email' -- this field's own url() preserves a literal"
            " '@' when rebuilding the URL, so a client keying off this"
            " metadata needs the same signal."
        )
        found.add((plugin_name, token_key))

    # Scan all declared email tokens so new fields must join the allowlist.
    for plugin in N_MGR.plugins():
        for key, token in plugin.template_tokens.items():
            if token.get("type") == "email":
                assert (plugin.__name__, key) in found, (
                    f"{plugin.__name__}.template_tokens[{key!r}] is tagged"
                    " 'email' but isn't listed in expected_email_tokens --"
                    " add it there (after confirming this field's own"
                    " url() actually needs it, per this test's docstring)."
                )


def test_apprise_details_template_at_sign():
    """An @ in a URL template separates the login from the host.

    Anything after the first / is the path, where an @ is just text.
    """
    for plugin in N_MGR.plugins():
        for template in plugin.templates:
            rest = template.split("://", 1)[-1]
            path = rest[len(rest.split("/", 1)[0]) :].split("?", 1)[0]
            assert "@" not in path, (
                f"{plugin.__name__} has the template {template!r} with an"
                " @ after the path begins. An @ may only separate the"
                " login from the host, before the first /."
            )


def test_apprise_details_tokens_writable():
    """Every token can be written into a URL.

    A token is written through a template placeholder, through another
    token that sets the same value (map_to), or in the query string under
    an alias of it (alias_of), which is the same item by another name.
    Otherwise a URL builder has nowhere to put it.
    """
    template_token_re = re.compile(r"\{([^}]+)\}")
    for plugin in N_MGR.plugins():
        info = plugins.details(plugin)
        tokens, args = info["tokens"], info["args"]

        # The values each template placeholder or argument sets
        written = set()
        for template in info["templates"]:
            for name in template_token_re.findall(template):
                written.add(tokens.get(name, {}).get("map_to", name))

        for meta in args.values():
            aliases = meta.get("alias_of", ())
            for alias in (aliases,) if isinstance(aliases, str) else aliases:
                written.add(tokens.get(alias, {}).get("map_to", alias))

            if "map_to" in meta:
                written.add(meta["map_to"])

        for name, meta in tokens.items():
            if name == "schema" or "alias_of" in meta:
                continue

            assert meta["map_to"] in written, (
                f"{plugin.__name__}.template_tokens[{name!r}] can't be"
                " written into a URL. Use it in a template, give it the"
                " map_to of a token a template uses, or add an alias_of"
                " argument for it."
            )


def test_apprise_send_format_handlers_match_notify_format():
    """
    API: send_text()/send_html()/send_markdown() vs notify_format sanity

    A format-specific send_<format>() method must be reachable through
    the plugin's notify_format declaration.
    """

    for plugin in N_MGR.plugins():
        label = plugin.__name__

        # Only consider format-specific methods defined directly on this
        # class (not merely inherited), so a subclass that narrows
        # notify_format isn't blamed for a handler its parent defined.
        declared_handlers = {
            fmt for fmt in NOTIFY_FORMATS if f"send_{fmt}" in vars(plugin)
        }

        if not declared_handlers:
            continue

        # notify_format may be a single NotifyFormat or a tuple; resolve
        # it the same way NotifyBase._formats() does.
        supported = set(parse_list(plugin.notify_format, sort=False))

        missing = declared_handlers - supported
        assert not missing, (
            f"{label} defines send_{next(iter(missing))}() but "
            f"{next(iter(missing))!r} is not declared in its "
            f"notify_format {plugin.notify_format!r}; the handler can "
            "never be reached."
        )


def test_apprise_multi_format_plugins_no_scalar_comparison():
    """Multi-format plugins must resolve before scalar comparisons."""

    scalar_compare_re = re.compile(r"self\.notify_format\s*==")

    for plugin in N_MGR.plugins():
        formats = parse_list(plugin.notify_format, sort=False)
        if len(formats) <= 1:
            # Single-format plugins can compare their scalar directly.
            continue

        try:
            source = inspect.getsource(plugin)
        except (OSError, TypeError):
            # Dynamic plugins have no source file to inspect.
            continue

        assert not scalar_compare_re.search(source), (
            f"{plugin.__name__} declares a multi-format notify_format "
            f"{plugin.notify_format!r} but compares self.notify_format "
            "directly somewhere in its source; use "
            "self.resolve_format(body_format) instead, since a tuple "
            "never equals a scalar and the comparison can never be "
            "True."
        )


@mock.patch("requests.request")
@mock.patch("asyncio.gather", wraps=asyncio.gather)
@mock.patch(
    "concurrent.futures.ThreadPoolExecutor",
    wraps=concurrent.futures.ThreadPoolExecutor,
)
def test_apprise_async_mode(mock_threadpool, mock_gather, mock_request):
    """
    API: Apprise() async_mode tests

    """
    mock_request.return_value.status_code = requests.codes.ok

    # Define some services
    services = [
        "xml://localhost",
        "json://localhost",
    ]

    # Services use asynchronous mode by default.
    asset = AppriseAsset()
    assert asset.async_mode is True

    # Build an Apprise object with that shared asset.
    a = Apprise(asset=asset)

    # Add both test services.
    a.add(services=services)

    # Both service URLs should load.
    assert len(a) == 2

    # Both services share the asset's asynchronous setting.
    for service in a:
        assert service.asset.async_mode is True

    # Reset the process-wide pool so this test observes its first creation.
    # mock.patch restores any pool that an earlier test created.
    with mock.patch("apprise.apprise._shared_executor", None):
        # Send both notifications asynchronously.
        assert bool(a.notify("async")) is True

        # The first send creates the shared worker pool once.
        assert mock_threadpool.call_count == 1
        mock_threadpool.reset_mock()

        # Repeat the test with asynchronous mode disabled.
        asset = AppriseAsset(async_mode=False)
        assert asset.async_mode is False

        # Build a fresh Apprise object with the new asset.
        a = Apprise(asset=asset)

        # The new object keeps the disabled setting.
        assert a.asset.async_mode is False

        # Add both test services again.
        a.add(services=services)

        # Both service URLs should load.
        assert len(a) == 2

        # Both services now use ordered delivery.
        for service in a:
            assert service.asset.async_mode is False

        # Send both notifications one at a time.
        assert bool(a.notify("sync")) is True
        # Ordered delivery does not need asyncio.gather().
        assert mock_gather.call_count == 0
        mock_gather.reset_mock()

        # Each loaded service exposes the same disabled setting.
        assert a[0].asset.async_mode is False
        assert a[1].asset.async_mode is False

        # Changing the shared asset through one service affects both.
        a[0].asset.async_mode = True
        assert a[0].asset.async_mode is True

        # The second service sees the same shared asset change.
        assert a[1].asset.async_mode is True

        # Give only the second service its own asset.
        a[1].asset = AppriseAsset(async_mode=False)
        assert a[0].asset.async_mode is True
        assert a[1].asset.async_mode is False

        # Send one service each way in the same batch.
        assert bool(a.notify("a mixed batch")) is True

        # The single async-mode service still goes through the thread
        # pool even though it's alone in its batch: AppriseAsset.
        # service_timeout defaults to 60s, so a deadline applies, and
        # only a thread-pool dispatch can abandon a service that runs
        # past its deadline. No NEW executor is constructed though --
        # the one from the first dispatch above is shared and reused.
        assert mock_threadpool.call_count == 0

        # Disable this service's own timeout budget entirely -- with no
        # deadline of any kind in effect, a single async-mode service has
        # nothing that could ever need abandoning, so the thread-pool
        # shortcut applies again (no executor use at all, shared or not).
        a[0].asset = AppriseAsset(async_mode=True, service_timeout=0)
        a[1].asset = AppriseAsset(async_mode=False)
        assert bool(a.notify("a mixed batch, no timeout")) is True
        assert mock_threadpool.call_count == 0

        # Shut down the executor constructed inside this patched block
        # before it's discarded -- otherwise its worker threads would
        # sit idle forever with nothing left referencing them once
        # mock.patch restores apprise.apprise._shared_executor below.
        import apprise.apprise as apprise_module

        if apprise_module._shared_executor is not None:
            apprise_module._shared_executor.shutdown(wait=False)


def test_notify_matrix_dynamic_importing(tmpdir):
    """
    API: Apprise() Notify Matrix Importing

    """

    # Make our new path valid
    suite = tmpdir.mkdir("apprise_notify_test_suite")
    suite.join("__init__.py").write("")

    module_name = "badnotify"

    # Update our path to point to our new test suite
    sys.path.insert(0, str(suite))

    # Create a base area to work within
    base = suite.mkdir(module_name)
    base.join("__init__.py").write("")

    # Test no app_id
    base.join("NotifyBadFile1.py").write(
        cleandoc("""
        class NotifyBadFile1:
            pass
        """)
    )

    # No class of the same name
    base.join("NotifyBadFile2.py").write(
        cleandoc("""
        class BadClassName:
            pass
        """)
    )

    # Exception thrown
    base.join("NotifyBadFile3.py").write("""raise ImportError()""")

    # Utilizes a schema:// already occupied (as string)
    base.join("NotifyGoober.py").write(
        cleandoc("""
        from apprise import NotifyBase
        class NotifyGoober(NotifyBase):
            # This class tests the fact we have a new class name, but we're
            # trying to over-ride items previously used

            # The default simple (insecure) protocol (used by NotifyMail)
            protocol = ('mailto', 'goober')

            # The default secure protocol (used by NotifyMail)
            secure_protocol = 'mailtos'

            @staticmethod
            def parse_url(url, *args, **kwargs):
                # always parseable
                return ConfigBase.parse_url(url, verify_host=False)
        """)
    )

    # Utilizes a schema:// already occupied (as tuple)
    base.join("NotifyBugger.py").write(
        cleandoc("""
        from apprise import NotifyBase
        class NotifyBugger(NotifyBase):
            # This class tests the fact we have a new class name, but we're
            # trying to over-ride items previously used

            # The default simple (insecure) protocol (used by NotifyMail), the
            # other isn't
            protocol = ('mailto', 'bugger-test' )

            # The default secure protocol (used by NotifyMail), the other isn't
            secure_protocol = ('mailtos', ['garbage'])

            @staticmethod
            def parse_url(url, *args, **kwargs):
                # always parseable
                return ConfigBase.parse_url(url, verify_host=False)
            """)
    )

    N_MGR.load_modules(path=str(base), name=module_name)


def test_apprise_ipv6_host_preserved():
    """
    API: an IPv6 host in a URL reaches the plugin intact

    """
    # Compressed IPv6 addresses
    for url, host in (
        ("json://[2001:db8::1]:8080/path", "[2001:db8::1]"),
        ("json://[fd00::5]:8080/path", "[fd00::5]"),
        ("json://[::1]:8080/path", "[::1]"),
        (
            "form://[2001:db8:85a3::8a2e:370:7334]/p",
            "[2001:db8:85a3::8a2e:370:7334]",
        ),
        (
            "xml://[2001:0db8:85a3:0000:0000:8a2e:0370:7334]/p",
            "[2001:0db8:85a3:0000:0000:8a2e:0370:7334]",
        ),
    ):
        obj = Apprise.instantiate(url, suppress_exceptions=False)
        assert obj is not None
        assert obj.host == host

        # The generated url carries the same address, so re-loading it keeps
        # pointing at the same place
        assert host in obj.url()

        reloaded = Apprise.instantiate(obj.url(), suppress_exceptions=False)
        assert reloaded.host == host
        assert reloaded.url() == obj.url()


def test_apprise_ipv6_host_invalid():
    """
    API: a malformed IPv6 host in a URL is refused

    """
    # More than one :: is not a valid address, so there is nothing sensible
    # to deliver to
    for url in (
        "json://[2001:db8::1::2]:8080/path",
        "json://[2001:db8::12345]/path",
        "json://[not:an:address]/path",
    ):
        assert Apprise.instantiate(url, suppress_exceptions=True) is None


@pytest.mark.parametrize(
    "url",
    (
        "workflows://host:443/wf/sig/?template={file}",
        "discord://123456/abcdefg/?template={file}",
        "slack://T1JJ3T3L2/A1BRTD4JD/TIiajkdnlazkcOXrIdevi7FQ/#general"
        "?template={file}",
        "tgram://123456789:abcdefg_hijklmnop/12315544/?template={file}",
        pytest.param(
            "fcm://project/device/?mode=oauth2&keyfile={file}",
            marks=pytest.mark.skipif(
                find_spec("cryptography") is None,
                reason="Requires cryptography",
            ),
        ),
        "mailto://user:pass@example.com/?pgppub={file}",
        "mailto://user:pass@example.com/?pgpprv={file}",
    ),
)
def test_apprise_location_limits_url_files(url, tmpdir):
    """Files named in a URL follow the same path rules as attachments."""
    path = tmpdir.join("file.json")
    path.write("{}")
    local = url.format(file=f"file://{path}")
    remote = url.format(file="https://example.com/file.json")

    # Without a restriction, a local file can be used
    assert Apprise().add(local) is True

    # When the asset allows no folder, a local file is refused
    asset = AppriseAsset(allow_path="")
    hosted = Apprise(asset=asset)
    assert hosted.add(local) is False
    assert len(Apprise(local, asset=asset)) == 0
    assert Apprise.instantiate(local, asset=asset) is None

    # The deprecated Apprise(location=) still applies, to its own copy of
    # the asset
    shared = AppriseAsset()
    manager = Apprise(asset=shared, location=ContentLocation.HOSTED)
    assert manager.add(local) is False
    assert manager.location == ContentLocation.HOSTED
    assert shared.path_filter.allow_rules == ((None, PathRuleKind.ANY),)

    # ... while hosted content is still allowed
    assert hosted.add(remote) is True

    # The restriction is kept when the object is copied through pickle
    assert pickle.loads(pickle.dumps(hosted)).add(local) is False


def test_apprise_pickle_with_url_lists():
    """An Apprise object whose asset holds download rules can be pickled."""
    asset = AppriseAsset(reject_url="evil.com", allow_path="")
    a = Apprise(asset=asset)
    assert a.add("json://localhost")

    copied = pickle.loads(pickle.dumps(a))
    assert copied.asset.path_filter.allow_rules == ()
    assert not copied.asset.url_filter.is_allowed(
        "https://evil.com/", resolve=False
    )


def test_apprise_old_pickle_location():
    """A location saved beside the asset is kept when unpickled."""
    a = Apprise()
    state = a.__getstate__()

    # The location sits beside the asset
    state["location"] = "hosted"
    restored = Apprise.__new__(Apprise)
    restored.__setstate__(state)
    assert restored.location == ContentLocation.HOSTED

    # It never loosens an asset that is already stricter
    state["asset"] = AppriseAsset(allow_path="", allow_url="")
    restored.__setstate__(state)
    assert restored.location == ContentLocation.INACCESSIBLE


def test_apprise_location_setter():
    """Setting Apprise.location still works and leaves a shared asset alone.

    - A name or a ContentLocation is accepted
    - LOCAL and None leave the asset as it is
    - A restriction is never loosened
    - Anything else is refused
    - Reading or setting it logs a deprecation notice
    """
    shared = AppriseAsset()
    a = Apprise(asset=shared)

    # Nothing restricted reads as None
    assert a.location is None

    a.location = ContentLocation.LOCAL
    a.location = None
    assert a.location is None

    a.location = "Hosted"
    assert a.location == ContentLocation.HOSTED
    assert shared.path_filter.allow_rules == ((None, PathRuleKind.ANY),)

    a.location = "local"
    assert a.location == ContentLocation.HOSTED

    a.location = ContentLocation.INACCESSIBLE
    assert a.location == ContentLocation.INACCESSIBLE

    with pytest.raises(AppriseImproperlyConfigured):
        a.location = "invalid"

    # Remove the global test-suite log suppression for this check
    logging.disable(logging.NOTSET)
    try:
        with LogCapture(level=logging.DEPRECATE) as stream:
            assert a.location == ContentLocation.INACCESSIBLE
            a.location = None
            logs = stream.getvalue()

    finally:
        # Restore log suppression for the remainder of the test suite
        logging.disable(logging.CRITICAL)

    assert "Apprise.location is deprecated" in logs
    assert "Apprise(location=) is deprecated" in logs


def test_apprise_truncate_keeps_checked_attachment(tmpdir):
    """Truncate mode keeps a send-time attachment for a stricter service."""
    paths = []
    for name in ("a.txt", "b.txt"):
        path = tmpdir.join(name)
        path.write(name)
        paths.append(str(path))

    # The caller may attach local files; this service may not name them
    a = Apprise()
    assert a.add(
        "json://localhost/?overflow=truncate",
        asset=AppriseAsset(allow_path=""),
    )

    received = []

    def send(self, body, title="", notify_type=None, attach=None, **kwargs):
        received.append(len(attach) if attach else 0)
        return True

    with mock.patch("apprise.plugins.custom_json.NotifyJSON.send", send):
        assert a.notify("body", attach=paths)

    # Only the first attachment was sent, as truncate mode asks
    assert received == [1]


def test_shared_pools_use_a_fixed_size():
    """Each shared pool runs up to 32 calls at once, whatever the CPU count."""
    import apprise.apprise as apprise_module

    with (
        mock.patch.object(apprise_module, "_shared_executor", None),
        mock.patch.object(apprise_module, "_coordinator_executor", None),
    ):
        shared = apprise_module.get_shared_executor()
        coordinator = apprise_module.get_coordinator_executor()
        try:
            assert apprise_module.POOL_SIZE_DEFAULT == 32
            assert apprise_module.pool_size == 32
            assert shared._max_workers == 32
            assert coordinator._max_workers == 32

        finally:
            shared.shutdown(wait=False)
            coordinator.shutdown(wait=False)


def test_set_pool_size_swaps_the_pools_without_stopping_them():
    """A new size makes new pools; the old ones keep working.

    - The size never drops below POOL_SIZE_DEFAULT.
    - Asking for the same size again changes nothing.
    """
    import apprise.apprise as apprise_module

    default = apprise_module.POOL_SIZE_DEFAULT
    with (
        mock.patch.object(apprise_module, "_shared_executor", None),
        mock.patch.object(apprise_module, "_coordinator_executor", None),
        mock.patch.object(apprise_module, "pool_size", default),
    ):
        old_shared = apprise_module.get_shared_executor()
        old_coordinator = apprise_module.get_coordinator_executor()
        made = [old_shared, old_coordinator]
        try:
            apprise_module.set_pool_size(default + 40)
            shared = apprise_module.get_shared_executor()
            coordinator = apprise_module.get_coordinator_executor()
            made += [shared, coordinator]
            assert shared is not old_shared
            assert coordinator is not old_coordinator
            assert shared._max_workers == default + 40
            assert coordinator._max_workers == default + 40

            # The old pools were never shut down, so a send that picked
            # one up just before the swap still runs
            assert old_shared.submit(lambda: "sent").result(5) == "sent"
            assert old_coordinator.submit(lambda: "ok").result(5) == "ok"

            # The same size again keeps the pools as they are
            apprise_module.set_pool_size(default + 40)
            assert apprise_module.get_shared_executor() is shared

            # A smaller size than the default is raised to the default
            apprise_module.set_pool_size(1)
            assert apprise_module.pool_size == default
            shared = apprise_module.get_shared_executor()
            made.append(shared)
            assert shared._max_workers == default

        finally:
            for executor in made:
                executor.shutdown(wait=False)


def test_shared_pool_is_never_missing_while_resized():
    """A pool is always handed back, even while another thread resizes."""
    import apprise.apprise as apprise_module

    default = apprise_module.POOL_SIZE_DEFAULT
    made = []
    stop = threading.Event()

    def resize():
        # Keep swapping the pools while the other thread asks for them
        size = default
        while not stop.is_set():
            size = default + 1 if size == default else default
            apprise_module.set_pool_size(size)

    with (
        mock.patch.object(apprise_module, "_shared_executor", None),
        mock.patch.object(apprise_module, "_coordinator_executor", None),
        mock.patch.object(apprise_module, "pool_size", default),
    ):
        resizer = threading.Thread(target=resize)
        resizer.start()
        try:
            for _ in range(2000):
                executor = apprise_module.get_shared_executor()
                assert executor is not None
                made.append(executor)

        finally:
            stop.set()
            resizer.join()
            for executor in {id(e): e for e in made}.values():
                executor.shutdown(wait=False)
