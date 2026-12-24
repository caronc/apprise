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

# WAHA (WhatsApp HTTP API) is a self-hosted gateway that sends WhatsApp
# messages from your own number by linking it the same way WhatsApp Web
# does (by scanning a QR code).
#
#  1. Start WAHA, for example with Docker:
#        docker run -it -p 3000:3000 devlikeapro/waha
#  2. Open the dashboard (http://localhost:3000/dashboard), start the
#     "default" session and scan the QR code shown with WhatsApp on your
#     phone (Settings > Linked Devices > Link a Device).
#  3. If WAHA was started with an API key (WAHA_API_KEY), keep it handy.
#
#  Your Apprise URL should be assembled as:
#     waha://{apikey}@{host}:{port}/{phone}
#     waha://{apikey}@{host}:{port}/{phone}/{group_id}
#     wahas://{apikey}@{host}/{chat_id}?session={session}
#
#  Phone numbers are given in international format.  Group IDs may be
#  given either as the bare number or as the full ID ending in @g.us.  Any
#  other chat ID (such as one ending in @lid or @newsletter) is passed
#  along as-is.
#
# Resources:
# - https://waha.devlike.pro/docs/how-to/send-messages/
# - https://waha.devlike.pro/docs/how-to/security/

from __future__ import annotations

from json import dumps, loads
import re
from typing import Any, Optional

import requests

from ..attachment.base import AttachBase
from ..common import NotifyFormat, NotifyType
from ..conversion import (
    COMMONMARK_ESCAPABLE,
    commonmark_decode_backslash_escapes,
    commonmark_emphasis_run,
    commonmark_find_backtick_run,
    commonmark_headings_to_bold,
    commonmark_index_backtick_runs,
    commonmark_new_scan_budget,
    commonmark_open_link_label,
    commonmark_pick_emphasis_sentinel,
    commonmark_render_emphasis_markers,
    commonmark_scan_angle_dest,
    commonmark_scan_autolink_dest,
    commonmark_scan_paren_dest,
    commonmark_take_link_label,
)
from ..exception import AppriseException, AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import (
    is_phone_no,
    parse_bool,
    parse_phone_no,
    validate_regex,
)
from .base import NotifyBase

# Extend HTTP Error Messages
# Based on: https://waha.devlike.pro/docs/how-to/security/
WAHA_HTTP_ERROR_MAP = {
    401: "Unauthorized - Invalid API Key.",
    422: "The session was not found or is not ready.",
}

# A group ID is 16 or more digits, well past the 15 digit phone number
# maximum.  Older groups use the form {creator_phone}-{timestamp}.
IS_GROUP_ID = re.compile(r"^(?P<id>[0-9]{16,}|[0-9]{10,}-[0-9]{10,})$")

# Any full chat ID such as 120363...@g.us, 1234...@lid or 1203...@newsletter
IS_CHAT_ID = re.compile(r"^[^\s@/]+@[a-z0-9.]+$", re.I)

# The files WhatsApp shows inline; anything else is sent as a document
WAHA_MEDIA_METHODS = {
    "image/jpeg": "sendImage",
    "video/mp4": "sendVideo",
}


class NotifyWAHA(NotifyBase):
    """A wrapper for WAHA (WhatsApp HTTP API) Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "WAHA"

    # The services URL
    service_url = "https://waha.devlike.pro/"

    # The default protocol (plain HTTP)
    protocol = "waha"

    # The default secure protocol (HTTPS)
    secure_protocol = "wahas"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/waha/"

    # Files can be sent along with our message
    attachment_support = True

    # WAHA sets no limit of its own, but WhatsApp watches for bursts of
    # messages from a linked device.  Wait half a second between requests.
    request_rate_per_sec = 0.5

    # The maximum length of a WhatsApp text message
    body_maxlen = 4096

    # WhatsApp messages have no title field.  Setting this to zero will
    # cause any title (if defined) to get placed into the message body.
    title_maxlen = 0

    # WhatsApp has its own Markdown-like formatting
    notify_format = NotifyFormat.MARKDOWN

    # The session WAHA creates for us when none was named
    default_session = "default"

    # Define object URL templates
    templates = (
        "{schema}://{host}/{targets}",
        "{schema}://{host}:{port}/{targets}",
        "{schema}://{apikey}@{host}/{targets}",
        "{schema}://{apikey}@{host}:{port}/{targets}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "host": {
                "name": _("Hostname"),
                "type": "string",
                "required": True,
            },
            "port": {
                "name": _("Port"),
                "type": "int",
                "min": 1,
                "max": 65535,
            },
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "private": True,
            },
            "target_phone": {
                "name": _("Target Phone No"),
                "type": "string",
                "prefix": "+",
                "regex": (r"^[0-9\s)(+-]+$", "i"),
                "map_to": "targets",
            },
            "target_group": {
                "name": _("Target Group ID"),
                "type": "string",
                "regex": (r"^[0-9-]+(@g\.us)?$", "i"),
                "map_to": "targets",
            },
            "target_chat": {
                "name": _("Target Chat ID"),
                "type": "string",
                "regex": (r"^[^\s@/]+@[a-z0-9.]+$", "i"),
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
            "apikey": {
                "alias_of": "apikey",
            },
            "session": {
                "name": _("Session"),
                "type": "string",
                "default": "default",
            },
            "preview": {
                "name": _("Web Page Preview"),
                "type": "bool",
                "default": True,
            },
            "to": {
                "alias_of": "targets",
            },
        },
    )

    def __init__(
        self,
        apikey: Optional[str] = None,
        targets: Optional[Any] = None,
        session: Optional[str] = None,
        preview: Optional[bool] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize WAHA Object."""
        super().__init__(**kwargs)

        # Our API Key; WAHA can also run without one
        self.apikey = None
        if apikey:
            self.apikey = validate_regex(apikey)
            if not self.apikey:
                msg = f"An invalid WAHA API Key ({apikey}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # The WAHA session linked to our WhatsApp number
        self.session = self.default_session
        if session:
            self.session = validate_regex(session, r"^[^\s/?#]+$")
            if not self.session:
                msg = f"An invalid WAHA session ({session}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # Show a preview of the first link in our message
        self.preview = (
            self.template_args["preview"]["default"]
            if preview is None
            else parse_bool(preview)
        )

        # The chat IDs we will notify
        self.targets = []

        # Anything we could not make sense of; kept for url()
        self.invalid_targets = []

        for target in parse_phone_no(targets):
            # A full chat ID is passed along as-is
            if IS_CHAT_ID.match(target):
                self.targets.append(target)
                continue

            # A bare group ID needs its @g.us suffix
            result = IS_GROUP_ID.match(target)
            if result:
                self.targets.append(f"{result.group('id')}@g.us")
                continue

            # Otherwise we expect a phone number
            result = is_phone_no(target)
            if result:
                # WAHA addresses a phone number as {digits}@c.us
                self.targets.append(f"{result['full']}@c.us")
                continue

            self.logger.warning(
                "Dropped invalid WAHA target (%s) specified.", target
            )
            self.invalid_targets.append(target)

        return

    # Adapt HTML-derived CommonMark to WhatsApp formatting.
    # Direct WhatsApp Markdown is left unchanged.
    # Syntax: https://faq.whatsapp.com/539178204879377/
    @staticmethod
    def _append_whatsapp_link(
        out: list[str], link_stack: list[int], raw_url: str
    ) -> None:
        """Replace a buffered link with WhatsApp's ``label (url)`` form.

        CommonMark escapes are decoded and closing parentheses are protected.
        """
        url = commonmark_decode_backslash_escapes(raw_url)

        # Recover the buffered label and remove its opening ``[``.
        text = commonmark_take_link_label(out, link_stack)

        # Protect wrapper parentheses from URL content.
        safe_url = url.replace(")", "%29")

        # Omit the label when only a bare URL is available.
        out.append(f"{text} ({safe_url})" if text else safe_url)

    def dialect_convert(
        self,
        body: str,
        body_format: Optional[NotifyFormat] = None,
        *args: Any,
        **kwargs: Any,
    ) -> str:
        """Translate repaired CommonMark to WhatsApp formatting."""
        if body_format != NotifyFormat.MARKDOWN:
            return body
        return self._commonmark_to_whatsapp(body)

    @classmethod
    def _commonmark_to_whatsapp(cls, body: str) -> str:
        """Translate CommonMark to WhatsApp formatting.

        CommonMark          WhatsApp
        ------------------  ---------------------------
        # heading           *heading* (WhatsApp has no heading syntax)
        **bold**            *bold*
        *italic*            _italic_
        `code`              ```code``` (triple backticks)
        [label](<url>)      label (url)
        \\*                 *

        WhatsApp auto-links bare URLs but has no custom-label link syntax.
        Backslash escapes are removed because WhatsApp does not use them.
        """
        # WhatsApp represents headings as bold while preserving code.
        body = commonmark_headings_to_bold(body)

        # Accumulate translated characters one item at a time.
        out = []
        # Record ``*`` and ``_`` markup in order, then match it after the scan.
        delimiters = []
        # Track possible link-label openings in LIFO order.
        link_stack = []

        # Initialize the single-pass scanner.
        i = 0
        n = len(body)

        # Record backtick positions so matching code spans is quick.
        backtick_runs = commonmark_index_backtick_runs(body)
        # Pick a temporary marker that does not occur in the message.
        sentinel = commonmark_pick_emphasis_sentinel(body)
        # Bound the total work spent scanning labeled-link destinations.
        scan_budget = commonmark_new_scan_budget(body)

        while i < n:
            ch = body[i]

            # Drop CommonMark escapes because WhatsApp does not use them.
            # Any other backslash (such as in a Windows path) is kept.
            if (
                ch == "\\"
                and i + 1 < n
                and body[i + 1] in COMMONMARK_ESCAPABLE
            ):
                out.append(body[i + 1])
                i += 2
                continue

            # Normalize matched CommonMark code spans to triple backticks.
            if ch == "`":
                j = i
                # Measure the run length by counting consecutive backticks.
                while j < n and body[j] == "`":
                    j += 1
                run = j - i
                # Search the pre-built index for the next matching close run.
                close = commonmark_find_backtick_run(backtick_runs, j, run)

                if close is not None:
                    # WhatsApp uses triple backticks for monospace text.
                    # Collapse runs of three or more backticks to two so
                    # embedded content cannot close the WhatsApp span early.
                    content = re.sub(r"`{3,}", "``", body[j:close])
                    out.append("```" + content + "```")
                    # Skip past the closing backtick run.
                    i = close + run
                    continue

                # Preserve unmatched backticks as literal text.
                out.append(body[i:j])
                i = j
                continue

            # Record a possible CommonMark link-label opening.
            if ch == "[" and commonmark_open_link_label(out, link_stack):
                i += 1
                continue

            # Convert a complete CommonMark link to ``label (url)``.
            if body.startswith("](<", i) and link_stack:
                # Scan forward with escape awareness for the ">)" terminator.
                close = commonmark_scan_angle_dest(
                    body, i, n, budget=scan_budget
                )

                if close is not None:
                    raw_url = body[i + 3 : close]
                    cls._append_whatsapp_link(out, link_stack, raw_url)
                    # Skip past the closing ">)" of the destination.
                    i = close + 2
                    continue

                # Let the bare-link check handle this failed angle form.

            # Convert bare destinations without scanning their URL as emphasis.
            if body.startswith("](", i) and link_stack:
                close = commonmark_scan_paren_dest(
                    body, i + 1, n, budget=scan_budget
                )

                if close is not None:
                    raw_url = body[i + 2 : close]
                    cls._append_whatsapp_link(out, link_stack, raw_url)
                    # Skip past the closing ")" of the destination.
                    i = close + 1
                    continue

                # Same reasoning as the angle-dest case above.
                link_stack.pop()

            # A "]" that never forms "](" cannot close a link. Retire the
            # innermost pending "[" so a later, unrelated "](" cannot
            # incorrectly reuse it as its own opener.
            if ch == "]" and link_stack and not body.startswith("](", i):
                link_stack.pop()

            # Drop autolink brackets; WhatsApp recognizes the remaining URL.
            if ch == "<":
                close, still_valid = commonmark_scan_autolink_dest(body, i, n)
                if close is not None:
                    out.append(body[i + 1 : close])
                    i = close + 1
                    continue
                if not still_valid:
                    # Not an autolink -- fall through as a literal "<".
                    out.append(ch)
                    i += 1
                    continue
                # Ignore markup characters inside an unfinished autolink.
                out.append(body[i:])
                i = n
                continue

            # Map CommonMark emphasis to WhatsApp's ``*``/``_`` syntax.
            if ch == "*":
                i = commonmark_emphasis_run(
                    body, i, n, delimiters, out, sentinel
                )
                continue

            # Preserve ordinary characters.
            out.append(ch)
            i += 1

        # Replace temporary markers with WhatsApp bold and italic markup.
        return commonmark_render_emphasis_markers(
            "".join(out), delimiters, ("*", "*"), ("_", "_"), sentinel
        )

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        attach: Optional[list[AttachBase]] = None,
        **kwargs: Any,
    ) -> bool:
        """Perform WAHA Notification."""

        if not self.targets:
            # We have nothing to notify
            self.logger.warning("There are no WAHA targets to notify.")
            return False

        # Verify every attachment is accessible before anything is sent so
        # that no chat receives only part of the message
        for attachment in attach or []:
            if not attachment:
                self.logger.warning(
                    "Could not access WAHA attachment %s.",
                    attachment.url(privacy=True),
                )
                return False

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

        # The API key is only needed when WAHA was started with one
        if self.apikey:
            headers["X-Api-Key"] = self.apikey

        # Prepare our base URL
        base_url = "{schema}://{host}{port}/api/".format(
            schema="https" if self.secure else "http",
            host=self.host,
            port=f":{self.port}" if self.port else "",
        )

        # error tracking (used for function return)
        has_error = False

        # Chats that get no more files during this attempt, because their
        # text or one of their earlier files was not delivered
        blocked = set()

        for target in self.targets:
            # A message made of attachments alone has no text to send.
            # Skip a target that already accepted this message so a retry
            # does not deliver it twice.
            if not body or self.is_delivered(target):
                continue

            # Prepare our payload
            payload = {
                "session": self.session,
                "chatId": target,
                "text": body,
                "linkPreview": self.preview,
            }

            if not self._send(f"{base_url}sendText", payload, headers):
                # Mark our failure; no files follow a failed message
                has_error = True
                blocked.add(target)
                continue

            # Delivered; a retry can safely skip this text.
            self.mark_delivered(target)

        # Files are read and sent one at a time, so only one is ever held
        # in memory no matter how many are attached
        for no, attachment in enumerate(attach or []):
            # Each file is tracked on its own for every chat, so a retry
            # only sends the ones that did not make it
            pending = [
                target
                for target in self.targets
                if target not in blocked
                and not self.is_delivered((target, no))
            ]

            if not pending:
                # Every chat already has this file, or is blocked
                continue

            try:
                # WAHA takes the file content as base64 text
                content = attachment.base64()

            except AppriseException:
                # The read failed and was already logged.  This file and
                # the ones after it wait for a retry.
                return False

            # Pick how WhatsApp should present this file
            method = WAHA_MEDIA_METHODS.get(attachment.mimetype, "sendFile")

            # Prepare the file once; every pending chat receives the same one
            file = {
                "mimetype": attachment.mimetype,
                "filename": attachment.name or "attachment.dat",
                "data": content,
            }

            for target in pending:
                # Prepare our payload
                payload = {
                    "session": self.session,
                    "chatId": target,
                    "file": file,
                }

                if not self._send(f"{base_url}{method}", payload, headers):
                    # Mark our failure; later files wait for a retry
                    has_error = True
                    blocked.add(target)
                    continue

                # Delivered; a retry can safely skip this file.
                self.mark_delivered((target, no))

        return not has_error

    def _send(
        self,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str],
    ) -> bool:
        """Post one message to WAHA and return whether it was sent."""

        self.logger.debug(
            "WAHA POST URL: %s (cert_verify=%r)",
            url,
            self.verify_certificate,
        )

        # Leave the (possibly large) file content out of our logs
        self.logger.debug(
            "WAHA Payload: %s",
            {k: v for k, v in payload.items() if k != "file"},
        )

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = requests.post(
                url,
                data=dumps(payload),
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            if r.status_code not in (
                requests.codes.ok,
                requests.codes.created,
            ):
                try:
                    content = loads(r.content)

                except (AttributeError, TypeError, ValueError):
                    # The response was not JSON
                    content = {}

                # An error response looks like:
                # {"message": "Unauthorized", "statusCode": 401}
                message = (
                    content.get("message")
                    if isinstance(content, dict)
                    else None
                )

                # Prefer WAHA's own explanation when it gave one
                status_str = (
                    message
                    if isinstance(message, str) and message
                    else NotifyWAHA.http_response_code_lookup(
                        r.status_code, WAHA_HTTP_ERROR_MAP
                    )
                )

                self.logger.warning(
                    "Failed to send WAHA notification to %s: %s%serror=%s.",
                    payload["chatId"],
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return False

            self.logger.info(
                "Sent WAHA notification to %s.", payload["chatId"]
            )

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending WAHA notification to %s.",
                payload["chatId"],
            )
            self.logger.debug("Socket Exception: %s", str(e))
            return False

        return True

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""
        # Always return at least 1 so the framework counts this instance
        return len(self.targets) if self.targets else 1

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        # The server and the session identify the linked WhatsApp number
        return (
            self.secure_protocol if self.secure else self.protocol,
            self.host,
            self.port if self.port else (443 if self.secure else 80),
            self.apikey,
            self.session,
        )

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Our URL parameters
        params = {}

        if self.session != self.default_session:
            params["session"] = self.session

        if self.preview != self.template_args["preview"]["default"]:
            params["preview"] = "yes" if self.preview else "no"

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{apikey}{host}{port}/{targets}?{params}".format(
            schema=self.secure_protocol if self.secure else self.protocol,
            apikey=(
                "{}@".format(self.pprint(self.apikey, privacy, safe=""))
                if self.apikey
                else ""
            ),
            host=self.host,
            port=f":{self.port}" if self.port else "",
            targets="/".join(
                NotifyWAHA.quote(x, safe="@+")
                for x in (self.targets + self.invalid_targets)
            ),
            params=NotifyWAHA.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=True)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # The API key is placed in the user field of the URL
        results["apikey"] = (
            NotifyWAHA.unquote(results["user"]) if results["user"] else None
        )

        # Allow the API key to be given as ?apikey= instead
        if results["qsd"].get("apikey"):
            results["apikey"] = NotifyWAHA.unquote(results["qsd"]["apikey"])

        # Our chat IDs are in the path
        results["targets"] = NotifyWAHA.split_path(results["fullpath"])

        # The WAHA session to send from
        if results["qsd"].get("session"):
            results["session"] = NotifyWAHA.unquote(results["qsd"]["session"])

        # Link preview toggle
        if "preview" in results["qsd"]:
            results["preview"] = parse_bool(results["qsd"]["preview"])

        # Support ?to= for targets
        if results["qsd"].get("to"):
            results["targets"] += NotifyWAHA.parse_phone_no(
                results["qsd"]["to"]
            )

        return results
