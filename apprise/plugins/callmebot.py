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

# CallMeBot is a free service that sends notifications to yourself on
# WhatsApp, Signal, Facebook Messenger or Telegram (text or a voice call).
# CallMeBot can only ever message you, so each one is set up once:
#
#  WhatsApp:
#    Add the CallMeBot number shown on the page below to your contacts and
#    send it "I allow callmebot to send me messages".  It replies with
#    your API key.
#      - https://www.callmebot.com/blog/free-api-whatsapp-messages/
#      - callmebot://{apikey}/{phone}
#
#  Signal:
#    Send "I allow callmebot to send me messages" to the CallMeBot Signal
#    number shown on the page below.  It replies with your API key.
#      - https://www.callmebot.com/blog/free-api-signal-send-messages/
#      - callmebot://{apikey}/{phone_or_uuid}?mode=signal
#
#  Facebook Messenger:
#    Send "create apikey" to https://m.me/api.callmebot
#      - https://www.callmebot.com/blog/free-api-facebook-messenger/
#      - callmebot://{apikey}
#
#  Telegram (text and voice calls):
#    Allow CallMeBot to contact you by sending /start to @CallMeBot_txtbot
#    (no API key is needed; your @username identifies you).
#      - https://www.callmebot.com/blog/telegram-text-messages/
#      - https://www.callmebot.com/telegram-call-api/
#      - callmebot://@username
#      - callmebot://@username?mode=call

from __future__ import annotations

from html import escape
import re
from typing import Any, Optional

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import (
    is_phone_no,
    is_uuid,
    parse_bool,
    parse_choice,
    parse_list,
    parse_phone_no,
    parse_qsd,
    validate_regex,
)
from .base import NotifyBase


class CallMeBotMode:
    """The CallMeBot channels a notification can be sent through."""

    # A WhatsApp message to your own phone
    WHATSAPP = "whatsapp"

    # A Signal message to your own phone number or UUID
    SIGNAL = "signal"

    # A Facebook Messenger message to yourself
    MESSENGER = "messenger"

    # A Telegram text message to one or more @usernames
    TELEGRAM = "telegram"

    # A Telegram voice call that reads the message out loud
    CALL = "call"


# Define our CallMeBot modes
CALLMEBOT_MODES = (
    CallMeBotMode.WHATSAPP,
    CallMeBotMode.SIGNAL,
    CallMeBotMode.MESSENGER,
    CallMeBotMode.TELEGRAM,
    CallMeBotMode.CALL,
)

# The modes that need no API key; Telegram users authorize CallMeBot instead
CALLMEBOT_KEYLESS_MODES = (CallMeBotMode.TELEGRAM, CallMeBotMode.CALL)

# Where each mode is sent
CALLMEBOT_URLS = {
    CallMeBotMode.WHATSAPP: "https://api.callmebot.com/whatsapp.php",
    CallMeBotMode.SIGNAL: "https://signal.callmebot.com/signal/send.php",
    CallMeBotMode.MESSENGER: "https://api.callmebot.com/facebook/send.php",
    CallMeBotMode.TELEGRAM: "https://api.callmebot.com/text.php",
    CallMeBotMode.CALL: "https://api.callmebot.com/start.php",
}

# The CallMeBot web addresses users are given, and the mode each one means
CALLMEBOT_NATIVE_PATHS = {
    "whatsapp.php": CallMeBotMode.WHATSAPP,
    "signal/send.php": CallMeBotMode.SIGNAL,
    "facebook/send.php": CallMeBotMode.MESSENGER,
    "text.php": CallMeBotMode.TELEGRAM,
    "start.php": CallMeBotMode.CALL,
}

# CallMeBot reports most failures with a 2xx code and an explanation in the
# page it returns.  These phrases (in lower case) mark a failed request.
CALLMEBOT_ERRORS = (
    ("apikey is invalid", "Invalid API Key."),
    ("account is paused", "Account is paused; send 'resume' to CallMeBot."),
    ("permission denied", "CallMeBot has not been allowed to contact you."),
    ("calls disabled", "Calls are disabled in your Telegram settings."),
    ("not activated", "CallMeBot is not activated for this account."),
    ("as spam", "CallMeBot was reported as spam on this account."),
    ("too many requests", "Too many requests were made."),
    ("there was an error", "CallMeBot reported an error."),
)

# A WhatsApp message CallMeBot accepted is always answered with this phrase
# (in lower case); a page without it was not sent
CALLMEBOT_WHATSAPP_OK = "message queued"

# Extend HTTP Error Messages.  CallMeBot uses 203 and 208 for messages it
# did not send, even though both are 2xx codes.
CALLMEBOT_HTTP_ERROR_MAP = {
    203: "CallMeBot did not accept the request.",
    208: "CallMeBot did not send the message.",
    503: "Too many requests were made.",
}

# When a voice call also sends the message as text:
#   yes    -- always (CallMeBot's default)
#   no     -- never
#   missed -- only when the call is missed or rejected
#   only   -- send the text and skip the call (dedicated bots only)
CALLMEBOT_CC_MODES = ("yes", "no", "missed", "only")

# A Telegram @username (the @ is optional)
IS_USER = re.compile(r"^@?(?P<user>[a-z][a-z0-9_]{4,31})$", re.I)


class NotifyCallMeBot(NotifyBase):
    """A wrapper for CallMeBot Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "CallMeBot"

    # The services URL
    service_url = "https://www.callmebot.com/"

    # The default secure protocol
    secure_protocol = "callmebot"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/callmebot/"

    # CallMeBot messages have no title field.  Setting this to zero will
    # cause any title (if defined) to get placed into the message body.
    title_maxlen = 0

    # Define object URL templates
    templates = (
        "{schema}://{apikey}",
        "{schema}://{apikey}/{targets}",
        "{schema}://{targets}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "private": True,
                # One unbroken token of a sane length
                "regex": (r"^[^\s]{1,128}$", "i"),
            },
            "target_phone": {
                "name": _("Target Phone No"),
                "type": "string",
                "prefix": "+",
                "regex": (r"^[0-9\s)(+-]+$", "i"),
                "map_to": "targets",
            },
            "target_uuid": {
                "name": _("Target User ID"),
                "type": "string",
                "regex": (
                    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-"
                    r"[0-9a-f]{4}-[0-9a-f]{12}$",
                    "i",
                ),
                "map_to": "targets",
            },
            "target_user": {
                "name": _("Target User"),
                "type": "string",
                "prefix": "@",
                "regex": (r"^[a-z][a-z0-9_]{4,31}$", "i"),
                "map_to": "targets",
            },
            "targets": {
                "name": _("Targets"),
                "type": "list:string",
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
            "mode": {
                "name": _("Mode"),
                "type": "choice:string",
                "values": CALLMEBOT_MODES,
            },
            "preview": {
                "name": _("Web Page Preview"),
                "type": "bool",
                "default": False,
            },
            "lang": {
                "name": _("Language"),
                "type": "string",
            },
            "repeat": {
                "name": _("Repeat"),
                "type": "int",
                # CallMeBot reads a message out one to three times
                "min": 1,
                "max": 3,
            },
            "cc": {
                "name": _("Carbon Copy"),
                "type": "choice:string",
                "values": CALLMEBOT_CC_MODES,
            },
            "timeout": {
                "name": _("Timeout"),
                "type": "int",
                "min": 1,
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
        mode: Optional[str] = None,
        preview: Optional[bool] = None,
        lang: Optional[str] = None,
        repeat: Optional[int] = None,
        cc: Optional[str] = None,
        timeout: Optional[int] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize CallMeBot Object."""
        super().__init__(**kwargs)

        # Our recipients, before we know how to read them
        entries = []
        for entry in parse_list(targets, allow_whitespace=False, sort=False):
            words = entry.split()
            if words and all(
                is_uuid(w) or any(c.isalpha() for c in w) for w in words
            ):
                # A UUID, a Telegram user or anything else holding letters
                # is taken whole, so the digits inside one are never read
                # as a phone number (a mistyped UUID is reported as written)
                entries += words
                continue

            # Phone numbers are found here; anything else is kept as it
            # was written so it can be reported below
            entries += parse_phone_no(entry, prefix=True)

        # Our API Key (not used by Telegram)
        self.apikey = (
            validate_regex(apikey, *self.template_tokens["apikey"]["regex"])
            if apikey
            else None
        )

        if isinstance(mode, str) and mode.strip():
            # An explicit mode wins; a few letters are enough
            self.mode = parse_choice(mode, CALLMEBOT_MODES)
            if not self.mode:
                msg = f"The CallMeBot mode specified ({mode}) is invalid."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        else:
            # Without an API key only Telegram can be meant.  A key alone
            # is Facebook Messenger, a key with UUIDs is Signal, and a key
            # with phone numbers is WhatsApp.
            self.mode = (
                CallMeBotMode.TELEGRAM
                if not apikey
                else CallMeBotMode.MESSENGER
                if not entries
                else CallMeBotMode.SIGNAL
                if all(is_uuid(x) for x in entries)
                else CallMeBotMode.WHATSAPP
            )

        if self.mode in CALLMEBOT_KEYLESS_MODES:
            # Telegram users authorize CallMeBot; no key is used
            self.apikey = None

        elif not self.apikey:
            # Never repeat the key; it may be a real one with a typo
            msg = f"A valid CallMeBot API Key is required for {self.mode}."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Show a preview of the first link in a Telegram message
        self.preview = (
            self.template_args["preview"]["default"]
            if preview is None
            else parse_bool(preview)
        )

        # The language a voice call is read out in (CallMeBot picks English
        # when none is given)
        self.lang = lang.strip() if isinstance(lang, str) else None

        # How many times a voice call reads the message out
        self.repeat = None
        if repeat is not None:
            try:
                self.repeat = int(repeat)
                if not (
                    self.template_args["repeat"]["min"]
                    <= self.repeat
                    <= self.template_args["repeat"]["max"]
                ):
                    raise ValueError()

            except (TypeError, ValueError, OverflowError):
                msg = f"The CallMeBot repeat specified ({repeat}) is invalid."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg) from None

        # When a voice call also sends the message as text
        self.cc = None
        if isinstance(cc, str) and cc.strip():
            # A few letters are enough
            self.cc = parse_choice(cc, CALLMEBOT_CC_MODES)
            if not self.cc:
                msg = f"The CallMeBot cc specified ({cc}) is invalid."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # How many seconds a voice call rings before it is ended
        self.timeout = None
        if timeout is not None:
            try:
                self.timeout = int(timeout)
                if self.timeout < self.template_args["timeout"]["min"]:
                    raise ValueError()

            except (TypeError, ValueError, OverflowError):
                msg = (
                    f"The CallMeBot timeout specified ({timeout}) is invalid."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg) from None

        # The recipients we will notify
        self.targets = []

        # Anything we could not make sense of; kept for url()
        self.invalid_targets = []

        for target in entries:
            # WhatsApp, Signal and voice calls accept a phone number
            if self.mode in (
                CallMeBotMode.WHATSAPP,
                CallMeBotMode.SIGNAL,
                CallMeBotMode.CALL,
            ):
                result = is_phone_no(target)
                if result:
                    # CallMeBot wants the + and the country code
                    self.targets.append(f"+{result['full']}")
                    continue

            # Signal also accepts the account's UUID
            if self.mode == CallMeBotMode.SIGNAL and is_uuid(target):
                self.targets.append(target.lower())
                continue

            # Telegram text and voice calls accept an @username
            if self.mode in CALLMEBOT_KEYLESS_MODES:
                result = IS_USER.match(target)
                if result:
                    self.targets.append(f"@{result.group('user')}")
                    continue

            self.logger.warning(
                "Dropped invalid CallMeBot %s target (%s) specified.",
                self.mode,
                target,
            )
            self.invalid_targets.append(target)

    @property
    def body_maxlen(self) -> int:
        """The maximum length of one message for the active mode."""
        # A voice call reads out at most 256 characters.  Every other mode
        # sends the message inside the web address, so keep each piece to
        # a size any web server accepts.
        return 256 if self.mode == CallMeBotMode.CALL else 1000

    @property
    def request_rate_per_sec(self) -> float:
        """Seconds to wait between requests for the active mode."""
        # CallMeBot turns away callers that send faster than one message
        # every 10 seconds, or one voice call every 65 seconds.
        return 65.0 if self.mode == CallMeBotMode.CALL else 10.0

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform CallMeBot Notification."""

        # Where this mode is sent
        url = CALLMEBOT_URLS[self.mode]

        if self.mode == CallMeBotMode.MESSENGER:
            # Messenger knows who we are from our API key alone
            return self._send(
                url, {"apikey": self.apikey, "text": body}, "Messenger"
            )

        if not self.targets:
            # We have nothing to notify
            self.logger.warning("There are no CallMeBot targets to notify.")
            return False

        if self.mode == CallMeBotMode.TELEGRAM:
            # One request reaches every user, separated by a |
            users = "|".join(self.targets)
            return self._send(
                url,
                {
                    "user": users,
                    "text": body,
                    "links": "yes" if self.preview else "no",
                },
                users,
            )

        # error tracking (used for function return)
        has_error = False

        for target in self.targets:
            # Skip a target that already accepted this message so a retry
            # does not deliver it twice.
            if self.is_delivered(target):
                continue

            if self.mode == CallMeBotMode.CALL:
                # Prepare our voice call
                params = {"user": target, "text": body}
                if self.lang:
                    params["lang"] = self.lang

                if self.repeat:
                    params["rpt"] = str(self.repeat)

                if self.cc:
                    params["cc"] = self.cc

                if self.timeout:
                    params["timeout"] = str(self.timeout)

            else:
                # Prepare our WhatsApp or Signal message
                params = {
                    "phone": target,
                    "apikey": self.apikey,
                    "text": body,
                }

            if not self._send(url, params, target):
                # Mark our failure
                has_error = True
                continue

            # Delivered; a retry can safely skip this target.
            self.mark_delivered(target)

        return not has_error

    def _send(self, url: str, params: dict[str, str], target: str) -> bool:
        """Send one CallMeBot request and return whether it was accepted."""

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
        }

        self.logger.debug(
            "CallMeBot GET URL: %s (cert_verify=%r)",
            url,
            self.verify_certificate,
        )

        # Keep the API key out of our logs
        self.logger.debug(
            "CallMeBot Payload: %s",
            {k: v for k, v in params.items() if k != "apikey"},
        )

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = requests.get(
                url,
                params=params,
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            # Read the page CallMeBot answered with
            page = r.text.lower()

            # The page repeats our message back to us, as written or
            # HTML-escaped.  A phrase only comes from CallMeBot when it
            # appears more often than our own message holds it, so our
            # words never pass for CallMeBot's (or hide them).
            text = params["text"].lower()
            echoes = (text, escape(text, quote=False), escape(text))

            def said(phrase: str) -> bool:
                return page.count(phrase) > max(
                    e.count(phrase) for e in echoes
                )

            # Look for CallMeBot's explanation of a failure
            error = next(
                (msg for phrase, msg in CALLMEBOT_ERRORS if said(phrase)),
                None,
            )

            if (
                not error
                and self.mode == CallMeBotMode.WHATSAPP
                and not said(CALLMEBOT_WHATSAPP_OK)
            ):
                # WhatsApp always confirms a message it accepted
                error = "CallMeBot did not confirm the message."

            if (
                error
                or r.status_code in CALLMEBOT_HTTP_ERROR_MAP
                or not 200 <= r.status_code < 300
            ):
                status_str = (
                    error
                    or NotifyCallMeBot.http_response_code_lookup(
                        r.status_code, CALLMEBOT_HTTP_ERROR_MAP
                    )
                )

                self.logger.warning(
                    "Failed to send CallMeBot %s notification to %s: "
                    "%s%serror=%s.",
                    self.mode,
                    target,
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )

                self.logger.debug(
                    "Response Details:\r\n%r", self._hide_key(r.text[:2000])
                )
                return False

            self.logger.info(
                "Sent CallMeBot %s notification to %s.", self.mode, target
            )

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending CallMeBot %s "
                "notification to %s.",
                self.mode,
                target,
            )
            # A connection error can quote the web address back, and our
            # API key travels inside it
            self.logger.debug("Socket Exception: %s", self._hide_key(str(e)))
            return False

        return True

    def _hide_key(self, text: str) -> str:
        """Return the text with our API key (as written or URL-encoded)
        masked out, so it is safe to log."""
        if self.apikey:
            for secret in (
                self.apikey,
                NotifyCallMeBot.quote(self.apikey, safe=""),
            ):
                text = text.replace(secret, "****")

        return text

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""
        # Telegram reaches every user in one request.  Always return at
        # least 1 so the framework counts this instance.
        return (
            1
            if self.mode == CallMeBotMode.TELEGRAM
            else max(1, len(self.targets))
        )

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another similar one.

        Targets or end points should never be identified here.
        """
        # The channel and its API key identify who we send as
        return (self.secure_protocol, self.mode, self.apikey)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # The mode is always written so the URL reads back the same way
        params = {"mode": self.mode}

        if self.preview != self.template_args["preview"]["default"]:
            params["preview"] = "yes" if self.preview else "no"

        if self.lang:
            params["lang"] = self.lang

        if self.repeat:
            params["repeat"] = str(self.repeat)

        if self.cc:
            params["cc"] = self.cc

        if self.timeout:
            params["timeout"] = str(self.timeout)

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        # Our API key comes first, followed by our recipients.  Telegram
        # users are written without their @ so the first one reads as an
        # ordinary host; the mode tells them apart from an API key.
        # Rejected recipients are kept exactly as written (any @ encoded)
        # so they are still rejected when the URL is read back.
        entries = [
            NotifyCallMeBot.quote(x.lstrip("@"), safe="+")
            for x in self.targets
        ] + [NotifyCallMeBot.quote(x, safe="+") for x in self.invalid_targets]
        if self.apikey:
            entries.insert(0, self.pprint(self.apikey, privacy, safe=""))

        return "{schema}://{entries}/?{params}".format(
            schema=self.secure_protocol,
            entries="/".join(entries),
            params=NotifyCallMeBot.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # A Telegram user written first (callmebot://@user) is read as an
        # empty login followed by the host, so put its @ back
        host = NotifyCallMeBot.unquote(results["host"] or "")
        if host and results["user"] == "":
            host = f"@{host}"

        # Everything in the URL, in order
        entries = ([host] if host else []) + NotifyCallMeBot.split_path(
            results["fullpath"]
        )

        # The mode, when one was given
        mode = NotifyCallMeBot.unquote(results["qsd"].get("mode") or "")
        results["mode"] = mode

        if results["qsd"].get("apikey"):
            # The API key was given on its own; the rest are recipients
            results["apikey"] = NotifyCallMeBot.unquote(
                results["qsd"]["apikey"]
            )

        elif entries and not (
            entries[0].startswith("@")
            or parse_choice(mode, CALLMEBOT_MODES) in CALLMEBOT_KEYLESS_MODES
        ):
            # The first entry is our API key, unless it is a Telegram user
            # or a Telegram mode was chosen
            results["apikey"] = entries.pop(0)

        # Support ?to= for targets; these are never read as the API key
        if results["qsd"].get("to"):
            entries += parse_list(
                results["qsd"]["to"], allow_whitespace=False, sort=False
            )

        # Everything else is a recipient
        results["targets"] = entries

        # Link preview toggle
        if "preview" in results["qsd"]:
            results["preview"] = parse_bool(results["qsd"]["preview"])

        # The voice call options
        for key in ("lang", "repeat", "cc", "timeout"):
            if results["qsd"].get(key):
                results[key] = NotifyCallMeBot.unquote(results["qsd"][key])

        return results

    @staticmethod
    def parse_native_url(url: str) -> Optional[dict[str, Any]]:
        """Support the web addresses CallMeBot gives out, such as
        https://api.callmebot.com/whatsapp.php?phone=...&apikey=..."""
        result = re.match(
            r"^https?://(?:api|signal)\.callmebot\.com/"
            r"(?P<path>whatsapp\.php|signal/send\.php|facebook/send\.php"
            r"|text\.php|start\.php)"
            r"(\?(?P<params>[^#]*))?(#.*)?$",
            url,
            re.I,
        )

        if not result:
            return None

        # Read the query string the same way Apprise reads its own
        qsd = parse_qsd(result.group("params") or "", simple=True)["qsd"]

        # Our options, starting with the channel this address belongs to
        params = {"mode": CALLMEBOT_NATIVE_PATHS[result.group("path").lower()]}
        for ours, theirs in (
            ("lang", "lang"),
            ("repeat", "rpt"),
            ("cc", "cc"),
            ("timeout", "timeout"),
            ("preview", "links"),
        ):
            if qsd.get(theirs):
                params[ours] = qsd[theirs]

        # The API key and the recipients are kept apart, so neither can be
        # mistaken for the other
        if qsd.get("apikey"):
            params["apikey"] = qsd["apikey"]

        # The phone number (spaces and all) or the Telegram users, which
        # CallMeBot separates with a |
        to = [
            x.strip()
            for x in re.split(
                r"[|,]", qsd.get("phone") or qsd.get("user") or ""
            )
            if x.strip()
        ]
        if to:
            params["to"] = ",".join(to)

        return NotifyCallMeBot.parse_url(
            "{schema}://?{params}".format(
                schema=NotifyCallMeBot.secure_protocol,
                params=NotifyCallMeBot.urlencode(params),
            )
        )
