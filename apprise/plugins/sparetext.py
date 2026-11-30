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

# Sparetext sends each text from your own Android phone or iPhone, from
# your own number, so the people you notify see a number they know and can
# reply to.
#     https://sparetext.dev
#
#  1. Sign up at https://sparetext.dev, install the Sparetext app on your
#     phone (https://sparetext.dev/download) and pair it with your account.
#  2. Open API keys in the dashboard and choose New API key.  The key
#     starts with spt_live_.
#
#  Your Apprise URL should be assembled as:
#     sparetext://{apikey}/{to_phone}
#     sparetext://{apikey}/{to_phone1}/{to_phone2}/{to_phoneN}
#
#  These always reach sparetext.dev over https, whether written as
#  sparetext:// or sparetexts://.
#
#  To send through a Sparetext server of your own (such as a local or
#  staging server), write its host first, followed by the API Key:
#     sparetext://{host}/{apikey}/{to_phone}
#     sparetexts://{user}:{pass}@{host}:{port}/{apikey}/{to_phone}
#
#  sparetext:// talks http to that server and sparetexts:// talks https.
#  A user and password, when given, are sent to it as HTTP Basic auth
#  (for a server behind a reverse proxy that asks for one).
#
#  Apprise works out which of the two is meant from the URL.  When it
#  guesses wrong, ?mode=cloud or ?mode=private says which.
#
#  Write each phone number with its country code (+12025550123).  A number
#  written without one is read in the country set on your Sparetext
#  account.
#
#  When more than one phone is paired with your account, ?device= picks the
#  one that sends.  Its Device ID is the "id" that the API lists for it:
#     curl -H "x-api-key: {apikey}" https://sparetext.dev/api/v1/devices
#
#  Up to 100 phone numbers go in one request; ?batch=no sends one request
#  per phone number instead.
#
#  JPEG, PNG and GIF attachments are sent as pictures (MMS), however many
#  there are.  Sparetext fits 3 in one text, so more are spread over
#  follow-up texts.
#
# Resources:
# - https://sparetext.dev/docs

from __future__ import annotations

from json import dumps, loads
import re
from typing import Any, Optional, Union
from uuid import uuid4

import requests

from ..attachment.base import AttachBase
from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import (
    is_hostname,
    is_phone_no,
    parse_bool,
    parse_phone_no,
    validate_regex,
)
from .base import NotifyBase


class SparetextMode:
    """Tracks the Sparetext server a URL sends through."""

    # The hosted Sparetext service at sparetext.dev
    CLOUD = "cloud"

    # A Sparetext server of your own, such as a local or staging server
    PRIVATE = "private"


# Define our Sparetext Modes
SPARETEXT_MODES = (
    SparetextMode.CLOUD,
    SparetextMode.PRIVATE,
)

# Extend HTTP Error Messages; Sparetext's own explanation is shown instead
# whenever it gives one
SPARETEXT_HTTP_ERROR_MAP = {
    400: "Bad Request - Check the phone numbers, the message and pictures.",
    401: "Unauthorized - The API Key is missing or revoked.",
    402: "Payment Required - Your plan's texts for the month are used up.",
    403: "Forbidden - Your Sparetext number is suspended.",
    409: "Conflict - No phone can send this text, or all opted out.",
    413: "Payload Too Large - A picture is over 5 MB.",
}

# A phone number written with its leading + (international format)
IS_INTERNATIONAL = re.compile(r"^[\s(]*\+")

# Sparetext API Keys start with spt_ (spt_live_, or spt_test_ on staging).
# Only used to guess the mode; any key the API Key check allows is sent.
IS_SPARETEXT_APIKEY = re.compile(r"^spt_[a-z0-9]+_", re.I)

# The hosted Sparetext service, written out as the host
IS_SPARETEXT_HOST = re.compile(r"^(www\.)?sparetext\.dev\.?$", re.I)

# The kinds of pictures Sparetext can send
SPARETEXT_MEDIA_TYPES = ("image/gif", "image/jpeg", "image/png")


class NotifySparetext(NotifyBase):
    """A wrapper for Sparetext Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Sparetext"

    # The services URL
    service_url = "https://sparetext.dev"

    # The insecure protocol; only a private server is ever reached over
    # http with it, sparetext.dev is always reached over https
    protocol = "sparetext"

    # The secure protocol
    secure_protocol = "sparetexts"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/sparetext/"

    # The hosted Sparetext service (cloud mode)
    cloud_url = "https://sparetext.dev"

    # Where the API lives on every Sparetext server.  Sparetext uses the
    # http protocol with JSON requests, posted to {api_path}/messages.
    # Pictures are uploaded to {api_path}/media before they are sent.
    api_path = "/api/v1"

    # Pictures can be sent (MMS)
    attachment_support = True

    # Sparetext takes up to 100 phone numbers in one request
    default_batch_size = 100

    # Sparetext takes up to 3 pictures in one text
    media_per_text = 3

    # The largest picture Sparetext takes (5 MB)
    media_max_size_bytes = 5242880

    # The maximum length of the body; Sparetext accepts up to 1600
    # characters in one text
    body_maxlen = 1600

    # A title can not be used for SMS Messages.  Setting this to zero will
    # cause any title (if defined) to get placed into the message body.
    title_maxlen = 0

    # Define object templates
    templates = (
        # Cloud mode (the default) sends through sparetext.dev
        "{schema}://{apikey}/{targets}",
        # Private mode (?mode=private) sends through a server of your own
        "{schema}://{host}/{apikey}/{targets}",
        "{schema}://{host}:{port}/{apikey}/{targets}",
        "{schema}://{user}@{host}/{apikey}/{targets}",
        "{schema}://{user}@{host}:{port}/{apikey}/{targets}",
        "{schema}://{user}:{password}@{host}/{apikey}/{targets}",
        "{schema}://{user}:{password}@{host}:{port}/{apikey}/{targets}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "host": {
                "name": _("Hostname"),
                "type": "string",
            },
            "port": {
                "name": _("Port"),
                "type": "int",
                "min": 1,
                "max": 65535,
            },
            "user": {
                "name": _("Username"),
                "type": "string",
            },
            "password": {
                "name": _("Password"),
                "type": "string",
                "private": True,
            },
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[a-z0-9_-]+$", "i"),
            },
            "target_phone": {
                "name": _("Target Phone No"),
                "type": "string",
                "prefix": "+",
                "regex": (r"^[0-9\s)(+-]+$", "i"),
                "map_to": "targets",
            },
            "targets": {
                "name": _("Targets"),
                "type": "list:string",
                "required": True,
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "key": {
                "alias_of": "apikey",
            },
            "to": {
                "alias_of": "targets",
            },
            "mode": {
                "name": _("Mode"),
                "type": "choice:string",
                "values": SPARETEXT_MODES,
                "default": SparetextMode.CLOUD,
            },
            "device": {
                "name": _("Device ID"),
                "type": "string",
                "regex": (r"^[a-z0-9_-]+$", "i"),
            },
            "batch": {
                "name": _("Batch Mode"),
                "type": "bool",
                "default": True,
            },
        },
    )

    def __init__(
        self,
        apikey: Optional[str] = None,
        targets: Optional[Any] = None,
        device: Optional[str] = None,
        batch: Optional[bool] = None,
        mode: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Sparetext Object."""
        super().__init__(**kwargs)

        # The Sparetext server we send through
        if isinstance(mode, str) and mode.strip():
            # Asked for by name
            self.mode = mode.strip().lower()

        elif self.host:
            # A host of our own was given, so it is a server of our own
            self.mode = SparetextMode.PRIVATE

        else:
            # sparetext.dev
            self.mode = self.template_args["mode"]["default"]

        if self.mode not in SPARETEXT_MODES:
            msg = f"An invalid Sparetext Mode ({mode}) was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        if self.mode == SparetextMode.PRIVATE and not (
            self.host and is_hostname(self.host)
        ):
            # A server of our own can not be reached without its address
            msg = "A private Sparetext server requires a valid host."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Our API Key
        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            msg = f"An invalid Sparetext API Key ({apikey}) was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The phone that sends; Sparetext uses your default phone when it is
        # not given, and so it does when the value is blank
        self.device = None
        if device and str(device).strip():
            self.device = validate_regex(
                device, *self.template_args["device"]["regex"]
            )
            if not self.device:
                msg = (
                    f"An invalid Sparetext Device ID ({device}) was specified."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # Send up to 100 phone numbers in one request, or one at a time
        self.batch = (
            self.template_args["batch"]["default"]
            if batch is None
            else parse_bool(batch, self.template_args["batch"]["default"])
        )

        # The phone numbers we will notify, as Sparetext reads them: with a
        # leading + when written with their country code
        self.targets = []

        # Anything we could not make sense of; kept for url()
        self.invalid_targets = []

        for target in parse_phone_no(targets):
            # Parse each phone number we found
            result = is_phone_no(target)
            if not result:
                self.logger.warning(
                    "Dropped invalid Sparetext phone # (%s) specified.",
                    target,
                )
                self.invalid_targets.append(target)
                continue

            # A number without its + is left for Sparetext to read in the
            # country set on the account, so it never reaches a stranger
            # with the same digits in another country
            self.targets.append(
                ("+" if IS_INTERNATIONAL.match(target) else "")
                + result["full"]
            )

        return

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        attach: Optional[Any] = None,
        **kwargs: Any,
    ) -> bool:
        """Perform Sparetext Notification."""

        if not self.targets:
            # We have nothing to notify
            self.logger.warning("There are no Sparetext targets to notify.")
            return False

        # The Sparetext ids of the pictures this notification carries
        media = []

        if attach and self.attachment_support:
            for position, attachment in enumerate(attach):
                # Upload each picture once; every text below refers to it
                media_id = self._upload(attachment, position)
                if media_id is False:
                    # The notification can not go out as it was asked for
                    return False

                if media_id:
                    media.append(media_id)

        if not (body or media):
            # Every attachment was ignored and there is no message left
            self.logger.warning(
                "There is no message or picture to send with Sparetext."
            )
            return False

        # Every picture is sent.  Sparetext fits 3 in one text, so they go
        # out in groups of 3, and only the first text carries the message.
        texts = [
            media[index : index + self.media_per_text]
            for index in range(0, len(media), self.media_per_text)
        ] or [[]]

        # error tracking (used for function return)
        has_error = False

        # Send in batches if identified to do so
        batch_size = self.default_batch_size if self.batch else 1

        for index in range(0, len(self.targets), batch_size):
            # The phone numbers in this request
            batch = self.targets[index : index + batch_size]

            for no, pictures in enumerate(texts):
                # Skip a text that this batch already accepted so a retry
                # does not deliver it twice.
                key = (tuple(batch), no)
                if self.is_delivered(key):
                    continue

                # Prepare our payload; only the first text carries the
                # message
                payload = {
                    "to": batch,
                    "text": "" if no else body,
                }

                if pictures:
                    payload["media"] = pictures

                if self.device:
                    payload["deviceId"] = self.device

                # Sparetext honours an Idempotency-Key header.  The key is
                # kept across retries of this notification, so if a
                # response is lost after the text was accepted, the retry
                # does not send it a second time.
                idempotency_key = self.recall(("idempotency", key))
                if idempotency_key is None:
                    idempotency_key = str(uuid4())
                    self.remember(("idempotency", key), idempotency_key)

                # Some Debug Logging
                self.logger.debug("Sparetext Payload: %s", payload)

                okay, content = self._send(
                    f"{self.api_url}/messages",
                    dumps(payload),
                    "application/json",
                    "notification to {}".format(", ".join(batch)),
                    idempotency_key=idempotency_key,
                )

                if not okay:
                    # Mark our failure; the pictures that follow are left
                    # for a retry so they never arrive without the message
                    has_error = True
                    break

                # A successful response (202) looks like:
                # {"batchId": "b_...", "messages": [{...}, ...],
                #  "estimatedCompletionAt": "2026-11-25T12:00:00.000Z",
                #  "skipped": [{"to": "+12025550123",
                #               "reason": "opted_out", ...}]}
                #
                # Sparetext never texts a number on the account's opt-out
                # list (it replied STOP, or was added by hand).  The others
                # in the request still get the text, so this is not
                # counted as a failure.  When every number in a request
                # opted out, Sparetext refuses it (409) instead.
                skipped = content.get("skipped")
                for entry in skipped if isinstance(skipped, list) else []:
                    if isinstance(entry, dict) and entry.get("to"):
                        self.logger.warning(
                            "Sparetext did not text %s: %s.",
                            entry["to"],
                            "it is on your opt-out list"
                            if entry.get("reason") == "opted_out"
                            else entry.get("reason") or "skipped",
                        )

                self.logger.info(
                    "Sent Sparetext notification to %s.", ", ".join(batch)
                )

                # Delivered; a retry can safely skip this text.
                self.mark_delivered(key)

        return not has_error

    def _upload(
        self, attachment: AttachBase, position: int
    ) -> Union[str, bool, None]:
        """Upload the picture at ``position`` and return its id, ``None`` if
        it was ignored or ``False`` on failure."""

        # Verify we can access the attachment before opening it
        if not attachment:
            self.logger.warning(
                "Could not access Sparetext attachment %s.",
                attachment.url(privacy=True),
            )
            return False

        # Sparetext only sends JPEG, PNG and GIF pictures
        mimetype = attachment.mimetype.lower()
        if mimetype not in SPARETEXT_MEDIA_TYPES:
            self.logger.warning(
                "Ignoring unsupported Sparetext attachment %s.",
                attachment.url(privacy=True),
            )
            return None

        # Sparetext takes pictures of up to 5 MB.  Checking first saves
        # sending a large file only to have it refused.
        file_size = len(attachment)
        if not (0 < file_size <= self.media_max_size_bytes):
            self.logger.warning(
                "Sparetext can not send an attachment of %d bytes (empty, "
                "or over 5 MB): %s",
                file_size,
                attachment.url(privacy=True),
            )
            return False

        # Look up the name before the file is opened.  With caching turned
        # off, each lookup fetches the attachment again, which would close
        # a handle that is already open.
        name = attachment.name or "attachment"

        # A retry finds the picture by its place among the attachments.
        # Its path can change each time an uncached file is fetched again,
        # and a new upload would change the text that the retry resends.
        media_key = ("media", position)

        # Reuse the picture an earlier attempt already uploaded
        media_id = self.recall(media_key)
        if media_id:
            return media_id

        self.logger.debug(
            "Uploading Sparetext attachment %s.",
            attachment.url(privacy=True),
        )

        try:
            # Sparetext takes the picture's bytes as they are, with its
            # type in the Content-Type header.  The handle is closed
            # whether the upload worked or not.
            with attachment.open() as handle:
                okay, content = self._send(
                    f"{self.api_url}/media",
                    handle,
                    mimetype,
                    f"attachment {name}",
                )

        except OSError as e:
            self.logger.warning(
                "An I/O error occurred while reading %s.",
                name,
            )
            self.logger.debug("I/O Exception: %s", str(e))
            return False

        if not okay:
            # The reason was already logged
            return False

        # A successful response (201) looks like:
        # {"media": {"id": "...", "contentType": "image/png",
        #            "size": 1024, "expiresAt": "..."}}
        media = content.get("media")
        media_id = media.get("id") if isinstance(media, dict) else None
        if not media_id:
            self.logger.warning(
                "Sparetext did not return an id for attachment %s.",
                name,
            )
            return False

        # Keep it so a retry of this notification does not upload it again
        self.remember(media_key, media_id)
        return media_id

    def _send(
        self,
        url: str,
        data: Any,
        content_type: str,
        name: str,
        idempotency_key: Optional[str] = None,
    ) -> tuple[bool, dict[str, Any]]:
        """POST ``data`` to Sparetext ``url`` and return whether it was
        accepted, with the answer it gave."""

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Content-Type": content_type,
            "x-api-key": self.apikey,
        }

        if idempotency_key:
            # Sparetext answers a repeated key with its first result
            headers["Idempotency-Key"] = idempotency_key

        # Some Debug Logging
        self.logger.debug(
            "Sparetext POST URL: %s (cert_verify=%r)",
            url,
            self.verify_certificate,
        )

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = requests.post(
                url,
                data=data,
                headers=headers,
                # A user and password only ever go to a server of our own,
                # never to sparetext.dev
                auth=(
                    self.request_auth
                    if self.mode == SparetextMode.PRIVATE
                    else None
                ),
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            try:
                content = loads(r.content)

            except (AttributeError, TypeError, ValueError):
                # The response was not JSON; rely on the status code
                content = {}

            if not isinstance(content, dict):
                # Any other JSON tells us nothing we can use
                content = {}

            # Sparetext answers 202 for a text and 201 for a picture.  It
            # never answers 200, so a 200 usually means a proxy in front of
            # a private server answered instead (such as its sign-in page).
            if r.status_code not in (
                requests.codes.created,
                requests.codes.accepted,
            ):
                # We had a problem
                status_str = NotifySparetext.http_response_code_lookup(
                    r.status_code, SPARETEXT_HTTP_ERROR_MAP
                )

                # An error response looks like:
                # {"error": {"code": "unauthorized",
                #            "message": "Sign in or send an API key."}}
                #
                # Sparetext explains each refusal in a sentence; it says
                # more than the status code does
                error = content.get("error")
                if isinstance(error, dict) and error.get("message"):
                    status_str = str(error["message"]).rstrip(".")

                self.logger.warning(
                    "Failed to send Sparetext %s: %s%serror=%s.",
                    name,
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return (False, content)

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending Sparetext %s.", name
            )
            self.logger.debug("Socket Exception: %s", str(e))
            return (False, {})

        # We were successful
        return (True, content)

    @property
    def api_url(self) -> str:
        """Return the address of the Sparetext API this URL sends through."""
        if self.mode == SparetextMode.CLOUD:
            # sparetext.dev is always reached over https
            return f"{self.cloud_url}{self.api_path}"

        # A server of our own; sparetexts:// uses https, sparetext:// http
        return "{schema}://{host}{port}{path}".format(
            schema="https" if self.secure else "http",
            host=self.host,
            port=f":{self.port}" if self.port else "",
            path=self.api_path,
        )

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        if self.mode == SparetextMode.CLOUD:
            # Both schemas reach sparetext.dev the same way, so the API Key
            # and the phone that sends identify the sender
            return (self.protocol, self.mode, self.apikey, self.device)

        # A server of our own is told apart by how it is reached too
        return (
            self.secure_protocol if self.secure else self.protocol,
            self.mode,
            self.host,
            self.port if self.port else (443 if self.secure else 80),
            self.user,
            self.password,
            self.apikey,
            self.device,
        )

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Our URL parameters
        params = {
            "batch": "yes" if self.batch else "no",
        }

        if self.mode == SparetextMode.PRIVATE:
            # Cloud is the default, so only a server of our own is written
            params["mode"] = self.mode

        if self.device:
            params["device"] = self.device

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        # Our API Key, then every phone number we were given
        path = "{apikey}/{targets}".format(
            apikey=self.pprint(self.apikey, privacy, safe=""),
            targets="/".join(
                [
                    NotifySparetext.quote(x, safe="+")
                    for x in self.targets + self.invalid_targets
                ]
            ),
        )

        if self.mode == SparetextMode.CLOUD:
            # sparetext.dev needs no host of its own in the URL
            return "{schema}://{path}?{params}".format(
                schema=self.protocol,
                path=path,
                params=NotifySparetext.urlencode(params),
            )

        return "{schema}://{auth}{host}{port}/{path}?{params}".format(
            schema=self.secure_protocol if self.secure else self.protocol,
            auth=self.url_auth(privacy),
            host=self.host,
            port=f":{self.port}" if self.port else "",
            path=path,
            params=NotifySparetext.urlencode(params),
        )

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""

        # Each request counts once; always return 1 at least
        batch_size = self.default_batch_size if self.batch else 1
        return max(1, -(-len(self.targets) // batch_size))

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Our phone numbers are in the path
        results["targets"] = NotifySparetext.split_path(results["fullpath"])

        # Allow the API Key to be given as ?key= instead
        key = (
            NotifySparetext.unquote(results["qsd"]["key"])
            if "key" in results["qsd"] and len(results["qsd"]["key"])
            else None
        )

        # The host as written (an API Key, a phone number or a server)
        host = NotifySparetext.unquote(results["host"] or "")

        # sparetext.dev itself may be written out as the host
        official = bool(IS_SPARETEXT_HOST.match(host))

        # The Sparetext server we send through
        if "mode" in results["qsd"] and results["qsd"]["mode"]:
            # Asked for by name, so no guessing is done
            results["mode"] = NotifySparetext.unquote(
                results["qsd"]["mode"].strip().lower()
            )

        elif official or IS_SPARETEXT_APIKEY.match(host):
            # sparetext.dev, or our API Key in the host
            results["mode"] = SparetextMode.CLOUD

        elif results["user"] or results["password"] or results["port"]:
            # sparetext.dev never needs a login or a port, so this is a
            # server of our own
            results["mode"] = SparetextMode.PRIVATE

        elif (
            is_hostname(host)
            and not is_phone_no(host)
            and (
                # ?key= gave our API Key, so the host is a server
                key
                # An API Key never holds a dot, so this host is a server
                or not validate_regex(
                    host, *NotifySparetext.template_tokens["apikey"]["regex"]
                )
                # A host name followed by our API Key
                or (
                    results["targets"]
                    and IS_SPARETEXT_APIKEY.match(results["targets"][0])
                )
            )
        ):
            # A server of our own
            results["mode"] = SparetextMode.PRIVATE

        else:
            # Anything else is our API Key (or a phone number) on
            # sparetext.dev
            results["mode"] = SparetextMode.CLOUD

        if results["mode"] == SparetextMode.PRIVATE:
            # The host is our own server, and the API Key leads the path
            # unless ?key= gave it
            if key:
                results["apikey"] = key

            elif results["targets"]:
                results["apikey"] = results["targets"].pop(0)

        else:
            if key:
                # The host is then a phone number to notify too, unless it
                # is sparetext.dev itself
                results["apikey"] = key
                results["targets"] = [
                    *NotifySparetext.parse_phone_no("" if official else host),
                    *results["targets"],
                ]

            elif not official:
                # The host is our API Key
                results["apikey"] = host

            elif results["targets"]:
                # sparetext.dev was written out, so the API Key leads the
                # path
                results["apikey"] = results["targets"].pop(0)

            # Cloud mode always sends through sparetext.dev, so there is no
            # host of our own; reporting one would read the API Key twice
            results["host"] = None

        # Support the 'to' variable so that we can support targets this way too
        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifySparetext.parse_phone_no(
                results["qsd"]["to"]
            )

        # The phone (device) that sends
        if "device" in results["qsd"] and len(results["qsd"]["device"]):
            results["device"] = NotifySparetext.unquote(
                results["qsd"]["device"]
            )

        # One request for up to 100 phone numbers, or one each; a value
        # we can not read keeps the default
        default_batch = NotifySparetext.template_args["batch"]["default"]
        results["batch"] = parse_bool(
            results["qsd"].get("batch", default_batch), default_batch
        )

        return results
