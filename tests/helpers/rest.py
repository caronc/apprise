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

# Disable logging for a cleaner testing output
import logging
import os
from random import choice
import re
from string import ascii_uppercase as str_alpha, digits as str_num
from unittest import mock

import requests

from apprise import (
    Apprise,
    AppriseAsset,
    AppriseAttachment,
    NotifyBase,
    NotifyType,
    PersistentStoreMode,
)
from apprise.common import OverflowMode
from apprise.fields import fields_to_url
from apprise.manager_plugins import NotificationManager
from apprise.utils.parse import GET_SCHEMA_RE, parse_url, url_decode

logging.disable(logging.CRITICAL)

# Grant access to our Notification Manager Singleton
N_MGR = NotificationManager()


def damaged_urls(url):
    """Return copies of a URL that are cut short or end badly."""
    base = url.split("?")[0]
    return [
        # A stray separator at the end, which may or may not mean something
        *(base + end for end in ("?", "/?", "?&", "?=", "#", "@", ":", "/%")),
        # Text that can not be written as UTF-8
        base + "/\udcff",
        # Cut on either side of everything that separates two values
        *(url[: m.start()] for m in re.finditer(r"[:/@?&=#]", url)),
        *(url[: m.end()] for m in re.finditer(r"[:/@?&=#]", url)),
    ]


def assert_damaged_urls_refused(url):
    """A plugin must read a damaged URL or refuse it, but never raise.

    The plugins are called directly, since Apprise hides what they raise.
    """
    # Different cuts can leave the same text, so each is only tried once
    for damaged in dict.fromkeys(damaged_urls(url)):
        match = GET_SCHEMA_RE.match(damaged)
        if match is None:
            # Apprise refuses this before any plugin sees it
            continue

        schema = match.group("schema").lower()
        parsers = (
            [N_MGR[schema].parse_url]
            if schema in N_MGR
            else [plugin.parse_native_url for plugin in N_MGR.plugins()]
        )
        for parser in parsers:
            try:
                results = parser(damaged)

            except Exception as e:
                raise AssertionError(
                    f"{parser.__qualname__}() raised {e!r} for {damaged!r}"
                ) from e

            assert not results or isinstance(results, dict)


# The host, login, path entries and option values of a URL, but not the port
URL_TEXT_RE = re.compile(
    r"(?<==)[^&;=]+|(?!(?<=:)\d+(?:[/?]|$))(?<=[/:@])[^/:@?&;=]+"
)


def read_values(plugin, url):
    """Return what a service reads from a URL, or None if it is refused."""

    def plain(value):
        """Return a value as the plugin would hold it once loaded."""
        if isinstance(value, dict):
            return {str(k): plain(v) for k, v in value.items()}

        if isinstance(value, (list, tuple)):
            return [plain(v) for v in value]

        if isinstance(value, (set, frozenset)):
            return sorted(plain(v) for v in value)

        return str(value) if isinstance(value, str) else value

    results = plugin.parse_url(url.replace("/#", "/%23"))
    if not results:
        return None

    # URLBase decodes these when it is loaded, unless they already were
    for key in ("host", "user", "password", "fullpath"):
        if isinstance(results.get(key), str):
            results[key] = url_decode(results[key])

    # Leave out what only repeats the URL itself
    return {
        k: plain(v)
        for k, v in results.items()
        if k not in ("url", "path", "query") and not k.startswith("qsd")
    }


def assert_decoded_once(plugin, url, encoded_lists=()):
    """Check that every part of a URL is decoded once, and only once.

    The last letter of each part is written three other ways:
      - as another letter; if nothing changes, the part is not used
      - encoded once (%63); this has to read the same as the letter
      - encoded twice (%2563); this must not read the same as the letter

    ``encoded_lists`` names options holding entries that are each encoded on
    their own, such as a list split on a slash its entries may also hold.
    """
    schema, _, rest = url.partition("://")
    if not rest or schema.lower() in ("http", "https"):
        # A native URL is matched as it is written
        return

    expected = read_values(plugin, url)
    if expected is None or expected != read_values(plugin, url):
        # Refused, or it holds something different each time it is read
        return

    for part in URL_TEXT_RE.finditer(f"/{rest}"):
        text = part.group()
        found = re.search(r"[A-Za-z0-9](?=[^A-Za-z0-9%]*$)", text)
        if not found or "%" in text or "$" in text:
            # Nothing to write differently, or it holds an escape already
            continue

        start = part.start() + found.start()
        letter = found.group()

        # The name of the option this value belongs to, if it is one
        option = re.search(r"[?&;](\w+)=$", f"/{rest}"[: part.start()])

        def written(as_text, start=start):
            """Return the URL with the letter written another way."""
            full = f"/{rest}"
            full = full[:start] + as_text + full[start + 1 :]
            return f"{schema}://{full[1:]}"

        code = f"{ord(letter):02X}"
        other = "7" if letter.isdigit() and letter != "7" else "8"
        if not letter.isdigit():
            other = "b" if letter.lower() != "b" else "c"

        if read_values(plugin, written(other)) == expected:
            continue

        # Only a host name that holds a % may be refused
        once = read_values(plugin, written(f"%{code}"))
        refused = once is None and (
            re.search(r"[^/]@$", f"/{rest}"[: part.start()])
            or not parse_url(written(f"%{code}"))
        )
        if once != expected and not refused:
            raise AssertionError(
                f"URL: {written(f'%{code}')} does not read the same as"
                f" {url}. A value was used before it was decoded in"
                " parse_url()."
            )

        if option and option[1] in encoded_lists:
            continue

        if read_values(plugin, written(f"%25{code}")) == expected:
            raise AssertionError(
                f"URL: {written(f'%25{code}')} reads the same as {url}, so"
                " a value is decoded twice. Everything parse_url() returns"
                " is decoded already, except for the path; use"
                " split_path() for that one."
            )


def assert_written_encoded(url):
    """Check that url() encodes what it writes, so it reads back the same.

    Each character with a meaning in a URL is placed inside each part of it.
    The plugin may refuse the result, but must not lose or change it.
    """

    def content(plugin):
        """Return what a plugin holds, no matter the order it is in."""
        return (
            sorted(re.split(r"[/?&=,]|%2C", plugin.url())),
            plugin.url_identifier,
            len(plugin),
        )

    schema, _, rest = url.partition("://")
    if not rest or schema.lower() in ("http", "https"):
        # A native URL is not what url() writes
        return

    for part in URL_TEXT_RE.finditer(f"/{rest}"):
        if re.fullmatch(r"[\d+,]+", part.group()):
            # A phone number holding anything else is no longer one
            continue

        # Place it ahead of the last character of this part
        last = re.search(r"(?:%[0-9A-Fa-f]{2}|.)$", part.group())
        at = part.start() + last.start() - 1
        for char in "@#?/%:":
            changed = f"{schema}://{rest[:at]}%{ord(char):02X}{rest[at:]}"
            first = Apprise.instantiate(changed)
            if first is None:
                continue

            written = first.url()
            second = Apprise.instantiate(written)
            if second is None or content(second) != content(first):
                raise AssertionError(
                    f"URL: {changed} is written by url() as {written}, which"
                    f" reads back as {second and second.url()}. Encode each"
                    " value in url(), which construct_url() does for you."
                )


def ordered(fields):
    """Return fields with every list sorted, so order is not compared."""
    return {
        name: sorted(value, key=str) if isinstance(value, list) else value
        for name, value in fields.items()
    }


def leaves(value):
    """Return every text value inside a field, lists and maps included."""
    if isinstance(value, dict):
        value = list(value.values())

    if isinstance(value, list):
        return [text for entry in value for text in leaves(entry)]

    return [value] if isinstance(value, str) else []


class AppriseURLTester:
    # Some exception handling we'll use
    req_exceptions = (
        requests.ConnectionError(0, "requests.ConnectionError() not handled"),
        requests.RequestException(
            0, "requests.RequestException() not handled"
        ),
        requests.HTTPError(0, "requests.HTTPError() not handled"),
        requests.ReadTimeout(0, "requests.ReadTimeout() not handled"),
        requests.TooManyRedirects(
            0, "requests.TooManyRedirects() not handled"
        ),
    )

    # Attachment Testing Directory
    __test_var_dir = os.path.join(
        os.path.dirname(os.path.dirname(__file__)), "var"
    )

    # Our URLs we'll test against
    __tests = []

    # Define how many characters exist per line
    row = 80

    # Some variables we use to control the data we work with
    body_len = 1024
    title_len = 1024

    def __init__(self, tests=None, *args, **kwargs):
        """Our initialization."""
        # Create a large body and title with random data
        self.body = "".join(
            choice(str_alpha + str_num + " ") for _ in range(self.body_len)
        )
        self.body = "\r\n".join(
            [
                self.body[i : i + self.row]
                for i in range(0, len(self.body), self.row)
            ]
        )

        # Create our title using random data
        self.title = "".join(
            choice(str_alpha + str_num) for _ in range(self.title_len)
        )

        if tests:
            self.__tests = tests

    @staticmethod
    def __iter_content(robj):
        """Build ``iter_content()`` for a mocked response.

        The configured body is returned as one chunk for streaming plugins.
        """

        def _iter_content(chunk_size=None, *args, **kwargs):
            content = robj.content or b""
            if isinstance(content, str):
                content = content.encode("utf-8")
            return iter([content]) if content else iter([])

        return _iter_content

    def add(self, url, meta):
        """Adds a test suite to our object."""
        self.__tests.append(
            {
                "url": url,
                "meta": meta,
            }
        )

    def run_all(self, tmpdir=None):
        """Run all of our tests."""
        # iterate over our dictionary and test it out
        for url, meta in self.__tests:
            self.run(url, meta, tmpdir)

    @mock.patch("requests.get")
    @mock.patch("requests.post")
    @mock.patch("requests.request")
    def run(self, url, meta, tmpdir, mock_request, mock_post, mock_get):
        """Run a specific test."""

        if meta is False:
            # Prepare a default structure to make life easy
            meta = {
                "instance": TypeError,
            }

        # Our expected instance
        instance = meta.get("instance")

        # Our expected server objects
        self_ = meta.get("self")

        # Our expected privacy url
        # Don't set this if don't need to check it's value
        privacy_url = meta.get("privacy_url")

        # Our regular expression
        url_matches = meta.get("url_matches")

        # Whether the URL's fields should turn back into the same URL
        fields_round_trip = meta.get("fields_round_trip", True)

        # Detect our storage path (used to set persistent storage
        # mode
        storage_path = (
            tmpdir
            if tmpdir and isinstance(tmpdir, str) and os.path.isdir(tmpdir)
            else None
        )

        # Our storage mode to set
        storage_mode = meta.get(
            "storage_mode",
            (
                PersistentStoreMode.MEMORY
                if not storage_path
                else PersistentStoreMode.AUTO
            ),
        )

        # Debug Mode
        pdb = meta.get("pdb", False)

        # Whether or not we should include an image with our request; unless
        # otherwise specified, we assume that images are to be included
        include_image = meta.get("include_image", True)
        if include_image:
            # a default asset
            asset = AppriseAsset(
                storage_mode=storage_mode,
                storage_path=storage_path,
            )

        else:
            # Disable images
            asset = AppriseAsset(
                image_path_mask=False,
                image_url_mask=False,
                storage_mode=storage_mode,
                storage_path=storage_path,
            )
            asset.image_url_logo = None

        # Mock our request object
        robj = mock.Mock()
        robj.content = ""
        robj.iter_content = self.__iter_content(robj)
        mock_get.return_value = robj
        mock_post.return_value = robj
        mock_request.return_value = robj

        if pdb:
            # Makes it easier to debug with this piece of code
            # just add `pdb': True to the call that is failing
            import pdb

            pdb.set_trace()

        if isinstance(url, str):
            # A mistyped URL must never crash the plugin
            assert_damaged_urls_refused(url)

        try:
            # We can now instantiate our object:
            obj = Apprise.instantiate(
                url, asset=asset, suppress_exceptions=False
            )

        except Exception as e:
            # Handle our exception
            if instance is None:
                raise e

            if not isinstance(e, instance):
                raise e

            # We're okay if we get here
            return

        if obj is None:
            if instance is not None:
                # We're done (assuming this is what we were
                # expecting)
                raise AssertionError()
            # We're done because we got the results we expected
            return

        if instance is None:
            # Expected None but didn't get it
            raise AssertionError()

        if not isinstance(obj, instance):
            raise AssertionError()

        if isinstance(obj, NotifyBase):
            # Ensure we are not performing any type of thorttling
            obj.request_rate_per_sec = 0

            # We loaded okay; now lets make sure we can reverse
            # this url
            assert isinstance(obj.url(), str) is True

            # Test that we support a url identifier
            url_id = obj.url_id()

            # It can be either disabled or a string; nothing else
            assert isinstance(url_id, str) or (
                url_id is None and obj.url_identifier is False
            )

            # Verify we can acquire a target count as an integer
            assert isinstance(len(obj), int)

            # Test url() with privacy=True
            assert isinstance(obj.url(privacy=True), str) is True

            # Some Simple Invalid Instance Testing
            assert instance.parse_url(None) is None
            assert instance.parse_url(object) is None
            assert instance.parse_url(42) is None

            # Assess that our privacy url is as expected
            if privacy_url and not obj.url(privacy=True).startswith(
                privacy_url
            ):
                raise AssertionError(
                    f"URL: {url} Privacy URL:"
                    f" '{obj.url(privacy=True)[: len(privacy_url)]}' !="
                    f" expected '{privacy_url}'"
                )

            # Assess that our URL matches a set regex
            if url_matches and not re.search(url_matches, obj.url()):
                raise AssertionError(
                    f"URL: {url} generated an reloadable "
                    f"url() of {obj.url()} that does not match "
                    f"'{url_matches}'"
                )

            # Instantiate the exact same object again using the URL
            # from the one that was already created properly
            obj_cmp = Apprise.instantiate(obj.url())

            if not isinstance(obj_cmp, NotifyBase):
                raise AssertionError(
                    f"URL: {url} generated an un-reloadable "
                    f"url() of {obj.url()}"
                )

            # Our new object should produce the same url identifier
            elif obj.url_identifier != obj_cmp.url_identifier:
                raise AssertionError(
                    f"URL: {url} URL Identifier: "
                    f"'{obj_cmp.url_identifier}' != expected"
                    f" '{obj.url_identifier}'"
                )

            # Back our check up
            if obj.url_id() != obj_cmp.url_id():
                raise AssertionError(
                    f"URL: {url} URL ID(): '{obj_cmp.url_id()}' != expected"
                    f" '{obj.url_id()}'"
                )

            # Verify there is no change from the old and the new
            if len(obj) != len(obj_cmp):
                raise AssertionError(
                    f"URL: {url} generated an reloadable "
                    f"url() of {obj.url()} produced target miscount "
                    f"{len(obj)} != {len(obj_cmp)}"
                )

            # The URL split into its fields assembles the same URL again,
            # whenever the plugin reads its own URL back unchanged. When
            # only the order of its lists changes, the same service with
            # the same fields (in any order) is enough.
            fields = obj.url_fields()
            same = obj_cmp.url() == obj.url()
            if fields_round_trip and (
                same or ordered(obj_cmp.url_fields()) == ordered(fields)
            ):
                built = fields_to_url(fields)
                obj_fields = Apprise.instantiate(built) if built else None
                if not isinstance(obj_fields, NotifyBase) or (
                    obj_fields.url_id() != obj.url_id()
                    or ordered(obj_fields.url_fields()) != ordered(fields)
                    or (same and obj_fields.url() != obj.url())
                ):
                    raise AssertionError(
                        f"URL: {url} was split into the fields {fields},"
                        f" which were put back together as {built}. That"
                        " URL does not load as the same service. Check"
                        " that the plugin's templates and template_tokens"
                        " describe the URL its url() writes."
                    )

            # Each value is read into one field only, unless the URL
            # itself writes it more than once. A parse_url() that copies a
            # value into another field (a host that is really a topic or a
            # token) has to clear the original, or a form built from the
            # fields shows it twice and puts it back together twice.
            written = url_decode(obj.url())
            read_as = {}
            for name, value in fields.items():
                if name == "schema" or name not in obj.template_tokens:
                    continue

                for text in leaves(value):
                    first = read_as.setdefault(text, name)
                    if first != name and written.count(text) < 2:
                        raise AssertionError(
                            f"URL: {url} reads '{text}' as both the"
                            f" {first} and the {name} field, but its url()"
                            f" {obj.url()} writes it once. Clear the field"
                            " it was copied from in parse_url()."
                        )

            # The privacy fields show no text the privacy URL hides
            shown = obj.url(privacy=True)
            shown = (shown, url_decode(shown))
            for name, value in obj.url_fields(privacy=True).items():
                for text in leaves(value):
                    if text != "****" and not any(
                        entry in where
                        for where in shown
                        for entry in (text, NotifyBase.quote(text, safe=""))
                    ):
                        raise AssertionError(
                            f"URL: {url} has the privacy field {name}"
                            f" showing '{text}', which its privacy URL"
                            f" {shown[0]} hides."
                        )

            # Every part of the URL is decoded once, and only once
            assert_decoded_once(obj, url, meta.get("encoded_lists", ()))

            # What url() writes is read back the same
            assert_written_encoded(url)

            # Tidy our object
            del obj_cmp
            del instance

        if self_:
            # Iterate over our expected entries inside of our
            # object
            for key, val in self_.items():
                # Test that our object has the desired key
                assert hasattr(obj, key) is True
                assert getattr(obj, key) == val

        try:
            self.__notify(url, obj, meta, asset)

        except AssertionError:
            # Don't mess with these entries
            raise

        # Tidy our object and allow any possible defined destructors to
        # be executed.
        del obj

    @mock.patch("requests.get")
    @mock.patch("requests.post")
    @mock.patch("requests.head")
    @mock.patch("requests.put")
    @mock.patch("requests.delete")
    @mock.patch("requests.patch")
    @mock.patch("requests.request")
    def __notify(
        self,
        url,
        obj,
        meta,
        asset,
        mock_request,
        mock_patch,
        mock_del,
        mock_put,
        mock_head,
        mock_post,
        mock_get,
    ):
        """Perform notification testing against object specified."""
        #
        # Prepare our options
        #

        # Allow notification type override, otherwise default to INFO
        notify_type = meta.get("notify_type", NotifyType.INFO)

        # Whether or not we're testing exceptions or not
        test_requests_exceptions = meta.get("test_requests_exceptions", False)

        # Our expected Query response (True, False, or exception type)
        response = meta.get("response", True)

        # Our expected Notify response (True or False)
        notify_response = meta.get("notify_response", response)

        # Our expected Notify Attachment response (True or False)
        attach_response = meta.get("attach_response", notify_response)

        # Test attachments
        # Don't set this if don't need to check it's value
        check_attachments = meta.get("check_attachments", True)

        # Debug/Trace Monitoring
        force_debug = meta.get("force_debug", False)

        # Allow us to force the server response code to be something other then
        # the defaults
        requests_response_code = meta.get(
            "requests_response_code",
            requests.codes.ok if response else requests.codes.not_found,
        )

        # Allow us to force the server response text to be something other then
        # the defaults
        requests_response_text = meta.get("requests_response_text")
        requests_response_content = None

        if isinstance(requests_response_text, str):
            requests_response_content = requests_response_text.encode("utf-8")

        elif isinstance(requests_response_text, bytes):
            requests_response_content = requests_response_text
            requests_response_text = requests_response_text.decode("utf-8")

        elif not isinstance(requests_response_text, str):
            # Convert to string
            requests_response_text = dumps(requests_response_text)
            requests_response_content = requests_response_text.encode("utf-8")

        else:
            requests_response_content = ""
            requests_response_text = ""

        # A request
        robj = mock.Mock()
        robj.content = ""
        robj.text = ""
        robj.iter_content = self.__iter_content(robj)
        mock_get.return_value = robj
        mock_post.return_value = robj
        mock_head.return_value = robj
        mock_patch.return_value = robj
        mock_del.return_value = robj
        mock_put.return_value = robj
        mock_request.return_value = robj

        if test_requests_exceptions is False:
            # Handle our default response
            mock_put.return_value.status_code = requests_response_code
            mock_head.return_value.status_code = requests_response_code
            mock_del.return_value.status_code = requests_response_code
            mock_post.return_value.status_code = requests_response_code
            mock_get.return_value.status_code = requests_response_code
            mock_patch.return_value.status_code = requests_response_code
            mock_request.return_value.status_code = requests_response_code

            # Handle our default text response
            mock_get.return_value.content = requests_response_content
            mock_post.return_value.content = requests_response_content
            mock_del.return_value.content = requests_response_content
            mock_put.return_value.content = requests_response_content
            mock_head.return_value.content = requests_response_content
            mock_patch.return_value.content = requests_response_content
            mock_request.return_value.content = requests_response_content

            mock_get.return_value.text = requests_response_text
            mock_post.return_value.text = requests_response_text
            mock_put.return_value.text = requests_response_text
            mock_del.return_value.text = requests_response_text
            mock_head.return_value.text = requests_response_text
            mock_patch.return_value.text = requests_response_text
            mock_request.return_value.text = requests_response_text

            # Ensure there is no side effect set
            mock_post.side_effect = None
            mock_del.side_effect = None
            mock_put.side_effect = None
            mock_head.side_effect = None
            mock_get.side_effect = None
            mock_patch.side_effect = None
            mock_request.side_effect = None

        else:
            # Handle exception testing; first we turn the boolean flag
            # into a list of exceptions
            test_requests_exceptions = self.req_exceptions

        try:
            if test_requests_exceptions is False:
                # Verify we can acquire a target count as an integer
                targets = len(obj)

                # check that we're as expected
                resp = obj.notify(
                    body=self.body, title=self.title, notify_type=notify_type
                )
                if resp != notify_response:
                    raise AssertionError(
                        f"notify() call; notify_response={resp} "
                        f"(expected {notify_response}) on {url}"
                    )

                if notify_response:
                    # If we successfully got a response, there must have been
                    # at least 1 target present
                    assert targets > 0

                # check that this doesn't change using different overflow
                # methods
                assert (
                    obj.notify(
                        body=self.body,
                        title=self.title,
                        notify_type=notify_type,
                        overflow=OverflowMode.UPSTREAM,
                    )
                    == notify_response
                )
                assert (
                    obj.notify(
                        body=self.body,
                        title=self.title,
                        notify_type=notify_type,
                        overflow=OverflowMode.TRUNCATE,
                    )
                    == notify_response
                )
                assert (
                    obj.notify(
                        body=self.body,
                        title=self.title,
                        notify_type=notify_type,
                        overflow=OverflowMode.SPLIT,
                    )
                    == notify_response
                )

                #
                # Handle varations of the Asset Object missing fields
                #

                # First make a backup
                app_id = asset.app_id
                app_desc = asset.app_desc

                # now clear records
                asset.app_id = None
                asset.app_desc = None

                # Notify should still work
                assert (
                    obj.notify(
                        body=self.body,
                        title=self.title,
                        notify_type=notify_type,
                    )
                    == notify_response
                )

                # App ID only
                asset.app_id = app_id
                asset.app_desc = None

                # Notify should still work
                assert (
                    obj.notify(
                        body=self.body,
                        title=self.title,
                        notify_type=notify_type,
                    )
                    == notify_response
                )

                # App Desc only
                asset.app_id = None
                asset.app_desc = app_desc

                if force_debug:
                    # Enable access to areas otherwise locked away by the log
                    # level
                    original_is_enabled_for = obj.logger.isEnabledFor
                    original_debug = obj.logger.debug
                    try:
                        # Force code paths guarded by isEnabledFor(DEBUG)
                        obj.logger.isEnabledFor = mock.Mock(return_value=True)

                        # Prevent actual logging emission (avoids pytest
                        # capture closed stream)
                        obj.logger.debug = mock.Mock()

                        assert (
                            obj.notify(
                                body=self.body,
                                title=self.title,
                                notify_type=notify_type,
                            )
                            == notify_response
                        )

                    finally:
                        # Restore
                        obj.logger.isEnabledFor = original_is_enabled_for
                        obj.logger.debug = original_debug
                else:
                    assert (
                        obj.notify(
                            body=self.body,
                            title=self.title,
                            notify_type=notify_type,
                        )
                        == notify_response
                    )

                # Restore
                asset.app_id = app_id
                asset.app_desc = app_desc

                if check_attachments:
                    # Test single attachment support; even if the service
                    # doesn't support attachments, it should still
                    # gracefully ignore the data
                    attach = os.path.join(
                        self.__test_var_dir, "apprise-test.gif"
                    )
                    assert (
                        obj.notify(
                            body=self.body,
                            title=self.title,
                            notify_type=notify_type,
                            attach=attach,
                        )
                        == attach_response
                    )

                    # Same results should apply to a list of attachments
                    attach = AppriseAttachment(
                        (
                            os.path.join(
                                self.__test_var_dir, "apprise-test.gif"
                            ),
                            os.path.join(
                                self.__test_var_dir, "apprise-test.png"
                            ),
                            os.path.join(
                                self.__test_var_dir, "apprise-test.jpeg"
                            ),
                        )
                    )

                    assert (
                        obj.notify(
                            body=self.body,
                            title=self.title,
                            notify_type=notify_type,
                            attach=attach,
                        )
                        == attach_response
                    )

                    if obj.attachment_support:
                        #
                        # Services that support attachments should support
                        # sending a attachment (or more) without a body or
                        # title specified:
                        #
                        assert (
                            obj.notify(
                                body=None,
                                title=None,
                                notify_type=notify_type,
                                attach=attach,
                            )
                            == attach_response
                        )

                        # Turn off attachment support on the notifications
                        # that support it so we can test that any logic we
                        # have ot test against this flag is ran
                        obj.attachment_support = False

                        #
                        # Notifications should still transmit as normal if
                        # Attachment support is flipped off
                        #
                        assert (
                            obj.notify(
                                body=self.body,
                                title=self.title,
                                notify_type=notify_type,
                                attach=attach,
                            )
                            == notify_response
                        )

                        #
                        # We should not be able to send a message without a
                        # body or title in this circumstance
                        #
                        assert (
                            obj.notify(
                                body=None,
                                title=None,
                                notify_type=notify_type,
                                attach=attach,
                            )
                            is False
                        )

                        # Toggle Back
                        obj.attachment_support = True

                    else:  # No Attachment support
                        #
                        # We should not be able to send a message without a
                        # body or title in this circumstance
                        #
                        assert (
                            obj.notify(
                                body=None,
                                title=None,
                                notify_type=notify_type,
                                attach=attach,
                            )
                            is False
                        )
            else:
                for exception in self.req_exceptions:
                    mock_post.side_effect = exception
                    mock_head.side_effect = exception
                    mock_del.side_effect = exception
                    mock_put.side_effect = exception
                    mock_get.side_effect = exception
                    mock_patch.side_effect = exception
                    mock_request.side_effect = exception

                    try:
                        assert (
                            obj.notify(
                                body=self.body,
                                title=self.title,
                                notify_type=notify_type,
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
            try:
                if not isinstance(e, response):
                    raise e

            except TypeError:
                raise e  # noqa: B904 - intentional re-raising in test helper

        #
        # Do the test again but without a title defined
        #
        try:
            if test_requests_exceptions is False:
                # check that we're as expected
                assert (
                    obj.notify(body="body", notify_type=notify_type)
                    == notify_response
                )

            else:
                for exception in self.req_exceptions:
                    mock_post.side_effect = exception
                    mock_del.side_effect = exception
                    mock_put.side_effect = exception
                    mock_head.side_effect = exception
                    mock_get.side_effect = exception
                    mock_patch.side_effect = exception
                    mock_request.side_effect = exception

                    try:
                        assert (
                            obj.notify(body=self.body, notify_type=notify_type)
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
                raise e

        return True
