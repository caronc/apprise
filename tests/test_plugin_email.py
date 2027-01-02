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

from base64 import b64decode
from datetime import datetime, timezone
from email import message_from_string
from email.header import decode_header, make_header
from email.utils import formataddr, getaddresses, parseaddr
from inspect import cleandoc
from json import dumps, loads
import logging
import os
import pickle
import re
import shutil
import smtplib
import ssl
import sys
import time
import tracemalloc
from unittest import mock
from urllib.parse import parse_qsl, unquote

import pytest
import requests

from apprise import (
    Apprise,
    AppriseAsset,
    AppriseAttachment,
    AttachBase,
    NotifyBase,
    NotifyFormat,
    NotifyType,
    PersistentStoreMode,
    utils,
)
from apprise.attachment.memory import AttachMemory
from apprise.config import ConfigBase
from apprise.exception import AppriseException, AppriseImproperlyConfigured
from apprise.plugins import email, office365

try:
    import pgpy
except ImportError:
    pgpy = None

# Disable logging for a cleaner testing output
logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

TEST_URLS = (
    ##################################
    # NotifyEmail
    ##################################
    (
        "mailto://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "mailtos://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "mailto://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # No Username
    (
        "mailtos://:pass@nuxref.com:567",
        {
            # Can't prepare a To address using this expression
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        # invalid Timezone
        "mailto://user:pass@fastmail.com?tz=invalid",
        {
            # An error is thrown for this
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Pre-Configured Email Services
    (
        "mailto://user:pass@gmail.com",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailto://user:pass@hotmail.com",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailto://user:pass@live.com",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailto://user:pass@prontomail.com",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailto://user:pass@yahoo.com",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailto://user:pass@yahoo.ca",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailto://user:pass@fastmail.com?tz=UTC",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailto://user:pass@sendgrid.com",
        {
            "instance": email.NotifyEmail,
        },
    ),
    # GMX Support
    (
        "mailto://user:pass@gmx.net",
        {
            "instance": email.NotifyEmail,
            "privacy_url": "mailtos://user:****@gmx.net",
        },
    ),
    (
        "mailto://user:pass@gmx.com",
        {
            "instance": email.NotifyEmail,
            "privacy_url": "mailtos://user:****@gmx.com",
        },
    ),
    (
        "mailto://user:pass@gmx.de",
        {
            "instance": email.NotifyEmail,
            "privacy_url": "mailtos://user:****@gmx.de",
        },
    ),
    (
        # STARTTLS flag checking (and privacy URL expectation)
        "mailtos://user:pass@gmx.net?mode=starttls",
        {
            "instance": email.NotifyEmail,
            "privacy_url": "mailtos://user:****@gmx.net",
        },
    ),
    # Yandex
    (
        "mailto://user:pass@yandex.com",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailto://user:pass@yandex.ru",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailto://user:pass@yandex.fr",
        {
            "instance": email.NotifyEmail,
        },
    ),
    # Custom Emails
    (
        "mailtos://user:pass@nuxref.com:567",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailto://user:pass@nuxref.com?mode=ssl",
        {
            # mailto:// with mode=ssl causes us to convert to ssl
            "instance": email.NotifyEmail,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "mailtos://user:****@nuxref.com",
        },
    ),
    (
        "mailto://user:pass@nuxref.com:567?format=html",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailtos://user:pass@nuxref.com:567?to=l2g@nuxref.com",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailtos://user:pass@domain.com?user=admin@mail-domain.com",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailtos://%20@domain.com?user=admin@mail-domain.com",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailtos://%20@domain.com?user=admin@mail-domain.com&pgp=yes",
        {
            # The legacy yes/no boolean spelling of pgp= is no longer
            # supported because it is now an unrecognized mode string.
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "mailtos://%20@domain.com?user=admin@mail-domain.com&pgp=encrypt",
        {
            # Test canonical pgp=encrypt mode string; notify() fails because
            # no public key is available to encrypt with.
            "instance": email.NotifyEmail,
            "response": False,
        },
    ),
    (
        "mailtos://%20@domain.com?user=admin@mail-domain.com&pgp=e",
        {
            # Test pgp= prefix shorthand ('e' -> 'encrypt'); notify() fails
            # because no public key is available to encrypt with.
            "instance": email.NotifyEmail,
            "response": False,
        },
    ),
    (
        "mailtos://%20@domain.com?user=admin@mail-domain.com&pgp=sign",
        {
            # Test pgp=sign mode string; notify() fails because no private key
            # is provided and signing requires one.
            "instance": email.NotifyEmail,
            "response": False,
        },
    ),
    (
        "mailtos://%20@domain.com?user=admin@mail-domain.com&pgp=s",
        {
            # Test pgp= prefix shorthand ('s' -> 'sign'); notify() fails
            # because no private key is provided.
            "instance": email.NotifyEmail,
            "response": False,
        },
    ),
    (
        "mailtos://%20@domain.com?user=admin@mail-domain.com&wkd=yes",
        {
            # wkd=yes implies pgp=encrypt; notify() fails because no public
            # key can be discovered (no WKD server behind this test address).
            "instance": email.NotifyEmail,
            "response": False,
        },
    ),
    (
        "mailtos://%20@domain.com?user=admin@mail-domain.com"
        "&pgp=encrypt&pgppub=%2Fpath%2Fto%2Fpub.asc",
        {
            # Encryption fails when pgppub= cannot be found.
            "instance": email.NotifyEmail,
            "response": False,
        },
    ),
    (
        "mailtos://user:pass@nuxref.com:567/l2g@nuxref.com",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        (
            "mailto://user:pass@example.com:2525?user=l2g@example.com"
            "&pass=l2g@apprise!is!Awesome"
        ),
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        (
            "mailto://user:pass@example.com:2525?user=l2g@example.com"
            "&pass=l2g@apprise!is!Awesome&format=text"
        ),
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        # Test Carbon Copy
        (
            "mailtos://user:pass@example.com?smtp=smtp.example.com"
            "&name=l2g&cc=noreply@example.com,test@example.com"
        ),
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        # Test Blind Carbon Copy
        (
            "mailtos://user:pass@example.com?smtp=smtp.example.com"
            "&name=l2g&bcc=noreply@example.com,test@example.com"
        ),
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        # Test Carbon Copy with bad email
        (
            "mailtos://user:pass@example.com?smtp=smtp.example.com"
            "&name=l2g&cc=noreply@example.com,@"
        ),
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        # Test Blind Carbon Copy with bad email
        (
            "mailtos://user:pass@example.com?smtp=smtp.example.com"
            "&name=l2g&bcc=noreply@example.com,@"
        ),
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        # Test Reply To
        (
            "mailtos://user:pass@example.com?smtp=smtp.example.com"
            "&name=l2g&reply=test@example.com,test2@example.com"
        ),
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        # Test Reply To with bad email
        (
            "mailtos://user:pass@example.com?smtp=smtp.example.com"
            "&name=l2g&reply=test@example.com,@"
        ),
        {
            "instance": email.NotifyEmail,
        },
    ),
    # headers
    (
        (
            "mailto://user:pass@localhost.localdomain"
            "?+X-Customer-Campaign-ID=Apprise"
        ),
        {
            "instance": email.NotifyEmail,
        },
    ),
    # No Password
    (
        "mailtos://user:@nuxref.com",
        {
            "instance": email.NotifyEmail,
        },
    ),
    # Invalid From Address; but just gets put as the from name instead
    # Hence the below generats From: "@ <user@nuxref.com>"
    (
        "mailtos://user:pass@nuxref.com?from=@",
        {
            "instance": email.NotifyEmail,
        },
    ),
    # Invalid From Address
    (
        "mailtos://nuxref.com?user=&pass=.",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Invalid To Address is accepted, but we won't be able to properly email
    # using the notify() call
    (
        "mailtos://user:pass@nuxref.com?to=@",
        {
            "instance": email.NotifyEmail,
            "response": False,
        },
    ),
    # Valid URL, but can't structure a proper email
    (
        'mailtos://nuxref.com?user=%20"&pass=.',
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Invalid From (and To) Address
    (
        "mailtos://nuxref.com?to=test",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Invalid Secure Mode
    (
        "mailtos://user:pass@example.com?mode=notamode",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # STARTTLS flag checking
    (
        "mailtos://user:pass@gmail.com?mode=starttls",
        {
            "instance": email.NotifyEmail,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "mailtos://user:****@gmail.com",
        },
    ),
    # SSL flag checking
    (
        "mailtos://user:pass@gmail.com?mode=ssl",
        {
            "instance": email.NotifyEmail,
        },
    ),
    # Can make a To address using what we have (l2g@nuxref.com)
    (
        "mailtos://nuxref.com?user=l2g&pass=.",
        {
            "instance": email.NotifyEmail,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "mailtos://l2g:****@nuxref.com",
        },
    ),
    (
        "mailto://user:pass@localhost:2525",
        {
            "instance": email.NotifyEmail,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_smtplib_exceptions": True,
        },
    ),
    # Use of both 'name' and 'from' together; these are synonymous
    (
        (
            "mailtos://user:pass@nuxref.com?"
            "from=jack@gmail.com&name=Jason<jason@gmail.com>"
        ),
        {"instance": email.NotifyEmail},
    ),
    # Test no auth at all
    (
        "mailto://localhost?from=test@example.com&to=test@example.com",
        {
            "instance": email.NotifyEmail,
            "privacy_url": "mailto://localhost",
        },
    ),
    # Test multi-emails where some are bad
    (
        "mailto://user:pass@localhost/test@example.com/test2@/$@!/",
        {
            "instance": email.NotifyEmail,
            "privacy_url": "mailto://user:****@localhost/",
        },
    ),
    (
        "mailto://user:pass@localhost/?bcc=test2@,$@!/",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailto://user:pass@localhost/?cc=test2@,$@!/",
        {
            "instance": email.NotifyEmail,
        },
    ),
    (
        "mailto://user:pass@localhost/?reply=test2@,$@!/",
        {
            "instance": email.NotifyEmail,
        },
    ),
)


@mock.patch("smtplib.SMTP")
@mock.patch("smtplib.SMTP_SSL")
def test_plugin_email(mock_smtp, mock_smtpssl):
    """NotifyEmail() General Checks."""

    # iterate over our dictionary and test it out
    for url, meta in TEST_URLS:
        # Our expected instance
        instance = meta.get("instance", None)

        # Our expected server objects
        self = meta.get("self", None)

        # Our expected Query response (True, False, or exception type)
        response = meta.get("response", True)

        # Our expected privacy url
        # Leave this unset when its value is not needed.
        privacy_url = meta.get("privacy_url")

        test_smtplib_exceptions = meta.get("test_smtplib_exceptions", False)

        # Our mock of our socket action
        mock_socket = mock.Mock()
        mock_socket.starttls.return_value = True
        mock_socket.login.return_value = True
        # An empty refusal map means SMTP accepted every recipient.
        mock_socket.sendmail.return_value = {}

        # Create a mock SMTP Object
        mock_smtp.return_value = mock_socket
        mock_smtpssl.return_value = mock_socket

        if test_smtplib_exceptions:
            # Handle exception testing; first we turn the boolean flag ito
            # a list of exceptions
            test_smtplib_exceptions = (
                smtplib.SMTPHeloError(
                    0, "smtplib.SMTPHeloError() not handled"
                ),
                smtplib.SMTPException(
                    0, "smtplib.SMTPException() not handled"
                ),
                smtplib.SMTPRecipientsRefused(
                    "smtplib.SMTPRecipientsRefused() not handled"
                ),
                smtplib.SMTPSenderRefused(
                    0,
                    "smtplib.SMTPSenderRefused() not handled",
                    "addr@example.com",
                ),
                smtplib.SMTPDataError(
                    0, "smtplib.SMTPDataError() not handled"
                ),
                smtplib.SMTPServerDisconnected(
                    "smtplib.SMTPServerDisconnected() not handled"
                ),
            )

        try:
            obj = Apprise.instantiate(url, suppress_exceptions=False)

            if obj is None:
                # We're done (assuming this is what we were expecting)
                assert instance is None
                continue

            if instance is None:
                # Expected None but didn't get it
                raise AssertionError()

            assert isinstance(obj, instance)

            if isinstance(obj, NotifyBase):
                # We loaded okay; now lets make sure we can reverse this url
                assert isinstance(obj.url(), str)

                # Get our URL Identifier
                assert isinstance(obj.url_id(), str)

                # Verify we can acquire a target count as an integer
                assert isinstance(len(obj), int)

                # Test url() with privacy=True
                assert isinstance(obj.url(privacy=True), str)

                # Some Simple Invalid Instance Testing
                assert instance.parse_url(None) is None
                assert instance.parse_url(object) is None
                assert instance.parse_url(42) is None

                if privacy_url and not obj.url(privacy=True).startswith(
                    # Assess that our privacy url is as expected
                    privacy_url
                ):
                    raise AssertionError(
                        f"URL: {url} Privacy URL:"
                        f" '{obj.url(privacy=True)[: len(privacy_url)]}' !="
                        f" expected '{privacy_url}'"
                    )

                # Instantiate the exact same object again using the URL from
                # the one that was already created properly
                obj_cmp = Apprise.instantiate(obj.url())

                # Our object should be the same instance as what we had
                # originally expected above.
                if not isinstance(obj_cmp, NotifyBase):
                    # Assert messages are hard to trace back with the way
                    # these tests work. Just printing before throwing our
                    # assertion failure makes things easier to debug later on
                    raise AssertionError()

                # Verify there is no change from the old and the new
                assert len(obj) == len(obj_cmp), (
                    f"{len(obj)} targets found in "
                    f"{obj.url(privacy=True)}, "
                    f"But {len(obj_cmp)} targets found in "
                    f"{obj_cmp.url(privacy=True)}"
                )
            if self:
                # Iterate over our expected entries inside of our object
                for key, val in self.items():
                    # Test that our object has the desired key
                    assert hasattr(key, obj)
                    assert getattr(key, obj) == val

            try:
                if test_smtplib_exceptions is False:
                    # Verify we can acquire a target count as an integer
                    targets = len(obj)

                    # check that we're as expected
                    assert (
                        obj.notify(
                            title="test",
                            body="body",
                            notify_type=NotifyType.INFO,
                        )
                        == response
                    )

                    if response:
                        # If we successfully got a response, there must have
                        # been at least 1 target present
                        assert targets > 0

                else:
                    for exception in test_smtplib_exceptions:
                        mock_socket.sendmail.side_effect = exception
                        try:
                            assert (
                                obj.notify(
                                    title="test",
                                    body="body",
                                    notify_type=NotifyType.INFO,
                                )
                                is False
                            )

                        except AssertionError:
                            # Don't mess with these entries
                            raise

                        except Exception:
                            # We can't handle this exception type
                            raise

            except AssertionError:
                # Don't mess with these entries
                raise

            except Exception as e:
                # Check that we were expecting this exception to happen
                if not isinstance(e, response):
                    raise

        except AssertionError:
            # Don't mess with these entries
            raise

        except Exception as e:
            # Handle our exception
            if instance is None:
                raise

            if not isinstance(e, instance):
                raise


@mock.patch("smtplib.SMTP")
@mock.patch("smtplib.SMTP_SSL")
def test_plugin_email_webbase_lookup(mock_smtp, mock_smtpssl):
    """NotifyEmail() Web Based Lookup Tests."""

    # Insert a test email at the head of our table
    email.templates.EMAIL_TEMPLATES = (
        *(
            (
                "Testing Lookup",
                re.compile(r"^(?P<id>[^@]+)@(?P<domain>l2g\.com)$", re.I),
                {
                    "port": 123,
                    "smtp_host": "smtp.l2g.com",
                    "secure": True,
                    "login_type": (email.WebBaseLogin.USERID,),
                },
            ),
        ),
        *email.templates.EMAIL_TEMPLATES,
    )

    obj = Apprise.instantiate(
        "mailto://user:pass@l2g.com",
        suppress_exceptions=True,
    )

    assert isinstance(obj, email.NotifyEmail)
    assert len(obj.targets) == 1
    assert (False, "user@l2g.com") in obj.targets
    assert obj.from_addr[0] == obj.app_id
    assert obj.from_addr[1] == "user@l2g.com"
    assert obj.password == "pass"
    assert obj.user == "user"
    assert obj.secure is True
    assert obj.port == 123
    assert obj.smtp_host == "smtp.l2g.com"

    # We get the same results if an email is identified as the username
    # because the USERID variable forces that we can't use an email
    obj = Apprise.instantiate(
        "mailto://_:pass@l2g.com?user=user@test.com", suppress_exceptions=True
    )
    assert obj.user == "user"


@mock.patch("smtplib.SMTP")
def test_plugin_email_smtplib_init_fail(mock_smtplib):
    """NotifyEmail() Test exception handling when calling smtplib.SMTP()"""

    obj = Apprise.instantiate(
        "mailto://user:pass@gmail.com", suppress_exceptions=False
    )
    assert isinstance(obj, email.NotifyEmail)

    # Support Exception handling of smtplib.SMTP
    mock_smtplib.side_effect = OSError("Test")

    assert (
        bool(
            obj.notify(body="body", title="test", notify_type=NotifyType.INFO)
        )
        is False
    )

    # A handled and expected exception
    mock_smtplib.side_effect = smtplib.SMTPException("Test")
    assert (
        bool(
            obj.notify(body="body", title="test", notify_type=NotifyType.INFO)
        )
        is False
    )

    # AppriseSMTPController re-raises RuntimeError (part of its own
    # SMTP_EXCEPTIONS catch-all in __enter__) after cleanup, so send()
    # must still catch it here rather than let it escape
    mock_smtplib.side_effect = RuntimeError("Test")
    assert (
        bool(
            obj.notify(body="body", title="test", notify_type=NotifyType.INFO)
        )
        is False
    )


@mock.patch("smtplib.SMTP")
def test_plugin_email_smtplib_send_okay(mock_smtplib):
    """NotifyEmail() Test a successfully sent email."""

    # Defaults to HTML
    obj = Apprise.instantiate(
        "mailto://user:pass@gmail.com", suppress_exceptions=False
    )
    assert isinstance(obj, email.NotifyEmail)

    # Support an email simulation where we can correctly quit
    mock_smtplib.return_value.starttls.return_value = True
    mock_smtplib.return_value.login.return_value = True
    mock_smtplib.return_value.sendmail.return_value = {}
    mock_smtplib.return_value.quit.return_value = True

    assert (
        bool(
            obj.notify(body="body", title="test", notify_type=NotifyType.INFO)
        )
        is True
    )

    # Set Text
    obj = Apprise.instantiate(
        "mailto://user:pass@gmail.com?format=text", suppress_exceptions=False
    )
    assert isinstance(obj, email.NotifyEmail)

    assert (
        bool(
            obj.notify(body="body", title="test", notify_type=NotifyType.INFO)
        )
        is True
    )

    # Create an apprise object to work with as well
    a = Apprise()
    assert a.add("mailto://user:pass@gmail.com?format=text")
    assert a.add("mailto://other:pass@gmail.com?format=text")

    # Send Attachment with success
    attach = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    assert (
        bool(
            obj.notify(
                body="body",
                title="test",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is True
    )

    # same results happen from our Apprise object
    assert bool(a.notify(body="body", title="test", attach=attach)) is True

    # test using an Apprise Attachment object
    assert (
        bool(
            obj.notify(
                body="body",
                title="test",
                notify_type=NotifyType.INFO,
                attach=AppriseAttachment(attach),
            )
        )
        is True
    )

    # same results happen from our Apprise object
    assert (
        bool(
            a.notify(
                body="body", title="test", attach=AppriseAttachment(attach)
            )
        )
        is True
    )

    # test using an Apprise in memory attachement object
    attachment = AppriseAttachment()
    attachment.add(
        AttachMemory(
            content="attachment",
            name="attached.txt",
            mimetype="text/plain",
        )
    )
    assert (
        obj.notify(
            body="body",
            title="test",
            notify_type=NotifyType.INFO,
            attach=attachment,
        )
        is True
    )

    # same results happen from our Apprise object
    result = a.notify(body="body", title="test", attach=attachment)
    assert bool(result) is True
    assert len(result) == 2

    max_file_size = AttachBase.max_file_size
    # Now do a case where the file can't be sent

    AttachBase.max_file_size = 1
    assert (
        bool(
            obj.notify(
                body="body",
                title="test",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is False
    )

    # same results happen from our Apprise object
    assert bool(a.notify(body="body", title="test", attach=attach)) is False

    # Restore value
    AttachBase.max_file_size = max_file_size


@mock.patch("smtplib.SMTP")
def test_plugin_email_smtplib_send_multiple_recipients(mock_smtplib):
    """Verify that NotifyEmail() will use a single SMTP session for submitting
    multiple emails."""

    # Defaults to HTML
    obj = Apprise.instantiate(
        "mailto://user:pass@mail.example.org?"
        "to=foo@example.net,bar@example.com&"
        "cc=baz@example.org&bcc=qux@example.org",
        suppress_exceptions=False,
    )
    assert isinstance(obj, email.NotifyEmail)
    mock_smtplib.return_value.sendmail.return_value = {}

    assert (
        bool(
            obj.notify(body="body", title="test", notify_type=NotifyType.INFO)
        )
        is True
    )

    assert mock_smtplib.mock_calls == [
        mock.call("mail.example.org", 25, None, timeout=15),
        mock.call().login("user", "pass"),
        mock.call().sendmail(
            "user@mail.example.org",
            ["foo@example.net", "baz@example.org", "qux@example.org"],
            mock.ANY,
        ),
        mock.call().sendmail(
            "user@mail.example.org",
            ["bar@example.com", "baz@example.org", "qux@example.org"],
            mock.ANY,
        ),
        mock.call().quit(),
    ]

    # No from= used in the above
    assert re.match(r".*from=.*", obj.url()) is None
    # No mode= as this isn't a secure connection
    assert re.match(r".*mode=.*", obj.url()) is None
    # No smtp= as the SMTP server is the same as the hostname in this case
    assert re.match(r".*smtp=.*", obj.url()) is None
    # URL is assembled based on provided user
    assert (
        re.match(r"^mailto://user:pass\@mail.example.org/.*", obj.url())
        is not None
    )

    # Verify our added emails are still part of the URL
    assert re.match(r".*/foo@example.net[/?].*", obj.url()) is not None
    assert re.match(r".*/bar@example.com[/?].*", obj.url()) is not None

    assert re.match(r".*bcc=qux%40example.org.*", obj.url()) is not None
    assert re.match(r".*cc=baz%40example.org.*", obj.url()) is not None


@mock.patch("smtplib.SMTP")
def test_plugin_email_timezone(mock_smtp):
    """NotifyEmail() Timezone Handling"""

    response = mock.Mock()
    # An empty refusal map means SMTP accepted every recipient.
    response.sendmail.return_value = {}
    mock_smtp.return_value = response

    # Loads America/Toronto
    results = email.NotifyEmail.parse_url(
        "mailtos://user:pass123@hotmail.com:123?tz=Toronto"
    )
    assert isinstance(results, dict)
    # timezone is detected
    assert "tz" in results

    # Instantiate the object
    obj = email.NotifyEmail(**results)
    assert isinstance(obj, email.NotifyEmail)
    assert obj.tzinfo.key == "America/Toronto"
    # Verify our URL has defined our timezone
    assert "tz=America/Toronto" in obj.url()

    # No Timezone setup/default
    results = email.NotifyEmail.parse_url(
        "mailtos://user:pass123@hotmail.com:1235"
    )
    assert "tz" not in results

    # Instantiate the object
    obj = email.NotifyEmail(**results)
    assert isinstance(obj, email.NotifyEmail)
    # Defaults to our system
    assert obj.tzinfo == datetime.now().astimezone().tzinfo
    assert "tz=" not in obj.url()

    # Now we'll work with an Asset to identify how it can hold
    # our default global variable (initialization proves case
    # insensitive initialization is supported)
    asset = AppriseAsset(timezone="aMErica/vanCOUver")

    # Instatiate our object once again using the same variable set
    # as above
    obj = email.NotifyEmail(**results, asset=asset)
    # Defaults to our system
    # lower() is required since Mac and Window are not case sensitive and will
    # See output as it was passed in and not corrected per IANA
    assert obj.tzinfo.key.lower() == "america/vancouver"
    assert "tz=" not in obj.url()

    # Having ourselves a default variable also does not prevent
    # A caller may still provide its own override:

    # Loads America/Montreal
    results = email.NotifyEmail.parse_url(
        "mailtos://user:pass123@hotmail.com:321?tz=Montreal"
    )
    assert isinstance(results, dict)
    # timezone is detected
    assert "tz" in results

    # Instantiate the object
    obj = email.NotifyEmail(**results)
    assert isinstance(obj, email.NotifyEmail)
    assert obj.tzinfo.key == "America/Montreal"
    # Verify our URL has defined our timezone
    assert "tz=America/Montreal" in obj.url()

    # The UTC family has no ZoneInfo key, but is still written back
    for value in ("UTC", "utc", "Z", "GMT"):
        obj = Apprise.instantiate(
            f"mailtos://user:pass123@hotmail.com:321?tz={value}"
        )
        assert isinstance(obj, email.NotifyEmail)
        assert obj.tzinfo == timezone.utc
        assert "tz=UTC" in obj.url()

        # A copy built from url() keeps UTC
        assert Apprise.instantiate(obj.url()).tzinfo == timezone.utc


@mock.patch("smtplib.SMTP")
def test_plugin_email_smtplib_internationalization(mock_smtp):
    """NotifyEmail() Internationalization Handling."""

    # i18n test
    email_url = "".join(
        [
            "mailto://user:pass@gmail.com?",
            "name=Например%20так",  # noqa: RUF001
        ]
    )

    obj = Apprise.instantiate(
        email_url,
        suppress_exceptions=False,
    )

    assert isinstance(obj, email.NotifyEmail)

    class SMTPMock:
        def sendmail(self, *args, **kwargs):
            """Capture sendmail calls to check international formatting."""

            message = message_from_string(args[2])

            # Verify our output was correctly stored
            name, address = parseaddr(message["From"])
            assert address == "user@gmail.com"
            assert str(make_header(decode_header(name))) == "Например так"

            assert (
                str(make_header(decode_header(message["Subject"])))
                == "دعونا نجعل العالم مكانا أفضل."
            )

        # Dummy Function
        def quit(self, *args, **kwargs):
            return True

        # Dummy Function
        def starttls(self, *args, **kwargs):
            return True

        # Dummy Function
        def login(self, *args, **kwargs):
            return True

    # Prepare our object we will test our generated email against
    mock_smtp.return_value = SMTPMock()

    # Further test encoding through the message content as well
    assert (
        bool(
            obj.notify(
                # Google Translated to Arabic:
                #  "Let's make the world a better place."
                title="دعونا نجعل العالم مكانا أفضل.",
                # Google Translated to Hungarian: "One line of code at a time.'
                body="Egy sor kódot egyszerre.",
                notify_type=NotifyType.INFO,
            )
        )
        is True
    )


def test_plugin_email_url_escaping():
    """NotifyEmail() Test that user/passwords are properly escaped from URL."""
    # quote(' %20')
    passwd = "%20%2520"

    # Basically we want to check that ' ' equates to %20 and % equates to %25
    # So the above translates to ' %20' (a space in front of %20).  We want
    # to verify the handling of the password escaping and when it happens.
    # a very bad response would be '  ' (double space)
    obj = email.NotifyEmail.parse_url(
        f"mailto://user:{passwd}@gmail.com?format=text"
    )

    assert isinstance(obj, dict)
    assert "password" in obj

    # The password is decoded once while the URL is parsed
    assert obj.get("password") == " %20"

    obj = Apprise.instantiate(
        f"mailto://user:{passwd}@gmail.com?format=text",
        suppress_exceptions=False,
    )
    assert isinstance(obj, email.NotifyEmail)

    # It is not decoded a second time when the object is created
    assert obj.password == " %20"

    # The same goes for a password given with pass= or password=
    for key in ("pass", "password"):
        obj = Apprise.instantiate(
            f"mailto://user@gmail.com?{key}=a{passwd}&format=text",
            suppress_exceptions=False,
        )
        assert isinstance(obj, email.NotifyEmail)
        assert obj.password == "a %20"


def test_plugin_email_url_variations():
    """NotifyEmail() Test URL variations to ensure parsing is correct."""
    # Test variations of username required to be an email address
    # user@example.com
    obj = Apprise.instantiate(
        "mailto://{user}:{passwd}@example.com?smtp=example.com".format(
            user="apprise%40example21.ca", passwd="abcd123"
        ),
        suppress_exceptions=False,
    )
    assert isinstance(obj, email.NotifyEmail)

    assert obj.password == "abcd123"
    assert obj.user == "apprise@example21.ca"

    # No from= used in the above
    assert re.match(r".*from=.*", obj.url()) is None
    # No mode= as this isn't a secure connection
    assert re.match(r".*mode=.*", obj.url()) is None
    # No smtp= as the SMTP server is the same as the hostname in this case
    # even though it was explicitly specified
    assert re.match(r".*smtp=.*", obj.url()) is None
    # URL is assembled based on provided user
    assert (
        re.match(r"^mailto://apprise:abcd123\@example.com/.*", obj.url())
        is not None
    )

    # test username specified in the url body (as an argument)
    # this always over-rides the entry at the front of the url
    obj = Apprise.instantiate(
        "mailto://_:{passwd}@example.com?user={user}".format(
            user="apprise%40example21.ca", passwd="abcd123"
        ),
        suppress_exceptions=False,
    )
    assert isinstance(obj, email.NotifyEmail)

    assert obj.password == "abcd123"
    assert obj.user == "apprise@example21.ca"

    # No from= used in the above
    assert re.match(r".*from=.*", obj.url()) is None
    # No mode= as this isn't a secure connection
    assert re.match(r".*mode=.*", obj.url()) is None
    # No smtp= as the SMTP server is the same as the hostname in this case
    assert re.match(r".*smtp=.*", obj.url()) is None
    # URL is assembled based on provided user
    assert (
        re.match(r"^mailto://apprise:abcd123\@example.com/.*", obj.url())
        is not None
    )

    # test user and password specified in the url body (as an argument)
    # this always over-rides the entries at the front of the url
    obj = Apprise.instantiate(
        "mailtos://_:_@example.com?user={user}&pass={passwd}".format(
            user="apprise%40example21.ca", passwd="abcd123"
        ),
        suppress_exceptions=False,
    )
    assert isinstance(obj, email.NotifyEmail)

    assert obj.password == "abcd123"
    assert obj.user == "apprise@example21.ca"
    assert len(obj.targets) == 1
    assert (False, "apprise@example.com") in obj.targets
    assert obj.from_addr[0] == obj.app_id
    assert obj.from_addr[1] == "apprise@example.com"
    assert obj.targets[0][0] is False
    assert obj.targets[0][1] == obj.from_addr[1]

    # No from= used in the above
    assert re.match(r".*from=.*", obj.url()) is None
    # Default mode is starttls
    assert re.match(r".*mode=starttls.*", obj.url()) is not None
    # No smtp= as the SMTP server is the same as the hostname in this case
    assert re.match(r".*smtp=.*", obj.url()) is None
    # URL is assembled based on provided user
    assert (
        re.match(r"^mailtos://apprise:abcd123\@example.com/.*", obj.url())
        is not None
    )

    # test user and password specified in the url body (as an argument)
    # this always over-rides the entries at the front of the url
    # this is similar to the previous test except we're only specifying
    # this information in the kwargs
    obj = Apprise.instantiate(
        "mailto://example.com?user={user}&pass={passwd}".format(
            user="apprise%40example21.ca", passwd="abcd123"
        ),
        suppress_exceptions=False,
    )
    assert isinstance(obj, email.NotifyEmail)

    assert obj.password == "abcd123"
    assert obj.user == "apprise@example21.ca"
    assert len(obj.targets) == 1
    assert (False, "apprise@example.com") in obj.targets
    assert obj.from_addr[0] == obj.app_id
    assert obj.from_addr[1] == "apprise@example.com"
    assert obj.targets[0][0] is False
    assert obj.targets[0][1] == obj.from_addr[1]
    assert obj.smtp_host == "example.com"

    # No from= used in the above
    assert re.match(r".*from=.*", obj.url()) is None
    # No mode= as this isn't a secure connection
    assert re.match(r".*mode=.*", obj.url()) is None
    # No smtp= as the SMTP server is the same as the hostname in this case
    assert re.match(r".*smtp=.*", obj.url()) is None
    # URL is assembled based on provided user
    assert (
        re.match(r"^mailto://apprise:abcd123\@example.com/.*", obj.url())
        is not None
    )

    # test a complicated example
    obj = Apprise.instantiate(
        "mailtos://{user}:{passwd}@{host}:{port}"
        "?smtp={smtp_host}&format=text&from=Charles<{this}>&to={that}".format(
            user="apprise%40example21.ca",
            passwd="abcd123",
            host="example.com",
            port=1234,
            this="from@example.jp",
            that="to@example.jp",
            smtp_host="smtp.example.edu",
        ),
        suppress_exceptions=False,
    )
    assert isinstance(obj, email.NotifyEmail)

    assert obj.password == "abcd123"
    assert obj.user == "apprise@example21.ca"
    assert obj.host == "example.com"
    assert obj.port == 1234
    assert obj.smtp_host == "smtp.example.edu"
    assert len(obj.targets) == 1
    assert (False, "to@example.jp") in obj.targets
    assert obj.from_addr[0] == "Charles"
    assert obj.from_addr[1] == "from@example.jp"
    assert (
        re.match(r".*from=Charles%20%3Cfrom%40example.jp%3E.*", obj.url())
        is not None
    )

    # Test Tagging under various urll encodings
    for toaddr in (
        "/john.smith+mytag@domain.com",
        "?to=john.smith+mytag@domain.com",
        "/john.smith%2Bmytag@domain.com",
        "?to=john.smith%2Bmytag@domain.com",
    ):
        obj = Apprise.instantiate(f"mailto://user:pass@domain.com{toaddr}")
        assert isinstance(obj, email.NotifyEmail)
        assert obj.password == "pass"
        assert obj.user == "user"
        assert obj.host == "domain.com"
        assert obj.from_addr[0] == obj.app_id
        assert obj.from_addr[1] == "user@domain.com"
        assert len(obj.targets) == 1
        assert obj.targets[0][0] is False
        assert obj.targets[0][1] == "john.smith+mytag@domain.com"


def test_plugin_email_dict_variations():
    """NotifyEmail() Test email dictionary variations to ensure parsing is
    correct."""
    # Test variations of username required to be an email address
    # user@example.com
    obj = Apprise.instantiate(
        {
            "schema": "mailto",
            "user": "apprise@example.com",
            "password": "abd123",
            "host": "example.com",
        },
        suppress_exceptions=False,
    )
    assert isinstance(obj, email.NotifyEmail)


def test_plugin_email_from_roundtrip():
    """A custom from= address survives a url() round trip."""

    for url, from_addr, targets in (
        # custom from=, no recipient
        (
            "mailtos://user:pass@gmail.com?from=user@other.com",
            (False, "user@other.com"),
            [(False, "user@other.com")],
        ),
        # custom from= with a display name, no recipient
        (
            "mailtos://user:pass@gmail.com"
            "?from=Rene Descartes <r@example.com>",
            ("Rene Descartes", "r@example.com"),
            [(False, "r@example.com")],
        ),
        # custom from= with more than one recipient
        (
            "mailtos://user:pass@gmail.com/a@example.com/b@example.com"
            "?from=user@other.com",
            (False, "user@other.com"),
            [(False, "a@example.com"), (False, "b@example.com")],
        ),
        # custom from= with a display name and no user
        (
            "mailto://example.com?smtp=smtp.example.com"
            "&from=Rene%20%3Cr%40example.com%3E",
            ("Rene", "r@example.com"),
            [(False, "r@example.com")],
        ),
    ):
        obj = Apprise.instantiate(url, suppress_exceptions=False)
        assert isinstance(obj, email.NotifyEmail)
        assert tuple(obj.from_addr) == from_addr
        assert obj.targets == targets

        obj2 = Apprise.instantiate(obj.url(), suppress_exceptions=False)
        assert isinstance(obj2, email.NotifyEmail)
        assert tuple(obj2.from_addr) == from_addr
        assert obj2.targets == targets

    # Pickling goes through url() as well
    a = Apprise()
    assert a.add("mailtos://user:pass@gmail.com?from=user@other.com")
    b = pickle.loads(pickle.dumps(a))
    assert tuple(b[0].from_addr) == (False, "user@other.com")
    assert b[0].targets == [(False, "user@other.com")]

    # No custom from=; nothing extra is added to the URL
    obj = Apprise.instantiate("mailtos://user:pass@gmail.com/a@example.com")
    assert isinstance(obj, email.NotifyEmail)
    assert "from=" not in obj.url()


@pytest.mark.parametrize(
    "sender",
    (
        "é@example.com",
        "Me <é@example.com>",
        "me@test.exämple",
    ),
)
def test_plugin_email_unusable_from_refused(sender):
    """A from= address that can't be used never falls back to the login."""
    url = "mailtos://user:pass@gmail.com?from={}".format(
        email.NotifyEmail.quote(sender, safe="")
    )
    with pytest.raises(AppriseImproperlyConfigured):
        Apprise.instantiate(url, suppress_exceptions=False)


@pytest.mark.parametrize(
    "sender",
    (
        # Long runs of @ that make a careless pattern retry at every @
        "a@" * 40000 + " x",
        "<" + "a@" * 40000,
        "é" + "a@" * 40000,
    ),
)
def test_plugin_email_long_from_is_fast(sender):
    """Checking a very long from= value takes moments, never seconds."""
    url = "mailtos://user:pass@gmail.com"

    # Load the plugins first so only the from= check itself is timed
    assert Apprise.instantiate(url)

    started = time.monotonic()
    Apprise.instantiate(
        "{}?from={}".format(url, email.NotifyEmail.quote(sender, safe=""))
    )

    # This takes well under a second; a slow pattern needs over ten
    assert time.monotonic() - started < 3.0


@pytest.mark.parametrize("sender", ("Rene", "Ops @ Home"))
def test_plugin_email_from_name_only(sender):
    """A from= display name keeps the login address as the sender."""
    url = "mailtos://user:pass@gmail.com?from={}".format(
        email.NotifyEmail.quote(sender, safe="")
    )
    obj = Apprise.instantiate(url, suppress_exceptions=False)
    assert tuple(obj.from_addr) == (sender, "user@gmail.com")


@pytest.mark.parametrize(
    "url, from_addr",
    (
        # a name on its own
        (
            "mailtos://user:pass@nuxref.com?name=Jason",
            ("Jason", "user@nuxref.com"),
        ),
        # a name and address together
        (
            "mailtos://user:pass@nuxref.com?name=Jason<jason@gmail.com>",
            ("Jason", "jason@gmail.com"),
        ),
        # a name alongside a from= address
        (
            "mailtos://user:pass@nuxref.com?from=jason@gmail.com&name=Jason",
            ("Jason", "jason@gmail.com"),
        ),
        # a whole sender in name= is used in place of from=
        (
            "mailtos://user:pass@nuxref.com"
            "?from=jack@gmail.com&name=Jason<jason@gmail.com>",
            ("Jason", "jason@gmail.com"),
        ),
        # a name replaces the one from= holds, keeping its address
        (
            "mailtos://user:pass@nuxref.com"
            "?from=Jason<jason@gmail.com>&name=Other",
            ("Other", "jason@gmail.com"),
        ),
        # neither one is an address, so the login address sends
        (
            "mailtos://user:pass@nuxref.com?from=Joe&name=Bob",
            ("Bob <Joe>", "user@nuxref.com"),
        ),
    ),
)
def test_plugin_email_name_is_deprecated(url, from_addr):
    """name= still works, logs a deprecation notice and comes back as from=."""
    with mock.patch.object(email.base.logger, "deprecate") as deprecate:
        obj = Apprise.instantiate(url, suppress_exceptions=False)
    assert deprecate.call_count == 1
    assert "name=" in deprecate.call_args[0][0]
    assert tuple(obj.from_addr) == from_addr

    # url() only ever writes from=, which reads back the same way
    out = obj.url(privacy=False)
    assert "name=" not in out
    assert "from=" in out
    with mock.patch.object(email.base.logger, "deprecate") as deprecate:
        again = Apprise.instantiate(out, suppress_exceptions=False)
    assert deprecate.call_count == 0
    assert tuple(again.from_addr) == from_addr


@pytest.mark.parametrize(
    "entry, from_addr",
    (
        ("name: Ops Team", ("Ops Team", "user@example.com")),
        (
            "name: Ops Team\n      from: alerts@example.com",
            ("Ops Team", "alerts@example.com"),
        ),
        # YAML reads this as a number
        ("name: 2024", ("2024", "user@example.com")),
    ),
)
def test_plugin_email_yaml_name_is_deprecated(entry, from_addr):
    """A YAML name: still works and logs a deprecation notice."""
    content = (
        "urls:\n  - mailtos://user:pass@example.com:\n    - " + entry + "\n"
    )
    with mock.patch.object(email.base.logger, "deprecate") as deprecate:
        result, _ = ConfigBase.config_parse(content, asset=AppriseAsset())
    assert deprecate.call_count == 1
    assert len(result) == 1
    assert tuple(result[0].from_addr) == from_addr
    assert "name=" not in result[0].url(privacy=False)


@pytest.mark.parametrize(
    "sender, from_addr",
    (
        # commas inside a name are part of the name
        ("Chris Caron,John Smith", ("Chris Caron,John Smith", "user@a.ca")),
        (
            "Chris Caron, John Smith <me@b.ca>",
            ("Chris Caron, John Smith", "me@b.ca"),
        ),
        # a comma between the name and address only separates them
        ("Chris Caron, me@b.ca", ("Chris Caron", "me@b.ca")),
        # commas at either end are ignored
        ("Chris <me@b.ca>, ", ("Chris", "me@b.ca")),
        # unless it is inside of the quotes around the name
        ('"ACME," <me@b.ca>', ("ACME,", "me@b.ca")),
        ('"ACME," <user@a.ca>', ("ACME,", "user@a.ca")),
        ("me@b.ca,", (False, "me@b.ca")),
        (",Chris Caron,", ("Chris Caron", "user@a.ca")),
        ("Chris <me@b.ca>,\x0b", ("Chris", "me@b.ca")),
        # a plus sign is part of what was typed and is kept
        ("+1 Ops Desk", ("+1 Ops Desk", "user@a.ca")),
        # nothing left but commas keeps the default sender
        (",", ("Apprise", "user@a.ca")),
    ),
)
def test_plugin_email_from_commas(sender, from_addr):
    """A comma in from= only matters when a second sender follows it."""
    obj = Apprise.instantiate(
        "mailtos://user:pass@a.ca?from="
        + email.NotifyEmail.quote(sender, safe=""),
        suppress_exceptions=False,
    )
    assert tuple(obj.from_addr) == from_addr

    # url() writes a from= that reads back the same way
    again = Apprise.instantiate(obj.url(privacy=False))
    assert tuple(again.from_addr) == from_addr


def test_plugin_email_invalid_recipients_kept():
    """Recipients that are all invalid never turn into the sender."""
    # No recipients given: mail goes to the sender's own address
    obj = email.NotifyEmail(host="a.ca", user="user", password="pass")
    assert obj.targets == [(False, "user@a.ca")]
    again = Apprise.instantiate(obj.url(privacy=False))
    assert again.targets == [(False, "user@a.ca")]

    # Recipients given, but none valid: there is nobody to send to, and
    # url() keeps it that way
    obj = email.NotifyEmail(
        host="a.ca", user="user", password="pass", targets=["not-an-email"]
    )
    assert obj.targets == []
    assert obj.invalid_targets == ["not-an-email"]
    again = Apprise.instantiate(obj.url(privacy=False))
    assert again.targets == []
    assert again.invalid_targets == ["not-an-email"]


@pytest.mark.parametrize(
    "display", ("Doe, Jane", "Ops @ Home", "Semi; Colon", "Plain Name")
)
def test_plugin_email_target_names_round_trip(display):
    """url() writes a recipient name so it reads back whole."""
    obj = email.NotifyEmail(
        host="a.ca",
        user="user",
        password="pass",
        targets=[f'"{display}" <jane@b.ca>', "bob@b.ca"],
    )
    assert obj.targets == [(display, "jane@b.ca"), (False, "bob@b.ca")]

    again = Apprise.instantiate(obj.url(privacy=False))
    assert again.targets == obj.targets


@pytest.mark.parametrize(
    "target, written",
    (
        # the sender's own address with no name is left out of the URL
        ("user@a.ca", False),
        # given a name, it is written so the name comes back
        ('"Doe, Jane" <user@a.ca>', True),
        ("Jane <user@a.ca>", True),
    ),
)
def test_plugin_email_named_self_recipient_kept(target, written):
    """A name given to the sender's own address survives url()."""
    obj = email.NotifyEmail(
        host="a.ca", user="user", password="pass", targets=[target]
    )
    url = obj.url(privacy=False)
    assert ("user@a.ca" in url.split("?")[0]) is written

    again = Apprise.instantiate(url)
    assert again.targets == obj.targets


@pytest.mark.parametrize(
    "sender",
    (
        "me@b.ca,you@b.ca",
        "Chris Caron, John Smith <me@b.ca>,you@b.ca",
        "Chris <me@b.ca>, John",
        "me@b.ca, you@b.ca",
        "me@b.ca; you@b.ca",
        "me@b.ca, John you@b.ca",
        "o'brien@b.ca, you@b.ca",
        "o'brien@b.ca,you@b.ca",
        "'me@b.ca', 'you@b.ca'",
        "'me@b.ca','you@b.ca'",
        '"me@b.ca", "you@b.ca"',
        "<me@b.ca>, <you@b.ca>",
        "me@b.ca you@b.ca",
        "'me@b.ca' 'you@b.ca'",
        "me@b.ca\nyou@b.ca",
        "me@b.ca, Pat <you@b.ca>",
        "me@b.ca Pat <you@b.ca>",
        "me@b.ca\n<you@b.ca>",
        "'me@b.ca', 'Pat' <you@b.ca>",
        # Only double quotes keep a comma inside of the name
        "'me@b.ca, Team' <you@b.ca>",
        "me@b.ca,tag+you@b.ca",
        "me@localhost, you@localhost",
    ),
)
def test_plugin_email_from_one_sender_only(sender):
    """from= with more than one sender is refused."""
    with pytest.raises(AppriseImproperlyConfigured):
        email.NotifyEmail(
            host="a.ca", user="user", password="pass", from_addr=sender
        )


@pytest.mark.parametrize(
    "sender, name",
    (
        ("me@b.ca <you@b.ca>", "me@b.ca"),
        ("me@b.ca: you@b.ca", "me@b.ca"),
        # Double quotes keep a comma inside of the name
        ('"me@b.ca, Team" <you@b.ca>', "me@b.ca, Team"),
    ),
)
def test_plugin_email_from_named_by_address(sender, name):
    """A sender may use an address in its name."""
    obj = email.NotifyEmail(
        host="a.ca", user="user", password="pass", from_addr=sender
    )
    again = Apprise.instantiate(obj.url(privacy=False))
    for entry in (obj, again):
        assert entry.from_addr == (name, "you@b.ca")


def test_plugin_email_apostrophe_round_trip():
    """Addresses holding an apostrophe survive url()."""
    address = "o'brien@b.ca"
    obj = email.NotifyEmail(
        host="a.ca",
        user="user",
        password="pass",
        from_addr=f"Pat O'Brien <{address}>",
        targets=["'jane@b.ca", f"James' Phone <{address}>"],
        cc=address,
        bcc=address,
        reply_to=address,
    )

    again = Apprise.instantiate(obj.url(privacy=False))
    for entry in (obj, again):
        assert entry.from_addr == ("Pat O'Brien", address)
        assert entry.targets == [
            (False, "'jane@b.ca"),
            ("James' Phone", address),
        ]
        assert entry.cc == entry.bcc == entry.reply_to == {address}


@pytest.mark.parametrize("separator", (";", "%3B", ";%20", ",", "%2C%20"))
def test_plugin_email_recipient_separators(separator):
    """A comma or a semicolon divides recipients in a URL."""
    entry = f"me@b.ca{separator}Pat%20<you@b.ca>"
    expected = [(False, "me@b.ca"), ("Pat", "you@b.ca")]

    # As the target of the URL
    obj = Apprise.instantiate(f"mailtos://user:pass@a.ca/{entry}")
    assert obj.targets == expected

    # As an option
    obj = Apprise.instantiate(
        f"mailtos://user:pass@a.ca?to={entry}&cc={entry}"
        f"&bcc={entry}&reply={entry}"
    )
    again = Apprise.instantiate(obj.url(privacy=False))
    for result in (obj, again):
        assert result.targets == expected
        assert result.cc == {"me@b.ca", "you@b.ca"}
        assert result.bcc == result.reply_to == result.cc


@pytest.mark.parametrize(
    "sender, expected",
    (
        ("me@b.ca;", (False, "me@b.ca")),
        ("Pat <me@b.ca>;", ("Pat", "me@b.ca")),
        ("Pat; me@b.ca", ("Pat", "me@b.ca")),
    ),
)
def test_plugin_email_from_semicolon(sender, expected):
    """A semicolon around a sender is treated the same as a comma."""
    obj = email.NotifyEmail(
        host="a.ca", user="user", password="pass", from_addr=sender
    )
    assert obj.from_addr == expected


@mock.patch("smtplib.SMTP")
def test_plugin_email_tag_delivered(mock_smtp):
    """Mail is sent to the address with its tags in place."""
    # An empty reply means the server accepted every recipient
    sendmail = mock_smtp.return_value.sendmail
    sendmail.return_value = {}

    address = "user+a+b@gmail.com"
    obj = Apprise.instantiate(f"mailtos://user:pass@a.ca?to={address}")
    again = Apprise.instantiate(obj.url(privacy=False))
    for result in (obj, again):
        assert result.notify("body")
        assert sendmail.call_args[0][1] == [address]


@pytest.mark.parametrize("name", ("C@k3MiX", "me@b.ca", "Chris C"))
@pytest.mark.parametrize("style", ("{} <you@b.ca>", "{}: you@b.ca"))
def test_plugin_email_recipient_name_with_at(name, style):
    """A recipient's name may hold an @ and is never sent to."""
    obj = Apprise.instantiate(
        "mailtos://user:pass@a.ca?to={}".format(
            email.NotifyEmail.quote(style.format(name), safe="")
        )
    )
    again = Apprise.instantiate(obj.url(privacy=False))
    for result in (obj, again):
        assert result.targets == [(name, "you@b.ca")]
        assert result.invalid_targets == []


@pytest.mark.parametrize("value", (";;a@b.ca", "a@b.ca;;", ";%20;a@b.ca"))
def test_plugin_email_repeated_semicolons(value):
    """Extra semicolons never turn a recipient into the sender."""
    obj = Apprise.instantiate(f"mailtos://user:pass@a.ca?to={value}")
    assert obj.targets == [(False, "a@b.ca")]


@pytest.mark.parametrize(
    "address",
    (
        "<you@test.exämple>",
        "<bad>",
        "<>",
        "<@b.ca>",
        "<bad",
        ": bad",
        ": @b.ca",
        ": you@",
        "?cc=you@b.ca",
    ),
)
def test_plugin_email_unusable_address_beside_name(address):
    """An unusable address never sends to the name in front of it."""
    entry = f"me@b.ca{address}"
    obj = Apprise.instantiate(
        "mailtos://user:pass@a.ca?to={}".format(
            email.NotifyEmail.quote(entry, safe="")
        )
    )
    again = Apprise.instantiate(obj.url(privacy=False))
    for result in (obj, again):
        assert result.targets == []
        assert result.invalid_targets == [entry]


def test_plugin_email_shortened_recipient_refused():
    """A recipient that can't be used is never sent to a shorter one."""
    bad = "o'brien@test.exämple"
    obj = email.NotifyEmail(
        host="a.ca", user="user", password="pass", targets=[bad]
    )

    again = Apprise.instantiate(obj.url(privacy=False))
    for entry in (obj, again):
        # Nobody is left to notify, and the sender is not used instead
        assert entry.targets == []
        assert entry.invalid_targets == [bad]


def test_plugin_email_non_ascii_tag_refused():
    """A non-ASCII label (café+owner@) is no usable address."""
    # As the sender it is refused, rather than sent from the login
    with pytest.raises(AppriseImproperlyConfigured):
        email.NotifyEmail(
            host="a.ca",
            user="user",
            password="pass",
            from_addr="café+owner@b.ca",
        )

    # As a recipient it is dropped, while an ASCII label is kept
    obj = email.NotifyEmail(
        host="a.ca",
        user="user",
        password="pass",
        targets=["café+owner@b.ca", "tag+owner@b.ca"],
    )
    assert obj.targets == [(False, "tag+owner@b.ca")]


@pytest.mark.parametrize(
    "query, sender",
    (
        ("name=Operations", "Operations"),
        ("from=ops@b.ca&name=Operations", "Operations <ops@b.ca>"),
    ),
)
def test_plugin_email_name_kept_by_parse_fields(query, sender):
    """parse_fields() keeps the sender a deprecated name= gives."""
    from apprise.fields import parse_fields

    fields = parse_fields("mailtos://user:pass@a.ca?" + query)
    assert fields["from"] == sender
    assert "name" not in fields


def test_plugin_email_name_not_in_fields():
    """name is not offered as an email option."""
    assert "name" not in email.NotifyEmail.template_args
    assert "name" not in email.NotifyEmail.template_tokens


@pytest.mark.parametrize(
    "query",
    (
        "name=Jason<jason@gmail.com>",
        "from=jason@gmail.com&name=Jason",
        "from=jack@gmail.com&name=Jason<jason@gmail.com>",
    ),
)
def test_plugin_email_name_and_from_url(query):
    """from=Name <address> is what a name= URL turns into."""
    obj = Apprise.instantiate(
        "mailtos://user:pass@nuxref.com?" + query,
        suppress_exceptions=False,
    )
    assert "from=Jason%20%3Cjason%40gmail.com%3E" in obj.url(privacy=False)


def test_plugin_email_from_needs_no_notice():
    """from= on its own logs no deprecation notice."""
    with mock.patch.object(email.base.logger, "deprecate") as deprecate:
        Apprise.instantiate(
            "mailtos://user:pass@nuxref.com?from=Jason<jason@gmail.com>",
            suppress_exceptions=False,
        )
    assert deprecate.call_count == 0


@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_url_parsing(mock_smtp, mock_smtp_ssl):
    """NotifyEmail() Test email url parsing."""

    response = mock.Mock()
    # An empty refusal map means SMTP accepted every recipient.
    response.sendmail.return_value = {}
    mock_smtp_ssl.return_value = response
    mock_smtp.return_value = response

    # Accept a full email username and a custom template port.
    results = email.NotifyEmail.parse_url(
        "mailtos://user:pass123@hotmail.com:444"
        "?to=user2@yahoo.com&name=test%20name"
    )
    assert isinstance(results, dict)
    assert results["from_addr"] == "test name"
    assert results["user"] == "user"
    assert results["port"] == 444
    assert results["host"] == "hotmail.com"
    assert results["password"] == "pass123"
    assert "user2@yahoo.com" in results["targets"]

    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1
    # Store our Sent Arguments
    # Syntax is:
    #  sendmail(from_addr, to_addrs, msg, mail_options=(), rcpt_options=())
    #             [0]        [1]     [2]
    from_ = response.sendmail.call_args[0][0]
    to = response.sendmail.call_args[0][1]
    msg = response.sendmail.call_args[0][2]
    assert from_ == "user@hotmail.com"
    assert isinstance(to, list)
    assert len(to) == 1
    assert to[0] == "user2@yahoo.com"
    assert msg.split("\n")[-3] == "test"

    # Our URL port was over-ridden (on template) to use 444
    # We can verify that this was correctly saved
    assert obj.url().startswith(
        "mailtos://user:pass123@hotmail.com:444/user2@yahoo.com/"
    )
    assert "mode=starttls" in obj.url()
    assert "smtp=smtp-mail.outlook.com" in obj.url()

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    # The below switches the `name` with the `to` to verify the results
    # are the same; it also verfies that the mode gets changed to SSL
    # instead of STARTTLS
    results = email.NotifyEmail.parse_url(
        "mailtos://user:pass123@hotmail.com?smtp=override.com"
        "&name=test%20name&to=user2@yahoo.com&mode=ssl"
    )
    assert isinstance(results, dict)
    assert results["from_addr"] == "test name"
    assert results["user"] == "user"
    assert results["host"] == "hotmail.com"
    assert results["password"] == "pass123"
    assert "user2@yahoo.com" in results["targets"]
    assert results["secure_mode"] == "ssl"
    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 1
    assert response.starttls.call_count == 0
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1
    # Store our Sent Arguments
    # Syntax is:
    #  sendmail(from_addr, to_addrs, msg, mail_options=(), rcpt_options=())
    #             [0]        [1]     [2]
    from_ = response.sendmail.call_args[0][0]
    to = response.sendmail.call_args[0][1]
    msg = response.sendmail.call_args[0][2]
    assert from_ == "user@hotmail.com"
    assert isinstance(to, list)
    assert len(to) == 1
    assert to[0] == "user2@yahoo.com"
    assert msg.split("\n")[-3] == "test"

    user, pw = response.login.call_args[0]
    # the SMTP Server was ovr
    assert pw == "pass123"
    assert user == "user"

    assert obj.url().startswith(
        "mailtos://user:pass123@hotmail.com/user2@yahoo.com/"
    )
    # Confirm the template override.
    assert "mode=ssl" in obj.url()
    assert "smtp=override.com" in obj.url()
    # No reply address specified
    assert "reply=" not in obj.url()

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    #
    # Test outlook/hotmail lookups
    #
    results = email.NotifyEmail.parse_url("mailtos://user:pass123@hotmail.com")
    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)
    assert obj.smtp_host == "smtp-mail.outlook.com"
    # No entries in the reply_to
    assert not obj.reply_to

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1

    user, pw = response.login.call_args[0]
    assert pw == "pass123"
    assert user == "user@hotmail.com"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    results = email.NotifyEmail.parse_url("mailtos://user:pass123@outlook.com")
    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)
    assert obj.smtp_host == "smtp.outlook.com"
    # No entries in the reply_to
    assert not obj.reply_to

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1

    user, pw = response.login.call_args[0]
    assert pw == "pass123"
    assert user == "user@outlook.com"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    results = email.NotifyEmail.parse_url(
        "mailtos://user:pass123@outlook.com.au"
    )
    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)
    assert obj.smtp_host == "smtp.outlook.com"
    # No entries in the reply_to
    assert not obj.reply_to

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1

    user, pw = response.login.call_args[0]
    assert pw == "pass123"
    assert user == "user@outlook.com.au"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    # Consisitency Checks
    results = email.NotifyEmail.parse_url(
        "mailtos://outlook.com?smtp=smtp.outlook.com"
        "&user=user@outlook.com&pass=app.pw"
    )
    obj1 = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj1, email.NotifyEmail)
    assert obj1.smtp_host == "smtp.outlook.com"
    assert obj1.user == "user@outlook.com"
    assert obj1.password == "app.pw"
    assert obj1.secure_mode == "starttls"
    assert obj1.port == 587

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 0
    assert bool(obj1.notify("test")) is True
    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1

    user, pw = response.login.call_args[0]
    assert pw == "app.pw"
    assert user == "user@outlook.com"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    results = email.NotifyEmail.parse_url("mailtos://user:app.pw@outlook.com")
    obj2 = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj2, email.NotifyEmail)
    assert obj2.smtp_host == obj1.smtp_host
    assert obj2.user == obj1.user
    assert obj2.password == obj1.password
    assert obj2.secure_mode == obj1.secure_mode
    assert obj2.port == obj1.port

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 0
    assert bool(obj2.notify("test")) is True
    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1

    user, pw = response.login.call_args[0]
    assert pw == "app.pw"
    assert user == "user@outlook.com"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    results = email.NotifyEmail.parse_url("mailto://user:pass@comcast.net")
    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)
    assert obj.smtp_host == "smtp.comcast.net"
    assert obj.user == "user@comcast.net"
    assert obj.password == "pass"
    assert obj.secure_mode == "ssl"
    assert obj.port == 465

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 1
    assert response.starttls.call_count == 0
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1

    user, pw = response.login.call_args[0]
    assert pw == "pass"
    assert user == "user@comcast.net"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    results = email.NotifyEmail.parse_url("mailtos://user:pass123@live.com")
    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)
    # No entries in the reply_to
    assert not obj.reply_to

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1

    user, pw = response.login.call_args[0]
    assert pw == "pass123"
    assert user == "user@live.com"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    results = email.NotifyEmail.parse_url("mailtos://user:pass123@hotmail.com")
    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)
    # No entries in the reply_to
    assert not obj.reply_to

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1

    user, pw = response.login.call_args[0]
    assert pw == "pass123"
    assert user == "user@hotmail.com"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    #
    # Test Port Over-Riding
    #
    results = email.NotifyEmail.parse_url(
        "mailtos://abc:password@xyz.cn:465?smtp=smtp.exmail.qq.com&mode=ssl"
    )
    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)

    # Verify our over-rides are in place
    assert obj.smtp_host == "smtp.exmail.qq.com"
    assert obj.port == 465
    assert obj.from_addr[0] == obj.app_id
    assert obj.from_addr[1] == "abc@xyz.cn"
    assert obj.secure_mode == "ssl"
    # No entries in the reply_to
    assert not obj.reply_to

    # No from= used in the above
    assert re.match(r".*from=.*", obj.url()) is None
    # No Our secure connection is SSL
    assert re.match(r".*mode=ssl.*", obj.url()) is not None
    # No smtp= as the SMTP server is the same as the hostname in this case
    assert re.match(r".*smtp=smtp.exmail.qq.com.*", obj.url()) is not None
    # URL is assembled based on provided user (:465 is dropped because it
    # is a default port when using xyz.cn)
    assert (
        re.match(r"^mailtos://abc:password@xyz.cn/.*", obj.url()) is not None
    )

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 1
    assert response.starttls.call_count == 0
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1

    user, pw = response.login.call_args[0]
    assert pw == "password"
    assert user == "abc"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    results = email.NotifyEmail.parse_url(
        "mailtos://abc:password@xyz.cn?"
        "smtp=smtp.exmail.qq.com&mode=ssl&port=465"
    )
    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)

    # Verify our over-rides are in place
    assert obj.smtp_host == "smtp.exmail.qq.com"
    assert obj.port == 465
    assert obj.from_addr[0] == obj.app_id
    assert obj.from_addr[1] == "abc@xyz.cn"
    assert obj.secure_mode == "ssl"
    # No entries in the reply_to
    assert not obj.reply_to

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 1
    assert response.starttls.call_count == 0
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1

    user, pw = response.login.call_args[0]
    assert pw == "password"
    assert user == "abc"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    #
    # Test Reply-To Email
    #
    results = email.NotifyEmail.parse_url(
        "mailtos://user:pass@example.com?reply=noreply@example.com"
    )
    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)
    # Verify our over-rides are in place
    assert obj.smtp_host == "example.com"
    assert obj.from_addr[0] == obj.app_id
    assert obj.from_addr[1] == "user@example.com"
    assert obj.secure_mode == "starttls"
    assert obj.url().startswith("mailtos://user:pass@example.com")
    # Confirm the template override.
    assert "reply=noreply%40example.com" in obj.url()

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1

    user, pw = response.login.call_args[0]
    assert pw == "pass"
    assert user == "user"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    #
    # Test Reply-To Email with Name Inline
    #
    results = email.NotifyEmail.parse_url(
        "mailtos://user:pass@example.com?reply=Chris<noreply@example.ca>"
    )
    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)
    # Verify our over-rides are in place
    assert obj.smtp_host == "example.com"
    assert obj.from_addr[0] == obj.app_id
    assert obj.from_addr[1] == "user@example.com"
    assert obj.secure_mode == "starttls"
    assert obj.url().startswith("mailtos://user:pass@example.com")
    # Confirm the template override.
    assert "reply=Chris%20%3Cnoreply%40example.ca%3E" in obj.url()

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1

    user, pw = response.login.call_args[0]
    assert pw == "pass"
    assert user == "user"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    # Fast Mail Handling

    # Accept a full email username and a custom template port.
    results = email.NotifyEmail.parse_url(
        "mailto://fastmail.com/?to=hello@concordium-explorer.nl"
        "&user=joe@mydomain.nl&pass=abc123"
        "&from=Concordium Explorer Bot<bot@concordium-explorer.nl>"
    )
    assert isinstance(results, dict)
    assert (
        results["from_addr"]
        == "Concordium Explorer Bot<bot@concordium-explorer.nl>"
    )
    assert results["user"] == "joe@mydomain.nl"
    assert results["port"] is None
    assert results["host"] == "fastmail.com"
    assert results["password"] == "abc123"
    assert "hello@concordium-explorer.nl" in results["targets"]

    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 1
    assert response.starttls.call_count == 0
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1
    # Store our Sent Arguments
    # Syntax is:
    #  sendmail(from_addr, to_addrs, msg, mail_options=(), rcpt_options=())
    #             [0]        [1]     [2]
    from_ = response.sendmail.call_args[0][0]
    to = response.sendmail.call_args[0][1]
    msg = response.sendmail.call_args[0][2]
    assert from_ == "bot@concordium-explorer.nl"
    assert isinstance(to, list)
    assert len(to) == 1
    assert to[0] == "hello@concordium-explorer.nl"
    assert msg.split("\n")[-3] == "test"

    user, pw = response.login.call_args[0]
    assert pw == "abc123"
    assert user == "joe@mydomain.nl"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    # Omitting to= sends to the authenticated account itself:
    #  mailto://fastmail.com?user=username@customdomain.com \
    #          &to=username@customdomain.com&pass=password123
    #  mailto://fastmail.com?user=username@customdomain.com&pass=password123
    # See https://github.com/caronc/apprise/issues/1040
    results = email.NotifyEmail.parse_url(
        "mailto://fastmail.com?user=username@customdomain.com&pass=password123"
    )
    assert isinstance(results, dict)
    assert results["user"] == "username@customdomain.com"
    assert results["from_addr"] == ""
    assert results["port"] is None
    assert results["host"] == "fastmail.com"
    assert results["password"] == "password123"
    assert results["smtp_host"] == ""

    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)
    # During instantiation, our variables get detected
    assert obj.smtp_host == "smtp.fastmail.com"
    assert obj.from_addr == ["Apprise", "username@customdomain.com"]
    assert obj.host == "customdomain.com"
    # detected from
    assert (False, "username@customdomain.com") in obj.targets

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 1
    assert response.starttls.call_count == 0
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1
    # Store our Sent Arguments
    # Syntax is:
    #  sendmail(from_addr, to_addrs, msg, mail_options=(), rcpt_options=())
    #             [0]        [1]     [2]
    from_ = response.sendmail.call_args[0][0]
    to = response.sendmail.call_args[0][1]
    msg = response.sendmail.call_args[0][2]
    assert from_ == "username@customdomain.com"
    assert isinstance(to, list)
    assert len(to) == 1
    assert to[0] == "username@customdomain.com"
    assert msg.split("\n")[-3] == "test"

    user, pw = response.login.call_args[0]
    assert pw == "password123"
    assert user == "username@customdomain.com"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    # Confirm that From= can be overridden.
    # with these custom URLs as well and not require a full email
    results = email.NotifyEmail.parse_url(
        "mailto://fastmail.com?user=username@customdomain.com"
        "&pass=password123&from=Custom"
    )
    assert isinstance(results, dict)
    assert results["user"] == "username@customdomain.com"
    assert results["from_addr"] == "Custom"
    assert results["port"] is None
    assert results["host"] == "fastmail.com"
    assert results["password"] == "password123"
    assert results["smtp_host"] == ""

    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)
    # During instantiation, our variables get detected
    assert obj.smtp_host == "smtp.fastmail.com"
    assert obj.from_addr == ["Custom", "username@customdomain.com"]
    assert obj.host == "customdomain.com"
    # detected from
    assert (False, "username@customdomain.com") in obj.targets

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 1
    assert response.starttls.call_count == 0
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1
    # Store our Sent Arguments
    # Syntax is:
    #  sendmail(from_addr, to_addrs, msg, mail_options=(), rcpt_options=())
    #             [0]        [1]     [2]
    from_ = response.sendmail.call_args[0][0]
    to = response.sendmail.call_args[0][1]
    msg = response.sendmail.call_args[0][2]
    assert from_ == "username@customdomain.com"
    assert isinstance(to, list)
    assert len(to) == 1
    assert to[0] == "username@customdomain.com"
    assert msg.split("\n")[-3] == "test"

    user, pw = response.login.call_args[0]
    assert pw == "password123"
    assert user == "username@customdomain.com"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    # Issue github.com/caronc/apprise/issue/941

    # mail domain = mail-domain.com
    # host domain = domain.subdomain.com
    # PASSWORD needs to be fetched since a user= was provided
    #  - this is an edge case that is tested here
    results = email.NotifyEmail.parse_url(
        "mailtos://PASSWORD@domain.subdomain.com:587?"
        "user=admin@mail-domain.com&to=mail@mail-domain.com"
    )
    assert isinstance(results, dict)
    # From_Addr could not be detected at this stage, but will be
    # handled during instantiation
    assert results["from_addr"] == ""
    assert results["user"] == "admin@mail-domain.com"
    assert results["port"] == 587
    assert results["host"] == "domain.subdomain.com"
    assert results["password"] == "PASSWORD"
    assert "mail@mail-domain.com" in results["targets"]

    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)

    # Not that our from_address takes on 'admin@domain.subdomain.com'
    assert obj.from_addr == ["Apprise", "admin@domain.subdomain.com"]

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 1
    assert response.starttls.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1
    # Store our Sent Arguments
    # Syntax is:
    #  sendmail(from_addr, to_addrs, msg, mail_options=(), rcpt_options=())
    #             [0]        [1]     [2]
    from_ = response.sendmail.call_args[0][0]
    to = response.sendmail.call_args[0][1]
    msg = response.sendmail.call_args[0][2]
    assert from_ == "admin@domain.subdomain.com"
    assert isinstance(to, list)
    assert len(to) == 1
    assert to[0] == "mail@mail-domain.com"
    assert msg.split("\n")[-3] == "test"

    user, pw = response.login.call_args[0]
    assert user == "admin@mail-domain.com"
    assert pw == "PASSWORD"


@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_plus_in_toemail(mock_smtp, mock_smtp_ssl):
    """NotifyEmail() support + in To Email address."""

    response = mock.Mock()
    # An empty refusal map means SMTP accepted every recipient.
    response.sendmail.return_value = {}
    mock_smtp_ssl.return_value = response
    mock_smtp.return_value = response

    # We want to test the case where a + is found in the To address; we want to
    # ensure that it is supported
    results = email.NotifyEmail.parse_url(
        "mailtos://user:pass123@gmail.com"
        "?to=Plus Support<test+notification@gmail.com>"
    )
    assert isinstance(results, dict)
    assert results["user"] == "user"
    assert results["host"] == "gmail.com"
    assert results["password"] == "pass123"
    assert results["port"] is None
    assert "Plus Support<test+notification@gmail.com>" in results["targets"]

    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)

    assert len(obj.targets) == 1
    assert ("Plus Support", "test+notification@gmail.com") in obj.targets
    assert obj.smtp_host == "smtp.gmail.com"
    assert obj.from_addr == ["Apprise", "user@gmail.com"]
    assert obj.host == "gmail.com"

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1
    # Store our Sent Arguments
    # Syntax is:
    #  sendmail(from_addr, to_addrs, msg, mail_options=(), rcpt_options=())
    #             [0]        [1]     [2]
    from_ = response.sendmail.call_args[0][0]
    to = response.sendmail.call_args[0][1]
    msg = response.sendmail.call_args[0][2]
    assert from_ == "user@gmail.com"
    assert isinstance(to, list)
    assert len(to) == 1
    assert to[0] == "test+notification@gmail.com"
    assert msg.split("\n")[-3] == "test"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    #
    # Perform the same test where the To field jsut contains the + in the
    # address
    #
    results = email.NotifyEmail.parse_url(
        "mailtos://user:pass123@gmail.com?to=test+notification@gmail.com"
    )
    assert isinstance(results, dict)
    assert results["user"] == "user"
    assert results["host"] == "gmail.com"
    assert results["password"] == "pass123"
    assert results["port"] is None
    assert "test+notification@gmail.com" in results["targets"]

    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)

    assert len(obj.targets) == 1
    assert (False, "test+notification@gmail.com") in obj.targets

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1
    # Store our Sent Arguments
    # Syntax is:
    #  sendmail(from_addr, to_addrs, msg, mail_options=(), rcpt_options=())
    #             [0]        [1]     [2]
    from_ = response.sendmail.call_args[0][0]
    to = response.sendmail.call_args[0][1]
    msg = response.sendmail.call_args[0][2]
    assert from_ == "user@gmail.com"
    assert isinstance(to, list)
    assert len(to) == 1
    assert to[0] == "test+notification@gmail.com"
    assert msg.split("\n")[-3] == "test"

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    #
    # Perform the same test where the To field is in the URL itself
    #
    results = email.NotifyEmail.parse_url(
        "mailtos://user:pass123@gmail.com/test+notification@gmail.com"
    )
    assert isinstance(results, dict)
    assert results["user"] == "user"
    assert results["host"] == "gmail.com"
    assert results["password"] == "pass123"
    assert results["port"] is None
    assert "test+notification@gmail.com" in results["targets"]

    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)

    assert len(obj.targets) == 1
    assert (False, "test+notification@gmail.com") in obj.targets

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert bool(obj.notify("test")) is True
    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1
    # Store our Sent Arguments
    # Syntax is:
    #  sendmail(from_addr, to_addrs, msg, mail_options=(), rcpt_options=())
    #             [0]        [1]     [2]
    from_ = response.sendmail.call_args[0][0]
    to = response.sendmail.call_args[0][1]
    msg = response.sendmail.call_args[0][2]
    assert from_ == "user@gmail.com"
    assert isinstance(to, list)
    assert len(to) == 1
    assert to[0] == "test+notification@gmail.com"
    assert msg.split("\n")[-3] == "test"


@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_formatting_990(mock_smtp, mock_smtp_ssl):
    """
    NotifyEmail() GitHub Issue 990
    https://github.com/caronc/apprise/issues/990
    Email formatting not working correctly

    """

    response = mock.Mock()
    # An empty refusal map means SMTP accepted every recipient.
    response.sendmail.return_value = {}
    mock_smtp_ssl.return_value = response
    mock_smtp.return_value = response

    results = email.NotifyEmail.parse_url(
        "mailtos://mydomain.com?smtp=mail.local.mydomain.com"
        "&user=noreply@mydomain.com&pass=mypassword"
        "&from=noreply@mydomain.com&to=me@mydomain.com&mode=ssl&port=465"
    )

    assert isinstance(results, dict)
    assert results["user"] == "noreply@mydomain.com"
    assert results["host"] == "mydomain.com"
    assert results["smtp_host"] == "mail.local.mydomain.com"
    assert results["password"] == "mypassword"
    assert results["secure_mode"] == "ssl"
    assert results["port"] == "465"
    assert "me@mydomain.com" in results["targets"]

    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)

    assert len(obj.targets) == 1
    assert (False, "me@mydomain.com") in obj.targets


def test_plugin_email_variables_1087():
    """
    NotifyEmail() GitHub Issue 1087
    https://github.com/caronc/apprise/issues/1087
    Email variables reported not working correctly

    """

    # Valid Configuration
    result, _ = ConfigBase.config_parse(
        cleandoc("""
    #
    # Test Email Parsing
    #
    urls:
      - mailtos://alt.lan/:
        - user: testuser@alt.lan
          pass: xxxxXXXxxx
          smtp: smtp.alt.lan
          to: alteriks@alt.lan
    """),
        asset=AppriseAsset(),
    )

    assert isinstance(result, list)
    assert len(result) == 1

    email_ = result[0]
    assert email_.from_addr == ["Apprise", "testuser@alt.lan"]
    assert email_.user == "testuser@alt.lan"
    assert email_.smtp_host == "smtp.alt.lan"
    assert email_.targets == [(False, "alteriks@alt.lan")]
    assert email_.password == "xxxxXXXxxx"

    # Valid Configuration
    result, _ = ConfigBase.config_parse(
        cleandoc("""
    #
    # YAML tokens override query-string values.
    #
    urls:
      - mailtos://alt.lan/?pass=abcd&user=joe@alt.lan:
        - user: testuser@alt.lan
          pass: xxxxXXXxxx
          smtp: smtp.alt.lan
          to: alteriks@alt.lan
    """),
        asset=AppriseAsset(),
    )

    assert isinstance(result, list)
    assert len(result) == 1

    # YAML child values override URL query values.
    email_ = result[0]
    assert email_.from_addr == ["Apprise", "testuser@alt.lan"]
    assert email_.user == "testuser@alt.lan"
    assert email_.smtp_host == "smtp.alt.lan"
    assert email_.targets == [(False, "alteriks@alt.lan")]
    assert email_.password == "xxxxXXXxxx"


@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_to_handling_1356(mock_smtp, mock_smtp_ssl):
    """
    NotifyEmail() GitHub Issue 1356
    https://github.com/caronc/apprise/issues/1356
    Email not correctly preparing the `to:`

    """

    response = mock.Mock()
    # An empty refusal map means SMTP accepted every recipient.
    response.sendmail.return_value = {}
    mock_smtp_ssl.return_value = response
    mock_smtp.return_value = response

    results = email.NotifyEmail.parse_url(
        "mailtos://smtp-relay.gmail.com?"
        "from=user@custom-domain.casa&to=alerts@anothercustomdomain.net"
    )

    assert isinstance(results, dict)
    assert results["user"] is None
    assert results["password"] is None
    assert results["host"] == "smtp-relay.gmail.com"
    assert results["port"] is None
    assert results["from_addr"] == "user@custom-domain.casa"
    assert results["smtp_host"] == ""
    assert "alerts@anothercustomdomain.net" in results["targets"]

    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)

    assert len(obj.targets) == 1
    assert (False, "alerts@anothercustomdomain.net") in obj.targets

    assert obj.smtp_host == "smtp-relay.gmail.com"
    assert obj.from_addr == (False, "user@custom-domain.casa")

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert bool(obj.notify("body", "title")) is True

    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    # No login occurs as no user/pass was provided
    assert response.login.call_count == 0
    assert response.sendmail.call_count == 1

    # Store our Sent Arguments
    # Syntax is:
    #  sendmail(from_addr, to_addrs, msg, mail_options=(), rcpt_options=())
    #             [0]        [1]     [2]
    from_ = response.sendmail.call_args[0][0]
    to = response.sendmail.call_args[0][1]
    msg = response.sendmail.call_args[0][2]
    assert from_ == "user@custom-domain.casa"
    assert isinstance(to, list)
    assert len(to) == 1
    assert to[0] == "alerts@anothercustomdomain.net"
    assert msg.split("\n")[-3] == "body"


@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_variables_1334(mock_smtp, mock_smtp_ssl):
    """
    NotifyEmail() GitHub Issue 1334
    https://github.com/caronc/apprise/issues/1334
    Localhost & Local Domain default user

    """

    response = mock.Mock()
    # An empty refusal map means SMTP accepted every recipient.
    response.sendmail.return_value = {}
    mock_smtp_ssl.return_value = response
    mock_smtp.return_value = response

    results = email.NotifyEmail.parse_url("mailto://localhost")

    assert isinstance(results, dict)
    assert results["user"] is None
    assert results["password"] is None
    assert results["host"] == "localhost"
    assert results["port"] is None
    assert results["from_addr"] == ""
    assert results["smtp_host"] == ""
    assert results["targets"] == []

    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)

    assert len(obj.targets) == 1
    assert (False, "root@localhost") in obj.targets

    assert obj.smtp_host == "localhost"
    assert obj.secure is False
    assert obj.from_addr == [False, "root@localhost"]

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert bool(obj.notify("body", "title")) is True

    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 0
    # No login occurs as no user/pass was provided
    assert response.login.call_count == 0
    assert response.sendmail.call_count == 1

    #
    # Again, but a different variation of the localhost domain
    #
    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    results = email.NotifyEmail.parse_url(
        "mailtos://user@localhost.localdomain"
    )

    assert isinstance(results, dict)
    assert results["user"] == "user"
    assert results["password"] is None
    assert results["host"] == "localhost.localdomain"
    assert results["port"] is None
    assert results["from_addr"] == ""
    assert results["smtp_host"] == ""
    assert results["targets"] == []

    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)

    assert len(obj.targets) == 1
    assert (False, "user@localhost.localdomain") in obj.targets

    assert obj.smtp_host == "localhost.localdomain"
    assert obj.secure is True
    assert obj.from_addr == ["Apprise", "user@localhost.localdomain"]

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert bool(obj.notify("body", "title")) is True

    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    # No login occurs as no user/pass was provided
    assert response.login.call_count == 0
    assert response.sendmail.call_count == 1


@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_host_detection_from_source_email(mock_smtp, mock_smtp_ssl):
    """NotifyEmail() Discord Issue reporting that the following did not work:

    mailtos://?smtp=mobile.charter.net&pass=password&user=name@spectrum.net
    """

    response = mock.Mock()
    # An empty refusal map means SMTP accepted every recipient.
    response.sendmail.return_value = {}
    mock_smtp_ssl.return_value = response
    mock_smtp.return_value = response

    results = email.NotifyEmail.parse_url(
        "mailtos://spectrum.net?smtp=mobile.charter.net"
        "&pass=password&user=name@spectrum.net"
    )

    assert isinstance(results, dict)
    assert results["user"] == "name@spectrum.net"
    assert results["host"] == "spectrum.net"
    assert results["smtp_host"] == "mobile.charter.net"
    assert results["password"] == "password"

    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail) is True

    assert len(obj.targets) == 1
    assert (False, "name@spectrum.net") in obj.targets
    assert obj.from_addr[0] == obj.app_id
    assert obj.from_addr[1] == "name@spectrum.net"
    assert obj.password == "password"
    assert obj.user == "name@spectrum.net"
    assert obj.secure is True
    assert obj.port == 587
    assert obj.smtp_host == "mobile.charter.net"

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert bool(obj.notify("body", "title")) is True

    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1
    # Store our Sent Arguments
    # Syntax is:
    #  sendmail(from_addr, to_addrs, msg, mail_options=(), rcpt_options=())
    #             [0]        [1]     [2]
    from_ = response.sendmail.call_args[0][0]
    to = response.sendmail.call_args[0][1]
    msg = response.sendmail.call_args[0][2]
    assert from_ == "name@spectrum.net"
    assert isinstance(to, list)
    assert len(to) == 1
    assert to[0] == "name@spectrum.net"
    assert msg.split("\n")[-3] == "body"

    #
    # Now let's do a shortened version of the same URL where the host isn't
    # specified but is parseable from he user login
    #
    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    results = email.NotifyEmail.parse_url(
        "mailtos://?smtp=mobile.charter.net"
        "&pass=password&user=name@spectrum.net"
    )

    assert isinstance(results, dict)
    assert results["user"] == "name@spectrum.net"
    assert results["host"] == ""  # No hostname; it is detected later.
    assert results["smtp_host"] == "mobile.charter.net"
    assert results["password"] == "password"

    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail) is True

    assert len(obj.targets) == 1
    assert (False, "name@spectrum.net") in obj.targets
    assert obj.from_addr[0] == obj.app_id
    assert obj.from_addr[1] == "name@spectrum.net"
    assert obj.password == "password"
    assert obj.user == "name@spectrum.net"
    assert obj.secure is True
    assert obj.port == 587
    assert obj.smtp_host == "mobile.charter.net"

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert bool(obj.notify("body", "title")) is True

    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1
    # Store our Sent Arguments
    # Syntax is:
    #  sendmail(from_addr, to_addrs, msg, mail_options=(), rcpt_options=())
    #             [0]        [1]     [2]
    from_ = response.sendmail.call_args[0][0]
    to = response.sendmail.call_args[0][1]
    msg = response.sendmail.call_args[0][2]
    assert from_ == "name@spectrum.net"
    assert isinstance(to, list)
    assert len(to) == 1
    assert to[0] == "name@spectrum.net"
    assert msg.split("\n")[-3] == "body"

    #
    # Now let's do a shortened version of the same URL where the host isn't
    # specified but is parseable from he user login
    #
    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    results = email.NotifyEmail.parse_url(
        "mailtos://?smtp=mobile.charter.net"
        "&pass=password&user=userid-without-domain"
    )

    assert isinstance(results, dict)
    assert results["user"] == "userid-without-domain"
    assert results["host"] == ""  # No hostname defined
    assert results["smtp_host"] == "mobile.charter.net"
    assert results["password"] == "password"

    with pytest.raises(AppriseImproperlyConfigured):
        # We will fail
        Apprise.instantiate(results, suppress_exceptions=False)

    #
    # Now support target emails in place of the hostname
    #

    mock_smtp.reset_mock()
    mock_smtp_ssl.reset_mock()
    response.reset_mock()

    results = email.NotifyEmail.parse_url(
        "mailtos://John Doe<john%40yahoo.ca>?smtp=mobile.charter.net"
        "&pass=password&user=name@spectrum.net"
    )

    assert isinstance(results, dict)
    assert results["user"] == "name@spectrum.net"
    assert results["host"] == ""  # No hostname; it is detected later.
    assert results["smtp_host"] == "mobile.charter.net"
    assert results["password"] == "password"

    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail) is True

    assert len(obj.targets) == 1
    assert ("John Doe", "john@yahoo.ca") in obj.targets
    assert obj.from_addr[0] == obj.app_id
    assert obj.from_addr[1] == "name@spectrum.net"
    assert obj.password == "password"
    assert obj.user == "name@spectrum.net"
    assert obj.secure is True
    assert obj.port == 587
    assert obj.smtp_host == "mobile.charter.net"

    assert mock_smtp.call_count == 0
    assert mock_smtp_ssl.call_count == 0
    assert bool(obj.notify("body", "title")) is True

    assert mock_smtp.call_count == 1
    assert mock_smtp_ssl.call_count == 0
    assert response.starttls.call_count == 1
    assert response.login.call_count == 1
    assert response.sendmail.call_count == 1
    # Store our Sent Arguments
    # Syntax is:
    #  sendmail(from_addr, to_addrs, msg, mail_options=(), rcpt_options=())
    #             [0]        [1]     [2]
    from_ = response.sendmail.call_args[0][0]
    to = response.sendmail.call_args[0][1]
    msg = response.sendmail.call_args[0][2]
    assert from_ == "name@spectrum.net"
    assert isinstance(to, list)
    assert len(to) == 1
    assert to[0] == "john@yahoo.ca"
    assert msg.split("\n")[-3] == "body"


@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_by_ipaddr_1113(mock_smtp, mock_smtp_ssl):
    """
    NotifyEmail() GitHub Issue 1113
    https://github.com/caronc/apprise/issues/1113
    Email with ip addresses not working

    """

    response = mock.Mock()
    # An empty refusal map means SMTP accepted every recipient.
    response.sendmail.return_value = {}
    mock_smtp_ssl.return_value = response
    mock_smtp.return_value = response

    results = email.NotifyEmail.parse_url(
        "mailto://10.0.0.195:25/?to=alerts@example.com&from=sender@example.com"
    )

    assert isinstance(results, dict)
    assert results["user"] is None
    assert results["password"] is None
    assert results["host"] == "10.0.0.195"
    assert results["from_addr"] == "sender@example.com"
    assert isinstance(results["targets"], list)
    assert len(results["targets"]) == 1
    assert results["targets"][0] == "alerts@example.com"
    assert results["port"] == 25

    email_ = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(email_, email.NotifyEmail) is True

    assert len(email_.targets) == 1
    assert (False, "alerts@example.com") in email_.targets

    assert email_.from_addr == (False, "sender@example.com")
    assert email_.user is None
    assert email_.password is None
    assert email_.smtp_host == "10.0.0.195"
    assert email_.port == 25
    assert email_.targets == [(False, "alerts@example.com")]


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_pgp(mock_smtp, mock_smtpssl, tmpdir):
    """NotifyEmail() PGP Tests."""
    # Our mock of our socket action
    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    # An empty refusal map means SMTP accepted every recipient.
    mock_socket.sendmail.return_value = {}

    # Create a mock SMTP Object
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    assert utils.pgp.PGP_SUPPORT is True
    utils.pgp.PGP_SUPPORT = False
    # Forces to run through section of code that produces a warning there is
    # no PGP
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com?pgp=encrypt")
    # No PGP Support and set enabled
    assert bool(obj.notify("test body")) is False

    # Return the PGP status for remaining checks
    utils.pgp.PGP_SUPPORT = True

    # Initialize our email (no from name)
    obj = Apprise.instantiate("mailto://user2:pass@nuxref.com?pgp=encrypt")

    # Nothing to lookup
    assert obj.pgp.public_keyfile() is None
    assert obj.pgp.public_key() is None
    assert obj.pgp.encrypt("message") is False
    # Keys cannot be generated in memory mode.
    assert obj.pgp.keygen() is False

    # The reason... no location to store data
    assert obj.store.mode == PersistentStoreMode.MEMORY

    tmpdir0 = tmpdir.mkdir("tmp00")
    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir0),
    )

    # Prepare PGP
    obj = Apprise.instantiate(
        "mailto://pgp:pass@nuxref.com?pgp=encrypt", asset=asset
    )
    assert obj.store.mode == PersistentStoreMode.FLUSH

    # Still no public key
    assert obj.pgp.public_key(autogen=False) is None
    assert obj.pgp.keygen() is True
    # Now we'll have a public key
    assert isinstance(obj.pgp.public_keyfile(), str)

    # Generate warning by second call
    assert obj.pgp.keygen() is True

    # Remove newly generated files
    os.unlink(os.path.join(obj.store.path, "pgp-pub.asc"))
    os.unlink(os.path.join(obj.store.path, "pgp-prv.asc"))
    obj = Apprise.instantiate(
        "mailto://pgp:pass@nuxref.com?pgp=encrypt", asset=asset
    )
    assert obj.store.mode == PersistentStoreMode.FLUSH
    assert obj.pgp.keygen() is True

    # Prepare PGP while providing it a key
    obj = Apprise.instantiate(
        "mailto://pgp:pass@nuxref.com?pgp=encrypt&"
        f"pgppub={obj.pgp.public_keyfile()}",
        asset=asset,
    )

    # keyfile Defined
    assert obj.pgp.pub_keyfile is not None

    # Get our key
    key = obj.pgp.public_key()

    # A replacement key cannot be generated in this case.
    # is immutable
    assert obj.pgp.keygen() is False

    # Our key is the same
    assert key is obj.pgp.public_key()

    tmpdir0 = tmpdir.mkdir("tmp00a")
    asset0 = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir0),
    )

    # Prepare Invalid PGP Key
    obj = Apprise.instantiate(
        "mailto://pgpX:pass@nuxref.com?pgp=encrypt", asset=asset0
    )

    # No keyfiles
    assert obj.pgp.pub_keyfile is None

    # Generate our keys
    assert obj.pgp.keygen() is True

    # Second call uses cache
    assert obj.pgp.keygen() is True

    # We will find our key
    key = obj.pgp.public_key()
    assert key is not None

    # Utilize force parameter
    assert obj.pgp.keygen(force=True) is True

    # Our key is new
    assert key != obj.pgp.public_key()
    assert obj.pgp.public_key() is not None

    # Prepare Invalid PGP Key
    obj = Apprise.instantiate(
        "mailto://pgp:pass@nuxref.com?pgp=encrypt&pgppub=invalid", asset=asset
    )

    # Returns false
    assert obj.pgp.pub_keyfile is False
    assert obj.pgp.public_keyfile() is False

    tmpdir2 = tmpdir.mkdir("tmp02")
    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir2),
    )
    obj = Apprise.instantiate(
        "mailto://chris:pass@nuxref.com?pgp=encrypt", asset=asset
    )

    assert obj.store.mode == PersistentStoreMode.FLUSH
    assert obj.pgp.keygen() is True

    # Second call uses cache
    assert obj.pgp.keygen() is True

    # We will find our key
    assert obj.pgp.public_key() is not None

    # Direct lookups without an address still use the sender's own key.
    tmpdir3 = tmpdir.mkdir("tmp03")
    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir3),
    )
    obj = Apprise.instantiate(
        "mailto://chris:pass@nuxref.com/user@example.com?pgp=encrypt",
        asset=asset,
    )

    assert obj.store.mode == PersistentStoreMode.FLUSH

    # We'll have a public key object to encrypt with
    assert obj.pgp.public_key() is not None

    encrypted = obj.pgp.encrypt("hello world")
    assert encrypted.startswith("-----BEGIN PGP MESSAGE-----")
    assert encrypted.rstrip().endswith("-----END PGP MESSAGE-----")

    dir_content = os.listdir(obj.store.path)
    assert "chris-pub.asc" in dir_content
    assert "chris-prv.asc" in dir_content

    assert obj.pgp.public_keyfile().endswith("chris-pub.asc")

    # A real send fails rather than generating an unknown recipient's key.
    assert bool(obj.notify("test body")) is False

    # The private key is not needed for sending the encrypted messages
    os.unlink(os.path.join(obj.store.path, "chris-prv.asc"))
    os.rename(
        os.path.join(obj.store.path, "chris-pub.asc"),
        os.path.join(obj.store.path, "user@example.com-pub.asc"),
    )

    assert obj.pgp.public_keyfile() is None
    assert obj.pgp.public_keyfile("not-reference@example.com") is None
    assert obj.pgp.public_keyfile("user@example.com").endswith(
        "user@example.com-pub.asc"
    )

    assert obj.pgp.public_keyfile("user@example.com").endswith(
        "user@example.com-pub.asc"
    )
    assert obj.pgp.public_keyfile("User@Example.com").endswith(
        "user@example.com-pub.asc"
    )
    assert obj.pgp.public_keyfile("unknown") is None

    shutil.copyfile(
        os.path.join(obj.store.path, "user@example.com-pub.asc"),
        os.path.join(obj.store.path, "user-pub.asc"),
    )

    assert obj.pgp.public_keyfile("user@example.com").endswith(
        "user@example.com-pub.asc"
    )
    assert obj.pgp.public_keyfile("User@Example.com").endswith(
        "user@example.com-pub.asc"
    )

    # Remove file
    os.unlink(os.path.join(obj.store.path, "user@example.com-pub.asc"))
    assert obj.pgp.public_keyfile("user@example.com").endswith("user-pub.asc")
    shutil.copyfile(
        os.path.join(obj.store.path, "user-pub.asc"),
        os.path.join(obj.store.path, "chris-pub.asc"),
    )
    # user-pub.asc still trumps still trumps
    assert obj.pgp.public_keyfile("user@example.com").endswith("user-pub.asc")
    shutil.copyfile(
        os.path.join(obj.store.path, "chris-pub.asc"),
        os.path.join(obj.store.path, "chris@nuxref.com-pub.asc"),
    )
    # user-pub still trumps
    assert obj.pgp.public_keyfile("user@example.com").endswith("user-pub.asc")
    # Never substitute the sender's key for a missing recipient key.
    assert obj.pgp.public_keyfile("invalid@example.com") is None

    # remove this file
    os.unlink(os.path.join(obj.store.path, "user-pub.asc"))

    # Removing the recipient key must not expose sender keys as fallbacks.
    assert obj.pgp.public_keyfile("user@example.com") is None
    os.unlink(os.path.join(obj.store.path, "chris@nuxref.com-pub.asc"))
    assert obj.pgp.public_keyfile("user@example.com") is None

    # Testing again
    tmpdir4 = tmpdir.mkdir("tmp04")
    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir4),
    )
    obj = Apprise.instantiate(
        "mailto://chris:pass@nuxref.com/user@example.com?pgp=encrypt",
        asset=asset,
    )

    with mock.patch("builtins.open", side_effect=FileNotFoundError):
        # can't open key
        assert obj.pgp.public_key() is None

    with mock.patch("builtins.open", side_effect=OSError):
        # can't open key
        assert obj.pgp.public_key() is None
        # Test unlink
        with mock.patch("os.unlink", side_effect=OSError):
            assert obj.pgp.public_key() is None

        # Key Generation will fail
        assert obj.pgp.keygen() is False

    with mock.patch("pgpy.PGPKey.new", side_effect=NameError):
        # Can't Generate keys
        assert obj.pgp.keygen() is False
        # can't open key
        assert obj.pgp.public_key() is None

    with mock.patch("pgpy.PGPKey.from_blob", side_effect=FileNotFoundError):
        # can't open key
        assert obj.pgp.public_key() is None

    with mock.patch("pgpy.PGPKey.from_blob", side_effect=OSError):
        # can't open key
        assert obj.pgp.public_key() is None

    # Can't encrypt key
    with mock.patch("pgpy.PGPKey.from_blob", side_effect=NameError):
        assert obj.pgp.public_key() is None

    with mock.patch("pgpy.PGPMessage.new", side_effect=NameError):
        assert obj.pgp.encrypt("message") is None
        # Attempts to encrypt a message
        assert bool(obj.notify("test-encrypt")) is False

    # Create new keys
    assert obj.pgp.keygen() is True
    with (
        mock.patch("os.path.isfile", return_value=False),
        mock.patch("builtins.open", side_effect=OSError),
        mock.patch("os.unlink", return_value=None),
    ):
        assert obj.pgp.keygen() is False

    # Testing again
    tmpdir5 = tmpdir.mkdir("tmp05")
    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir5),
    )
    obj = Apprise.instantiate(
        "mailto://chris:pass@nuxref.com/user@example.com?pgp=encrypt",
        asset=asset,
    )

    # Catch edge case where we just can't generate the the key
    with (
        mock.patch(
            "os.path.isfile",
            side_effect=(
                # 5x False to skip through pgp.public_keyfile()
                False,
                False,
                False,
                False,
                False,
                False,
                # 1x True to pass pgp.keygen()
                True,
                # 5x False to skip through pgp.public_keyfile() second call
                False,
                False,
                False,
                False,
                False,
                False,
            ),
        ),
        mock.patch("pgpy.PGPKey.from_blob", side_effect=FileNotFoundError),
    ):
        assert obj.pgp.public_key() is None

    # Corrupt Data
    tmpdir6 = tmpdir.mkdir("tmp06")
    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir6),
    )
    obj = Apprise.instantiate(
        "mailto://chris:pass@nuxref.com/user@example.com?pgp=encrypt",
        asset=asset,
    )

    # Use the recipient's filename to exercise the corrupt-key path.
    shutil.copyfile(
        os.path.join(TEST_VAR_DIR, "pgp", "corrupt-pub.asc"),
        os.path.join(obj.store.path, "user@example.com-pub.asc"),
    )

    # Key is corrupted
    assert bool(obj.notify("test")) is False

    shutil.copyfile(
        os.path.join(TEST_VAR_DIR, "apprise-test.jpeg"),
        os.path.join(obj.store.path, "user@example.com-pub.asc"),
    )

    # Key is a binary image; definitely not a valid key
    assert bool(obj.notify("test")) is False


@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_pgp_modes(mock_smtp, mock_smtpssl):
    """NotifyEmail() handles supported and unknown PGP modes."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    # An empty refusal map means SMTP accepted every recipient.
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    # pgp= absent -> pgp_mode defaults to 'no'
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com")
    assert obj is not None
    assert obj.pgp_mode == "no"
    assert obj.use_wkd is False

    # pgp=encrypt -> pgp_mode = 'encrypt'
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com?pgp=encrypt")
    assert obj.pgp_mode == "encrypt"

    # pgp=e (prefix shorthand) -> pgp_mode = 'encrypt'
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com?pgp=e")
    assert obj.pgp_mode == "encrypt"

    # "none" is an explicit synonym for "no".
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com?pgp=none")
    assert obj.pgp_mode == "no"

    # pgp=n -> prefix matches 'no'
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com?pgp=n")
    assert obj.pgp_mode == "no"

    # pgp=no -> direct mode match; canonical URL form
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com?pgp=no")
    assert obj.pgp_mode == "no"

    # Removed boolean spellings are rejected; canonical "no" remains valid.
    for legacy in ("yes", "true", "false"):
        with pytest.raises(AppriseImproperlyConfigured):
            Apprise.instantiate(
                f"mailto://user:pass@nuxref.com?pgp={legacy}",
                suppress_exceptions=False,
            )

    # url() emits 'pgp=encrypt' when mode is encrypt, and nothing when no
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com?pgp=encrypt")
    assert "pgp=encrypt" in obj.url()
    assert "pgp=no" not in obj.url()

    obj = Apprise.instantiate("mailto://user:pass@nuxref.com")
    assert "pgp=" not in obj.url()

    # The constructor also accepts pgp_mode directly.
    obj = email.NotifyEmail(
        user="user",
        password="pass",
        host="nuxref.com",
        pgp_mode="encrypt",
    )
    assert obj.pgp_mode == "encrypt"

    # pgppub= path is masked when privacy=True
    obj = Apprise.instantiate(
        "mailto://user:pass@nuxref.com?pgp=encrypt&pgppub=/path/to/my-pub.asc"
    )
    assert obj is not None
    assert obj.pgp_key == "/path/to/my-pub.asc"
    # Full URL includes pgppub= (path may be percent-encoded in the query
    # string); privacy URL must replace the value with literal ****
    assert "pgppub=" in obj.url(privacy=False)
    assert "pgppub=****" in obj.url(privacy=True)
    assert "my-pub.asc" not in obj.url(privacy=True)

    # The removed pgpkey alias is ignored and is no longer advertised.
    assert "pgpkey" not in email.NotifyEmail.template_args
    obj = Apprise.instantiate(
        "mailto://user:pass@nuxref.com?pgpkey=/old/public-key.asc"
    )
    assert obj is not None
    assert obj.pgp_key is None

    # An unknown old alias cannot replace the supported parameter.
    obj = Apprise.instantiate(
        "mailto://user:pass@nuxref.com"
        "?pgppub=/current/public-key.asc&pgpkey=/old/public-key.asc"
    )
    assert obj is not None
    assert obj.pgp_key == "/current/public-key.asc"

    # Reject typos instead of silently disabling encryption.
    with pytest.raises(AppriseImproperlyConfigured):
        email.NotifyEmail(
            user="user",
            password="pass",
            host="nuxref.com",
            pgp_mode="encrpyt",
        )

    # Same applies when the value arrives via the URL
    with pytest.raises(AppriseImproperlyConfigured):
        Apprise.instantiate(
            "mailto://user:pass@nuxref.com?pgp=encrpyt",
            suppress_exceptions=False,
        )


@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_wkd_param(mock_smtp, mock_smtpssl):
    """NotifyEmail() wkd= URL parameter and url() round-trip."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    # An empty refusal map means SMTP accepted every recipient.
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    # wkd=yes -> use_wkd=True; a WKD controller is wired into pgp
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com?wkd=yes")
    assert obj.use_wkd is True
    assert obj.pgp.wkd is not None

    # wkd=yes without pgp= implies pgp=encrypt
    assert obj.pgp_mode == "encrypt"

    # wkd=no -> use_wkd=False
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com?wkd=no")
    assert obj.use_wkd is False
    assert obj.pgp.wkd is None

    # url() includes wkd=yes when enabled; pgp=encrypt is implied
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com?wkd=yes")
    generated = obj.url()
    assert "wkd=yes" in generated
    assert "pgp=encrypt" in generated

    # wkd=yes alongside explicit pgp=no keeps no (explicit wins)
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com?pgp=no&wkd=yes")
    assert obj.pgp_mode == "no"

    # url() must emit pgp=no when wkd=yes and pgp=no is explicit so that
    # the round-trip URL does not re-apply the wkd=yes->encrypt implication
    generated = obj.url()
    assert "pgp=no" in generated
    assert "wkd=yes" in generated

    # Parsing the round-trip URL must preserve pgp=no (not re-imply encrypt)
    obj2 = Apprise.instantiate(generated)
    assert obj2 is not None
    assert obj2.pgp_mode == "no"
    assert obj2.use_wkd is True

    # use_wkd as a string 'no' must disable WKD (bool('no') would be True)
    obj = email.NotifyEmail(
        user="user", password="pass", host="nuxref.com", use_wkd="no"
    )
    assert obj.use_wkd is False

    # Direct __init__ call with use_wkd=True and no pgp_mode
    obj = email.NotifyEmail(
        user="user", password="pass", host="nuxref.com", use_wkd=True
    )
    assert obj.use_wkd is True
    assert obj.pgp_mode == "encrypt"

    # url() omits wkd= when disabled (it is the default)
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com")
    assert "wkd=" not in obj.url()


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_wkd_key_discovery(mock_smtp, mock_smtpssl, tmpdir):
    """Email send uses the WKD-fetched key when no local key exists."""
    import pgpy

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    # An empty refusal map means SMTP accepted every recipient.
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    # Generate a real key pair to serve as the WKD response
    key = pgpy.PGPKey.new(
        pgpy.constants.PubKeyAlgorithm.RSAEncryptOrSign, 2048
    )
    uid = pgpy.PGPUID.new("Chris", email="chris@nuxref.com")
    key.add_uid(
        uid,
        usage={
            pgpy.constants.KeyFlags.Sign,
            pgpy.constants.KeyFlags.EncryptCommunications,
        },
        hashes=[pgpy.constants.HashAlgorithm.SHA256],
        ciphers=[pgpy.constants.SymmetricKeyAlgorithm.AES256],
        compression=[pgpy.constants.CompressionAlgorithm.ZLIB],
    )
    pub_bytes = str(key.pubkey).encode()

    # Keep WKD as the only key source in this test.
    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir),
        pgp_autogen=False,
    )

    obj = Apprise.instantiate(
        "mailto://chris:pass@nuxref.com?pgp=encrypt&wkd=yes",
        asset=asset,
    )
    assert obj.use_wkd is True

    # Patch WKD fetch to return our generated public key
    with mock.patch.object(obj.pgp.wkd, "fetch", return_value=pub_bytes):
        assert bool(obj.notify("test body")) is True

    # Clear the cache so the next fetch uses only its mock result.
    obj.pgp._ApprisePGPController__key_lookup.clear()

    # WKD returning None with autogen disabled falls through gracefully
    with mock.patch.object(obj.pgp.wkd, "fetch", return_value=None):
        assert bool(obj.notify("test body")) is False


@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_pgp_sign_mode_param(mock_smtp, mock_smtpssl):
    """NotifyEmail() pgp=sign mode round-trip and attribute checks."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    # An empty refusal map means SMTP accepted every recipient.
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    # pgp=sign sets pgp_mode to 'sign'
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com?pgp=sign")
    assert obj is not None
    assert obj.pgp_mode == "sign"

    # pgp=s (prefix shorthand) also resolves to 'sign'
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com?pgp=s")
    assert obj is not None
    assert obj.pgp_mode == "sign"

    # url() round-trip preserves pgp=sign
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com?pgp=sign")
    generated = obj.url()
    assert "pgp=sign" in generated
    obj2 = Apprise.instantiate(generated)
    assert obj2 is not None
    assert obj2.pgp_mode == "sign"

    # pgp=sign + wkd=yes: sign mode is respected; wkd implication does NOT
    # override an explicit pgp=sign to pgp=encrypt
    obj = Apprise.instantiate("mailto://user:pass@nuxref.com?pgp=sign&wkd=yes")
    assert obj.pgp_mode == "sign"
    assert obj.use_wkd is True


@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_pgp_privkey_param(mock_smtp, mock_smtpssl, tmpdir):
    """NotifyEmail() pgpprv= URL parameter round-trip."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    # An empty refusal map means SMTP accepted every recipient.
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    prv_path = os.path.join(
        os.path.dirname(__file__), "var", "pgp", "valid-prv.asc"
    )

    # pgpprv= is stored on the instance
    obj = Apprise.instantiate(
        f"mailto://user:pass@nuxref.com?pgp=sign&pgpprv={prv_path}"
    )
    assert obj is not None
    assert obj.pgp_privkey == prv_path

    # url() includes pgpprv= in plain mode, masks it in privacy mode
    plain = obj.url(privacy=False)
    priv = obj.url(privacy=True)
    assert "pgpprv=" in plain
    assert prv_path in plain or "valid-prv.asc" in plain
    assert "pgpprv=****" in priv

    # Round-trip: parse the generated URL and verify pgp_privkey is preserved
    parsed = email.NotifyEmail.parse_url(plain)
    assert parsed is not None
    assert "pgp_privkey" in parsed
    assert "valid-prv.asc" in parsed["pgp_privkey"]


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_pgp_sign_send(mock_smtp, mock_smtpssl, tmpdir):
    """pgp=sign mode produces a multipart/signed email on send."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    # An empty refusal map means SMTP accepted every recipient.
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    prv_path = os.path.join(
        os.path.dirname(__file__), "var", "pgp", "valid-prv.asc"
    )
    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir),
    )
    obj = Apprise.instantiate(
        f"mailto://user:pass@nuxref.com?pgp=sign&pgpprv={prv_path}",
        asset=asset,
    )
    assert obj is not None

    # Notification should succeed and sendmail should be called once
    assert bool(obj.notify("test body")) is True
    assert mock_socket.sendmail.call_count == 1

    # The emitted email must contain the multipart/signed structure
    raw = mock_socket.sendmail.call_args[0][2]
    assert "multipart/signed" in raw
    assert "application/pgp-signature" in raw


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_pgp_encrypt_send_with_autocrypt(
    mock_smtp, mock_smtpssl, tmpdir
):
    """Encrypt with a recipient key and advertise the sender key."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    pub_path = os.path.join(
        os.path.dirname(__file__), "var", "pgp", "valid-pub.asc"
    )

    # Generate a sender key that includes an encryption subkey.
    keygen_ctrl = utils.pgp.ApprisePGPController(
        path=str(tmpdir.mkdir("keygen")), email="user@nuxref.com"
    )
    assert keygen_ctrl.keygen() is True
    own_prv_path = keygen_ctrl.private_keyfile()

    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir.mkdir("send")),
    )
    obj = Apprise.instantiate(
        "mailto://user:pass@nuxref.com/recipient@example.com"
        f"?pgp=encrypt&pgppub={pub_path}&pgpprv={own_prv_path}",
        asset=asset,
    )
    assert obj is not None
    assert bool(obj.notify("test body")) is True

    raw = mock_socket.sendmail.call_args[0][2]
    assert "multipart/encrypted" in raw
    assert raw.count("Autocrypt:") == 1


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_pgp_encrypt_self_send_autogens_key(
    mock_smtp, mock_smtpssl, tmpdir
):
    """Encrypted self-sends may generate the sender's key."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir),
    )
    obj = Apprise.instantiate(
        "mailto://user:pass@nuxref.com?pgp=encrypt", asset=asset
    )
    assert obj is not None
    assert obj.pgp.private_key() is None

    assert bool(obj.notify("test body")) is True

    raw = mock_socket.sendmail.call_args[0][2]
    assert "multipart/encrypted" in raw
    assert obj.pgp.private_key() is not None


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_pgp_encrypt_external_recipient_no_autogen(
    mock_smtp, mock_smtpssl, tmpdir
):
    """Encrypted external sends never generate the recipient's key."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir),
    )
    obj = Apprise.instantiate(
        "mailto://user:pass@nuxref.com/other@example.org?pgp=encrypt",
        asset=asset,
    )
    assert obj is not None

    assert bool(obj.notify("test body")) is False
    assert obj.pgp.public_keyfile("other@example.org") is None


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_send_without_autocrypt(mock_smtp, mock_smtpssl, tmpdir):
    """Protected sends omit Autocrypt when no sender key is available."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    # An empty refusal map means SMTP accepted every recipient.
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    prv_path = os.path.join(
        os.path.dirname(__file__), "var", "pgp", "valid-prv.asc"
    )
    pub_path = os.path.join(
        os.path.dirname(__file__), "var", "pgp", "valid-pub.asc"
    )

    with mock.patch.object(
        utils.pgp.ApprisePGPController,
        "autocrypt_header",
        return_value=None,
    ):
        # Sign mode
        asset = AppriseAsset(
            storage_mode=PersistentStoreMode.FLUSH,
            storage_path=str(tmpdir.mkdir("sign")),
        )
        obj = Apprise.instantiate(
            f"mailto://user:pass@nuxref.com?pgp=sign&pgpprv={prv_path}",
            asset=asset,
        )
        assert bool(obj.notify("test body")) is True
        raw = mock_socket.sendmail.call_args[0][2]
        assert "Autocrypt:" not in raw

        mock_socket.reset_mock()

        # Encrypt mode
        asset = AppriseAsset(
            storage_mode=PersistentStoreMode.FLUSH,
            storage_path=str(tmpdir.mkdir("encrypt")),
        )
        obj = Apprise.instantiate(
            f"mailto://user:pass@nuxref.com?pgp=encrypt&pgppub={pub_path}",
            asset=asset,
        )
        assert bool(obj.notify("test body")) is True
        raw = mock_socket.sendmail.call_args[0][2]
        assert "Autocrypt:" not in raw


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_autocrypt_deduplication(mock_smtp, mock_smtpssl, tmpdir):
    """Generated Autocrypt headers replace custom case variants."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    # An empty refusal map means SMTP accepted every recipient.
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    # Generate a sender key that Autocrypt can advertise.
    keygen_ctrl = utils.pgp.ApprisePGPController(
        path=str(tmpdir.mkdir("keygen")), email="user@nuxref.com"
    )
    assert keygen_ctrl.keygen() is True
    prv_path = keygen_ctrl.private_keyfile()

    # Keep iterations isolated, even on case-insensitive filesystems.
    for index, custom_key in enumerate(
        ("Autocrypt", "autocrypt", "AUTOCRYPT")
    ):
        mock_socket.reset_mock()
        asset = AppriseAsset(
            storage_mode=PersistentStoreMode.FLUSH,
            storage_path=str(tmpdir.mkdir(f"sign-{index}")),
        )
        spoofed_value = "addr%3Dattacker%40example.com%3B%20keydata%3Dbogus"
        obj = Apprise.instantiate(
            f"mailto://user:pass@nuxref.com?pgp=sign&pgpprv={prv_path}"
            f"&+{custom_key}={spoofed_value}",
            asset=asset,
        )
        assert bool(obj.notify("test body")) is True
        raw = mock_socket.sendmail.call_args[0][2]

        # Keep only the controller-generated Autocrypt value.
        assert raw.lower().count("autocrypt:") == 1
        assert "attacker@example.com" not in raw
        assert "keydata=bogus" not in raw


@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_autocrypt_custom_only_deduplication(
    mock_smtp, mock_smtpssl
):
    """Custom Autocrypt header names are deduplicated case-insensitively."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    # pgp=no prevents a controller-generated Autocrypt header.
    obj = Apprise.instantiate(
        "mailto://user:pass@nuxref.com/friend@example.org"
        "?+Autocrypt=first&+autocrypt=second"
    )
    assert bool(obj.notify("test body")) is True

    raw = mock_socket.sendmail.call_args[0][2]
    assert raw.lower().count("autocrypt:") == 1
    assert "Autocrypt: first" in raw
    assert "second" not in raw


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
def test_plugin_email_pgp_sign_crlf_roundtrip(tmpdir):
    """PGP signature must verify against CRLF content, not bare LF.

    This test verifies we are following RFC 3156's requirement
    """
    import pgpy as _pgpy

    prv_path = os.path.join(TEST_VAR_DIR, "pgp", "valid-prv.asc")

    # Build a controller that uses the test fixture private key
    ctrl = utils.pgp.ApprisePGPController(
        path=str(tmpdir), prv_keyfile=prv_path
    )

    # Obtain the corresponding public key so we can verify independently;
    # the private key object exposes its own public sub-key via .pubkey
    prv_key = ctrl.private_key()
    assert prv_key is not None
    pub_key = prv_key.pubkey

    # Simulate a MIME body with bare LF endings (as Python produces on Linux)
    raw_body = "Content-Type: text/plain\r\n\r\nHello RFC 3156\n"

    # Build the CRLF form — exactly what the fixed code passes to sign()
    crlf_body = re.sub(r"(?:\r\n|\n|\r(?!\n))", "\r\n", raw_body)

    # Build the bare-LF form — what the unfixed code would have passed
    lf_body = re.sub(r"\r\n", "\n", crlf_body)

    # Sign the CRLF form (as the production code does)
    result = ctrl.sign(crlf_body)
    assert result is not None, "sign() must succeed with a valid private key"
    sig_str, micalg = result
    assert micalg.startswith("pgp-")

    # Parse the returned armored signature back to a PGPSignature object
    sig = _pgpy.PGPSignature.from_blob(sig_str)

    # Verify the CRLF form received by the recipient.
    # PGPy reports verification through the result's truth value.
    crlf_ok = bool(pub_key.verify(crlf_body, sig))
    assert crlf_ok, (
        "Signature did not verify against CRLF content -- "
        "the signed body must use CRLF line endings (RFC 3156)"
    )

    # The bare-LF form must not verify after CRLF normalization.
    lf_ok = bool(pub_key.verify(lf_body, sig))
    assert not lf_ok, (
        "Signature verified against bare-LF content -- CRLF normalisation "
        "before pgp.sign() may have been removed (regression)"
    )


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_pgp_sign_wire_content_crlf(
    mock_smtp, mock_smtpssl, tmpdir
):
    """Content passed to pgp.sign() must have no bare LF line endings.

    Further verification ensureing RFC 3156 requirements are met
    """
    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    # An empty refusal map means SMTP accepted every recipient.
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    prv_path = os.path.join(TEST_VAR_DIR, "pgp", "valid-prv.asc")

    # Capture the exact content forwarded to pgp.sign() during send
    signed_content = {}
    original_sign = utils.pgp.ApprisePGPController.sign

    def capturing_sign(self, message):
        # Record the message that base.py passes to the signer
        signed_content["message"] = message
        return original_sign(self, message)

    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir),
    )
    obj = Apprise.instantiate(
        f"mailto://user:pass@nuxref.com?pgp=sign&pgpprv={prv_path}",
        asset=asset,
    )
    assert obj is not None

    # Send while intercepting sign() to record the input content
    with mock.patch.object(
        utils.pgp.ApprisePGPController, "sign", capturing_sign
    ):
        assert bool(obj.notify("test body")) is True

    # Confirm send actually happened and our interceptor was triggered
    assert mock_socket.sendmail.call_count == 1
    assert "message" in signed_content, (
        "pgp.sign() was not called during the send — "
        "the interception wrapper was not reached"
    )

    # Verify every line ending in the signed content must be CRLF
    assert not re.search(r"(?<!\r)\n", signed_content["message"]), (
        "pgp.sign() received content with bare LF line endings — "
        "CRLF normalisation (RFC 3156 compliance) may have been removed "
        "from base.py"
    )


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_pgp_sign_no_privkey_fails(
    mock_smtp, mock_smtpssl, tmpdir
):
    """pgp=sign with no accessible private key causes send to fail."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    # An empty refusal map means SMTP accepted every recipient.
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir),
    )
    # Sign mode requested but no private key in tmpdir and none specified
    obj = Apprise.instantiate(
        "mailto://user:pass@nuxref.com?pgp=sign",
        asset=asset,
    )
    assert obj is not None
    assert bool(obj.notify("test body")) is False


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_pgp_sign_opportunistic_encrypt(
    mock_smtp, mock_smtpssl, tmpdir
):
    """pgp=sign with WKD: signs always, encrypts when WKD key found."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    # An empty refusal map means SMTP accepted every recipient.
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    prv_path = os.path.join(
        os.path.dirname(__file__), "var", "pgp", "valid-prv.asc"
    )

    # Generate a public key to serve as the WKD payload
    key = pgpy.PGPKey.new(
        pgpy.constants.PubKeyAlgorithm.RSAEncryptOrSign, 2048
    )
    uid = pgpy.PGPUID.new("User", email="user@nuxref.com")
    key.add_uid(
        uid,
        usage={
            pgpy.constants.KeyFlags.Sign,
            pgpy.constants.KeyFlags.EncryptCommunications,
        },
        hashes=[pgpy.constants.HashAlgorithm.SHA256],
        ciphers=[pgpy.constants.SymmetricKeyAlgorithm.AES256],
        compression=[pgpy.constants.CompressionAlgorithm.ZLIB],
    )
    pub_bytes = str(key.pubkey).encode()

    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir),
    )
    obj = Apprise.instantiate(
        f"mailto://user:pass@nuxref.com?pgp=sign&wkd=yes&pgpprv={prv_path}",
        asset=asset,
    )
    assert obj is not None
    assert obj.pgp_mode == "sign"

    # With WKD returning a public key: sign + encrypt
    with mock.patch.object(obj.pgp.wkd, "fetch", return_value=pub_bytes):
        assert bool(obj.notify("test body")) is True

    raw = mock_socket.sendmail.call_args[0][2]
    # The outer structure is multipart/encrypted (the signed body is inside)
    assert "multipart/encrypted" in raw
    mock_socket.sendmail.reset_mock()

    # Clear the cache so the next call re-queries WKD
    obj.pgp._ApprisePGPController__key_lookup.clear()

    # With WKD returning nothing: sign only, no failure
    with mock.patch.object(obj.pgp.wkd, "fetch", return_value=None):
        assert bool(obj.notify("test body")) is True

    raw = mock_socket.sendmail.call_args[0][2]
    # No encryption this time; just a signed message
    assert "multipart/signed" in raw
    assert "multipart/encrypted" not in raw


@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_pgp_sign_no_pgp_support(mock_smtp, mock_smtpssl):
    """pgp=sign fails gracefully when PGPy is not installed."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    # An empty refusal map means SMTP accepted every recipient.
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    prv_path = os.path.join(
        os.path.dirname(__file__), "var", "pgp", "valid-prv.asc"
    )
    obj = Apprise.instantiate(
        f"mailto://user:pass@nuxref.com?pgp=sign&pgpprv={prv_path}"
    )
    assert obj is not None

    # Simulate PGPy not installed
    import apprise.utils.pgp as pgp_utils

    real_support = pgp_utils.PGP_SUPPORT
    pgp_utils.PGP_SUPPORT = False
    try:
        assert bool(obj.notify("test body")) is False
    finally:
        pgp_utils.PGP_SUPPORT = real_support


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_pgp_sign_encrypt_none_mode(
    mock_smtp, mock_smtpssl, tmpdir
):
    """prepare_emails() skips PGP entirely when pgp_mode is PGPMode.NONE."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    # An empty refusal map means SMTP accepted every recipient.
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    prv_path = os.path.join(
        os.path.dirname(__file__), "var", "pgp", "valid-prv.asc"
    )
    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir),
    )

    # pgp=no disables all PGP even when a private key is provided
    obj = Apprise.instantiate(
        f"mailto://user:pass@nuxref.com?pgp=no&pgpprv={prv_path}",
        asset=asset,
    )
    assert obj is not None
    assert bool(obj.notify("test body")) is True

    # The email must not contain any PGP markers
    raw = mock_socket.sendmail.call_args[0][2]
    assert "pgp-signature" not in raw.lower()
    assert "pgp-encrypted" not in raw.lower()


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_pgp_sign_keygen_auto(mock_smtp, mock_smtpssl, tmpdir):
    """pgp=sign auto-discovers a private key generated by keygen()."""

    mock_socket = mock.Mock()
    mock_socket.starttls.return_value = True
    mock_socket.login.return_value = True
    # An empty refusal map means SMTP accepted every recipient.
    mock_socket.sendmail.return_value = {}
    mock_smtp.return_value = mock_socket
    mock_smtpssl.return_value = mock_socket

    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir),
    )
    obj = Apprise.instantiate(
        "mailto://user:pass@nuxref.com?pgp=sign",
        asset=asset,
    )
    assert obj is not None

    # Generate the key pair into the storage directory
    assert obj.pgp.keygen() is True

    # Sending must discover the generated private key.
    assert bool(obj.notify("test body")) is True


@mock.patch("smtplib.SMTP")
def test_plugin_email_multi_format(mock_smtp):
    """NotifyEmail() declares HTML+TEXT and resolves per-call."""

    assert email.NotifyEmail.notify_format == (
        NotifyFormat.HTML,
        NotifyFormat.TEXT,
    )

    instance = mock_smtp.return_value
    instance.sendmail.return_value = {}

    aobj = Apprise()
    assert aobj.add("mailto://user:pass@example.com") is True

    # Default (no body_format): still builds a multipart/alternative
    # message with both an HTML and a derived plain-text part.
    assert bool(aobj.notify(body="<b>Bold HTML</b> body")) is True
    msg = instance.sendmail.call_args_list[-1][0][2]
    assert "multipart" in msg
    assert "text/plain" in msg
    assert "text/html" in msg

    # body_format=TEXT aligns directly to TEXT mode (no HTML round
    # trip); the exact original text is sent, unescaped and unchanged.
    assert (
        bool(
            aobj.notify(
                body="Plain text with <literal> angle brackets.",
                body_format=NotifyFormat.TEXT,
            )
        )
        is True
    )
    msg = instance.sendmail.call_args_list[-1][0][2]
    assert "multipart" not in msg
    assert "text/plain" in msg
    assert "text/html" not in msg
    assert "Plain text with <literal> angle brackets." in msg


def test_plugin_email_prepare():
    """NotifyEmail() prepare_emails static function."""
    with pytest.raises(AppriseException):
        # No To: provided
        for _e in email.NotifyEmail.prepare_emails(
            subject="Email Subject",
            body="Email Body",
            from_addr=(None, "test@test.com"),
            to=[],
        ):
            pass

    # Most basic call (a lot of defaults are used)
    iterator = email.NotifyEmail.prepare_emails(
        subject="Email Subject",
        body="Email Body",
        from_addr=(None, "test@test.com"),
        to=[
            ("Apprise User", "apprise@test.com"),
        ],
    )
    entries = list(iterator)
    assert len(entries) == 1


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
def test_plugin_pgp(tmpdir):
    """Pretty Good Privacy Testing."""

    p_obj = utils.pgp.ApprisePGPController(path=None)
    # No Path
    assert p_obj.keygen() is False
    assert p_obj.public_keyfile() is None

    p_obj = utils.pgp.ApprisePGPController(path=None, email="l2g@email.com")
    # No Path
    assert p_obj.keygen() is False

    tmpdir0 = tmpdir.mkdir("tmp00")
    p_obj = utils.pgp.ApprisePGPController(
        path=str(tmpdir0), email="l2g@email.com"
    )

    # A key can be generated with a path defined
    assert p_obj.keygen() is True
    assert p_obj.public_keyfile() is not None
    # A key can be generated with a path defined
    assert p_obj.keygen(name="Apprise", force=True) is True
    assert (
        p_obj.keygen(email="l2g@email.com", name="Apprise", force=True) is True
    )

    assert utils.pgp.PGP_SUPPORT is True
    utils.pgp.PGP_SUPPORT = False

    with pytest.raises(AppriseException):
        assert p_obj.public_keyfile()

    # Return the PGP status for remaining checks
    utils.pgp.PGP_SUPPORT = True

    tmpdir1 = tmpdir.mkdir("tmp01")
    p_obj = utils.pgp.ApprisePGPController(
        path=str(tmpdir1), pub_keyfile="bad-file"
    )
    assert p_obj.public_keyfile() is False


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
def test_pgp_public_keyfile_skips_self_email(tmpdir):
    """Test pgp.public_keyfile() when self.email is None and skipped."""

    key_dir = tmpdir.mkdir("pgpkeytest2")
    key_path = os.path.join(str(key_dir), "externaluser-pub.asc")

    # Create a fake matching keyfile to trigger discovery
    with open(key_path, "w") as f:
        f.write("-----BEGIN PGP PUBLIC KEY BLOCK-----\n")

    # Controller without setting self.email
    pgp = utils.pgp.ApprisePGPController(path=str(key_dir), email=None)

    # Should skip over `if self.email:` logic entirely
    result = pgp.public_keyfile("externaluser@email.com")

    assert result.endswith("externaluser-pub.asc")


@mock.patch("smtplib.SMTP")
def test_plugin_email_gmx_template_lookup(mock_smtp):
    """NotifyEmail() GMX template lookup tests."""

    response = mock.Mock()
    # An empty refusal map means SMTP accepted every recipient.
    response.sendmail.return_value = {}
    mock_smtp.return_value = response

    for domain, smtp_host in (
        ("gmx.com", "mail.gmx.com"),
        ("gmx.fr", "mail.gmx.com"),
        ("gmx.net", "mail.gmx.net"),
        ("gmx.de", "mail.gmx.net"),
        ("gmx.at", "mail.gmx.net"),
        ("gmx.ch", "mail.gmx.net"),
    ):
        results = email.NotifyEmail.parse_url(
            f"mailtos://user:pass123@{domain}"
        )
        obj = Apprise.instantiate(results, suppress_exceptions=False)
        assert isinstance(obj, email.NotifyEmail)

        # Template-driven defaults
        assert obj.smtp_host == smtp_host
        assert obj.secure_mode == "starttls"
        assert obj.port == 587
        assert obj.secure is True

        # Send once to trigger SMTP/login behaviour
        assert bool(obj.notify("body", "title")) is True

        # STARTTLS used
        assert response.starttls.call_count == 1
        assert response.login.call_count == 1

        login_user, login_pass = response.login.call_args[0]
        mock_smtp.reset_mock()

        assert login_pass == "pass123"

        # GMX should authenticate with full email, not just the local part
        assert login_user == f"user@{domain}"


@mock.patch("smtplib.SMTP")
def test_plugin_email_teneo_template_lookup(mock_smtp):
    """NotifyEmail() Teneo template lookup tests."""

    response = mock.Mock()
    # An empty refusal map means SMTP accepted every recipient.
    response.sendmail.return_value = {}
    mock_smtp.return_value = response

    # The login is the full address; it can be given as a bare user id
    # (the host completes it) or already complete.
    for url in (
        "mailto://mailclass-demo:pass123@tlsrelay.teneo.be",
        "mailtos://mailclass-demo:pass123@tlsrelay.teneo.be",
        "mailto://mailclass-demo%40tlsrelay.teneo.be:pass123"
        "@tlsrelay.teneo.be",
    ):
        results = email.NotifyEmail.parse_url(
            url + "/to@example.com?from=alerts@example.com"
        )
        obj = Apprise.instantiate(results, suppress_exceptions=False)
        assert isinstance(obj, email.NotifyEmail)

        # Template-driven defaults
        assert obj.smtp_host == "tlsrelay.teneo.be"
        assert obj.secure_mode == "starttls"
        assert obj.port == 587
        assert obj.secure is True

        # Send once to trigger SMTP/login behaviour
        assert bool(obj.notify("body", "title")) is True

        # STARTTLS used
        assert mock_smtp.call_args[0][:2] == ("tlsrelay.teneo.be", 587)
        assert response.starttls.call_count == 1
        assert response.login.call_count == 1

        login_user, login_pass = response.login.call_args[0]
        assert login_pass == "pass123"

        # Teneo authenticates with the full address, not the local part
        assert login_user == "mailclass-demo@tlsrelay.teneo.be"

        # The envelope sender is the authenticated from= address
        assert response.sendmail.call_args[0][0] == "alerts@example.com"
        assert response.sendmail.call_args[0][1] == ["to@example.com"]

        mock_smtp.reset_mock()
        response.reset_mock()

    # Other domains are not affected by the template
    results = email.NotifyEmail.parse_url("mailtos://user:pass@teneo.be")
    obj = Apprise.instantiate(results, suppress_exceptions=False)
    assert isinstance(obj, email.NotifyEmail)
    assert obj.smtp_host != "tlsrelay.teneo.be"


@mock.patch("smtplib.SMTP")
@mock.patch("smtplib.SMTP_SSL")
def test_plugin_email_tls_certificate_verification(mock_smtpssl, mock_smtp):
    """Verify that SMTPS and STARTTLS honour the verify_certificate setting by
    passing a validating SSL context to smtplib."""

    response = mock.Mock()
    # An empty refusal map means SMTP accepted every recipient.
    response.sendmail.return_value = {}
    response.starttls.return_value = True
    response.login.return_value = True
    response.sendmail.return_value = {}
    response.quit.return_value = True
    mock_smtp.return_value = response
    mock_smtpssl.return_value = response

    # 1. SMTPS (mode=ssl) with the default verify_certificate=True should
    #    pass a context that validates the certificate and hostname.
    obj = Apprise.instantiate(
        "mailtos://user:pass@example.com?mode=ssl",
        suppress_exceptions=False,
    )
    assert isinstance(obj, email.NotifyEmail)
    assert obj.verify_certificate is True
    assert bool(obj.notify(body="body", title="title")) is True

    assert mock_smtpssl.call_count == 1
    context = mock_smtpssl.call_args.kwargs.get("context")
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True

    mock_smtp.reset_mock()
    mock_smtpssl.reset_mock()

    # 2. SMTPS (mode=ssl) with verify=no should pass a context that does not
    #    validate the certificate.
    obj = Apprise.instantiate(
        "mailtos://user:pass@example.com?mode=ssl&verify=no",
        suppress_exceptions=False,
    )
    assert obj.verify_certificate is False
    assert bool(obj.notify(body="body", title="title")) is True

    assert mock_smtpssl.call_count == 1
    context = mock_smtpssl.call_args.kwargs.get("context")
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_NONE
    assert context.check_hostname is False

    mock_smtp.reset_mock()
    mock_smtpssl.reset_mock()

    # 3. STARTTLS with the default verify_certificate=True should pass a
    #    validating context to starttls().
    obj = Apprise.instantiate(
        "mailtos://user:pass@example.com?mode=starttls",
        suppress_exceptions=False,
    )
    assert obj.verify_certificate is True
    assert bool(obj.notify(body="body", title="title")) is True

    assert response.starttls.call_count == 1
    context = response.starttls.call_args.kwargs.get("context")
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True

    response.starttls.reset_mock()

    # 4. STARTTLS with verify=no should pass a non-validating context.
    obj = Apprise.instantiate(
        "mailtos://user:pass@example.com?mode=starttls&verify=no",
        suppress_exceptions=False,
    )
    assert obj.verify_certificate is False
    assert bool(obj.notify(body="body", title="title")) is True

    assert response.starttls.call_count == 1
    context = response.starttls.call_args.kwargs.get("context")
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_NONE
    assert context.check_hostname is False


@mock.patch("smtplib.SMTP")
def test_plugin_email_starttls_certificate_failure_handling(mock_smtp):
    """A rejected STARTTLS certificate must be a normal send failure."""
    response = mock.Mock()
    # An empty refusal map means SMTP accepted every recipient.
    response.sendmail.return_value = {}
    response.starttls.side_effect = ssl.SSLCertVerificationError(
        "certificate verify failed"
    )
    # A real socket is no longer connected after the failed TLS handshake.
    response.quit.side_effect = smtplib.SMTPServerDisconnected(
        "Server not connected"
    )
    mock_smtp.return_value = response

    obj = Apprise.instantiate(
        "mailtos://user:pass@example.com?mode=starttls",
        suppress_exceptions=False,
    )
    assert isinstance(obj, email.NotifyEmail)

    assert bool(obj.notify(body="body", title="title")) is False
    response.login.assert_not_called()
    response.sendmail.assert_not_called()


@mock.patch("smtplib.SMTP")
def test_plugin_email_attachment_filename(mock_smtplib):
    """Email: an attachment name is sent as one intact filename."""
    sent_messages = []

    class SMTPMock:
        def __init__(self, *a, **kw):
            pass

        def sendmail(self, from_addr, to_addrs, message):
            sent_messages.append(message)

        def quit(self, *a, **kw):
            pass

        def starttls(self, *a, **kw):
            pass

        def login(self, *a, **kw):
            pass

    mock_smtplib.return_value = SMTPMock()

    # A quote can not add a second parameter, and accents survive, both
    # for a regular attachment and for one shown inline
    quoted = 'a"; name="evil.exe'
    for url in (
        "mailto://user:pass@gmail.com",
        "mailto://user:pass@gmail.com?inline=yes",
    ):
        sent_messages.clear()
        obj = Apprise.instantiate(url, suppress_exceptions=False)
        assert obj.notify(
            body='<img src="cid:r\u00e9sum\u00e9.png">',
            title="test",
            notify_type=NotifyType.INFO,
            attach=[
                AttachMemory(
                    content=b"%PDF", name=quoted, mimetype="application/pdf"
                ),
                AttachMemory(
                    content=b"PNG",
                    name="r\u00e9sum\u00e9.png",
                    mimetype="image/png",
                ),
            ],
        )
        assert len(sent_messages) == 1
        found = {}
        for part in message_from_string(sent_messages[0]).walk():
            disposition = part.get_params(header="content-disposition")
            if disposition:
                # Only one name, and it is the one given
                assert [k for k, _ in disposition[1:]] == ["filename"]
                found[part.get_filename()] = disposition[0][0]

        assert found == {
            quoted: "attachment",
            "r\u00e9sum\u00e9.png": (
                "inline" if "inline=yes" in url else "attachment"
            ),
        }


@mock.patch("smtplib.SMTP")
def test_plugin_email_inline_attachments(mock_smtplib):
    """Test ?inline=yes RFC 2387 inline attachment handling."""

    # Capture raw email bodies sent via SMTP
    sent_messages = []

    class SMTPMock:
        def __init__(self, *a, **kw):
            pass

        def sendmail(self, from_addr, to_addrs, message):
            sent_messages.append(message)

        def quit(self, *a, **kw):
            pass

        def starttls(self, *a, **kw):
            pass

        def login(self, *a, **kw):
            pass

    mock_smtplib.return_value = SMTPMock()

    img = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    img_name = "apprise-test.gif"
    img2 = os.path.join(TEST_VAR_DIR, "apprise-test.png")
    img2_name = "apprise-test.png"

    # inline=False (default): multipart/mixed, attachment
    obj = Apprise.instantiate(
        "mailto://user:pass@gmail.com", suppress_exceptions=False
    )
    assert isinstance(obj, email.NotifyEmail)
    assert obj.inline is False

    sent_messages.clear()
    assert (
        bool(
            obj.notify(
                body="<p>hello</p>",
                title="test",
                notify_type=NotifyType.INFO,
                attach=img,
            )
        )
        is True
    )
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    # Standard mode: mixed wrapper, attachment disposition, no Content-ID
    assert "multipart/mixed" in msg
    assert "Content-Disposition: attachment" in msg
    assert "Content-ID" not in msg

    obj = Apprise.instantiate(
        "mailto://user:pass@gmail.com?inline=yes", suppress_exceptions=False
    )
    assert isinstance(obj, email.NotifyEmail)
    assert obj.inline is True

    # inline=True, HTML, image with no pre-existing cid: ref:
    # a <br/><img src="cid:name"> anchor is appended to the body and
    # the attachment is embedded inline
    sent_messages.clear()
    assert (
        bool(
            obj.notify(
                body="<p>no cid ref here</p>",
                title="test",
                notify_type=NotifyType.INFO,
                attach=img,
            )
        )
        is True
    )
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    # Unreferenced images receive an automatic inline anchor.
    assert "multipart/related" in msg
    assert "Content-Disposition: inline" in msg
    assert "Content-ID:" in msg
    assert img_name in msg

    # inline=True, HTML, image WITH pre-existing cid: ref:
    # no duplicate anchor is added; attachment still inlined
    html_with_ref = f'<img src="cid:{img_name}">'

    sent_messages.clear()
    assert (
        bool(
            obj.notify(
                body=html_with_ref,
                title="test",
                notify_type=NotifyType.INFO,
                attach=img,
            )
        )
        is True
    )
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    # Still related + inline; body should not have a second <br/><img>
    assert "multipart/related" in msg
    assert "Content-Disposition: inline" in msg
    assert "Content-ID:" in msg
    # Only one cid: anchor expected in the body part
    assert msg.count(f"cid:{img_name}") == 1

    # inline=True, HTML, two images: both inlined, body gets an
    # anchor appended for the one not already referenced
    html_one_ref = f'<img src="cid:{img_name}">'

    sent_messages.clear()
    assert (
        bool(
            obj.notify(
                body=html_one_ref,
                title="test",
                notify_type=NotifyType.INFO,
                attach=AppriseAttachment([img, img2]),
            )
        )
        is True
    )
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    # Both images are inline; second one had its anchor appended
    assert "multipart/related" in msg
    assert msg.count("Content-Disposition: inline") == 2
    assert msg.count("Content-ID:") == 2
    assert img_name in msg
    assert img2_name in msg

    # inline=True, HTML, non-image attachment: stays as regular
    # download regardless of inline flag
    img_jpeg = os.path.join(TEST_VAR_DIR, "apprise-test.jpeg")

    from apprise.attachment.file import AttachFile

    pdf_attach = AttachFile(img_jpeg, mimetype="application/pdf")
    aa = AppriseAttachment()
    aa.add(pdf_attach)

    sent_messages.clear()
    assert (
        bool(
            obj.notify(
                body="<p>body</p>",
                title="test",
                notify_type=NotifyType.INFO,
                attach=aa,
            )
        )
        is True
    )
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    # No image -> no related wrapper, no inline, no Content-ID
    assert "multipart/mixed" in msg
    assert "Content-Disposition: attachment" in msg
    assert "Content-ID" not in msg

    # inline=True, TEXT format: [Image: name] is appended to the
    # text body; attachment stays as a regular download
    obj_txt = Apprise.instantiate(
        "mailto://user:pass@gmail.com?inline=yes&format=text",
        suppress_exceptions=False,
    )
    assert isinstance(obj_txt, email.NotifyEmail)
    assert obj_txt.inline is True

    sent_messages.clear()
    assert (
        bool(
            obj_txt.notify(
                body="plain text body",
                title="test",
                notify_type=NotifyType.INFO,
                attach=img,
            )
        )
        is True
    )
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    # Text mode: mixed wrapper, attachment disposition, placeholder in body
    assert "multipart/mixed" in msg
    assert "Content-Disposition: attachment" in msg
    assert "Content-ID" not in msg
    assert f"[Image: {img_name}]" in msg

    # inline=True, TEXT format, non-image attachment
    sent_messages.clear()
    assert (
        bool(
            obj_txt.notify(
                body="plain text body",
                title="test",
                notify_type=NotifyType.INFO,
                attach=aa,  # application/pdf is not an image
            )
        )
        is True
    )
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    # Non-image in text inline mode: body unchanged, no [Image:] annotation
    assert "Content-Disposition: attachment" in msg
    assert "[Image:" not in msg

    # inline=True, HTML, image attachment with uppercase mimetype
    upper_attach = AttachFile(img)
    upper_attach.detected_mimetype = "Image/GIF"
    aa_upper = AppriseAttachment()
    aa_upper.add(upper_attach)

    sent_messages.clear()
    assert (
        bool(
            obj.notify(
                body="<p>no cid</p>",
                title="test",
                notify_type=NotifyType.INFO,
                attach=aa_upper,
            )
        )
        is True
    )
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    # Uppercase mimetype must still be treated as an image
    assert "multipart/related" in msg
    assert "Content-Disposition: inline" in msg

    # inline=True, TEXT format, uppercase mimetype: [Image: name] marker must
    # also appear, proving the case-insensitive check works in the text path
    sent_messages.clear()
    assert (
        bool(
            obj_txt.notify(
                body="plain body",
                title="test",
                notify_type=NotifyType.INFO,
                attach=aa_upper,
            )
        )
        is True
    )
    assert len(sent_messages) == 1
    msg = sent_messages[0]
    assert f"[Image: {img_name}]" in msg

    # inline=True, HTML, cid: ref in body with no matching attachment:
    # warning is logged so the user can debug the mismatch
    with mock.patch("apprise.plugins.email.base.logger") as mock_logger:
        assert (
            bool(
                obj.notify(
                    body='<img src="cid:missing-file.jpg">',
                    title="test",
                    notify_type=NotifyType.INFO,
                    attach=img,
                )
            )
            is True
        )

        # Warning fired for the unmatched ref
        warning_texts = " ".join(
            str(c) for c in mock_logger.warning.call_args_list
        )
        assert "missing-file.jpg" in warning_texts

    # An unmatched cid: with only a PDF keeps the mixed wrapper.
    sent_messages.clear()
    with mock.patch("apprise.plugins.email.base.logger"):
        assert (
            bool(
                obj.notify(
                    body='<p>body <img src="cid:ghost.jpg"></p>',
                    title="test",
                    notify_type=NotifyType.INFO,
                    # application/pdf is not an image or ghost.jpg
                    attach=aa,
                )
            )
            is True
        )
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    # No inline parts exist: wrapper must be mixed, not related
    assert "multipart/mixed" in msg
    assert "multipart/related" not in msg
    assert "Content-ID" not in msg

    # A matching explicit cid: reference also inlines a PDF.
    sent_messages.clear()
    with mock.patch("apprise.plugins.email.base.logger") as mock_logger:
        assert (
            bool(
                obj.notify(
                    body=f'<p>body <embed src="cid:{pdf_attach.name}"></p>',
                    title="test",
                    notify_type=NotifyType.INFO,
                    # same PDF attachment as earlier tests
                    attach=aa,
                )
            )
            is True
        )
    # The body ref matched by name, so no "no attachment matches" warning
    for call in mock_logger.warning.call_args_list:
        assert "apprise-test" not in str(call)
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    # Explicit cid: ref to PDF must be honored: related wrapper, inline
    assert "multipart/related" in msg
    assert "Content-Disposition: inline" in msg
    assert "Content-ID" in msg

    # inline=True, HTML, cid: ref encoded with %20 for a file whose actual
    # name contains a space: the decoded ref matches the attachment so no
    # spurious warning is fired and the image is inlined exactly once
    spaced_attach = AttachFile(img, name="my photo.gif")
    aa_spaced = AppriseAttachment()
    aa_spaced.add(spaced_attach)

    sent_messages.clear()
    with mock.patch("apprise.plugins.email.base.logger") as mock_logger:
        assert (
            bool(
                obj.notify(
                    body='<img src="cid:my%20photo.gif">',
                    title="test",
                    notify_type=NotifyType.INFO,
                    attach=aa_spaced,
                )
            )
            is True
        )

    # Percent-decoding lets the cid: reference match the spaced filename.
    for call in mock_logger.warning.call_args_list:
        assert "my" not in str(call), (
            "Spurious warning fired for a cid: ref that should have "
            "matched after %20 normalisation"
        )
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    # Image is inlined exactly once (no duplicate anchor)
    assert msg.count("cid:my%20photo.gif") == 1
    assert "Content-Disposition: inline" in msg
    assert "Content-ID" in msg

    # inline=True, HTML, inaccessible attachment
    bad_attach = AttachFile("/nonexistent/path/photo.jpg")
    aa_bad = AppriseAttachment()
    aa_bad.add(bad_attach)

    sent_messages.clear()
    assert (
        bool(
            obj.notify(
                body="<p>body</p>",
                title="test",
                notify_type=NotifyType.INFO,
                attach=aa_bad,
            )
        )
        is False  # bad attachment detected by the main loop
    )
    # An inaccessible attachment fails before SMTP delivery.
    assert len(sent_messages) == 0

    # inline=True, TEXT format, inaccessible attachment
    sent_messages.clear()
    assert (
        bool(
            obj_txt.notify(
                body="plain body",
                title="test",
                notify_type=NotifyType.INFO,
                attach=aa_bad,
            )
        )
        is False
    )
    assert len(sent_messages) == 0

    # URL round-trip: inline=yes survives url() -> parse_url()
    assert "inline=yes" in obj.url()
    parsed = email.NotifyEmail.parse_url(obj.url())
    assert parsed is not None
    assert parsed.get("inline") is True

    # inline=no parses as False
    obj2 = Apprise.instantiate(
        "mailto://user:pass@gmail.com?inline=no", suppress_exceptions=False
    )
    assert isinstance(obj2, email.NotifyEmail)
    assert obj2.inline is False
    assert "inline" not in obj2.url()


def test_plugin_email_subject_line_breaks_are_flattened():
    """NotifyEmail() turns a multi-line title into a one-line subject."""

    messages = list(
        email.NotifyEmail.prepare_emails(
            subject="Build failed\r\non   host1\n\tBcc: evil@example.com",
            body="body",
            from_addr=("Apprise", "user@example.com"),
            to=[(None, "to@example.com")],
        )
    )
    assert len(messages) == 1

    # Only the header block matters here
    headers = messages[0].body.split("\n\n", 1)[0]
    assert "Subject: Build failed on host1 Bcc: evil@example.com" in headers

    # No extra header was injected by the line breaks
    assert "\nBcc:" not in headers


def test_plugin_email_pgp_subject_line_breaks_are_flattened():
    """NotifyEmail() flattens the subject inside PGP encrypted mail too."""

    # Capture the content handed over for encryption
    pgp = mock.Mock()
    pgp.encrypt.return_value = "-----BEGIN PGP MESSAGE-----"
    pgp.autocrypt_header.return_value = None

    with mock.patch.object(email.base._pgp, "PGP_SUPPORT", True):
        messages = list(
            email.NotifyEmail.prepare_emails(
                subject="Build failed\non host1",
                body="body",
                from_addr=("Apprise", "user@example.com"),
                to=[(None, "to@example.com")],
                pgp=pgp,
                pgp_mode=email.base.PGPMode.ENCRYPT,
            )
        )

    assert len(messages) == 1

    # Both the encrypted copy and the outer message use one line
    encrypted = pgp.encrypt.call_args[0][0]
    assert "Subject: Build failed on host1\n" in encrypted
    assert "Subject: Build failed on host1\n" in messages[0].body


def test_plugin_email_retry_skips_delivered_recipients():
    """NotifyEmail() retries only the recipients that failed."""

    sent = []

    def sendmail(from_addr, to_addrs, body):
        # Record the recipient and fail only for the second one
        sent.append(to_addrs[0])
        return to_addrs[0] != "b@example.com"

    controller = mock.MagicMock()
    controller.return_value.__enter__.return_value.sendmail.side_effect = (
        sendmail
    )

    with mock.patch.object(email.base, "AppriseSMTPController", controller):
        aobj = Apprise()
        assert aobj.add(
            "mailto://user:pass@example.com"
            "?to=a@example.com,b@example.com&retry=1&wait=0"
        )
        assert not aobj.notify(body="body", title="title")

    # The healthy recipient is contacted once, the failing one twice
    assert sent.count("a@example.com") == 1
    assert sent.count("b@example.com") == 2


def test_plugin_email_reply_to_multiple_recipients():
    """NotifyEmail() sets Reply-To on the email of every recipient."""

    sent = {}

    def sendmail(from_addr, to_addrs, body):
        # Keep the message sent to each recipient
        sent[to_addrs[0]] = body
        return True

    controller = mock.MagicMock()
    controller.return_value.__enter__.return_value.sendmail.side_effect = (
        sendmail
    )

    with mock.patch.object(email.base, "AppriseSMTPController", controller):
        aobj = Apprise()
        assert aobj.add(
            "mailto://user:pass@example.com"
            "?to=a@example.com,b@example.com,c@example.com"
            "&reply=Chris<noreply@example.com>"
        )
        assert aobj.notify(body="body", title="title")

    # Each recipient got its own email with the Reply-To header
    assert sorted(sent) == ["a@example.com", "b@example.com", "c@example.com"]
    for body in sent.values():
        headers = body.split("\n\n", 1)[0].splitlines()
        assert "Reply-To: Chris <noreply@example.com>" in headers


@pytest.mark.parametrize(
    "name",
    (
        'Pat "PJ" Doe',
        'Ops "old, old@b.ca, new" team',
        "Support: Billing",
        "a < b",
        "'t Hooft",
        "Back\\slash, Pat\\",
    ),
)
def test_plugin_email_names_reload(name):
    """Names are the same once the URL is read back."""
    entry = formataddr((name, "pat@b.ca"))
    obj = email.NotifyEmail(
        host="a.ca",
        user="user",
        password="pass",
        from_addr=formataddr((name, "me@b.ca")),
        targets=[entry, "x@b.ca"],
        cc=formataddr((name, "cc@b.ca")),
    )
    again = Apprise.instantiate(obj.url(privacy=False))
    for result in (obj, again):
        assert result.targets == [(name, "pat@b.ca"), (False, "x@b.ca")]
        assert tuple(result.from_addr) == (name, "me@b.ca")
        assert result.names["cc@b.ca"] == name
        assert not result.invalid_targets


# Names that would be split apart, or refused, if written without care
RECIPIENT_NAMES = (
    "Pat",
    "Pat O'Brien",
    "'t Hooft",
    "Doe, Jane",
    "Ops, old@b.ca, new",
    "Support: Billing",
    'Pat "PJ" Doe',
    "a < b; c",
    "Back\\slash, Pat\\",
    "Ünal Müller",
    "Müller, Ünal",
    "C@k3MiX",
    "C++",
    # Side by side, the text between these two would read as a comment
    "Pat =(",
    "Sam =)",
    "Pat (Ops)",
    # Spacing is part of a name
    "Alpha  Team",
    "Alpha\tTeam",
    "Alpha\u00a0Team",
    # The longest name that needs no quotes, and the first that does
    "x" * 128,
    "x" * 129,
)

# A URL of each service that sends email, up to its recipients
EMAIL_SERVICES = {
    "acs": "acs://me@b.ca/{}/contoso.communication.azure.com/".format(
        "YWJj" * 22
    ),
    "brevo": "brevo://abcd:me@b.ca/",
    "email": "mailtos://me:pass@b.ca/",
    "groundmail": "groundmail://abcd:me@b.ca/",
    "mailgun": "mailgun://me@b.ca/{}-{}-{}/".format(
        "a" * 32, "b" * 8, "c" * 8
    ),
    "mailersend": "mailersend://abcd:me@b.ca/",
    "office365": "o365://me@b.ca/ab-cd-ef-gh/aa-bb-cc-dd/abcd1234/",
    "pingram": "pingram://pingram_sk_key/",
    "postmark": "postmark://abcd:me@b.ca/",
    "resend": "resend://abcd:me@b.ca/",
    "sendpulse": "sendpulse://me@b.ca/abcd/efgh/",
    "sequenzy": "sequenzy://sq_live_123:me@b.ca/",
    "sendgrid": "sendgrid://abcd:me@b.ca/",
    "ses": "ses://me@b.ca/T1JJ3TD4JD/TIiajkdnlazk7FQ/us-west-2/",
    "smtp2go": "smtp2go://me@b.ca/{}/".format("a" * 32),
    "sparkpost": "sparkpost://me@b.ca/{}/".format("a" * 32),
}

# These send to an address only, and have no use for its name
UNNAMED_SERVICES = {"brevo", "mailersend", "sendgrid"}

# These accept a name with the sender's address in ?from=
NAMED_SENDER_SERVICES = {
    "email",
    "groundmail",
    "mailgun",
    "postmark",
    "resend",
    "sendpulse",
    "sequenzy",
    "ses",
}

# These have a ?reply= option (Office 365 calls it ?reply_to=)
NAMED_REPLY_SERVICES = {
    "acs",
    "email",
    "groundmail",
    "office365",
    "postmark",
    "resend",
    "sequenzy",
}
REPLY_SERVICES = NAMED_REPLY_SERVICES | {
    "brevo",
    "mailersend",
    "pingram",
    "ses",
}


def target_emails(obj):
    """Returns the addresses a service will send to, sorted."""
    return sorted(
        target["email"]
        if isinstance(target, dict)
        else (target[1] if isinstance(target, tuple) else target)
        for target in obj.targets
        if not isinstance(target, dict) or "email" in target
    )


@pytest.mark.parametrize("name", RECIPIENT_NAMES)
@pytest.mark.parametrize("short", (True, False))
def test_format_email(name, short):
    """What format_email() writes is read back as the same email."""
    entry = utils.parse.format_email("pat@b.ca", name, short=short)
    results = utils.parse.parse_emails(f"a@b.ca, {entry}, c@b.ca")
    assert results == ["a@b.ca", entry, "c@b.ca"]

    result = utils.parse.is_email(entry)
    assert (result["name"], result["full_email"]) == (name, "pat@b.ca")


@pytest.mark.parametrize(
    "value",
    (
        "b@b.ca, a@b.ca;b@b.ca c@b.ca",
        "[b@b.ca, a@b.ca]",
        ["b@b.ca", "a@b.ca", "b@b.ca", None, 5],
        "",
        "[]",
        ";,",
        None,
    ),
)
def test_parse_emails_unique_plain(value):
    """Plain emails are split like parse_list(), in the order given."""
    results = utils.parse.parse_emails(value, unique=True)
    expected = utils.parse.parse_list(value, sort=False)
    assert results == list(dict.fromkeys(expected))


def test_parse_emails_unique_named():
    """The first entry for an address is the one that is kept."""
    named = '"Doe, Jane" <jane@b.ca>'
    emails = ([f"b@b.ca, {named}", "jane@b.ca"], "bad@, bad@")
    assert utils.parse.parse_emails(*emails, unique=True) == [
        "b@b.ca",
        named,
        "bad@",
    ]

    # Everything is listed unless asked otherwise
    assert len(utils.parse.parse_emails(*emails)) == 5


@pytest.mark.parametrize(
    "text, expected",
    (
        ('"a@b.ca, b@b.ca"', ["a@b.ca", "b@b.ca"]),
        ('"Pat <a@b.ca>, Bob <b@b.ca>"', ["Pat <a@b.ca>", "Bob <b@b.ca>"]),
        ('"a@b.ca, b@b.ca"; c@b.ca', ["a@b.ca", "b@b.ca", "c@b.ca"]),
        # Here the quotes are around a name
        ('"a@b.ca, b@b.ca" <c@b.ca>', ['"a@b.ca, b@b.ca" <c@b.ca>']),
        ('"a@b.ca, b@b.ca": c@b.ca', ['"a@b.ca, b@b.ca": c@b.ca']),
    ),
)
def test_parse_emails_double_quoted_list(text, expected):
    """Double quotes can surround a list, a part of it, or a name."""
    assert utils.parse.parse_emails(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    (
        ('"Doe, Jane" (work) <a@b.ca>', []),
        ('"Doe, Jane"(work)<a@b.ca>', []),
        ('"Doe, Jane" (work): a@b.ca', []),
        # The address in a name or a comment is not used instead
        ('"old@b.ca" (work) <a@b.ca>', []),
        ('"Pat" (old@b.ca) <a@b.ca>', []),
        ('"Pat" (work <a@b.ca>', []),
        ('"Pat" (was (old@b.ca)) <a@b.ca>', []),
        # The next entry is still read
        ('"Pat" (x, y) <a@b.ca>, p@b.ca', [("", "p@b.ca")]),
        # A name with no quotes can hold a comment
        ("Pat (work) <a@b.ca>", [("Pat (work)", "a@b.ca")]),
        # These are two emails
        ('"a@b.ca" p@b.ca', [("", "a@b.ca"), ("", "p@b.ca")]),
    ),
)
def test_parse_emails_comment_after_quoted_name(text, expected):
    """A quoted name needs its address right after it."""
    found = filter(
        None, map(utils.parse.is_email, utils.parse.parse_emails(text))
    )
    assert [(e["name"], e["full_email"]) for e in found] == expected


@pytest.mark.parametrize(
    "text",
    (
        '"a@b.ca" (x) ',
        '"a" (x)',
        '"a@b.ca"' + " (x)" * 50,
        '"a" (',
        "a@b.ca(x)",
        "((x)",
        "(" + "(x)" * 50,
        '"a@b.ca" ((x)) ',
        '"a"\n (x) ',
        "(\n@",
        "a@",
        "a@" + "b" * 254,
        '"a\n ',
        '"a\n b" (x) ',
        '"a@b.ca" x ',
        '"a"' + " " * 500,
        '"a@b.ca" "x"',
    ),
)
def test_parse_emails_comments_are_quick(text):
    """Long text made of names and comments does not slow us down."""
    text = text * (60000 // len(text))
    start = time.monotonic()
    utils.parse.parse_emails(text)
    utils.parse.is_email(text)
    Apprise.instantiate(
        {"schema": "pingram", "apikey": "pingram_sk_key", "targets": text}
    )
    assert time.monotonic() - start < 10


@pytest.mark.parametrize(
    "text, name",
    (
        ("C++ <a@b.ca>", "C++"),
        ("C++: a@b.ca", "C++"),
        ("A+ Team+ <a@b.ca>", "A+ Team+"),
        # A + that touches what follows is a space from a URL
        ("Pat+<a@b.ca>", "Pat"),
        ("Pat+:a@b.ca", "Pat"),
        ("Pat + <a@b.ca>", "Pat +"),
    ),
)
def test_is_email_plus_after_name(text, name):
    """A + at the end of a name is kept when a real space follows it."""
    result = utils.parse.is_email(text)
    assert (result["name"], result["full_email"]) == (name, "a@b.ca")
    assert utils.parse.parse_emails(text) == [text]


@pytest.mark.parametrize(
    "text, expected",
    (
        # Brackets in a name are kept
        ("Pat [Ops] <a@b.ca>", ["Pat [Ops] <a@b.ca>"]),
        ("[Ops] Pat <a@b.ca>, b@b.ca", ["[Ops] Pat <a@b.ca>", "b@b.ca"]),
        ("[Ops] [EU] <a@b.ca>", ["[Ops] [EU] <a@b.ca>"]),
        ('"Doe, [x], Pat" <a@b.ca>', ['"Doe, [x], Pat" <a@b.ca>']),
        # and those around a list are not
        (
            '["Doe, [x], Pat" <a@b.ca>], [Jo <b@b.ca>]',
            ['"Doe, [x], Pat" <a@b.ca>', "Jo <b@b.ca>"],
        ),
        # A list inside of another one is not supported
        ("[[a@b.ca], [b@b.ca]]", ["[[a@b.ca]", "[b@b.ca]]"]),
        ("[]", []),
    ),
)
def test_parse_emails_square_brackets(text, expected):
    """Square brackets are only removed when they surround a list."""
    assert utils.parse.parse_emails(text) == expected


@pytest.mark.parametrize(
    "text",
    ("[", "[]", ",[", "[,", '["', "[\\", ',[\\"', "[a@b.ca],", "[ ", '"[\\"'),
)
def test_square_brackets_are_quick(text):
    """Many square brackets do not slow us down."""
    start = time.monotonic()
    utils.parse.remove_list_brackets(text * 50000 + "x")
    assert time.monotonic() - start < 5


@pytest.mark.parametrize("service", sorted(set(EMAIL_SERVICES) - {"pingram"}))
def test_email_services_default_sender_capitals(service):
    """Capitals in our own domain never make us a second recipient."""
    url = EMAIL_SERVICES[service].replace("me@b.ca", "me@B.CA")
    url = url.replace("pass@b.ca", "pass@B.CA")
    obj = Apprise.instantiate(
        url + "?cc=me@B.CA&bcc=me@b.ca", suppress_exceptions=False
    )
    assert "B.CA" in url
    for result in (obj, Apprise.instantiate(obj.url())):
        assert target_emails(result) == ["me@b.ca"]
        assert set(result.cc) | set(result.bcc) <= {"me@b.ca"}

        # Our own address is still not written as an option
        assert "from=" not in result.url()


@pytest.mark.parametrize("name", RECIPIENT_NAMES)
def test_plugin_email_legacy_name_reload(name):
    """The older name= option keeps any name as it was given."""
    obj = Apprise.instantiate(
        "mailtos://me:pass@b.ca/to@b.ca?from=ops@b.ca&name="
        + NotifyBase.quote(name, safe="")
    )
    for result in (obj, Apprise.instantiate(obj.url())):
        assert tuple(result.from_addr) == (name, "ops@b.ca")


@pytest.mark.parametrize("service", sorted(NAMED_SENDER_SERVICES))
def test_email_services_sender_on_two_lines(service):
    """A sender has to be on one line."""
    sender = NotifyBase.quote('"Support:\r\n Billing"\r\n <pat@b.ca>', safe="")
    with pytest.raises(AppriseImproperlyConfigured):
        Apprise.instantiate(
            EMAIL_SERVICES[service] + f"?from={sender}",
            suppress_exceptions=False,
        )


def test_pingram_long_list_is_quick():
    """A long list of ids is read in full, and does not slow us down."""
    start = time.monotonic()
    obj = Apprise.instantiate(
        {
            "schema": "pingram",
            "apikey": "pingram_sk_key",
            "targets": "bob " * 40000 + "a@b.ca",
        }
    )
    assert time.monotonic() - start < 10
    assert len(obj.targets) == 40000
    assert obj.targets[-1] == {"id": "bob", "email": "a@b.ca"}


@pytest.mark.parametrize("service", sorted(EMAIL_SERVICES))
@pytest.mark.parametrize(
    "text, expected",
    (
        ("pat@b.ca (formerly, old@c.ca, retired)", ["pat@b.ca"]),
        ("pat@b.ca (formerly\nold@c.ca, retired)", ["pat@b.ca"]),
        # A comment that has another one inside of it
        ("pat@b.ca (formerly (work), old@c.ca, retired)", ["pat@b.ca"]),
        ('pat@b.ca (formerly "Ops (EU)", old@c.ca, retired)', ["pat@b.ca"]),
        ("old@c.ca(work) <pat@b.ca>", ["pat@b.ca"]),
        # Only a part of the name is in quotes
        ('Pat "old@c.ca" Smith <pat@b.ca>', []),
        ('"old@c.ca" Smith: pat@b.ca', []),
        ('"old@c.ca" "new@c.ca" <pat@b.ca>', []),
        # A comment can't be next to a name in quotes, or touch an address
        ('"old@c.ca" (work) <pat@b.ca>', []),
        ('"old@c.ca" (Ops (EU)): pat@b.ca', []),
        ('"old@c.ca"(work) <pat@b.ca>', []),
        ("pat@b.ca(was, old@c.ca)", []),
    ),
)
def test_email_services_address_in_comment(service, text, expected):
    """An address in a comment, or in a name, is never emailed."""
    obj = Apprise.instantiate(
        EMAIL_SERVICES[service] + "?to=" + NotifyBase.quote(text, safe="")
    )
    for result in (obj, Apprise.instantiate(obj.url())):
        assert target_emails(result) == expected
        if not expected:
            # Nobody is left to notify, even by an id
            assert not result.targets
            assert unquote(result.url()).count("old@c.ca") == 1


@pytest.mark.parametrize(
    "text",
    (
        '"a@b.ca"\n<p@b.ca>',
        '"a@b.ca"\n "p@b.ca"',
        '"a@b.ca,\n p@b.ca"',
        '"a@b.ca",\n "p@b.ca"',
        '"a@b.ca", Pat <p@b.ca>',
        '"a@b.ca"\n Pat <p@b.ca>',
        "a@b.ca\n p@b.ca",
        '"a@b.ca" (Ops (EU)), p@b.ca',
        '"a@b.ca" (Ops (EU)), Pat (work) <p@b.ca>',
    ),
)
def test_parse_emails_separate_entries(text):
    """An address on its own is not mistaken for the name of the next one."""
    found = map(utils.parse.is_email, utils.parse.parse_emails(text))
    assert [e["full_email"] for e in found if e] == ["a@b.ca", "p@b.ca"]


def test_format_email_quotes():
    """Quotes are only added when the name needs them."""
    write = utils.parse.format_email
    assert write("pat@b.ca") == "pat@b.ca"
    assert write("pat@b.ca", False) == "pat@b.ca"
    assert write("pat@b.ca", "Pat") == "Pat <pat@b.ca>"
    assert write("pat@b.ca", "Pat", short=True) == "Pat:pat@b.ca"
    for short in (True, False):
        entry = write("pat@b.ca", "Doe, Pat", short=short)
        assert entry == '"Doe, Pat" <pat@b.ca>'


@pytest.mark.parametrize("name", RECIPIENT_NAMES)
@pytest.mark.parametrize("service", EMAIL_SERVICES)
@pytest.mark.parametrize("place", ("{}/?", "?to={}&"))
def test_email_services_names_reload(place, service, name):
    """Every recipient is the same once the URL is read back."""
    write = utils.parse.format_email
    options = "&".join(
        "{}={}".format(
            key, NotifyBase.quote(write(f"{key}@b.ca", name), safe="")
        )
        for key in ("cc", "bcc", "reply")
    )
    if service == "office365":
        options = options.replace("reply=", "reply_to=")

    url = "{}{}{}".format(
        EMAIL_SERVICES[service],
        place.format(NotifyBase.quote(write("to@b.ca", name), safe="")),
        options,
    )
    obj = Apprise.instantiate(url, suppress_exceptions=False)
    again = Apprise.instantiate(obj.url(), suppress_exceptions=False)

    # Nobody is lost or added, before or after
    for result in (obj, again):
        assert target_emails(result) == ["to@b.ca"]
        assert set(result.cc) == {"cc@b.ca"}
        assert set(result.bcc) == {"bcc@b.ca"}
        if service in REPLY_SERVICES:
            assert "reply@b.ca" in str(result.reply_to)

        # The names are kept wherever the service uses them
        if service in UNNAMED_SERVICES:
            assert not hasattr(result, "names")
            continue

        assert result.names["cc@b.ca"] == name
        if service in NAMED_REPLY_SERVICES:
            assert result.names["reply@b.ca"] == name

        if service in ("acs", "postmark", "sendpulse"):
            assert result.names["to@b.ca"] == name

        elif isinstance(result.targets[0], tuple):
            assert result.targets == [(name, "to@b.ca")]


# Recipients the way people type them, and who is to be emailed
TYPED_RECIPIENTS = (
    # An address used as a name
    ("me@c.ca: jane@b.ca", ["jane@b.ca"]),
    ("me@c.ca <jane@b.ca>", ["jane@b.ca"]),
    # Quotes and brackets around a whole list, or an entry
    ("'alice@b.ca', 'bob@b.ca'", ["alice@b.ca", "bob@b.ca"]),
    ('"alice@b.ca", "bob@b.ca"', ["alice@b.ca", "bob@b.ca"]),
    ('alice@b.ca, "bob@b.ca"', ["alice@b.ca", "bob@b.ca"]),
    ('"alice@b.ca, bob@b.ca"', ["alice@b.ca", "bob@b.ca"]),
    ('"alice@b.ca bob@b.ca"', ["alice@b.ca", "bob@b.ca"]),
    ('"a@b.ca, b@b.ca", c@b.ca', ["a@b.ca", "b@b.ca", "c@b.ca"]),
    ("alice@b.ca, 'bob@b.ca'", ["alice@b.ca", "bob@b.ca"]),
    ("[alice@b.ca, bob@b.ca]", ["alice@b.ca", "bob@b.ca"]),
    ("[a@b.ca],[b@b.ca]", ["a@b.ca", "b@b.ca"]),
    ("[a@b.ca] [b@b.ca], c@b.ca", ["a@b.ca", "b@b.ca", "c@b.ca"]),
    ("[a@b.ca][b@b.ca, c@b.ca]", ["a@b.ca", "b@b.ca", "c@b.ca"]),
    # Every way to separate one from the next
    ("a@b.ca,b@b.ca", ["a@b.ca", "b@b.ca"]),
    ("a@b.ca; b@b.ca", ["a@b.ca", "b@b.ca"]),
    ("a@b.ca c@b.ca b@b.ca", ["a@b.ca", "b@b.ca", "c@b.ca"]),
    # Comments
    ("pat@b.ca (at work)", ["pat@b.ca"]),
    ("pat@b.ca (formerly old@b.ca retired)", ["pat@b.ca"]),
    # Addresses holding characters a URL uses
    ("sales/eu@b.ca", ["sales/eu@b.ca"]),
    ("o'brien@b.ca, a+b@b.ca", ["a+b@b.ca", "o'brien@b.ca"]),
    # An apostrophe that starts an address belongs to it
    ("'alice@b.ca", ["'alice@b.ca"]),
    ("<'alice@b.ca>", ["'alice@b.ca"]),
    ("a@b.ca, 'alice@b.ca", ["'alice@b.ca", "a@b.ca"]),
)


@pytest.mark.parametrize("text, expected", TYPED_RECIPIENTS)
@pytest.mark.parametrize("service", EMAIL_SERVICES)
@pytest.mark.parametrize("place", ("{}/", "?to={}"))
def test_email_services_typed_recipients(place, service, text, expected):
    """Every service emails the same people for the same text."""
    if service == "pingram" and ("(" in text or "me@c.ca" in text):
        pytest.skip("Pingram reads words with no quotes as recipient ids")

    if (service, place) == ("office365", "{}/") and (
        text[-1] in ")]'\"" or text[0] in '["'
    ):
        pytest.skip("Office 365 keeps this as part of the secret")

    url = EMAIL_SERVICES[service] + place.format(
        NotifyBase.quote(text, safe="")
    )
    obj = Apprise.instantiate(url, suppress_exceptions=False)
    assert target_emails(obj) == expected

    again = Apprise.instantiate(obj.url(), suppress_exceptions=False)
    assert target_emails(again) == expected


@pytest.mark.parametrize(
    "ending",
    (
        "part2,foo@bar.ca",
        "foo@bar.ca,part2",
        "part2;foo@bar.ca",
        "foo@bar.ca part2",
        "##,foo@bar.ca",
        ",foo@bar.ca",
        "(x),foo@bar.ca",
        "[foo@bar.ca]",
    ),
)
def test_office365_secret_kept_whole(ending):
    """A secret that has a slash and an address in it is never cut short."""
    obj = Apprise.instantiate(
        "o365://me@b.ca/ab-cd-ef-gh/aa-bb-cc-dd/abcd1234/{}/to@b.ca".format(
            NotifyBase.quote(ending, safe="")
        )
    )
    for result in (obj, Apprise.instantiate(obj.url())):
        assert result.secret == f"abcd1234/{ending}"
        assert target_emails(result) == ["to@b.ca"]
        assert not result.invalid_targets

    # No part of it is shown when it is to be hidden
    assert "part2" not in obj.url(privacy=True)
    assert "bar.ca" not in obj.url(privacy=True)


@pytest.mark.parametrize(
    "value", ("sales%20eu", "sales/eu", "sales?eu", "sales#eu", "a%2Fb", "a+b")
)
def test_office365_url_decoded_once(value):
    """Every part of the URL is the same once it is read back."""
    address = f"{value}@b.ca"
    obj = Apprise.instantiate(
        {
            "schema": "o365",
            "source": address,
            "tenant": "ab-cd-ef-gh",
            "client_id": "aa-bb-cc-dd",
            "secret": value,
            "targets": [address],
        },
        suppress_exceptions=False,
    )
    again = Apprise.instantiate(obj.url(), suppress_exceptions=False)
    for result in (obj, again):
        assert result.source == address
        assert result.secret == value
        assert result.targets == [(False, address)]


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_office365_sender_in_request(mock_post, mock_get):
    """A sender with a # in it is escaped in the requests to Microsoft."""
    response = mock.Mock(
        status_code=202,
        content=b'{"access_token": "abc", "expires_in": 3600}',
        headers={},
    )
    mock_post.return_value = response
    mock_get.return_value = response
    obj = Apprise.instantiate(
        EMAIL_SERVICES["office365"] + "to@b.ca?from=pat_c.ca%23EXT%23@b.ca"
    )
    assert obj.notify("body") is True
    assert mock_post.call_args[0][0].endswith(
        "/users/pat_c.ca%23EXT%23@b.ca/sendMail"
    )


def test_office365_named_list_with_secret():
    """A list of names is read from the path if the secret is elsewhere."""
    text = NotifyBase.quote("Pat <pat@b.ca>, Bob <bob@c.ca>", safe="")
    obj = Apprise.instantiate(
        f"o365://me@b.ca/ab-cd-ef-gh/aa-bb-cc-dd/{text}?oauth_secret=abcd"
    )
    for result in (obj, Apprise.instantiate(obj.url())):
        assert result.secret == "abcd"
        assert sorted(result.targets) == [
            ("Bob", "bob@c.ca"),
            ("Pat", "pat@b.ca"),
        ]


@pytest.mark.parametrize(
    "path, expected",
    (
        ("pat@b.ca/other", ["pat@b.ca"]),
        ("other/pat@b.ca", ["pat@b.ca"]),
        ("a@b.ca/other/c@b.ca", ["a@b.ca", "c@b.ca"]),
    ),
)
def test_office365_recipients_with_secret(path, expected):
    """All recipients are found, and nothing else in the path is shown."""
    obj = Apprise.instantiate(
        f"o365://me@b.ca/ab-cd-ef-gh/aa-bb-cc-dd/{path}?oauth_secret=abcd"
    )
    for result in (obj, Apprise.instantiate(obj.url())):
        assert result.secret == "abcd"
        assert target_emails(result) == expected
        assert not result.invalid_targets
        assert "other" not in result.url()


@pytest.mark.parametrize(
    "path", ("other,pat@b.ca", "pat@b.ca,other", "Pat <pat@b.ca>,other")
)
def test_office365_unused_path_stays_hidden(path):
    """Path text that is not all emails is never used, saved or shown."""
    path = NotifyBase.quote(path, safe="")
    obj = Apprise.instantiate(
        f"o365://me@b.ca/ab-cd-ef-gh/aa-bb-cc-dd/{path}?oauth_secret=abcd"
    )
    for result in (obj, Apprise.instantiate(obj.url())):
        assert result.secret == "abcd"
        assert target_emails(result) == ["me@b.ca"]
        assert not result.invalid_targets
        assert "other" not in result.url(privacy=True)


@pytest.mark.parametrize("key", ("to", "cc", "bcc", "reply_to"))
def test_office365_plus_in_address(key):
    """A + is a space in these URLs, so one in an address is encoded."""
    obj = Apprise.instantiate(
        EMAIL_SERVICES["office365"] + f"?{key}=sam%2Balerts@b.ca"
    )
    for result in (obj, Apprise.instantiate(obj.url())):
        found = target_emails(result) if key == "to" else getattr(result, key)
        assert list(found) == ["sam+alerts@b.ca"]


@pytest.mark.parametrize(
    "targets, expected",
    (
        (["a@b.ca", None, 5], ["a@b.ca"]),
        (["a@b.ca", ["b@b.ca", ("c@b.ca",)]], ["a@b.ca", "b@b.ca", "c@b.ca"]),
        ({"a@b.ca"}, ["a@b.ca"]),
        (5, []),
    ),
)
def test_pingram_target_lists(targets, expected):
    """Lists inside of lists are read, and anything not text is ignored."""
    obj = Apprise.instantiate(
        {"schema": "pingram", "apikey": "pingram_sk_key", "targets": targets},
        suppress_exceptions=False,
    )
    assert target_emails(obj) == expected


@pytest.mark.parametrize("service", sorted(UNNAMED_SERVICES))
def test_email_services_send_once(service):
    """The same address is emailed once, even if its names differ."""
    text = NotifyBase.quote("Pat <a@b.ca>, Jane <a@b.ca>", safe="")
    for place in (f"{text}/", f"?to={text}"):
        obj = Apprise.instantiate(EMAIL_SERVICES[service] + place)
        assert obj.targets == ["a@b.ca"]


@pytest.mark.parametrize(
    "text, expected",
    (
        # An id goes with the email or phone number after it
        (
            "@alice pat@b.ca, Bob <bob@b.ca>",
            [
                {"id": "alice", "email": "pat@b.ca"},
                {"id": "Bob", "email": "bob@b.ca"},
            ],
        ),
        (
            "@alice a@b.ca +15551234567 @bob",
            [
                {"id": "alice", "email": "a@b.ca", "number": "+15551234567"},
                {"id": "bob"},
            ],
        ),
        # Quotes around an email do not matter
        (
            "alice \"a@b.ca\", bob 'b@b.ca'",
            [
                {"id": "alice", "email": "a@b.ca"},
                {"id": "bob", "email": "b@b.ca"},
            ],
        ),
        # A name in double quotes is not an id
        (
            '@alice "Doe, Jane" <jane@b.ca>, "Ops: b@b.ca": c@b.ca',
            [{"id": "alice", "email": "jane@b.ca"}, {"email": "c@b.ca"}],
        ),
        # When an email is refused, the id ahead of it is not used either
        ('@alice "old@c.ca" (Ops (EU)) <a@b.ca>', []),
        # A comment after an email is not used
        (
            "@alice a@b.ca (was (EU), old@c.ca)",
            [{"id": "alice", "email": "a@b.ca"}],
        ),
        ('alice "old@c.ca" Smith <a@b.ca>, b@b.ca', [{"email": "b@b.ca"}]),
        ("alice alice@, b@b.ca", [{"email": "b@b.ca"}]),
        ("alice +15551234567 alice@, b@b.ca", [{"email": "b@b.ca"}]),
        ("b@b.ca, alice alice@", [{"email": "b@b.ca"}]),
        # An entry of its own is skipped on its own
        ("alice, bad!, a@b.ca", [{"id": "alice", "email": "a@b.ca"}]),
        # Slashes stay in the address
        (
            "@alice sales/eu@b.ca",
            [{"id": "alice", "email": "sales/eu@b.ca"}],
        ),
        # Each recipient in its own square brackets
        (
            "[alice, pat@b.ca], [bob, sam@c.ca]",
            [
                {"id": "alice", "email": "pat@b.ca"},
                {"id": "bob", "email": "sam@c.ca"},
            ],
        ),
    ),
)
def test_pingram_recipient_groups(text, expected):
    """Ids, emails and phone numbers stay with the right recipient."""
    obj = Apprise.instantiate(
        EMAIL_SERVICES["pingram"] + NotifyBase.quote(text, safe="")
    )
    assert obj.targets == expected
    assert Apprise.instantiate(obj.url()).targets == expected


@pytest.mark.parametrize(
    "name", ("Support: old@b.ca", "old@b.ca", "C++", "Doe, Jane", "Ops")
)
def test_plugin_email_sender_name_reload(name):
    """A sender's name never becomes the address that is emailed."""
    sender = utils.parse.format_email("me@b.ca", name)
    obj = Apprise.instantiate(
        "mailtos://me:pass@b.ca/me@b.ca?from="
        + NotifyBase.quote(sender, safe="")
    )
    for result in (obj, Apprise.instantiate(obj.url())):
        assert tuple(result.from_addr) == (name, "me@b.ca")
        assert result.targets == [(False, "me@b.ca")]


def sender_details(obj):
    """Returns the name and address a service sends from."""
    if isinstance(obj.from_addr, (list, tuple)):
        name, address = obj.from_addr

    else:
        address = obj.from_addr
        name = getattr(obj, "from_name", None) or obj.names.get(address)

    return name, address


@pytest.mark.parametrize("name", ("old@c.ca", "Ops: old@c.ca", "C++", "Pat"))
@pytest.mark.parametrize("service", sorted(NAMED_SENDER_SERVICES))
def test_email_services_sender_name_reload(service, name):
    """A sender's name never becomes its address, or moves other details."""
    sender = utils.parse.format_email("me@b.ca", name)
    obj = Apprise.instantiate(
        EMAIL_SERVICES[service] + "?from=" + NotifyBase.quote(sender, safe="")
    )
    result = Apprise.instantiate(obj.url())
    assert sender_details(obj) == (name, "me@b.ca")
    assert sender_details(result) == (name, "me@b.ca")
    assert target_emails(result) == target_emails(obj)
    assert result.url_identifier == obj.url_identifier
    assert result.invalid_targets == obj.invalid_targets


@pytest.mark.parametrize(
    "sender, expected",
    (
        ("me@b.ca", "me@b.ca"),
        ("Ops", "Ops <me@b.ca>"),
        ("", "Apprise <me@b.ca>"),
    ),
)
@mock.patch("smtplib.SMTP")
def test_plugin_email_from_header_reload(mock_smtp, sender, expected):
    """The From header does not change once a URL is saved and loaded."""
    sendmail = mock_smtp.return_value.sendmail
    sendmail.return_value = {}
    obj = Apprise.instantiate(f"mailto://me:pass@b.ca/to@c.ca?from={sender}")
    for result in (obj, Apprise.instantiate(obj.url())):
        assert result.notify("body")
        message = message_from_string(sendmail.call_args[0][2])
        assert message["From"] == expected


@pytest.mark.parametrize("user", ("a/b", "a#b", "a?b", "a%41", "a+b", "o'b"))
@pytest.mark.parametrize("service", sorted(set(EMAIL_SERVICES) - {"pingram"}))
def test_email_services_sender_escaped(service, user):
    """A sender holding characters used by URLs is read back the same."""
    login = NotifyBase.quote(user, safe="")
    url = (
        EMAIL_SERVICES[service]
        .replace("//me:pass@", f"//{login}:pass@")
        .replace("me@b.ca", f"{login}@b.ca")
    )
    obj = Apprise.instantiate(url)
    result = Apprise.instantiate(obj.url())
    assert target_emails(obj) == [f"{user}@b.ca"]
    assert target_emails(result) == [f"{user}@b.ca"]
    assert result.url_identifier == obj.url_identifier
    assert not result.invalid_targets


@pytest.mark.parametrize("name", ("old@c.ca", "Ops: old@c.ca", "C++"))
@mock.patch("requests.post")
def test_office365_sender_name_reload(mock_post, name):
    """The sender's name is kept, and only its address is in the request."""
    mock_post.return_value = mock.Mock(
        status_code=200,
        content='{"access_token": "abcd", "expires_in": 3600}',
    )
    sender = NotifyBase.quote(
        utils.parse.format_email("me@b.ca", name), safe=""
    )
    obj = Apprise.instantiate(EMAIL_SERVICES["office365"] + f"?from={sender}")
    for result in (obj, Apprise.instantiate(obj.url())):
        assert result.source == "me@b.ca"
        assert result.from_name == name
        assert target_emails(result) == ["me@b.ca"]
        assert result.secret == "abcd1234"
        result.notify(body="body")
        assert "/users/me@b.ca/" in mock_post.call_args[0][0]


@pytest.mark.parametrize("name", ("old@c.ca", "Ops: old@c.ca"))
@pytest.mark.parametrize("option", ("", "?from="))
def test_sendpulse_secret_stays_hidden(name, option):
    """A name that reads as an email never moves the id and secret."""
    text = NotifyBase.quote(utils.parse.format_email("me@b.ca", name), safe="")
    obj = Apprise.instantiate(EMAIL_SERVICES["sendpulse"] + option + text)
    for result in (obj, Apprise.instantiate(obj.url())):
        assert result.from_addr == "me@b.ca"
        assert result.client_id == "abcd"
        assert result.client_secret == "efgh"
        assert not result.invalid_targets
        assert "efgh" not in result.url(privacy=True)


@pytest.mark.parametrize(
    "path, name, address",
    (
        # The sender is in the URL, and in an option
        ("me@b.ca/abcd/efgh/to@c.ca?user=sam@c.ca", None, "sam@c.ca"),
        ("me:pw@b.ca/abcd/efgh/to@c.ca?user=sam@c.ca", None, "sam@c.ca"),
        ("me@b.ca/abcd/efgh/to@c.ca?user=Pat<sam@c.ca>", "Pat", "sam@c.ca"),
        ("me@b.ca/abcd/efgh/to@c.ca?from=sam@c.ca", None, "sam@c.ca"),
        ("me@b.ca/abcd/efgh/to@c.ca?user=sam", None, "sam@b.ca"),
        # The sender is only in an option
        ("abcd/efgh/to@c.ca?user=sam@c.ca", None, "sam@c.ca"),
        ("abcd/efgh/to@c.ca?user=Pat<sam@c.ca>", "Pat", "sam@c.ca"),
        ("abcd/efgh/to@c.ca?from=sam@c.ca", None, "sam@c.ca"),
        ("b.ca/abcd/efgh/to@c.ca?user=sam", None, "sam@b.ca"),
        ("?id=abcd&secret=efgh&user=sam@c.ca&to=to@c.ca", None, "sam@c.ca"),
        (
            "abcd/efgh/to@c.ca?user=%22old@d.ca%22%20<sam@c.ca>",
            "old@d.ca",
            "sam@c.ca",
        ),
        # Both options; the address in from= is used first
        ("abcd/efgh/to@c.ca?from=sam@c.ca&user=bob", None, "sam@c.ca"),
        ("abcd/efgh/to@c.ca?from=sam@c.ca&user=me@b.ca", None, "sam@c.ca"),
        ("abcd/efgh/to@c.ca?from=Pat&user=sam@c.ca", "Pat", "sam@c.ca"),
        (
            "me@b.ca/abcd/efgh/to@c.ca?from=Pat&user=sam@c.ca",
            "Pat",
            "sam@c.ca",
        ),
    ),
)
def test_sendpulse_sender_options(path, name, address):
    """from= and user= set the sender, and never move the id and secret."""
    obj = Apprise.instantiate(f"sendpulse://{path}")
    for result in (obj, Apprise.instantiate(obj.url())):
        assert result.from_addr == address
        assert result.names[address] == (name or result.app_id)
        assert result.client_id == "abcd"
        assert result.client_secret == "efgh"
        assert result.targets == ["to@c.ca"]
        assert not result.invalid_targets
        assert "efgh" not in result.url(privacy=True)


@pytest.mark.parametrize(
    "source, mode, shown",
    (
        ("me@outlook.com", "org", True),
        ("me@outlook.com", "personal", True),
        ("me@b.ca", "personal", True),
        # An organization is the default here, so it is left out
        ("me@b.ca", "org", False),
    ),
)
def test_office365_mode_reload(source, mode, shown):
    """The chosen mode is kept, and so are the details that rely on it."""
    tenant = "ab-cd-ef-gh/" if mode == "org" else ""
    obj = Apprise.instantiate(
        f"o365://{source}/{tenant}aa-bb-cc-dd/abcd1234/to@c.ca?mode={mode}"
    )
    assert ("mode=" in obj.url()) is shown
    for result in (obj, Apprise.instantiate(obj.url())):
        assert result.mode == mode
        assert result.tenant == (tenant.rstrip("/") or None)
        assert result.client_id == "aa-bb-cc-dd"
        assert result.secret == "abcd1234"
        assert target_emails(result) == ["to@c.ca"]


@pytest.mark.parametrize(
    "text",
    (
        "Pat <pat@b.ca> (was (at work), old@b.ca)",
        'pat@b.ca (was ("old@b.ca"))',
        '"Pat <pat@b.ca> (was (at work), old@b.ca)"',
        "Pat (was (at work), old@b.ca) <pat@b.ca>",
        "Pat (Ops (EU)) <pat@b.ca>",
        "pat@b.ca (at work (EU))",
        '"Pat ((" <pat@b.ca>',
        "Pat ( <pat@b.ca>",
        "pat@b.ca (work), (home)",
    ),
)
def test_parse_emails_nested_comments(text):
    """An address inside of a comment is never used."""
    found = utils.parse.parse_emails(text, store_unparseable=False)
    assert [utils.parse.is_email(entry)["full_email"] for entry in found] == [
        "pat@b.ca"
    ]


@pytest.mark.parametrize("service", sorted(EMAIL_SERVICES))
def test_email_services_comment_reported(service):
    """A comment that holds an address is refused, and kept in the URL."""
    comment = "(was (work), old@c.ca)"
    text = NotifyBase.quote(f"a@b.ca {comment}, Pat <pat@b.ca>", safe="")
    obj = Apprise.instantiate(EMAIL_SERVICES[service] + f"?to={text}")
    for result in (obj, Apprise.instantiate(obj.url())):
        assert target_emails(result) == ["a@b.ca", "pat@b.ca"]
        invalid = getattr(result, "invalid_targets", None)
        assert (invalid or result._invalid_targets) == [comment]


# These accept ?from=; the others use the address that is in their URL
SENDER_SERVICES = NAMED_SENDER_SERVICES | {"acs", "office365", "pingram"}


@pytest.mark.parametrize("name", ("", "&name=Ops"))
@pytest.mark.parametrize(
    "sender",
    (
        # More than one sender
        "a@c.ca, Pat <pat@c.ca>",
        "a@c.ca; pat@c.ca",
        "a@c.ca Pat <pat@c.ca>",
        # An address that can't be used as it is
        "Pat <pat@c.ca> (work)",
        "pat@c.ca(work)",
        "pat@c.ca.",
        "pat@bad..ca",
    ),
)
@pytest.mark.parametrize("service", sorted(SENDER_SERVICES))
def test_email_services_unusable_sender(service, sender, name):
    """A sender that can't be used never falls back to another address."""
    url = EMAIL_SERVICES[service] + "?from=" + NotifyBase.quote(sender) + name
    with pytest.raises(AppriseImproperlyConfigured):
        Apprise.instantiate(url, suppress_exceptions=False)


@pytest.mark.parametrize("service", ("brevo", "mailersend", "sendgrid"))
def test_email_services_one_from_email(service):
    """A list is refused when it is passed in as the sender."""
    url = EMAIL_SERVICES[service]
    results = Apprise.instantiate(url).parse_url(url)
    results["schema"] = service
    results["from_email"] = "Pat <pat@c.ca>"
    assert Apprise.instantiate(dict(results)).from_email == "pat@c.ca"

    results["from_email"] = "a@c.ca, Pat <pat@c.ca>"
    with pytest.raises(AppriseImproperlyConfigured):
        Apprise.instantiate(results, suppress_exceptions=False)


@pytest.mark.parametrize("sender", ("pat@c.ca,", "Pat <pat@c.ca>;"))
@pytest.mark.parametrize("service", sorted(SENDER_SERVICES))
def test_email_services_sender_outer_commas(service, sender):
    """Commas and semicolons around the sender are ignored."""
    obj = Apprise.instantiate(
        EMAIL_SERVICES[service] + "?from=" + NotifyBase.quote(sender)
    )
    for result in (obj, Apprise.instantiate(obj.url())):
        address = getattr(result, "from_email", None) or result.from_addr
        if isinstance(address, tuple):
            address = address[1]

        assert address == "pat@c.ca"


@pytest.mark.parametrize("service", ("brevo", "mailersend", "ses"))
def test_email_services_one_reply_to(service):
    """These take one Reply-To address, so a list of them is refused."""
    url = EMAIL_SERVICES[service] + "?reply="
    obj = Apprise.instantiate(url + NotifyBase.quote("Pat <pat@c.ca>"))
    assert obj.reply_to in ("pat@c.ca", ("Pat", "pat@c.ca"))

    reply = NotifyBase.quote("a@c.ca, Pat <pat@c.ca>")
    with pytest.raises(AppriseImproperlyConfigured):
        Apprise.instantiate(url + reply, suppress_exceptions=False)


def test_pingram_one_reply_to():
    """A Reply-To that can't be used is reported and left out."""
    url = EMAIL_SERVICES["pingram"] + "to@b.ca?reply="
    obj = Apprise.instantiate(url + NotifyBase.quote("Pat <pat@c.ca>"))
    assert obj.reply_to == {"senderName": "Pat", "senderEmail": "pat@c.ca"}

    for reply in ("a@c.ca, Pat <pat@c.ca>", "Pat"):
        with mock.patch("apprise.plugins.pingram.NotifyPingram.logger") as log:
            obj = Apprise.instantiate(url + NotifyBase.quote(reply))

        assert obj.reply_to == {}
        assert "Reply-To" in str(log.warning.mock_calls)


def test_office365_personal_sender_outer_comma():
    """A comma after the sender does not change the mode or the details."""
    obj = Apprise.instantiate(
        "o365://me@b.ca/aa-bb-cc-dd/abcd1234/to@c.ca?from=me@outlook.com,"
    )
    for result in (obj, Apprise.instantiate(obj.url())):
        assert result.mode == "personal"
        assert result.source == "me@outlook.com"
        assert result.client_id == "aa-bb-cc-dd"
        assert result.secret == "abcd1234"


@pytest.mark.parametrize(
    "sender, expected",
    (
        ("Pat <pat@c.ca>", "Ops <pat@c.ca>"),
        ("pat@c.ca,", "Ops <pat@c.ca>"),
        ("Pat", "Ops <Pat>"),
        # There is nothing to keep
        (",", "Ops"),
        (None, "Ops"),
        # A sender that can't be used is left as it is
        ("a@c.ca, Pat <pat@c.ca>", "a@c.ca, Pat <pat@c.ca>"),
        ("Pat <pat@bad..ca>", "Pat <pat@bad..ca>"),
    ),
)
def test_rename_sender(sender, expected):
    """rename_sender() replaces the name, and never hides a bad sender."""
    assert utils.parse.rename_sender(sender, "Ops") == expected


@pytest.mark.parametrize("service", ("email", "mailgun", "sendpulse"))
def test_email_services_sender_forms(service):
    """from= takes a name, an address or both, and ignores outer commas."""
    for sender, expected in (
        ("pat@c.ca,", (None, "pat@c.ca")),
        ("Pat <pat@c.ca>;", ("Pat", "pat@c.ca")),
        ("Ops @ Home", ("Ops @ Home", "me@b.ca")),
        # There is nothing to use, so the defaults are kept
        (",", ("Apprise", "me@b.ca")),
    ):
        obj = Apprise.instantiate(
            EMAIL_SERVICES[service] + "?from=" + NotifyBase.quote(sender)
        )
        for result in (obj, Apprise.instantiate(obj.url())):
            name, address = sender_details(result)
            assert address == expected[1]
            # SendPulse uses our own name when there isn't one
            assert name == expected[0] or (
                not expected[0] and name in (False, "Apprise")
            )
            assert target_emails(result) == [address]


@pytest.mark.parametrize("service", ("email", "mailgun", "sendpulse"))
def test_email_services_number_as_sender(service):
    """A number given as the sender is used as its name."""
    results = Apprise.instantiate(EMAIL_SERVICES[service]).parse_url(
        EMAIL_SERVICES[service]
    )
    results.update({"schema": EMAIL_SERVICES[service].split(":")[0]})
    results["from_addr"] = 5
    obj = Apprise.instantiate(results, suppress_exceptions=False)
    for result in (obj, Apprise.instantiate(obj.url())):
        assert sender_details(result) == ("5", "me@b.ca")


def test_office365_number_as_source():
    """A number given as the source is read as text."""
    obj = Apprise.instantiate(
        {
            "schema": "o365",
            "source": 5,
            "tenant": "ab-cd-ef-gh",
            "client_id": "aa-bb-cc-dd",
            "secret": "abcd1234",
            "targets": "to@c.ca",
        },
        suppress_exceptions=False,
    )
    assert obj.source == "5"
    assert obj.url().startswith("azure://5/")


@pytest.mark.parametrize("count", (0, 1, 500))
def test_office365_ignored_path_entries(count):
    """Skipped entries are reported once, without showing what they hold."""
    url = "o365://me@b.ca/ab-cd-ef-gh/aa-bb-cc-dd/{}to@c.ca?{}".format(
        "old-secret/" * count, "oauth_secret=abcd1234"
    )
    with mock.patch("apprise.plugins.office365.NotifyOffice365.logger") as log:
        results = office365.NotifyOffice365.parse_url(url)

    assert results["targets"] == ["to@c.ca"]
    assert results["secret"] == "abcd1234"
    assert log.warning.call_count == (1 if count else 0)
    assert not count or log.warning.call_args[0][1] == count
    assert "old-secret" not in str(log.mock_calls)


@pytest.mark.parametrize("option", ("to", "cc", "bcc", "reply", "from"))
@pytest.mark.parametrize("service", sorted(EMAIL_SERVICES))
def test_email_services_log_on_one_line(service, option):
    """A new line in a refused address never starts a line in the log."""
    if service == "office365" and option == "reply":
        option = "reply_to"

    text = "a@b.ca (x (y)\r\nFAKE\r\n z@c.ca)"
    messages = []
    handler = logging.Handler()
    handler.emit = lambda record: messages.append(record.getMessage())

    logger = logging.getLogger("apprise")
    logger.addHandler(handler)
    logging.disable(logging.NOTSET)
    try:
        Apprise.instantiate(
            EMAIL_SERVICES[service]
            + f"?{option}="
            + NotifyBase.quote(text, safe="")
        )

    finally:
        logging.disable(logging.CRITICAL)
        logger.removeHandler(handler)

    refused = [message for message in messages if "FAKE" in message]
    assert not any("\n" in message for message in refused)

    # Every service reports a recipient that it refused
    assert refused or option != "to"


@pytest.mark.parametrize("short", (True, False))
def test_format_emails_keeps_every_entry(short):
    """No name in a list changes how the others are read."""
    names = {f"u{no}@b.ca": name for no, name in enumerate(RECIPIENT_NAMES)}
    entries = utils.parse.parse_emails(
        utils.parse.format_emails(names, names, short=short)
    )
    results = [utils.parse.is_email(entry) for entry in entries]
    assert {r["full_email"]: r["name"] for r in results} == names


def test_is_email_domain_capitals():
    """Only the domain of an address loses its capitals."""
    result = utils.parse.is_email("Pat <Tag+Pat@Example.COM>")
    assert result["name"] == "Pat"
    assert result["full_email"] == "Tag+Pat@example.com"
    assert result["email"] == "Pat@example.com"
    assert result["domain"] == "example.com"


@pytest.mark.parametrize("service", sorted(EMAIL_SERVICES))
def test_email_services_decode_options_once(service):
    """A percent sign in an option, header or token is kept."""
    plugin = type(Apprise.instantiate(EMAIL_SERVICES[service]))

    # %2541 is read as %41, which would be an A if it was decoded again
    options = [*plugin.template_args, "%2Bx-%2541", ":x-%2541"]
    results = plugin.parse_url(
        EMAIL_SERVICES[service]
        + "?"
        + "&".join(f"{option}=zq%2541" for option in options)
    )
    assert results["qsd+"] == {"x-%41": "zq%41"}
    assert results["qsd:"] == {"x-%41": "zq%41"}

    # Look at everything that was read, other than the URL itself
    del results["url"]
    assert "zq%41" in str(results)
    assert "zqA" not in str(results)
    assert "x-A" not in str(results)


def copied_emails(service, data):
    """Returns the (cc, bcc) addresses found in a request, sorted."""
    find = re.compile(r"[a-z]+@c\.ca").findall

    if service == "mailgun":
        fields = data

    elif service == "ses":
        # The CC list is in the email itself, which is sent as base64
        fields = dict(parse_qsl(data))
        message = message_from_string(
            b64decode(fields.pop("RawMessage.Data")).decode("utf-8")
        )
        assert "Bcc" not in message
        fields["cc"] = message.get("Cc", "")

    else:
        fields = loads(data)

    # Find the lists, as each service keeps them in a different place
    found = {"cc": [], "bcc": []}
    entries = [fields]
    while entries:
        entry = entries.pop()
        if isinstance(entry, list):
            entries.extend(entry)

        elif isinstance(entry, dict):
            for key, value in entry.items():
                name = re.match("b?cc", key.lower())
                if name:
                    found[name.group()] += find(str(value))
                else:
                    entries.append(value)

    if service in ("ses", "sparkpost"):
        # These have no BCC list. The email is sent to everyone, and those
        # left out of its "To" and "Cc" are the blind copies
        everyone = (
            [v for k, v in fields.items() if k.startswith("Destinations")]
            if service == "ses"
            else [r["address"]["email"] for r in fields["recipients"]]
        )
        found["bcc"] = find(str(everyone[1:]))
        for address in found["cc"]:
            found["bcc"].remove(address)

    return sorted(found["cc"]), sorted(found["bcc"])


@pytest.mark.parametrize(
    "options, first, second",
    (
        # The second recipient is also the only copy
        ("cc=copy@c.ca", (["copy@c.ca"], []), ([], [])),
        ("bcc=copy@c.ca", ([], ["copy@c.ca"]), ([], [])),
        # An address in both lists is only a blind copy
        (
            "cc=copy@c.ca,both@c.ca&bcc=both@c.ca",
            (["copy@c.ca"], ["both@c.ca"]),
            ([], ["both@c.ca"]),
        ),
        # Capitals in a domain do not make it a different address
        (
            "cc=copy@C.ca,both@C.CA&bcc=both@c.ca",
            (["copy@c.ca"], ["both@c.ca"]),
            ([], ["both@c.ca"]),
        ),
    ),
)
@pytest.mark.parametrize("service", sorted(set(EMAIL_SERVICES) - {"email"}))
def test_email_services_copied_recipients(service, options, first, second):
    """Each email holds the right CC and BCC lists."""
    obj = Apprise.instantiate(
        EMAIL_SERVICES[service]
        + f"?to=first@c.ca,copy@c.ca&{options}&batch=no"
    )
    obj.request_rate_per_sec = 0

    # Read each request as it is sent, as a payload may be used again
    sent = []

    def post(*args, **kwargs):
        data = kwargs["data"]
        data = data.decode("utf-8") if isinstance(data, bytes) else data

        # Ignore requests that only log in
        if "c.ca" in utils.parse.url_decode(str(data)):
            sent.append(copied_emails(service, data))

        content = {"access_token": "abcd", "expires_in": 3600, "id": "a"}
        return mock.Mock(
            status_code=requests.codes.ok,
            content=dumps(content).encode("utf-8"),
            text=dumps(content),
            headers={},
            json=mock.Mock(return_value=content),
        )

    with mock.patch("requests.post", side_effect=post):
        obj.send(body="body", title="title")

    assert sent == [first, second]


def test_plugin_email_long_sender_is_quick():
    """A very long name is not searched for addresses it can't hold."""
    with mock.patch("apprise.utils.parse.parse_emails") as parsed:
        name = "(\r\n" * 50000
        assert utils.parse.parse_sender(name) == (name.strip(), "")
        assert utils.parse.format_sender("a@b.ca", "Pat", "a@b.ca") == "Pat"

    parsed.assert_not_called()

    # Text that could hold an address is only read once
    with mock.patch(
        "apprise.utils.parse.parse_emails",
        side_effect=utils.parse.parse_emails,
    ) as parsed:
        assert utils.parse.parse_sender("Ops @ Home") == ("Ops @ Home", "")
        assert utils.parse.parse_sender("pat@bad..ca") is None

    assert parsed.call_count == 2


def test_ses_invalid_sender_message():
    """The error shows the sender that was refused."""
    with pytest.raises(AppriseImproperlyConfigured, match="pat@bad"):
        Apprise.instantiate(
            EMAIL_SERVICES["ses"] + "?from=pat@bad..ca",
            suppress_exceptions=False,
        )


def test_mailgun_name_replaces_sender_name():
    """name= is used in place of the name in from=."""
    obj = Apprise.instantiate(
        EMAIL_SERVICES["mailgun"] + "?name=Ops&from=Pat%20%3Cpat@c.ca%3E"
    )
    for result in (obj, Apprise.instantiate(obj.url())):
        assert result.from_addr == ("Ops", "pat@c.ca")


@pytest.mark.parametrize("short", (True, False))
@pytest.mark.parametrize("name", ("Pat\nDoe", "Pat\r\nDoe", "Doe,\r\nPat"))
def test_format_email_name_on_one_line(name, short):
    """A new line in a name becomes a space, so it can be read back."""
    text = utils.parse.format_email("pat@b.ca", name, short=short)
    assert utils.parse.parse_emails(text) == [text]
    result = utils.parse.is_email(text)
    assert result["name"] == " ".join(name.split())
    assert result["full_email"] == "pat@b.ca"


def test_format_emails():
    """format_emails() writes a list that parse_emails() reads back."""
    emails = ["a@b.ca", "c@b.ca", "d@b.ca"]
    names = {"a@b.ca": "Doe, Jane", "c@b.ca": "Pat", "d@b.ca": False}
    assert (
        utils.parse.format_emails(emails, names)
        == '"Doe, Jane" <a@b.ca>,Pat <c@b.ca>,d@b.ca'
    )
    text = utils.parse.format_emails(emails, names, short=True)
    assert text == '"Doe, Jane" <a@b.ca>,Pat:c@b.ca,d@b.ca'
    results = map(utils.parse.is_email, utils.parse.parse_emails(text))
    assert [result["full_email"] for result in results] == emails
    assert utils.parse.format_emails([], names) == ""


@pytest.mark.parametrize(
    "sender, expected",
    (
        (None, ("", "")),
        ("", ("", "")),
        (" ,; ", ("", "")),
        ("Ops", ("Ops", "")),
        ("Ops @ Home", ("Ops @ Home", "")),
        (5, ("5", "")),
        ("pat@b.ca", ("", "pat@b.ca")),
        ("Pat, pat@b.ca", ("Pat", "pat@b.ca")),
        ('"Doe, Pat" <pat@b.ca>,', ("Doe, Pat", "pat@b.ca")),
        # Punctuation inside of the quotes is part of the name
        ('"ACME," <pat@b.ca>', ("ACME,", "pat@b.ca")),
        ('"ACME;": pat@b.ca', ("ACME;", "pat@b.ca")),
        # Outside of them it only separates the name from the address
        ("ACME, <pat@b.ca>", ("ACME", "pat@b.ca")),
        ("pat@localhost", ("", "pat@localhost")),
        # A name that starts with what could be an address
        ("C@k3MiX Jr", ("C@k3MiX Jr", "")),
        ("pat@b.ca, jim@b.ca", None),
        ("Pat <pat@bad..ca>", None),
        # There is no address in this, so it is used as it was typed
        ("Pat <pat@>", ("Pat <pat@>", "")),
        # These can't be read as text
        (["pat@b.ca"], None),
        (b"pat@b.ca", None),
    ),
)
def test_parse_sender(sender, expected):
    """parse_sender() reads a name, an address, or both."""
    assert utils.parse.parse_sender(sender) == expected


@pytest.mark.parametrize(
    "name, expected",
    (
        # There is nothing to write
        (None, ""),
        (False, ""),
        # The name reads back as it is, so it can be on its own
        ("Pat", "Pat"),
        ("C++", "C++"),
        ("Ops @ Home", "Ops @ Home"),
        # These would not, so our address is next to them
        ("old@b.ca", '"old@b.ca" <a@b.ca>'),
        ("Ops: old@b.ca", '"Ops: old@b.ca" <a@b.ca>'),
        ("old@bad..ca", '"old@bad..ca" <a@b.ca>'),
        ("Pat,", '"Pat," <a@b.ca>'),
    ),
)
def test_format_sender(name, expected):
    """The default address is only written when the name needs it."""
    assert utils.parse.format_sender("a@b.ca", name, "a@b.ca") == expected

    # Any other address is always written
    result = utils.parse.format_sender("a@b.ca", name, "c@d.ca")
    assert utils.parse.parse_sender(result) == (name or "", "a@b.ca")


def test_parse_emails_checks_each_address_once():
    """The words of a name are not checked as if they were addresses."""
    text = ",".join(f"Pat Doe <pat{i}@b.ca>" for i in range(20))
    with mock.patch(
        "apprise.utils.parse.is_email", side_effect=utils.parse.is_email
    ) as checked:
        assert len(utils.parse.parse_emails(text)) == 20

    assert checked.call_count == 20


def test_plugin_email_from_unusable_address():
    """A sender with an unusable address is refused, not used as a name."""
    with pytest.raises(AppriseImproperlyConfigured):
        email.NotifyEmail(
            host="a.ca",
            user="user",
            password="pass",
            from_addr="Pat <user@b..ca>",
        )


def test_plugin_email_cc_without_recipient():
    """NotifyEmail() leaves out the Cc header when it would be empty."""

    messages = list(
        email.NotifyEmail.prepare_emails(
            subject="title",
            body="body",
            from_addr=("Apprise", "user@example.com"),
            to=[(None, "a@example.com"), (None, "b@example.com")],
            cc={"a@example.com"},
        )
    )

    assert len(messages) == 2
    headers = {
        m.recipient: m.body.split("\n\n", 1)[0].splitlines() for m in messages
    }

    # The only Cc address is the recipient itself, so no Cc header is set
    assert not [h for h in headers["a@example.com"] if h.startswith("Cc:")]

    # Every other recipient still sees the Cc address
    assert "Cc: a@example.com" in headers["b@example.com"]


@pytest.mark.parametrize("key", ("cc", "bcc", "reply"))
@pytest.mark.parametrize(
    "recipient, name",
    (
        # A comma in the name
        ('"Doe, John" <j@example.com>', "Doe, John"),
        # A non-ASCII name
        ("Ünal Müller <u@example.com>", "Ünal Müller"),
        # Both
        ('"Müller, Ünal" <m@example.com>', "Müller, Ünal"),
        # A backslash in the name
        ('"Back\\slash" <b@example.com>', "Back\\slash"),
        # Two entries that both hold a comma
        ('"A, B" <a@example.com>,"C, D" <c@example.com>', "C, D"),
    ),
)
def test_plugin_email_recipient_names(key, recipient, name):
    """NotifyEmail.url() emits cc/bcc/reply names that parse back as is."""

    url = "mailtos://user:pass@gmail.com?{}={}".format(
        key, email.NotifyEmail.quote(recipient, safe="")
    )
    obj = Apprise.instantiate(url, suppress_exceptions=False)
    addr = recipient.rsplit("<", 1)[1].rstrip(">")
    assert obj.names[addr] == name

    # Parse the URL it gives back
    obj2 = Apprise.instantiate(obj.url(), suppress_exceptions=False)
    assert obj2.names[addr] == name


def test_plugin_email_url_reload():
    """An Email URL loads back to the same URL, connect timeout included."""
    for url in (
        "mailto://user:pass@example.com/",
        "mailto://user:pass@example.com/a@b.com/?cto=20",
    ):
        first = Apprise.instantiate(url).url()
        assert Apprise.instantiate(first).url() == first


@pytest.mark.parametrize(
    "login, host, expected",
    (
        # These providers log in with the full address
        ("user", "gmail.com", "user@gmail.com"),
        ("user", "outlook.com", "user@outlook.com"),
        ("user", "hotmail.com", "user@hotmail.com"),
        ("user", "yahoo.com", "user@yahoo.com"),
        ("ops+alerts", "gmail.com", "ops+alerts@gmail.com"),
        # These log in with what is ahead of the @
        ("user", "yandex.com", "user"),
        ("user@yandex.com", "yandex.com", "user"),
        ("ops+alerts", "yandex.com", "ops+alerts"),
        ("ops+alerts@yandex.com", "yandex.com", "ops+alerts"),
        ("ops+alerts@sendgrid.com", "sendgrid.com", "ops+alerts"),
        # Any other server is given the login as it was typed
        ("user", "example.com", "user"),
        ("user@example.org", "example.com", "user@example.org"),
    ),
)
@pytest.mark.parametrize("password", ("pass", None))
@mock.patch("smtplib.SMTP_SSL")
@mock.patch("smtplib.SMTP")
def test_plugin_email_login_reload(
    mock_smtp, mock_smtp_ssl, password, login, host, expected
):
    """The login, sender and recipient are the same after a reload."""
    obj = Apprise.instantiate(
        "mailtos://{}{}@{}".format(
            email.NotifyEmail.quote(login, safe=""),
            f":{password}" if password else "",
            host,
        ),
        suppress_exceptions=False,
    )
    again = Apprise.instantiate(obj.url(), suppress_exceptions=False)
    address = "{}@{}".format(login.split("@")[0], host)
    for result in (obj, again):
        assert (result.user, result.password) == (expected, password)
        mock_smtp.reset_mock()
        mock_smtp_ssl.reset_mock()

        # An empty result means that nobody was refused
        mock_smtp.return_value.sendmail.return_value = {}
        mock_smtp_ssl.return_value.sendmail.return_value = {}
        assert result.from_addr[1] == address
        assert result.targets == [(False, address)]

        # What the mail server is given to log in with. There is no login
        # without a password
        assert result.notify("test") is True
        logins = (
            mock_smtp.return_value.login.call_args_list
            + mock_smtp_ssl.return_value.login.call_args_list
        )
        assert logins == ([mock.call(expected, password)] if password else [])

    assert again.url() == obj.url()
    assert again.url_id() == obj.url_id()


@pytest.mark.parametrize("option", ("cc", "bcc"))
@mock.patch("smtplib.SMTP")
def test_plugin_email_own_copy_with_capitals(mock_smtp, option):
    """We are only emailed once when our domain is typed with capitals."""
    sendmail = mock_smtp.return_value.sendmail
    sendmail.return_value = {}
    obj = Apprise.instantiate(f"mailto://me:pass@B.CA?{option}=me@B.CA")
    assert obj.notify("test") is True
    assert sendmail.call_count == 1
    assert sendmail.call_args[0][:2] == ("me@b.ca", ["me@b.ca"])


def test_plugin_email_long_headers():
    """Long headers are wrapped for mail servers and decode unchanged."""
    # A long non-English title and a long Cc list each pass the limit of
    # 998 characters when they are left on one line
    subject = "磁盘空间不足请尽快处理" * 30
    cc = {f"oncall-team-member{i}@example.com" for i in range(40)}

    entries = list(
        email.NotifyEmail.prepare_emails(
            subject=subject,
            body="Email Body",
            from_addr=(None, "test@test.com"),
            to=[(None, "apprise@test.com")],
            cc=cc,
            reply_to=cc,
        )
    )
    assert len(entries) == 1

    # No line is longer than a mail server accepts
    body = entries[0].body
    assert max(len(line) for line in body.splitlines()) <= 998

    # Nothing was lost by wrapping the headers
    message = message_from_string(body)
    assert str(make_header(decode_header(message["Subject"]))) == subject
    assert {addr for _, addr in getaddresses([message["Cc"]])} == cc
    assert {addr for _, addr in getaddresses([message["Reply-To"]])} == cc


@pytest.mark.parametrize(
    "text",
    (
        # Encoded text, starting on the same line as the header name
        "磁盘空间不足请尽快处理" * 30,
        "é" * 200,
        # Plain text with no space to wrap at
        "x" * 1200,
        "see https://example.com/" + "z" * 1200 + " now",
        # Plain text with a long run of spaces or tabs, which never wraps
        " " * 1000,
        # Only too long once the header name is counted
        " " * 995,
        "hello" + " " * 1000 + "world",
        " " * 500 + "a" * 600,
        "a" * 600 + " " * 400,
        "a" * 600 + "\t" * 400,
    ),
)
def test_plugin_email_encoded_header_width(text):
    """Encoded headers keep to the RFC 2047 limits and decode unchanged."""
    entries = list(
        email.NotifyEmail.prepare_emails(
            subject=text,
            body="Email Body",
            from_addr=(None, "test@test.com"),
            to=[(None, "apprise@test.com")],
            headers={"X-Custom": text},
        )
    )
    head = entries[0].body.split("\n\n", 1)[0]

    # At most 75 characters for each encoded word, and 76 for its line
    assert max(len(word) for word in re.findall(r"=\?\S+\?=", head)) <= 75
    encoded = [line for line in head.splitlines() if "=?" in line]
    assert max(len(line) for line in encoded) <= 76
    assert max(len(line) for line in head.splitlines()) <= 998

    message = message_from_string(entries[0].body)
    assert str(make_header(decode_header(message["X-Custom"]))) == text

    # Only the words are compared, as a subject does not keep runs of spaces
    # and older versions of Python leave the line breaks from wrapping in it
    subject = str(make_header(decode_header(message["Subject"])))
    assert subject.split() == text.split()


def test_plugin_email_plain_subject_not_encoded():
    """A long plain subject is wrapped at its spaces without encoding."""
    subject = " ".join(["word"] * 400)
    entries = list(
        email.NotifyEmail.prepare_emails(
            subject=subject,
            body="Email Body",
            from_addr=(None, "test@test.com"),
            to=[(None, "apprise@test.com")],
        )
    )
    message = message_from_string(entries[0].body)
    assert "=?" not in message["Subject"]
    assert " ".join(message["Subject"].split()) == subject


@pytest.mark.parametrize("inline", (True, False))
@pytest.mark.parametrize("name", ("四半期報告😀" * 40, "a" * 1200))
def test_plugin_email_long_attachment_name(name, inline):
    """A long attachment name is split up and read back unchanged."""
    entries = list(
        email.NotifyEmail.prepare_emails(
            subject="Test",
            body=f'<img src="cid:{name}">' if inline else "Email Body",
            from_addr=(None, "test@test.com"),
            to=[(None, "apprise@test.com")],
            attach=[AttachMemory(content="data", name=name)],
            inline=inline,
        )
    )
    part = message_from_string(entries[0].body).get_payload()[1]
    assert part.get_filename() == name
    assert part.get_content_disposition() == (
        "inline" if inline else "attachment"
    )
    lines = part["Content-Disposition"].splitlines()
    assert max(len(line) for line in lines) <= 76


@pytest.mark.parametrize(
    "name",
    (
        "a" * 1200,
        "報" * 128,
        "é.png",
        "a\nBcc: b.png",
        'a"><b>hi</b>.png',
        "a&amp;b.png",
        "a%20b.png",
        # Every kind of punctuation that is kept as is
        "a_b-c (1),+=@~.png",
    ),
)
def test_plugin_email_inline_image_id(name):
    """Every inline image has a short, safe ID that the HTML refers to."""
    entries = list(
        email.NotifyEmail.prepare_emails(
            subject="Test",
            body="Email Body",
            from_addr=(None, "test@test.com"),
            to=[(None, "a@test.com"), (None, "b@test.com")],
            attach=[
                AttachMemory(content="data", name=name, mimetype="image/png")
            ],
            inline=True,
        )
    )
    assert len(entries) == 2

    for entry in entries:
        assert max(len(line) for line in entry.body.splitlines()) <= 998
        content, image = message_from_string(entry.body).get_payload()
        html = content.get_payload()[1].get_payload(decode=True).decode()

        # The image is shown once, and its name added no markup
        cid = image["Content-ID"][1:-1]
        assert re.fullmatch(r"[\w.,()+=@~%-]+", cid, re.ASCII)
        assert html == f'Email Body<br/><img src="cid:{cid}">'
        assert image.get_filename() == " ".join(name.splitlines())


@pytest.mark.parametrize("word", ("word ", "word; ", "word, "))
@pytest.mark.parametrize("size", (10, 30, 55, 60, 65, 70, 100, 300, 900, 985))
def test_plugin_email_attachment_name_not_wrapped(word, size):
    """A name with spaces is never wrapped in the middle."""
    name = (word * 200)[:size].strip() + ".pdf"
    entries = list(
        email.NotifyEmail.prepare_emails(
            subject="Test",
            body="Email Body",
            from_addr=(None, "test@test.com"),
            to=[(None, "a@test.com")],
            attach=[AttachMemory(content="data", name=name)],
        )
    )
    assert max(len(line) for line in entries[0].body.splitlines()) <= 998
    part = message_from_string(entries[0].body).get_payload()[1]
    assert part.get_filename() == name


@pytest.mark.parametrize(
    "name",
    (
        # Written in double quotes because of the comma
        "Doe, Jane",
        "Doe, Jane of the Infrastructure Team, " * 4 + "Canada",
        # Wrapped at its spaces, as it needs no quotes
        "Jane Doe of the Infrastructure Team " * 4 + "Canada",
        # Nowhere to wrap
        "x" * 1200,
    ),
)
@pytest.mark.parametrize("size", (1, 20, 30, 40, 50, 60))
def test_plugin_email_display_name_not_wrapped(name, size):
    """A name written in plain letters is never wrapped in the middle."""
    address = "a" * size + "@test.com"
    cc = {f"{i}{address}" for i in range(5)}
    entries = list(
        email.NotifyEmail.prepare_emails(
            subject="Test",
            body="Email Body",
            from_addr=(name, address),
            to=[(name, "to@test.com")],
            cc=cc,
            reply_to=cc,
            names=dict.fromkeys(cc, name),
        )
    )
    assert max(len(line) for line in entries[0].body.splitlines()) <= 998

    message = message_from_string(entries[0].body)
    for header, count in (("From", 1), ("To", 1), ("Cc", 5), ("Reply-To", 5)):
        found = getaddresses([message[header]])
        assert len(found) == count
        for value, _ in found:
            assert str(make_header(decode_header(value))) == name


def test_plugin_email_attachment_name_spaces():
    """Spaces around an attachment name are sent as they are."""
    entries = list(
        email.NotifyEmail.prepare_emails(
            subject="Test",
            body="Email Body",
            from_addr=(None, "test@test.com"),
            to=[(None, "a@test.com")],
            attach=[AttachMemory(content="data", name=" a b.png ")],
        )
    )
    # get_filename() trims the name, so the header is checked instead
    part = message_from_string(entries[0].body).get_payload()[1]
    assert part["Content-Disposition"] == 'attachment; filename=" a b.png "'


def test_plugin_email_inline_similar_names():
    """Names that look alike each keep their own inline attachment."""
    # One long name starts with the other, and two only differ by a space
    names = ["a" * 160, "a" * 160 + "b", "é.png", "c d.png", "c%20d.png"]
    entries = list(
        email.NotifyEmail.prepare_emails(
            subject="Test",
            body="".join(f'<img src="cid:{name}">' for name in names[:3]),
            from_addr=(None, "test@test.com"),
            to=[(None, "a@test.com")],
            attach=[
                AttachMemory(content="data", name=name, mimetype="image/png")
                for name in names
            ],
            inline=True,
        )
    )
    content, *images = message_from_string(entries[0].body).get_payload()
    html = content.get_payload()[1].get_payload(decode=True).decode()

    # The images are shown in order, each with an ID of its own
    cids = [image["Content-ID"][1:-1] for image in images]
    assert re.findall(r'src="cid:([^"]+)"', html) == cids
    assert len(set(cids)) == len(names)


@pytest.mark.parametrize(
    "name, body",
    (
        ("report(1).png", '<img src="cid:report(1).png">'),
        ("report(final(1)).png", '<img src="cid:report(final(1)).png">'),
        ("a.png", "<img src='cid:a.png'>"),
        ("a.png", "<img src=cid:a.png>"),
        # Spaces are allowed around a reference
        ("é.png", "<img src= cid:é.png>"),
        ("é.png", '<img src=" cid:é.png ">'),
        ("é.png", '<p style="background:url( cid:é.png )">'),
        ("é.png", '<img srcset="https://localhost/a.png 1x, cid:é.png 2x">'),
        # A comma can follow a reference, or be part of the name
        ("é.png", '<img srcset="cid:é.png, https://localhost/a.png 2x">'),
        ("a,b.png", '<img src="cid:a,b.png">'),
        # The case of cid: does not matter
        ("é.png", '<img src="CID:é.png">'),
        ("é.png", "<style>p > b { background: url(cid:é.png) }</style>"),
        ("é.png", '<img alt="a > b" src="cid:é.png">'),
        ("a(1).png", "<p style=\"background:url('cid:a(1).png')\">"),
        ("my file.png", '<img src="cid:my%20file.png">'),
        ("résumé.png", '<img src="cid:r%C3%A9sum%C3%A9.png">'),
        # A percent sign in the name, written plainly and then encoded
        ("100%25.png", '<img src="cid:100%25.png">'),
        ("100%.png", '<img src="cid:100%25.png">'),
        # The last bracket belongs to url()
        ("a.png", '<p style="background:url(cid:a.png)">'),
    ),
)
def test_plugin_email_inline_reference_formats(name, body):
    """A reference finds its image, so the image is not added again."""
    with mock.patch.object(email.base.logger, "warning") as warning:
        entries = list(
            email.NotifyEmail.prepare_emails(
                subject="Test",
                body=body,
                from_addr=(None, "test@test.com"),
                to=[(None, "a@test.com")],
                attach=[
                    AttachMemory(
                        content="data", name=name, mimetype="image/png"
                    )
                ],
                inline=True,
            )
        )
    assert warning.call_count == 0

    content, image = message_from_string(entries[0].body).get_payload()
    html = content.get_payload()[1].get_payload(decode=True).decode()
    assert html.lower().count("cid:") == 1
    assert image["Content-ID"][1:-1] in html


@pytest.mark.parametrize(
    "body",
    (
        '<p>acid:é.png, cid:é.png, (cid:é.png) and "cid:é.png"</p>',
        # A description of an image
        '<img alt="cid:é.png" src="https://localhost/a.png">',
        "<p title='see cid:é.png'>Hi</p>",
        # Part of another URL
        '<a href="https://localhost/?a=cid:é.png&token=secret">Hi</a>',
        '<a href="/?a=cid:missing.png&token=secret">Hi</a>',
        '<a href="https://localhost/cid:é.png">Hi</a>',
    ),
)
def test_plugin_email_inline_text_not_rewritten(body):
    """Text that only looks like a reference is left alone."""
    with mock.patch.object(email.base.logger, "warning") as warning:
        entries = list(
            email.NotifyEmail.prepare_emails(
                subject="Test",
                body=body,
                from_addr=(None, "test@test.com"),
                to=[(None, "a@test.com")],
                attach=[
                    AttachMemory(
                        content="data", name="é.png", mimetype="image/png"
                    )
                ],
                inline=True,
            )
        )
    assert warning.call_count == 0

    content, image = message_from_string(entries[0].body).get_payload()
    html = content.get_payload()[1].get_payload(decode=True).decode()

    # The text is not a reference, so the image is added after it
    cid = image["Content-ID"][1:-1]
    assert html == f'{body}<br/><img src="cid:{cid}">'


@pytest.mark.parametrize(
    "names",
    (
        ("3/logo.png", "logo.png", "logo.png"),
        ("logo.png", "logo.png", "2/logo.png"),
    ),
)
def test_plugin_email_inline_unique_ids(names):
    """An ID made up for a repeated name does not clash with another file."""
    # Refer to the file whose name looks like a made up ID
    wanted = next(name for name in names if "/" in name)
    entries = list(
        email.NotifyEmail.prepare_emails(
            subject="Test",
            body=f'<img src="cid:{wanted}">',
            from_addr=(None, "test@test.com"),
            to=[(None, "a@test.com")],
            attach=[
                AttachMemory(content="data", name=name, mimetype="image/png")
                for name in names
            ],
            inline=True,
        )
    )
    content, *images = message_from_string(entries[0].body).get_payload()
    html = content.get_payload()[1].get_payload(decode=True).decode()

    cids = [image["Content-ID"][1:-1] for image in images]
    assert len(set(cids)) == 3

    # The reference comes first in the body, and finds the right file
    found = re.findall(r'src="cid:([^"]+)"', html)
    assert found[0] == cids[names.index(wanted)]
    assert sorted(found) == sorted(cids)


def test_plugin_email_inline_same_name():
    """Two images with the same name are both shown."""
    entries = list(
        email.NotifyEmail.prepare_emails(
            subject="Test",
            body='<img src="cid:logo.png">',
            from_addr=(None, "test@test.com"),
            to=[(None, "a@test.com")],
            attach=[
                AttachMemory(
                    content=content, name="logo.png", mimetype="image/png"
                )
                for content in ("first", "second")
            ],
            inline=True,
        )
    )
    content, *images = message_from_string(entries[0].body).get_payload()
    html = content.get_payload()[1].get_payload(decode=True).decode()

    # The reference shows the first one, and the second is added after it
    cids = [image["Content-ID"][1:-1] for image in images]
    assert cids[0] == "logo.png"
    assert cids[1] != cids[0]
    assert re.findall(r'src="cid:([^"]+)"', html) == cids
    assert [image.get_filename() for image in images] == ["logo.png"] * 2
    assert images[1].get_payload(decode=True) == b"second"


def test_plugin_email_inline_missing_reference():
    """One warning names the missing file as it was written."""
    name = "é" * 160
    with mock.patch.object(email.base.logger, "warning") as warning:
        entries = list(
            email.NotifyEmail.prepare_emails(
                subject="Test",
                body=f'<img src="cid:{name}">',
                from_addr=(None, "test@test.com"),
                to=[(None, "a@test.com"), (None, "b@test.com")],
                attach=[AttachMemory(content="data", name="a.txt")],
                inline=True,
            )
        )
    assert warning.call_count == 1
    assert warning.call_args[0][1] == name

    # The reference itself is left alone
    content = message_from_string(entries[0].body).get_payload()[0]
    html = content.get_payload()[1].get_payload(decode=True).decode()
    assert html == f'<img src="cid:{name}">'


def test_plugin_email_inline_missing_reference_limits():
    """Many missing files, or very long names, do not fill the logs."""
    refs = [f"{no:03}" + "a" * 5000 for no in range(50)]
    with mock.patch.object(email.base.logger, "warning") as warning:
        list(
            email.NotifyEmail.prepare_emails(
                subject="Test",
                body="".join(f'<img src="cid:{ref}">' for ref in refs),
                from_addr=(None, "test@test.com"),
                to=[(None, "a@test.com")],
                attach=[AttachMemory(content="data", name="a.txt")],
                inline=True,
            )
        )

    # Ten names are shown, cut short, and the rest are only counted
    *shown, summary = [call[0] for call in warning.call_args_list]
    assert [name for _, name in shown] == [ref[:255] for ref in refs[:10]]
    assert summary[1] == 40


@pytest.mark.parametrize(
    "html",
    (
        "<a " + "a" * 1000000,
        "<a " + "\"'\"''" * 200000,
        "<style>" + "a<" * 500000,
        '<img src="cid:' + "a" * 1000000 + '">',
        '<img src="cid:' + "," * 1000000 + '">',
        "<a " + ("url(" + " " * 50) * 20000,
        "<a " + ("alt=" + " " * 50) * 20000,
    ),
)
def test_plugin_email_inline_large_body(html):
    """A large body, however it is written, does not use up the memory."""
    # Memory may already be traced, so only count what is added from here
    was_tracing = tracemalloc.is_tracing()
    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        before, _ = tracemalloc.get_traced_memory()
        body, used, _ = email.common.link_inline(html, {"a.png": "a.png"})
        _, peak = tracemalloc.get_traced_memory()
    finally:
        if not was_tracing:
            tracemalloc.stop()

    assert body == html
    assert not used

    # The worst of these needs about 27 bytes for each character
    assert peak - before < 50 * len(html)


@mock.patch("smtplib.SMTP")
def test_plugin_email_broken_characters(mock_smtp):
    """Half of an emoji is replaced instead of losing the email."""
    response = mock_smtp.return_value
    response.sendmail.return_value = {}

    obj = Apprise.instantiate("mailto://user:pass@example.com?format=text")
    assert obj.notify(title="Title \ud83d", body="Body \ud83d") is True

    message = message_from_string(response.sendmail.call_args[0][2])
    assert message["Subject"] == "Title ?"
    assert message.get_payload(decode=True) == b"Body ?"


def test_plugin_email_header_values():
    """Header values that are not text are still accepted."""
    obj = email.NotifyEmail(
        host="example.com",
        user="user",
        password="pass",
        headers={"X-Priority": 1, "X-Empty": None, " X-Text ": "text"},
    )
    assert obj.headers == {"X-Priority": "1", "X-Empty": "", "X-Text": "text"}


def test_plugin_email_inline_text_multiple_recipients():
    """Each plain text email lists its inline images once."""
    entries = list(
        email.NotifyEmail.prepare_emails(
            subject="Test",
            body="Email Body",
            from_addr=(None, "test@test.com"),
            to=[(None, "a@test.com"), (None, "b@test.com")],
            attach=[
                AttachMemory(
                    content="data", name="a.png", mimetype="image/png"
                )
            ],
            notify_format=NotifyFormat.TEXT,
            inline=True,
        )
    )
    assert len(entries) == 2
    for entry in entries:
        text = message_from_string(entry.body).get_payload()[0]
        assert text.get_payload(decode=True) == (b"Email Body\n[Image: a.png]")


@pytest.mark.parametrize("name", ("報" * 128, "é" * 60, "Jörg\nMüller"))
def test_plugin_email_display_name_width(name):
    """Long display names keep to the RFC 2047 limits and are not changed."""
    entries = list(
        email.NotifyEmail.prepare_emails(
            subject=None,
            body="Email Body",
            from_addr=(name, "a@test.com"),
            to=[(name, "b@test.com")],
            cc={"c@test.com"},
            reply_to={"c@test.com"},
            names={"c@test.com": name},
        )
    )
    encoded = [line for line in entries[0].body.splitlines() if "=?" in line]
    assert max(len(line) for line in encoded) <= 76

    message = message_from_string(entries[0].body)
    for header in ("From", "To", "Cc", "Reply-To"):
        found, _ = getaddresses([message[header]])[0]
        assert str(make_header(decode_header(found))) == name.replace(
            "\n", " "
        )


@mock.patch("smtplib.SMTP")
def test_plugin_email_header_line_breaks(mock_smtp):
    """Line breaks in a URL can not break or add to the headers."""
    obj = Apprise.instantiate(
        "mailto://user:pass@example.com/to@example.com?name=Joe%0ABcc:%20a"
        "&cc=user@example.com&+X-Token=secret%0D%0ABcc:%20b&+X%20Bad=c"
    )

    # Headers with an invalid name are dropped
    assert obj.headers == {"X-Token": "secret\r\nBcc: b"}

    response = mock_smtp.return_value
    response.sendmail.return_value = {}
    attach = AttachMemory(content="data", name="a\nBcc: e")
    assert obj.send(body="body", title="title", attach=[attach]) is True

    message = message_from_string(response.sendmail.call_args[0][2])
    assert message["Bcc"] is None
    assert message["X-Token"] == "secret Bcc: b"
    assert parseaddr(message["From"])[0] == "Joe Bcc: a"
    assert parseaddr(message["Cc"])[0] == "Joe Bcc: a"
    assert message.get_payload()[1].get_filename() == "a Bcc: e"


@pytest.mark.parametrize(
    "subject", ("磁盘空间不足请尽快处理" * 30, "x" * 1200)
)
def test_plugin_email_long_headers_encrypted(subject):
    """Long headers inside an encrypted email are wrapped as well."""

    # Capture the message that would be encrypted
    pgp = mock.Mock()
    pgp.encrypt.return_value = "encrypted"
    pgp.autocrypt_header.return_value = None

    with mock.patch.object(utils.pgp, "PGP_SUPPORT", True):
        entries = list(
            email.NotifyEmail.prepare_emails(
                subject=subject,
                body="Email Body",
                from_addr=(None, "test@test.com"),
                to=[(None, "apprise@test.com")],
                pgp=pgp,
                pgp_mode=email.base.PGPMode.ENCRYPT,
            )
        )
    assert len(entries) == 1

    content = pgp.encrypt.call_args[0][0]
    assert max(len(line) for line in content.splitlines()) <= 998

    message = message_from_string(content)
    assert str(make_header(decode_header(message["Subject"]))) == subject


@pytest.mark.skipif("pgpy" not in sys.modules, reason="Requires PGPy")
def test_plugin_email_long_headers_signed(tmpdir):
    """Wrapping long headers leaves the signed content untouched."""
    prv_path = os.path.join(TEST_VAR_DIR, "pgp", "valid-prv.asc")
    pgp = utils.pgp.ApprisePGPController(
        path=str(tmpdir), prv_keyfile=prv_path, email="test@test.com"
    )

    # This file name does not fit on one line, so the signed part has a long
    # header of its own
    attach = AttachMemory(content="data", name="四半期報告" * 40)

    with mock.patch.object(pgp, "sign", wraps=pgp.sign) as mock_sign:
        entries = list(
            email.NotifyEmail.prepare_emails(
                subject="磁盘空间不足请尽快处理" * 30,
                body="Email Body",
                from_addr=(None, "test@test.com"),
                to=[(None, "apprise@test.com")],
                attach=[attach],
                pgp=pgp,
                pgp_mode=email.base.PGPMode.SIGN,
            )
        )
    assert len(entries) == 1

    # The text that was signed is sent exactly as it was
    body = re.sub(r"\r?\n", "\r\n", entries[0].body)
    assert mock_sign.call_args[0][0] in body
    assert max(len(line) for line in body.splitlines()) <= 998
