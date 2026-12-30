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
import base64
from email import message_from_bytes
from email.header import decode_header, make_header
from email.utils import getaddresses, parseaddr
import logging
import os
import sys
from unittest import mock
from urllib.parse import parse_qs

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseAttachment
from apprise.attachment.file import AttachFile
from apprise.attachment.memory import AttachMemory
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.ses import NotifySES

logging.disable(logging.CRITICAL)

if hasattr(sys, "pypy_version_info"):
    raise pytest.skip(
        reason="Skipping test cases which stall on PyPy",
        allow_module_level=True,
    )

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

AWS_SES_GOOD_RESPONSE = """
    <SendRawEmailResponse
         xmlns="http://ses.amazonaws.com/doc/2010-12-01/">
      <SendRawEmailResult>
        <MessageId>
           010f017d87656ee2-a2ea291f-79ea-
           44f3-9d25-00d041de3007-000000</MessageId>
      </SendRawEmailResult>
      <ResponseMetadata>
        <RequestId>7abb454e-904b-4e46-a23c-2f4d2fc127a6</RequestId>
      </ResponseMetadata>
    </SendRawEmailResponse>
    """

TEST_ACCESS_KEY_ID = "AHIAJGNT76XIMXDBIJYA"
TEST_ACCESS_KEY_SECRET = "bu1dHSdO22pfaaVy/wmNsdljF4C07D3bndi9PQJ9"
TEST_REGION = "us-east-2"
TEST_SESSION_TOKEN = "FwoGZXIvYXdzSESSIONTOKENABCDEFGHIJKLMNOPQRS"

# Our Testing URLs
apprise_url_tests = (
    (
        "ses://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "ses://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "ses://user@example.com/T1JJ3T3L2",
        {
            # Just Token 1 provided
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "ses://user@example.com/T1JJ3TD4JD/TIiajkdnlazk7FQ/",
        {
            # Missing a region
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "ses://T1JJ3T3L2/A1BRTD4JD/TIiajkdnlazkcevi7FQ/us-west-2",
        {
            # No email
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "ses://user@example.com/T1JJ3TD4JD/TIiajkdnlazk7FQ/user2@example.com",
        {
            # Missing a region (but has email)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        (
            "ses://user@example.com/T1JJ3T3L2/A1BRTD4JD/TIiajkdnlazkcevi7FQ/"
            "us-west-2?reply=invalid-email"
        ),
        {
            # An invalid reply-to address
            "instance": AppriseImproperlyConfigured,
            # Our response expected server response
            "requests_response_text": AWS_SES_GOOD_RESPONSE,
        },
    ),
    (
        (
            "ses://user@example.com/T1JJ3T3L2/A1BRTD4JD/TIiajkdnlazkcevi7FQ/"
            "us-west-2"
        ),
        {
            # we have a valid URL and we'll use our own email as a target
            "instance": NotifySES,
            # Our response expected server response
            "requests_response_text": AWS_SES_GOOD_RESPONSE,
        },
    ),
    (
        (
            "ses://user@example.com/T1JJ3TD4JD/TIiajkdnlazk7FQ/us-west-2/"
            "user2@example.ca/user3@example.eu"
        ),
        {
            # Multi Email Suppport
            "instance": NotifySES,
            # Our response expected server response
            "requests_response_text": AWS_SES_GOOD_RESPONSE,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "ses://user@example.com/T...D/****/us-west-2",
        },
    ),
    (
        (
            "ses://user@example.com/T1JJ3T3L2/A1BRTD4JD/TIiajkdnlaevi7FQ/us-east-1"
            "?to=user2@example.ca"
        ),
        {
            # leveraging to: keyword
            "instance": NotifySES,
            # Our response expected server response
            "requests_response_text": AWS_SES_GOOD_RESPONSE,
        },
    ),
    (
        (
            "ses://?from=user@example.com&region=us-west-2&access=T1JJ3T3L2"
            "&secret=A1BRTD4JD/TIiajkdnlaevi7FQ"
            "&reply=No One <noreply@yahoo.ca>"
            "&bcc=user.bcc@example.com,user2.bcc@example.com,invalid-email"
            "&cc=user.cc@example.com,user2.cc@example.com,invalid-email"
            "&to=user2@example.ca"
        ),
        {
            # leveraging a ton of our keywords
            # We also test invlid emails specified on the bcc and cc list
            "instance": NotifySES,
            # Our response expected server response
            "requests_response_text": AWS_SES_GOOD_RESPONSE,
        },
    ),
    (
        (
            "ses://user@example.com/T1JJ3T3L2/A1BRTD4JD/TIiacevi7FQ/us-west-2/"
            "?name=From%20Name&to=user2@example.ca,invalid-email"
        ),
        {
            # leveraging a ton of our keywords
            "instance": NotifySES,
            # Our response expected server response
            "requests_response_text": AWS_SES_GOOD_RESPONSE,
        },
    ),
    (
        (
            "ses://user@example.com/T1JJ3T3L2/A1BRTD4JD/TIiacevi7FQ/us-west-2/"
            "?format=text"
        ),
        {
            # Send email as a text (instead of HTML)
            "instance": NotifySES,
            # Our response expected server response
            "requests_response_text": AWS_SES_GOOD_RESPONSE,
        },
    ),
    (
        (
            "ses://user@example.com/T1JJ3T3L2/A1BRTD4JD/TIiacevi7FQ/us-west-2/"
            "?to=invalid-email"
        ),
        {
            # An invalid email will get dropped during the initialization
            # we'll have no targets to notify afterwards
            "instance": NotifySES,
            # Our response expected server response
            "requests_response_text": AWS_SES_GOOD_RESPONSE,
            # As a result, we won't be able to notify anyone
            "notify_response": False,
        },
    ),
    (
        (
            "ses://user@example.com/T1JJ3T3L2/A1BRTD4JD/TIiacevi7FQ/us-west-2/"
            "user2@example.com"
        ),
        {
            "instance": NotifySES,
            # Our response expected server response
            "requests_response_text": AWS_SES_GOOD_RESPONSE,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        (
            "ses://user@example.com/T1JJ3T3L2/A1BRTD4JD/TIiajkdnlavi7FQ/us-west-2/"
            "user2@example.com"
        ),
        {
            "instance": NotifySES,
            # Our response expected server response
            "requests_response_text": AWS_SES_GOOD_RESPONSE,
            # Throws a series of connection and transfer exceptions when this
            # flag is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
    (
        # Session token via ?token= query parameter
        "ses://user@example.com/T1JJ3T3L2/A1BRTD4JD/TIiacevi7FQ/us-west-2/"
        "user2@example.com?token=SESSIONTOKEN",
        {
            "instance": NotifySES,
            "requests_response_text": AWS_SES_GOOD_RESPONSE,
        },
    ),
    (
        # Access key via ?key= alias
        "ses://user@example.com/?key=T1JJ3T3L2"
        "&secret=A1BRTD4JD/TIiacevi7FQ&region=us-west-2"
        "&to=user2@example.com",
        {
            "instance": NotifySES,
            "requests_response_text": AWS_SES_GOOD_RESPONSE,
        },
    ),
    (
        # Session token + HTTP error
        "ses://user@example.com/T1JJ3T3L2/A1BRTD4JD/TIiacevi7FQ/us-west-2/"
        "user2@example.com?token=SESSIONTOKEN",
        {
            "instance": NotifySES,
            "requests_response_text": AWS_SES_GOOD_RESPONSE,
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        # Session token + request exceptions
        "ses://user@example.com/T1JJ3T3L2/A1BRTD4JD/TIiacevi7FQ/us-west-2/"
        "user2@example.com?token=SESSIONTOKEN",
        {
            "instance": NotifySES,
            "requests_response_text": AWS_SES_GOOD_RESPONSE,
            "test_requests_exceptions": True,
        },
    ),
    (
        # Session token in the URL password field
        "ses://user:SESSIONTOKEN@example.com/T1JJ3T3L2/A1BRTD4JD/"
        "TIiacevi7FQ/us-west-2/user2@example.com",
        {
            "instance": NotifySES,
            "requests_response_text": AWS_SES_GOOD_RESPONSE,
        },
    ),
)


def test_plugin_ses_urls():
    """NotifySES() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


# We initialize a post object just incase a test fails below
# we don't want it sending any notifications upstream
@mock.patch("requests.post")
def test_plugin_ses_edge_cases(mock_post):
    """NotifySES() Edge Cases."""

    # Initializes the plugin with a valid access, but invalid access key
    with pytest.raises(AppriseImproperlyConfigured):
        # No access_key_id specified
        NotifySES(
            from_addr="user@example.eu",
            access_key_id=None,
            secret_access_key=TEST_ACCESS_KEY_SECRET,
            region_name=TEST_REGION,
            targets="user@example.ca",
        )

    with pytest.raises(AppriseImproperlyConfigured):
        # No secret_access_key specified
        NotifySES(
            from_addr="user@example.eu",
            access_key_id=TEST_ACCESS_KEY_ID,
            secret_access_key=None,
            region_name=TEST_REGION,
            targets="user@example.ca",
        )

    with pytest.raises(AppriseImproperlyConfigured):
        # No region_name specified
        NotifySES(
            from_addr="user@example.eu",
            access_key_id=TEST_ACCESS_KEY_ID,
            secret_access_key=TEST_ACCESS_KEY_SECRET,
            region_name=None,
            targets="user@example.ca",
        )

    # No recipients
    obj = NotifySES(
        from_addr="user@example.eu",
        access_key_id=TEST_ACCESS_KEY_ID,
        secret_access_key=TEST_ACCESS_KEY_SECRET,
        region_name=TEST_REGION,
        targets=None,
    )

    # The object initializes properly but would not be able to send anything
    assert bool(obj.notify(body="test", title="test")) is False

    # The phone number is invalid, and without it, there is nothing
    # to notify; we
    obj = NotifySES(
        from_addr="user@example.eu",
        access_key_id=TEST_ACCESS_KEY_ID,
        secret_access_key=TEST_ACCESS_KEY_SECRET,
        region_name=TEST_REGION,
        targets="invalid-email",
    )

    # The object initializes properly but would not be able to send anything
    assert bool(obj.notify(body="test", title="test")) is False


def test_plugin_ses_url_parsing():
    """NotifySES() URL Parsing."""

    # No recipients
    results = NotifySES.parse_url(
        "ses://{}/{}/{}/{}/".format(
            "user@example.com",
            TEST_ACCESS_KEY_ID,
            TEST_ACCESS_KEY_SECRET,
            TEST_REGION,
        )
    )

    # Confirm that there were no recipients found
    assert len(results["targets"]) == 0
    assert "region_name" in results
    assert results["region_name"] == TEST_REGION
    assert "access_key_id" in results
    assert results["access_key_id"] == TEST_ACCESS_KEY_ID
    assert "secret_access_key" in results
    assert results["secret_access_key"] == TEST_ACCESS_KEY_SECRET

    # Detect recipients
    results = NotifySES.parse_url(
        "ses://{}/{}/{}/{}/{}/{}/".format(
            "user@example.com",
            TEST_ACCESS_KEY_ID,
            TEST_ACCESS_KEY_SECRET,
            # Uppercase Region won't break anything
            TEST_REGION.upper(),
            "user1@example.ca",
            "user2@example.eu",
        )
    )

    # Confirm that our recipients were found
    assert len(results["targets"]) == 2
    assert "user1@example.ca" in results["targets"]
    assert "user2@example.eu" in results["targets"]
    assert "region_name" in results
    assert results["region_name"] == TEST_REGION
    assert "access_key_id" in results
    assert results["access_key_id"] == TEST_ACCESS_KEY_ID
    assert "secret_access_key" in results
    assert results["secret_access_key"] == TEST_ACCESS_KEY_SECRET


def test_plugin_ses_aws_response_handling():
    """NotifySES() AWS Response Handling."""
    # Not a string
    response = NotifySES.aws_response_to_dict(None)
    assert response["type"] is None
    assert response["request_id"] is None

    # Invalid XML
    response = NotifySES.aws_response_to_dict(
        '<Bad Response xmlns="http://ses.amazonaws.com/doc/2010-03-31/">'
    )
    assert response["type"] is None
    assert response["request_id"] is None

    # Single Element in XML
    response = NotifySES.aws_response_to_dict(
        "<SingleElement></SingleElement>"
    )
    assert response["type"] == "SingleElement"
    assert response["request_id"] is None

    # Empty String
    response = NotifySES.aws_response_to_dict("")
    assert response["type"] is None
    assert response["request_id"] is None

    response = NotifySES.aws_response_to_dict("""
        <SendRawEmailResponse
             xmlns="http://ses.amazonaws.com/doc/2010-12-01/">
          <SendRawEmailResult>
            <MessageId>
               010f017d87656ee2-a2ea291f-79ea-44f3-9d25-00d041de307</MessageId>
          </SendRawEmailResult>
          <ResponseMetadata>
            <RequestId>7abb454e-904b-4e46-a23c-2f4d2fc127a6</RequestId>
          </ResponseMetadata>
        </SendRawEmailResponse>
        """)
    assert response["type"] == "SendRawEmailResponse"
    assert response["request_id"] == "7abb454e-904b-4e46-a23c-2f4d2fc127a6"
    assert (
        response["message_id"]
        == "010f017d87656ee2-a2ea291f-79ea-44f3-9d25-00d041de307"
    )

    response = NotifySES.aws_response_to_dict("""
        <ErrorResponse xmlns="http://ses.amazonaws.com/doc/2010-03-31/">
            <Error>
                <Type>Sender</Type>
                <Code>InvalidParameter</Code>
                <Message>Invalid parameter</Message>
            </Error>
            <RequestId>b5614883-babe-56ca-93b2-1c592ba6191e</RequestId>
        </ErrorResponse>
        """)
    assert response["type"] == "ErrorResponse"
    assert response["request_id"] == "b5614883-babe-56ca-93b2-1c592ba6191e"
    assert response["error_type"] == "Sender"
    assert response["error_code"] == "InvalidParameter"
    assert response["error_message"] == "Invalid parameter"

    # An empty known element (no text at all) doesn't blow up; it's
    # just treated as blank
    response = NotifySES.aws_response_to_dict("""
        <ErrorResponse xmlns="http://ses.amazonaws.com/doc/2010-03-31/">
            <Error>
                <Type>Sender</Type>
                <Code>InvalidParameter</Code>
                <Message/>
            </Error>
            <RequestId>b5614883-babe-56ca-93b2-1c592ba6191e</RequestId>
        </ErrorResponse>
        """)
    assert response["type"] == "ErrorResponse"
    assert response["error_message"] == ""

    # A response nested far deeper than Python's recursion limit still
    # parses instead of raising a RecursionError
    depth = sys.getrecursionlimit() + 1000
    response = NotifySES.aws_response_to_dict(
        ("<RequestId>" * depth)
        + "b5614883-babe-56ca-93b2-1c592ba6191e"
        + ("</RequestId>" * depth)
    )
    assert response["type"] == "RequestId"
    assert response["request_id"] == "b5614883-babe-56ca-93b2-1c592ba6191e"


@mock.patch("requests.post")
def test_plugin_ses_attachments(mock_post):
    """NotifySES() Attachment Checks."""

    # Prepare Mock return object
    response = mock.Mock()
    response.content = AWS_SES_GOOD_RESPONSE
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    # prepare our attachment
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    # Test our markdown
    obj = Apprise.instantiate(
        "ses://{}/{}/{}/{}/".format(
            "user@example.com",
            TEST_ACCESS_KEY_ID,
            TEST_ACCESS_KEY_SECRET,
            TEST_REGION,
        )
    )

    # Send a good attachment
    assert bool(obj.notify(body="test", attach=attach)) is True

    # Reset our mock object
    mock_post.reset_mock()

    # Add another attachment so we drop into the area of the PushBullet code
    # that sends remaining attachments (if more detected)
    attach.add(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    # Send our attachments
    assert bool(obj.notify(body="test", attach=attach)) is True

    # Test our call count
    assert mock_post.call_count == 1

    # Reset our mock object
    mock_post.reset_mock()

    # An invalid attachment will cause a failure
    path = os.path.join(TEST_VAR_DIR, "/invalid/path/to/an/invalid/file.jpg")
    attach = AppriseAttachment(path)
    assert bool(obj.notify(body="test", attach=attach)) is False


@mock.patch("requests.post")
def test_plugin_ses_attachment_filename(mock_post, tmpdir):
    """NotifySES() sends an attachment name as one intact filename."""
    response = mock.Mock()
    response.content = AWS_SES_GOOD_RESPONSE
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    obj = Apprise.instantiate(
        "ses://{}/{}/{}/{}/".format(
            "user@example.com",
            TEST_ACCESS_KEY_ID,
            TEST_ACCESS_KEY_SECRET,
            TEST_REGION,
        )
    )

    # A quote can not add a second parameter, and accents survive
    names = ['a"; name="evil.exe', "r\u00e9sum\u00e9.pdf"]
    path = tmpdir.join("file.pdf")
    path.write_binary(b"%PDF")
    assert obj.notify(
        body="test",
        attach=[
            AttachFile(str(path), name=n, mimetype="application/pdf")
            for n in names
        ],
    )
    assert mock_post.call_count == 1
    raw = base64.b64decode(
        parse_qs(mock_post.call_args[1]["data"])["RawMessage.Data"][0]
    )
    found = []
    for part in message_from_bytes(raw).walk():
        disposition = part.get_params(header="content-disposition")
        if disposition:
            # Only one name, and it is the one given
            assert [k for k, _ in disposition[1:]] == ["filename"]
            found.append(part.get_filename())

    assert found == names


@mock.patch("requests.post")
def test_plugin_ses_long_headers(mock_post):
    """Long headers are wrapped for mail servers and decode unchanged."""
    response = mock.Mock()
    response.content = AWS_SES_GOOD_RESPONSE
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    # A long non-English title and a long Cc list each pass the limit of
    # 998 characters when they are left on one line
    subject = "磁盘空间不足请尽快处理" * 30
    cc = {f"oncall-team-member{i}@example.com" for i in range(40)}

    obj = NotifySES(
        access_key_id=TEST_ACCESS_KEY_ID,
        secret_access_key=TEST_ACCESS_KEY_SECRET,
        region_name=TEST_REGION,
        from_addr="sender@example.com",
        targets=["recipient@example.com"],
        cc=list(cc),
        from_name="Joe\nBcc: a",
    )

    # This file name does not fit on one line either
    name = "四半期報告" * 40
    attach = AttachMemory(content="data", name=name)
    assert obj.send(body="test", title=subject, attach=[attach]) is True
    assert mock_post.call_count == 1

    # No line is longer than a mail server accepts
    raw = base64.b64decode(
        parse_qs(mock_post.call_args[1]["data"])["RawMessage.Data"][0]
    )
    assert max(len(line) for line in raw.splitlines()) <= 998

    # Encoded text keeps to the RFC 2047 limit
    encoded = [line for line in raw.splitlines() if b"=?" in line]
    assert max(len(line) for line in encoded) <= 76

    # Nothing was lost by wrapping the headers
    message = message_from_bytes(raw)
    assert str(make_header(decode_header(message["Subject"]))) == subject
    assert {addr for _, addr in getaddresses([message["Cc"]])} == cc
    assert message.get_payload()[1].get_filename() == name

    # A line break in the sender's name did not add a header
    assert message["Bcc"] is None
    assert parseaddr(message["From"])[0] == "Joe Bcc: a"

    # Without a target, the sender's name is used for the recipient too
    obj = NotifySES(
        access_key_id=TEST_ACCESS_KEY_ID,
        secret_access_key=TEST_ACCESS_KEY_SECRET,
        region_name=TEST_REGION,
        from_addr="sender@example.com",
        from_name="Joe\nBcc: a",
    )
    assert obj.send(body="test") is True
    raw = base64.b64decode(
        parse_qs(mock_post.call_args[1]["data"])["RawMessage.Data"][0]
    )
    message = message_from_bytes(raw)
    assert message["Bcc"] is None
    assert parseaddr(message["To"])[0] == "Joe Bcc: a"

    # There is no empty Cc header when there is no one to copy
    assert "Cc" not in message


@pytest.mark.parametrize(
    "sender, reply, reply_name",
    (
        # The reply address keeps its own name
        ("O'Brien <ops+alerts@b.ca>", "Support <help@c.ca>", "Support"),
        ("Zoë <ops@b.ca>", "Hélène <help@c.ca>", "Hélène"),
        # The sender's name is used when the reply address has none
        ("Ops <ops@b.ca>", "help@c.ca", "Ops"),
    ),
)
@mock.patch("requests.post")
def test_plugin_ses_sender_and_reply(mock_post, sender, reply, reply_name):
    """The sender and reply address reach Amazon as they were given."""
    mock_post.return_value = mock.Mock(
        content=AWS_SES_GOOD_RESPONSE, status_code=requests.codes.ok
    )
    obj = NotifySES(
        access_key_id=TEST_ACCESS_KEY_ID,
        secret_access_key=TEST_ACCESS_KEY_SECRET,
        region_name=TEST_REGION,
        from_addr=sender,
        reply_to=reply,
        targets=["recipient@example.com"],
    )
    assert obj.send(body="test") is True

    def read(value):
        """Returns the name and address held in a header."""
        name, address = parseaddr(value)
        return str(make_header(decode_header(name))), address

    payload = parse_qs(mock_post.call_args[1]["data"])
    message = message_from_bytes(
        base64.b64decode(payload["RawMessage.Data"][0])
    )
    expected = parseaddr(sender)
    assert read(payload["Source"][0]) == expected
    assert read(message["From"]) == expected
    assert read(message["Reply-To"]) == (reply_name, "help@c.ca")


@mock.patch("requests.post")
def test_plugin_ses_broken_characters(mock_post):
    """Half of an emoji is replaced instead of losing the email."""
    response = mock.Mock()
    response.content = AWS_SES_GOOD_RESPONSE
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    obj = NotifySES(
        access_key_id=TEST_ACCESS_KEY_ID,
        secret_access_key=TEST_ACCESS_KEY_SECRET,
        region_name=TEST_REGION,
        from_addr="sender@example.com",
        from_name="Joe \ud83d",
        targets=["recipient@example.com"],
    )
    assert obj.send(title="Title \ud83d", body="Body \ud83d") is True

    payload = parse_qs(mock_post.call_args[1]["data"])
    assert payload["Source"] == ["Joe ? <sender@example.com>"]

    message = message_from_bytes(
        base64.b64decode(payload["RawMessage.Data"][0])
    )
    assert parseaddr(message["From"])[0] == "Joe ?"
    subject = str(make_header(decode_header(message["Subject"])))
    assert subject == "Title ?"
    assert message.get_payload(decode=True) == b"Body ?"


@mock.patch("requests.post")
def test_plugin_ses_unreadable_attachment(mock_post):
    """Nothing is sent when an attachment can no longer be read."""
    obj = NotifySES(
        access_key_id=TEST_ACCESS_KEY_ID,
        secret_access_key=TEST_ACCESS_KEY_SECRET,
        region_name=TEST_REGION,
        from_addr="sender@example.com",
        targets=["recipient@example.com"],
    )
    attach = AttachMemory(content="data", name="a.txt")
    with mock.patch.object(attach, "open", side_effect=OSError("gone")):
        assert obj.send(body="test", attach=[attach]) is False
    assert mock_post.call_count == 0


@mock.patch("requests.post")
def test_plugin_ses_session_token(mock_post):
    """NotifySES() session token for temporary/IAM credentials."""

    response = mock.MagicMock()
    response.status_code = requests.codes.ok
    response.content = AWS_SES_GOOD_RESPONSE
    mock_post.return_value = response

    # Init with session token
    obj = NotifySES(
        access_key_id=TEST_ACCESS_KEY_ID,
        secret_access_key=TEST_ACCESS_KEY_SECRET,
        region_name=TEST_REGION,
        from_addr="sender@example.com",
        targets=["recipient@example.com"],
        session_token=TEST_SESSION_TOKEN,
    )
    assert obj.aws_session_token == TEST_SESSION_TOKEN

    # send() must include X-Amz-Security-Token in request headers
    assert bool(obj.notify(body="test")) is True
    call_kwargs = mock_post.call_args[1]
    assert "X-Amz-Security-Token" in call_kwargs["headers"]
    assert call_kwargs["headers"]["X-Amz-Security-Token"] == TEST_SESSION_TOKEN

    # x-amz-security-token must appear in the Authorization SignedHeaders
    auth = call_kwargs["headers"]["Authorization"]
    assert "x-amz-security-token" in auth

    # URL round-trip: token appears in the password field, not ?token=
    url = obj.url()
    assert f":{TEST_SESSION_TOKEN}@" in url
    assert "token=" not in url

    results = NotifySES.parse_url(url)
    assert results["session_token"] == TEST_SESSION_TOKEN
    assert results["access_key_id"] == TEST_ACCESS_KEY_ID

    obj2 = NotifySES(**results)
    assert obj2.aws_session_token == TEST_SESSION_TOKEN
    assert obj2.url_identifier == obj.url_identifier

    # Privacy URL must mask the token value (in the password position)
    priv_url = obj.url(privacy=True)
    assert TEST_SESSION_TOKEN not in priv_url
    assert "token=" not in priv_url

    # Without a session token no X-Amz-Security-Token header is sent
    mock_post.reset_mock()
    obj_plain = NotifySES(
        access_key_id=TEST_ACCESS_KEY_ID,
        secret_access_key=TEST_ACCESS_KEY_SECRET,
        region_name=TEST_REGION,
        from_addr="sender@example.com",
        targets=["recipient@example.com"],
    )
    assert obj_plain.aws_session_token is None
    assert bool(obj_plain.notify(body="test")) is True
    call_kwargs = mock_post.call_args[1]
    assert "X-Amz-Security-Token" not in call_kwargs["headers"]

    # url() without token has no token= param
    plain_url = obj_plain.url()
    assert "token=" not in plain_url


def test_plugin_ses_session_token_via_kwarg():
    """NotifySES() session token parsed from ?token= kwarg."""

    url = (
        f"ses://sender@example.com/{TEST_ACCESS_KEY_ID}"
        f"/{TEST_ACCESS_KEY_SECRET}/{TEST_REGION}"
        f"/recipient@example.com?token={TEST_SESSION_TOKEN}"
    )
    results = NotifySES.parse_url(url)
    assert results["session_token"] == TEST_SESSION_TOKEN
    assert results["access_key_id"] == TEST_ACCESS_KEY_ID

    obj = NotifySES(**results)
    assert obj.aws_session_token == TEST_SESSION_TOKEN


def test_plugin_ses_key_alias():
    """NotifySES() ?key= alias for access_key_id."""

    url = (
        "ses://sender@example.com/"
        f"?key={TEST_ACCESS_KEY_ID}"
        f"&secret={TEST_ACCESS_KEY_SECRET}"
        f"&region={TEST_REGION}"
        "&to=recipient@example.com"
    )
    results = NotifySES.parse_url(url)
    assert results["access_key_id"] == TEST_ACCESS_KEY_ID

    obj = NotifySES(**results)
    assert obj.aws_access_key_id == TEST_ACCESS_KEY_ID

    # ?key= takes priority over ?access= when both appear
    url_both = (
        "ses://sender@example.com/"
        f"?key={TEST_ACCESS_KEY_ID}&access=OTHERID"
        f"&secret={TEST_ACCESS_KEY_SECRET}"
        f"&region={TEST_REGION}"
        "&to=recipient@example.com"
    )
    results2 = NotifySES.parse_url(url_both)
    assert results2["access_key_id"] == TEST_ACCESS_KEY_ID


def test_plugin_ses_session_token_via_password_field():
    """NotifySES() session token parsed from URL password position."""

    # Token in the password field:
    # ses://sender:{token}@example.com/{access_key_id}/...
    url = (
        f"ses://sender:{TEST_SESSION_TOKEN}@example.com"
        f"/{TEST_ACCESS_KEY_ID}/{TEST_ACCESS_KEY_SECRET}"
        f"/{TEST_REGION}/recipient@example.com"
    )
    results = NotifySES.parse_url(url)
    assert results["session_token"] == TEST_SESSION_TOKEN
    assert results["access_key_id"] == TEST_ACCESS_KEY_ID

    obj = NotifySES(**results)
    assert obj.aws_session_token == TEST_SESSION_TOKEN
    assert obj.from_addr == "sender@example.com"

    # Round-trip: url() emits password-field form, which re-parses correctly
    regenerated = obj.url()
    assert f":{TEST_SESSION_TOKEN}@" in regenerated
    assert "token=" not in regenerated

    results2 = NotifySES.parse_url(regenerated)
    assert results2["session_token"] == TEST_SESSION_TOKEN

    obj2 = NotifySES(**results2)
    assert obj2.aws_session_token == TEST_SESSION_TOKEN
    assert obj2.from_addr == obj.from_addr

    # ?token= takes priority over the password field when both are present
    url_both = (
        f"ses://sender:WRONGTOKEN@example.com"
        f"/{TEST_ACCESS_KEY_ID}/{TEST_ACCESS_KEY_SECRET}"
        f"/{TEST_REGION}/recipient@example.com"
        f"?token={TEST_SESSION_TOKEN}"
    )
    results3 = NotifySES.parse_url(url_both)
    assert results3["session_token"] == TEST_SESSION_TOKEN

    obj3 = NotifySES(**results3)
    assert obj3.aws_session_token == TEST_SESSION_TOKEN


def test_plugin_ses_cc_bcc_invalid():
    """NotifySES() drops invalid CC and BCC entries."""
    # A list is used because parse_emails() already filters invalid
    # entries out of a comma-separated string before they are checked.
    obj = NotifySES(
        access_key_id="T1JJ3T3L2",
        secret_access_key="A1BRTD4JD/TIiajkdnlazkcevi7FQ",
        region_name="us-west-2",
        from_addr="user@example.com",
        targets=["new@example.com"],
        cc=["good@example.com", "notanemail"],
        bcc=["bcc@example.com", "alsonotanemail"],
    )

    # Only the valid CC and BCC entries were kept
    assert obj.cc == {"good@example.com"}
    assert obj.bcc == {"bcc@example.com"}


def test_plugin_ses_cc_names():
    """NotifySES() url() keeps the display names of CC addresses."""
    obj = Apprise.instantiate(
        "ses://user@example.com/T1JJ3T3L2/A1BRTD4JD/TIiajkdnlazkcevi7FQ/"
        "us-west-2/new@example.com"
        "?cc=Chris<l2g@nuxref.com>,plain@example.com"
    )
    assert isinstance(obj, NotifySES)
    assert obj.names["l2g@nuxref.com"] == "Chris"
    assert obj.names["plain@example.com"] is False

    url = obj.url()
    assert "Chris%3Al2g%40nuxref.com" in url

    # The names survive a round trip through url()
    obj2 = Apprise.instantiate(url)
    assert isinstance(obj2, NotifySES)
    assert obj2.cc == obj.cc
    assert obj2.names["l2g@nuxref.com"] == "Chris"
    assert obj2.names["plain@example.com"] is False


def test_plugin_ses_cc_names_with_spaces():
    """NotifySES() url() keeps CC display names that contain spaces."""
    obj = NotifySES(
        access_key_id="T1JJ3T3L2",
        secret_access_key="A1BRTD4JD/TIiajkdnlazkcevi7FQ",
        region_name="us-west-2",
        from_addr="user@example.com",
        targets=["new@example.com"],
        cc=["Chris Smith <l2g@nuxref.com>"],
        bcc=["Jane Doe <jane@example.com>"],
    )
    assert obj.names["l2g@nuxref.com"] == "Chris Smith"

    obj2 = Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifySES)
    assert obj2.cc == {"l2g@nuxref.com"}
    assert obj2.bcc == {"jane@example.com"}
    assert obj2.names["l2g@nuxref.com"] == "Chris Smith"

    # A BCC name with a space is kept whole when read from a URL
    obj3 = Apprise.instantiate(
        "ses://user@example.com/T1JJ3T3L2/A1BRTD4JD/TIiajkdnlazkcevi7FQ/"
        "us-west-2/new@example.com?bcc=Jane%20Doe<jane@example.com>"
    )
    assert isinstance(obj3, NotifySES)
    assert obj3.bcc == {"jane@example.com"}
    assert obj3.names["jane@example.com"] == "Jane Doe"


def test_plugin_ses_invalid_recipients_kept():
    """NotifySES() keeps invalid recipients so url() never targets self."""

    def build(targets):
        return NotifySES(
            from_addr="user@example.com",
            access_key_id="T1JJ3T3L2",
            secret_access_key="A1BRTD4JD/TIiajkdnlazkcevi7FQ",
            region_name="us-west-2",
            targets=targets,
        )

    # No recipients given, so the sender is emailed
    obj = build(None)
    assert obj.targets == [(False, "user@example.com")]
    obj2 = Apprise.instantiate(obj.url(privacy=False))
    assert obj2.targets == [(False, "user@example.com")]

    # Separators alone count the same as no recipients at all
    obj = build(";, ,")
    assert obj.targets == [(False, "user@example.com")]
    obj2 = Apprise.instantiate(obj.url(privacy=False))
    assert obj2.targets == [(False, "user@example.com")]

    # Every recipient is invalid, so nobody is emailed
    obj = build(["invalid", "bad@"])
    assert obj.targets == []
    assert obj.invalid_targets == ["invalid", "bad@"]

    # Reading the URL back still emails nobody, never the sender
    obj2 = Apprise.instantiate(obj.url(privacy=False))
    assert obj2.targets == []
    assert obj2.invalid_targets == ["invalid", "bad@"]
