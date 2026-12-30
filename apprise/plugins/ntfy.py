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

# Great sources
# - https://github.com/matrix-org/matrix-python-sdk
# - https://github.com/matrix-org/synapse/blob/master/docs/reverse_proxy.rst
#
# Examples:
#   ntfys://my-topic
#   ntfy://ntfy.local.domain/my-topic
#   ntfys://ntfy.local.domain:8080/my-topic
#   ntfy://ntfy.local.domain/?priority=max
from base64 import b64encode
from json import dumps, loads
from os.path import basename
import re
from urllib.parse import quote

import requests

from ..common import NotifyFormat, NotifyImageSize, NotifyType, OverflowMode
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import (
    URL_ENCODED_PATH_SAFE_CHARS,
    is_hostname,
    parse_bool,
    parse_list,
    validate_regex,
)
from ..utils.urlfilter import INVALID_PERCENT_ESCAPE
from .base import NotifyBase


class NtfyMode:
    """Define ntfy Notification Modes."""

    # App posts upstream to the developer API on ntfy's website
    CLOUD = "cloud"

    # Running a dedicated private ntfy Server
    PRIVATE = "private"


NTFY_MODES = (
    NtfyMode.CLOUD,
    NtfyMode.PRIVATE,
)

# A Simple regular expression used to auto detect Auth mode if it isn't
# otherwise specified:
NTFY_AUTH_DETECT_RE = re.compile(r"tk_[^ \t]+", re.IGNORECASE)

# Finds text already encoded for a header, such as =?UTF-8?B?w6k=?=
# See https://www.rfc-editor.org/rfc/rfc2047#section-2
#
# Only the character sets ntfy can read are listed. It gives up on the whole
# header when it finds another one, so those are treated as plain text.
NTFY_ENCODED_RE = re.compile(
    r"(=\?(?:utf-8|iso-8859-1|us-ascii)\?[BQ]\?[!->@-~]*\?=)", re.IGNORECASE
)


class NtfyAuth:
    """Define ntfy Authentication Modes."""

    # Basic auth (user and password provided)
    BASIC = "basic"

    # Auth Token based
    TOKEN = "token"


NTFY_AUTH = (
    NtfyAuth.BASIC,
    NtfyAuth.TOKEN,
)


class NtfyPriority:
    """Ntfy Priority Definitions."""

    MAX = "max"
    HIGH = "high"
    NORMAL = "default"
    LOW = "low"
    MIN = "min"


NTFY_PRIORITIES = (
    NtfyPriority.MAX,
    NtfyPriority.HIGH,
    NtfyPriority.NORMAL,
    NtfyPriority.LOW,
    NtfyPriority.MIN,
)

NTFY_PRIORITY_MAP = {
    # Maps against string 'low' but maps to Moderate to avoid
    # conflicting with actual ntfy mappings
    "l": NtfyPriority.LOW,
    # Maps against string 'moderate'
    "mo": NtfyPriority.LOW,
    # Maps against string 'normal'
    "n": NtfyPriority.NORMAL,
    # Maps against string 'high'
    "h": NtfyPriority.HIGH,
    # Maps against string 'emergency'
    "e": NtfyPriority.MAX,
    # Entries to additionally support (so more like Ntfy's API)
    # Maps against string 'min'
    "mi": NtfyPriority.MIN,
    # Maps against string 'max'
    "ma": NtfyPriority.MAX,
    # Maps against string 'default'
    "d": NtfyPriority.NORMAL,
    # support 1-5 values as well
    "1": NtfyPriority.MIN,
    # Maps against string 'moderate'
    "2": NtfyPriority.LOW,
    # Maps against string 'normal'
    "3": NtfyPriority.NORMAL,
    # Maps against string 'high'
    "4": NtfyPriority.HIGH,
    # Maps against string 'emergency'
    "5": NtfyPriority.MAX,
}


class NotifyNtfy(NotifyBase):
    """A wrapper for ntfy Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "ntfy"

    # The services URL
    service_url = "https://ntfy.sh/"

    # Insecure protocol (for those self hosted requests)
    protocol = "ntfy"

    # The default protocol
    secure_protocol = "ntfys"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/ntfy/"

    # Default upstream/cloud host if none is defined
    cloud_notify_url = "https://ntfy.sh"

    # Support attachments
    attachment_support = True

    # Maximum title length; ntfy refuses a longer one
    title_maxlen = 1024

    # Maximum body length; ntfy turns a longer message into an attachment, or
    # refuses it when the server does not accept attachments
    # See: https://docs.ntfy.sh/config/#message-limits
    #
    # The documented limit is 4096, but ntfy servers older than v2.39.0 treat
    # a message of exactly 4096 as too long, so we stay one below it
    body_maxlen = 4095

    # ntfy counts the title and message in bytes
    maxlen_in_bytes = True

    # Send a longer message as a file by default, so it is not refused
    overflow_mode = OverflowMode.ATTACH

    # Allows the user to specify the NotifyImageSize object
    image_size = NotifyImageSize.XY_256

    # Message time to live (if remote client isn't around to receive it)
    time_to_live = 2419200

    # if our hostname matches the following we automatically enforce
    # cloud mode
    __auto_cloud_host = re.compile(r"ntfy\.sh", re.IGNORECASE)

    # Define object templates
    templates = (
        "{schema}://{topic}",
        "{schema}://{host}/{targets}",
        "{schema}://{host}:{port}/{targets}",
        "{schema}://{user}@{host}/{targets}",
        "{schema}://{user}@{host}:{port}/{targets}",
        "{schema}://{user}:{password}@{host}/{targets}",
        "{schema}://{user}:{password}@{host}:{port}/{targets}",
        "{schema}://{token}@{host}/{targets}",
        "{schema}://{token}@{host}:{port}/{targets}",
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
            "token": {
                "name": _("Token"),
                "type": "string",
                "private": True,
            },
            "topic": {
                "name": _("Topic"),
                "type": "string",
                "map_to": "targets",
                "regex": (r"^[a-z0-9_-]{1,64}$", "i"),
            },
            "targets": {
                "name": _("Topics"),
                "type": "list:string",
                "required": True,
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "attach": {
                "name": _("Attach"),
                "type": "string",
            },
            "image": {
                "name": _("Include Image"),
                "type": "bool",
                "default": True,
                "map_to": "include_image",
            },
            "avatar_url": {
                "name": _("Avatar URL"),
                "type": "string",
            },
            "filename": {
                "name": _("Attach Filename"),
                "type": "string",
            },
            "click": {
                "name": _("Click"),
                "type": "string",
            },
            "delay": {
                "name": _("Delay"),
                "type": "string",
            },
            "email": {
                "name": _("Email"),
                "type": "string",
            },
            "priority": {
                "name": _("Priority"),
                "type": "choice:string",
                "values": NTFY_PRIORITIES,
                "default": NtfyPriority.NORMAL,
            },
            "xtags": {
                "name": _("Tags"),
                "type": "string",
            },
            "actions": {
                "name": _("Actions"),
                "type": "string",
            },
            "mode": {
                "name": _("Mode"),
                "type": "choice:string",
                "values": NTFY_MODES,
                "default": NtfyMode.PRIVATE,
            },
            "token": {
                "alias_of": "token",
            },
            "auth": {
                "name": _("Authentication Type"),
                "type": "choice:string",
                "values": NTFY_AUTH,
                "default": NtfyAuth.BASIC,
            },
            "to": {
                "alias_of": "targets",
            },
        },
    )

    def __init__(
        self,
        targets=None,
        attach=None,
        filename=None,
        click=None,
        delay=None,
        email=None,
        priority=None,
        xtags=None,
        actions=None,
        mode=None,
        include_image=True,
        avatar_url=None,
        auth=None,
        token=None,
        **kwargs,
    ):
        """Initialize ntfy Object."""
        super().__init__(**kwargs)

        # Infer the mode from whether a private host was supplied.
        if isinstance(mode, str):
            self.mode = mode.strip().lower()

        elif self.host:
            self.mode = self.template_args["mode"]["default"]

        else:
            self.mode = NtfyMode.CLOUD

        if self.mode not in NTFY_MODES:
            msg = f"An invalid ntfy Mode ({mode}) was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        if self.mode == NtfyMode.PRIVATE and not self.host:
            # A self-hosted server can't be reached without its address.
            # Its URL would otherwise read the first topic as the server
            msg = "A self-hosted (private) ntfy server requires a host."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Show image associated with notification
        self.include_image = include_image

        # Prepare our authentication type
        self.auth = (
            auth.strip().lower()
            if isinstance(auth, str)
            else self.template_args["auth"]["default"]
        )

        if self.auth not in NTFY_AUTH:
            msg = (
                f"An invalid ntfy Authentication type ({auth}) was specified."
            )
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Attach a file (URL supported)
        self.attach = attach

        # Our filename (if defined)
        self.filename = filename

        # A clickthrough option for notifications
        self.click = click if isinstance(click, str) else None

        # Time delay for notifications (various string formats)
        self.delay = delay

        # An email to forward notifications to
        self.email = email

        # Save our token
        self.token = token

        # The Priority of the message
        self.priority = (
            NotifyNtfy.template_args["priority"]["default"]
            if not priority
            else next(
                (
                    v
                    for k, v in NTFY_PRIORITY_MAP.items()
                    if str(priority).lower().startswith(k)
                ),
                NotifyNtfy.template_args["priority"]["default"],
            )
        )

        # Any optional tags to attach to the notification
        self.__tags = parse_list(xtags)

        # Action buttons
        self.__actions = actions

        # Avatar URL
        # This allows a user to provide an over-ride to the otherwise
        # dynamically generated avatar url images
        self.avatar_url = avatar_url

        # Build list of topics
        topics = parse_list(targets)
        self.topics = []
        for topic_ in topics:
            topic = validate_regex(
                topic_, *self.template_tokens["topic"]["regex"]
            )
            if not topic:
                self.logger.warning(
                    f"A specified ntfy topic ({topic_}) is invalid and will be"
                    " ignored"
                )
                continue
            self.topics.append(topic)
        return

    def send(
        self,
        body,
        title="",
        notify_type=NotifyType.INFO,
        attach=None,
        **kwargs,
    ):
        """Perform ntfy Notification."""

        # error tracking (used for function return)
        has_error = False

        if not len(self.topics):
            # We have nothing to notify; we're done
            self.logger.warning("There are no ntfy topics to notify")
            return False

        # Acquire image_url
        image_url = self.image_url(notify_type)

        if self.include_image and (image_url or self.avatar_url):
            image_url = self.avatar_url if self.avatar_url else image_url
        else:
            image_url = None

        # A split message carries the attach= URL on its first piece only, the
        # same as any other attachment
        link = bool(self.attach) and not kwargs.get("index")

        # Create a copy of the topics
        topics = list(self.topics)
        while len(topics) > 0:
            # Retrieve our topic
            topic = topics.pop()

            # Skip a topic that already accepted this message so
            # a retry does not deliver it twice.
            if self.is_delivered(topic):
                continue

            if attach and self.attachment_support:
                # Tracks whether every attachment made it out
                attach_ok = True

                # We need to upload our payload first so that we can source it
                # in remaining messages
                for no, attachment in enumerate(attach):
                    # Skip an attachment that already went out so a retry
                    # does not deliver it twice.
                    attachment_key = ("attachment", topic, no)
                    if self.is_delivered(attachment_key):
                        continue

                    # First message only includes the text (if defined)
                    body_ = body if not no and body else None
                    title_ = title if not no and title else None

                    # Perform some simple error checking
                    if not attachment:
                        # We could not access the attachment
                        self.logger.error(
                            "Could not access attachment"
                            f" {attachment.url(privacy=True)}."
                        )
                        has_error = True
                        attach_ok = False
                        break

                    self.logger.debug(
                        "Preparing ntfy attachment"
                        f" {attachment.url(privacy=True)}"
                    )

                    okay, _response = self._send(
                        topic,
                        body=body_,
                        title=title_,
                        image_url=image_url,
                        attach=attachment,
                    )
                    if not okay:
                        # Leave remaining attachments for a retry and
                        # continue to any other topics
                        has_error = True
                        attach_ok = False
                        break

                    # Delivered; a retry can safely skip this attachment.
                    self.mark_delivered(attachment_key)

                if not attach_ok:
                    # Leave this topic unmarked so a retry tries again
                    continue

                if link:
                    # ntfy accepts one attachment per message, so the attach=
                    # URL is sent in a message of its own
                    okay, _response = self._send(topic, image_url=image_url)
                    if not okay:
                        # Mark our failure, but continue to move on
                        has_error = True
                        continue

            else:
                # Send our Notification Message
                okay, _response = self._send(
                    topic,
                    body=body,
                    title=title,
                    image_url=image_url,
                    link=link,
                )
                if not okay:
                    # Mark our failure, but contiue to move on
                    has_error = True
                    continue

            # Delivered; a retry can safely skip this topic.
            self.mark_delivered(topic)

        return not has_error

    def _send(
        self,
        topic,
        body=None,
        title=None,
        attach=None,
        image_url=None,
        link=True,
        **kwargs,
    ):
        """Wrapper to the requests (post) object.

        Set ``link`` to False to leave out the attach= URL.
        """

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
        }

        # See https://ntfy.sh/docs/publish/#publish-as-json
        data = {}

        # Posting Parameters
        params = {}

        auth = None
        if self.auth == NtfyAuth.BASIC:
            # Basic Auth support handling for request
            auth = self.request_auth

        else:  # NtfyAuth.TOKEN
            if not self.token:
                self.logger.warning("No Ntfy Token was specified")
                return False, None

            # Set Token
            headers["Authorization"] = f"Bearer {self.token}"

        if self.mode == NtfyMode.CLOUD:
            # Cloud Service
            notify_url = self.cloud_notify_url

        else:  # NotifyNtfy.PRIVATE
            # Prepare our ntfy Template URL
            schema = "https" if self.secure else "http"

            notify_url = f"{schema}://{self.host}"
            if isinstance(self.port, int):
                notify_url += f":{self.port}"

        # Only look at whether we were given an attachment. Asking it if its
        # content is still there could change the answer part way through.
        if attach is None:
            headers["Content-Type"] = "application/json"

            data["topic"] = topic
            virt_payload = data

            if self.attach and link:
                virt_payload["attach"] = self.attach

                if self.filename:
                    virt_payload["filename"] = self.filename

        else:
            # Point our payload to our parameters
            virt_payload = params
            notify_url += f"/{topic}"

            # Prepare our Header
            virt_payload["filename"] = attach.name

            try:
                with attach as fp:
                    data = fp.read()

            except OSError as e:
                # The file was removed, or could not be retrieved again
                self.logger.warning(
                    "Could not read ntfy attachment"
                    f" {attach.url(privacy=True)}."
                )
                self.logger.debug(f"I/O Exception: {e!s}")
                return False, None

        if image_url:
            # The address may hold letters from any language
            headers["X-Icon"] = self.http_header_encode(
                image_url, keep_encoded=True
            )

        if title and attach is None:
            virt_payload["title"] = title

        elif title:
            # A file's other details go in the URL, which servers often log,
            # so the title is sent as a header instead
            headers["X-Title"] = self.http_header_encode(title)

        if body and attach is None:
            virt_payload["message"] = body

        elif body:
            # Keep the message out of access logs that record request URLs.
            headers["X-Message"] = self.http_header_encode(body)

        if self.notify_format == NotifyFormat.MARKDOWN:
            # Support Markdown
            headers["X-Markdown"] = "yes"

        if self.priority != NtfyPriority.NORMAL:
            headers["X-Priority"] = self.priority

        if self.delay is not None:
            # The delay may be written in any language
            headers["X-Delay"] = self.http_header_encode(
                self.delay, keep_encoded=True
            )

        if self.click is not None:
            # Support Internationalized URLs
            # Escapes already in the link (such as %20) are kept as they are.
            # A % that is not part of an escape is sent as %25.
            headers["X-Click"] = quote(
                INVALID_PERCENT_ESCAPE.sub("%25", self.click),
                safe=URL_ENCODED_PATH_SAFE_CHARS + "?#[],;",
            )

        if self.email is not None:
            # The address may hold letters from any language
            headers["X-Email"] = self.http_header_encode(
                self.email, keep_encoded=True
            )

        if self.__tags:
            # Tags may be written in any language
            headers["X-Tags"] = self.http_header_encode(
                ",".join(self.__tags), keep_encoded=True
            )

        if self.__actions:
            # Button labels and links may be written in any language
            headers["X-Actions"] = self.http_header_encode(
                self.__actions, keep_encoded=True
            )

        self.logger.debug(
            "ntfy POST URL:"
            f" {notify_url} (cert_verify={self.verify_certificate!r})"
        )

        # Default response type
        response = None

        if attach is None:
            # ntfy also limits the size of the whole JSON. Send letters as they
            # are, since writing them as \uXXXX could push a message that fits
            # over that limit.
            data = dumps(data, ensure_ascii=False).encode("utf-8", "replace")

        self.logger.debug(f"ntfy Payload: {virt_payload!s}")
        self.logger.debug(f"ntfy Headers: {headers!s}")

        # Always call throttle before any remote server i/o is made
        self.throttle()
        try:
            r = requests.post(
                notify_url,
                params=params if params else None,
                data=data,
                headers=headers,
                auth=auth,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            if r.status_code != requests.codes.ok:
                # We had a problem
                status_str = NotifyBase.http_response_code_lookup(
                    r.status_code
                )

                # set up our status code to use
                status_code = r.status_code

                try:
                    # Update our status response if we can
                    response = loads(r.content)
                    status_str = response.get("error", status_str)
                    status_code = int(response.get("code", status_code))

                except (AttributeError, RecursionError, TypeError, ValueError):
                    # ValueError = r.content is Unparsable
                    # TypeError = r.content is None
                    # AttributeError = r is None
                    # RecursionError = r.content is nested too deeply

                    # We could not parse JSON response.
                    # We will just use the status we already have.
                    self.logger.debug(
                        "Failed to parse ntfy JSON response; body: %r",
                        (r.content or b"")[:2000],
                    )
                    pass

                self.logger.warning(
                    "Failed to send ntfy notification to topic '{}': "
                    "{}{}error={}.".format(
                        topic,
                        status_str,
                        ", " if status_str else "",
                        status_code,
                    )
                )

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )

                return False, response

            # otherwise we were successful
            self.logger.info(f"Sent ntfy notification to '{notify_url}'.")

            return True, response

        except requests.RequestException as e:
            self.logger.warning(
                f"A Connection error occurred sending ntfy:{notify_url} "
                + "notification."
            )
            self.logger.debug(f"Socket Exception: {e!s}")

        except OSError as e:
            # The message and its attach= URL can be private, so they are only
            # shown when debugging
            self.logger.warning(
                "An I/O error occurred while sending to ntfy topic '%s'.",
                topic,
            )
            self.logger.debug(f"I/O Exception: {e!s}")

        return False, response

    @staticmethod
    def http_header_encode(text: str, keep_encoded: bool = False) -> str:
        """Return text in a form that is safe to send as a header.

        Plain English text is left as it is. Anything else is encoded in a
        way ntfy can read: https://docs.ntfy.sh/publish/

        Set ``keep_encoded`` to leave text that is already encoded alone.
        """
        # YAML can give a number or a yes/no value in place of text
        text = str(text).strip()

        # Separate what is already encoded from the plain text around it
        parts = NTFY_ENCODED_RE.split(text) if keep_encoded else [text]

        result = ""
        for index, part in enumerate(parts):
            # Every second part is one that was already encoded
            if index % 2 or (
                part.isascii()
                and part.isprintable()
                # ntfy takes =? as the start of encoded text, so plain text
                # with it is encoded to be shown exactly as it was typed
                and "=?" not in part
            ):
                result += part
                continue

            # Spaces are encoded with the text, since ntfy drops those found
            # between two encoded parts
            encoded = b64encode(part.encode("utf-8", "replace"))
            result += "=?UTF-8?B?{}?=".format(encoded.decode("ascii"))

        return result

    @property
    def request_rate_per_sec(self) -> float:
        """Seconds to wait between requests for the active mode."""
        # ntfy.sh lets each visitor burst 60 requests, then refills one
        # every 5 seconds, so pace ourselves on the shared public service.
        # A private server is the user's own and needs no pause.
        return 1.0 if self.mode == NtfyMode.CLOUD else 0.0

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """

        kwargs = [
            (
                self.secure_protocol
                if self.mode == NtfyMode.CLOUD
                else (self.secure_protocol if self.secure else self.protocol)
            ),
            self.host if self.mode == NtfyMode.PRIVATE else "",
            (
                443
                if self.mode == NtfyMode.CLOUD
                else (self.port if self.port else (443 if self.secure else 80))
            ),
        ]

        if self.auth == NtfyAuth.BASIC:
            kwargs.extend(
                [
                    self.user if self.user else None,
                    self.password if self.password else None,
                ]
            )

        elif self.token:  # NtfyAuth.TOKEN also
            kwargs.append(self.token)

        return kwargs

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""

        default_port = 443 if self.secure else 80

        params = {
            "priority": self.priority,
            "mode": self.mode,
            "image": "yes" if self.include_image else "no",
            "auth": self.auth,
        }

        if self.avatar_url:
            params["avatar_url"] = self.avatar_url

        if self.attach is not None:
            params["attach"] = self.attach

            # Keep our filename so it survives a url() round trip
            if self.filename:
                params["filename"] = self.filename

        if self.click is not None:
            params["click"] = self.click

        if self.delay is not None:
            params["delay"] = self.delay

        if self.email is not None:
            params["email"] = self.email

        if self.__tags:
            params["xtags"] = ",".join(self.__tags)

        if self.__actions:
            params["actions"] = self.__actions

        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        # Determine Authentication
        auth = ""
        if self.auth == NtfyAuth.BASIC:
            auth = self.url_auth(privacy)

        elif self.token:  # NtfyAuth.TOKEN also
            auth = "{token}@".format(
                token=self.pprint(self.token, privacy, safe=""),
            )

        if self.mode == NtfyMode.PRIVATE:
            return "{schema}://{auth}{host}{port}/{targets}?{params}".format(
                schema=self.secure_protocol if self.secure else self.protocol,
                auth=auth,
                host=self.host,
                port=(
                    ""
                    if self.port is None or self.port == default_port
                    else f":{self.port}"
                ),
                targets="/".join(
                    [NotifyNtfy.quote(x, safe="") for x in self.topics]
                ),
                params=NotifyNtfy.urlencode(params),
            )

        else:  # Cloud mode
            return "{schema}://{auth}{targets}?{params}".format(
                schema=self.secure_protocol,
                auth=auth,
                targets="/".join(
                    [NotifyNtfy.quote(x, safe="") for x in self.topics]
                ),
                params=NotifyNtfy.urlencode(params),
            )

    def __len__(self):
        """Returns the number of targets associated with this notification."""
        return 1 if not self.topics else len(self.topics)

    @staticmethod
    def parse_url(url):
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Set our priority
        if "priority" in results["qsd"] and len(results["qsd"]["priority"]):
            results["priority"] = NotifyNtfy.unquote(
                results["qsd"]["priority"]
            )

        if "attach" in results["qsd"] and len(results["qsd"]["attach"]):
            results["attach"] = NotifyNtfy.unquote(results["qsd"]["attach"])
            results_ = NotifyBase.parse_url(results["attach"])
            if results_:
                # Use the last element of the attachment path as our
                # filename.  The path is percent-encoded, so decode it
                # to get the name a person would recognize.
                results["filename"] = (
                    basename(NotifyNtfy.unquote(results_["fullpath"])) or None
                )

            if "filename" in results["qsd"] and len(
                results["qsd"]["filename"]
            ):
                results["filename"] = basename(
                    NotifyNtfy.unquote(results["qsd"]["filename"])
                )

        if "click" in results["qsd"] and len(results["qsd"]["click"]):
            results["click"] = NotifyNtfy.unquote(results["qsd"]["click"])

        if "delay" in results["qsd"] and len(results["qsd"]["delay"]):
            results["delay"] = NotifyNtfy.unquote(results["qsd"]["delay"])

        if "email" in results["qsd"] and len(results["qsd"]["email"]):
            results["email"] = NotifyNtfy.unquote(results["qsd"]["email"])

        # Support both 'xtags' (canonical) and legacy 'tags'.
        # Storing as 'xtags' prevents the config/base parser from
        # misinterpreting this as an apprise-level tag filter.
        if "tags" in results["qsd"]:
            NotifyNtfy.logger.deprecate(
                "The ntfy tags= option is deprecated; use xtags= instead "
                "(tags= clashes with Apprise's own tags in config files)"
            )

        raw_xtags = (
            results["qsd"].get("xtags") or results["qsd"].get("tags") or ""
        )
        if raw_xtags:
            results["xtags"] = parse_list(NotifyNtfy.unquote(raw_xtags))

        if "actions" in results["qsd"] and len(results["qsd"]["actions"]):
            results["actions"] = NotifyNtfy.unquote(results["qsd"]["actions"])

        # Boolean to include an image or not
        results["include_image"] = parse_bool(
            results["qsd"].get(
                "image", NotifyNtfy.template_args["image"]["default"]
            )
        )

        # Extract avatar url if it was specified
        if "avatar_url" in results["qsd"]:
            results["avatar_url"] = NotifyNtfy.unquote(
                results["qsd"]["avatar_url"]
            )

        # Acquire our targets/topics
        results["targets"] = NotifyNtfy.split_path(results["fullpath"])

        # Only path topics affect automatic mode detection.
        path_topics = bool(results["targets"])

        # A login (user, password or token) written before the host always
        # means a self-hosted server
        login = bool(results["user"] or results["password"])

        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyNtfy.parse_list(results["qsd"]["to"])

        # Token Specified
        if "token" in results["qsd"] and len(results["qsd"]["token"]):
            # Token presumed to be the one in use
            results["auth"] = NtfyAuth.TOKEN
            results["token"] = NotifyNtfy.unquote(results["qsd"]["token"])

        # Auth override
        if "auth" in results["qsd"] and results["qsd"]["auth"]:
            results["auth"] = (
                NotifyNtfy.unquote(results["qsd"]["auth"]).strip().lower()
            )

        if (
            not results.get("auth")
            and results["user"]
            and not results["password"]
        ):
            # We can try to detect the authentication type on the formatting of
            # the username. Look for tk_.*
            #
            # This isn't a surfire way to do things though; it's best to
            # specify the auth= flag
            results["auth"] = (
                NtfyAuth.TOKEN
                if NTFY_AUTH_DETECT_RE.match(results["user"])
                else NtfyAuth.BASIC
            )

        if results.get("auth") == NtfyAuth.TOKEN and not results.get("token"):
            # A token is sent on its own, so the user or password it was
            # written as is not kept as well (it would read twice)
            if results["user"] and not results["password"]:
                # Make sure we properly set our token
                results["token"] = NotifyNtfy.unquote(results["user"])
                results["user"] = None

            elif results["password"]:
                # Make sure we properly set our token
                results["token"] = NotifyNtfy.unquote(results["password"])
                results["password"] = None

        # Mode override
        if "mode" in results["qsd"] and results["qsd"]["mode"]:
            results["mode"] = (
                NotifyNtfy.unquote(results["qsd"]["mode"]).strip().lower()
            )

        else:
            # We can try to detect the mode based on the validity of the
            # hostname.
            #
            # This isn't a surfire way to do things though; it's best to
            # specify the mode= flag
            #
            # A login is never moved over to ntfy.sh, so a server address
            # that is not valid is refused below instead of the login
            # being sent to the public service.
            results["mode"] = (
                NtfyMode.PRIVATE
                # is_hostname() accepts an IP address too
                if login or (is_hostname(results["host"]) and path_topics)
                else NtfyMode.CLOUD
            )

        if results["mode"] == NtfyMode.CLOUD:
            # Store first entry as it can be a topic too in this case
            # But only if we also rule it out not being the words
            # ntfy.sh itself, something that starts wiht an non-alpha numeric
            # character:
            if not NotifyNtfy.__auto_cloud_host.search(results["host"]):
                # Add it to the front of the list for consistency
                results["targets"].insert(0, results["host"])

            # Cloud mode always posts to ntfy.sh, so there is no host of
            # our own; reporting one would read the first topic twice
            results["host"] = None

        elif results["mode"] == NtfyMode.PRIVATE and not is_hostname(
            results["host"]
        ):
            # Invalid Host (or IP address) for NtfyMode.PRIVATE
            return None

        return results

    @staticmethod
    def parse_native_url(url):
        """
        Support https://ntfy.sh/topic
        """

        # Quick lookup for users who want to just paste
        # the ntfy.sh url directly into Apprise
        result = re.match(
            r"^(http|ntfy)s?://ntfy\.sh"
            r"(?P<topics>/[^?]+)?"
            r"(?P<params>\?.+)?$",
            url,
            re.I,
        )

        if result:
            mode = f"mode={NtfyMode.CLOUD}"
            return NotifyNtfy.parse_url(
                "{schema}://{topics}{params}".format(
                    schema=NotifyNtfy.secure_protocol,
                    topics=(
                        result.group("topics")
                        if result.group("topics")
                        else ""
                    ),
                    params=(
                        f"?{mode}"
                        if not result.group("params")
                        else result.group("params") + f"&{mode}"
                    ),
                )
            )

        return None
