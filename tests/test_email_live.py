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

# Sends a real email through an email service and reads it back from a
# testmail.app inbox. It is skipped unless these are set:
#
#   APPRISE_TEST_EMAIL_URL  an email service URL without a recipient, such
#                           as sendgrid://{apikey}:{from_email}
#   TESTMAIL_API_KEY        a testmail.app API key
#   TESTMAIL_NAMESPACE      its namespace

import os
from uuid import uuid4

import pytest
import requests

from apprise import Apprise, AppriseAttachment, NotifyType

TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

EMAIL_URL = os.environ.get("APPRISE_TEST_EMAIL_URL")
TESTMAIL_API_KEY = os.environ.get("TESTMAIL_API_KEY")
TESTMAIL_NAMESPACE = os.environ.get("TESTMAIL_NAMESPACE")


@pytest.mark.skipif(
    not (EMAIL_URL and TESTMAIL_API_KEY and TESTMAIL_NAMESPACE),
    reason="APPRISE_TEST_EMAIL_URL, TESTMAIL_API_KEY and "
    "TESTMAIL_NAMESPACE are not set",
)
def test_email_live_attachment():
    """An attachment arrives with the MIME type it was sent with."""

    # A fresh address, so only this run's email is read back
    tag = uuid4().hex
    to = f"{TESTMAIL_NAMESPACE}.{tag}@inbox.testmail.app"

    apobj = Apprise()
    assert apobj.add(
        "{}{}to={}".format(EMAIL_URL, "&" if "?" in EMAIL_URL else "?", to)
    )

    # No extension in the name (as a URL attachment can have), so the type
    # the inbox reports can only come from the type the email was sent with
    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    attach = AppriseAttachment(
        "file://{}?mime={}&name={}".format(path, "image/gif", "apprise-test")
    )
    assert apobj.notify(
        body="body",
        title="title",
        notify_type=NotifyType.INFO,
        attach=attach,
    )

    # The live query answers once the email arrives, or redirects after
    # 60 seconds
    r = requests.get(
        "https://api.testmail.app/api/json",
        params={
            "apikey": TESTMAIL_API_KEY,
            "namespace": TESTMAIL_NAMESPACE,
            "tag": tag,
            "livequery": "true",
        },
        timeout=90,
        allow_redirects=False,
    )
    assert r.status_code == requests.codes.ok

    emails = r.json()["emails"]
    assert len(emails) == 1

    attachments = emails[0]["attachments"]
    assert len(attachments) == 1
    assert attachments[0]["filename"] == "apprise-test"
    assert attachments[0]["contentType"] == "image/gif"
