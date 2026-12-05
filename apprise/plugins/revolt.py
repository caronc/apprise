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

# Youll need your own Revolt Bot and a Channel Id for the notifications to
# be sent in since Revolt does not support webhooks yet.
#
#  Revolt was renamed to Stoat in 2025.  The stoat:// and revolt:// URLs
#  work the same way.
#
#  This plugin will simply work using the url of:
#     stoat://BOT_TOKEN/CHANNEL_ID
#
#  A self-hosted Stoat server serves its API from /api by default:
#     https://stoat.example.com/api/
#
#  Apprise adds /api for you; place the server in front of the token:
#     stoats://stoat.example.com/BOT_TOKEN/CHANNEL_ID
#
#  Use path= when the API lives somewhere else (path=/ for the host root):
#     stoats://api.example.com/BOT_TOKEN/CHANNEL_ID?path=/
#
# API Documentation:
#    - https://developers.stoat.chat/
#    - https://github.com/stoatchat/self-hosted
#

from datetime import datetime, timedelta, timezone
from json import dumps, loads
import re
from typing import Any, Optional, Union

import requests

from ..common import NotifyFormat, NotifyImageSize, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import is_hostname, parse_list, validate_regex
from .base import NotifyBase


class RevoltMode:
    """Define Revolt Notification Modes."""

    # Posts to the official hosted Revolt servers
    CLOUD = "cloud"

    # Posts to your own self-hosted Revolt server
    PRIVATE = "private"


REVOLT_MODES = (
    RevoltMode.CLOUD,
    RevoltMode.PRIVATE,
)


class NotifyRevolt(NotifyBase):
    """A wrapper for Revolt Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Stoat"

    # The services URL
    service_url = "https://stoat.chat/"

    # The default protocol; revolt:// is kept from before the rename
    protocol = ("stoat", "revolt")

    # The default secure protocol; revolts:// is kept from before the rename
    secure_protocol = ("stoats", "revolts")

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/revolt/"

    # Stoat Channel Message
    notify_url = "https://api.stoat.chat/"

    # A self-hosted host on one of these domains is the official service
    __auto_cloud_host = re.compile(
        r"(^|\.)(revolt|stoat)\.chat$", re.IGNORECASE
    )

    # Default API path for self-hosted servers; path= overrides it.
    default_private_notify_path = "/api/"

    # Revolt supports attachments but doesn't support it here (for now)
    attachment_support = False

    # Allows the user to specify the NotifyImageSize object
    image_size = NotifyImageSize.XY_256

    # Revolt is kind enough to return how many more requests we're allowed to
    # continue to make within it's header response as:
    # X-RateLimit-Reset: The epoc time (in seconds) we can expect our
    #                    rate-limit to be reset.
    # X-RateLimit-Remaining: an integer identifying how many requests we're
    #                        still allow to make.
    request_rate_per_sec = 3

    # Safety net
    clock_skew = timedelta(seconds=2)

    # The maximum allowable characters allowed in the body per message
    body_maxlen = 2000

    # Title Maximum Length
    title_maxlen = 100

    # Define object templates
    templates = (
        "{schema}://{bot_token}/{targets}",
        "{schema}://{host}/{bot_token}/{targets}",
        "{schema}://{host}:{port}/{bot_token}/{targets}",
    )

    # Defile out template tokens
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
            "bot_token": {
                "name": _("Bot Token"),
                "type": "string",
                "private": True,
                "required": True,
            },
            "target_channel": {
                "name": _("Channel ID"),
                "type": "string",
                "map_to": "targets",
                "regex": (r"^[a-z0-9_-]+$", "i"),
                "private": True,
                "required": True,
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
            "channel": {
                "alias_of": "targets",
            },
            "bot_token": {
                "alias_of": "bot_token",
            },
            "icon_url": {"name": _("Icon URL"), "type": "string"},
            "url": {
                "name": _("Embed URL"),
                "type": "string",
                "map_to": "link",
            },
            "to": {
                "alias_of": "targets",
            },
            "mode": {
                "name": _("Mode"),
                "type": "choice:string",
                "values": REVOLT_MODES,
                "default": RevoltMode.CLOUD,
            },
            "path": {
                "name": _("Path"),
                "type": "string",
                "map_to": "fullpath",
                "default": "/api/",
            },
        },
    )

    def __init__(
        self,
        bot_token: str,
        targets: Optional[Union[str, list[str]]],
        icon_url: Optional[str] = None,
        link: Optional[str] = None,
        mode: Optional[str] = None,
        fullpath: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Revolt Object."""
        super().__init__(**kwargs)

        # Infer the mode from whether a self-hosted server was supplied
        self.mode = (
            mode.strip().lower()
            if isinstance(mode, str)
            else (RevoltMode.PRIVATE if self.host else RevoltMode.CLOUD)
        )

        if self.mode not in REVOLT_MODES:
            msg = f"An invalid Stoat Mode ({mode}) was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        if self.mode == RevoltMode.PRIVATE and not self.host:
            # A self-hosted server can't be reached without its address
            msg = "A self-hosted (private) Stoat server requires a host."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        if self.mode == RevoltMode.PRIVATE and self.__auto_cloud_host.search(
            self.host
        ):
            # The official servers are always reached in cloud mode
            self.mode = RevoltMode.CLOUD
            self.logger.warning(
                "Stoat mode changed to %s mode because %s is an official"
                " Stoat host",
                self.mode,
                self.host,
            )

        # Self-hosted servers default to /api.  Use "/" for the host root.
        path = fullpath.strip() if isinstance(fullpath, str) else ""

        if self.mode == RevoltMode.CLOUD:
            # Cloud mode always uses the fixed Revolt API address
            if path.strip("/"):
                self.logger.warning(
                    "Ignoring the Stoat path (%s) specified; cloud mode"
                    " always posts to %s",
                    path,
                    self.notify_url,
                )

            path = "/"

        elif not path:
            path = self.default_private_notify_path

        # Wrap the path in slashes so channel details can follow it
        self.fullpath = "/" + path.strip("/")
        if not self.fullpath.endswith("/"):
            self.fullpath += "/"

        # Bot Token
        self.bot_token = validate_regex(bot_token)
        if not self.bot_token:
            msg = f"An invalid Revolt Bot Token ({bot_token}) was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Parse our Channel IDs
        self.targets = []
        for target in parse_list(targets):
            results = validate_regex(
                target, *self.template_tokens["target_channel"]["regex"]
            )

            if not results:
                self.logger.warning(
                    f"Dropped invalid Revolt channel ({target}) specified.",
                )
                continue

            # Add our target
            self.targets.append(target)

        # Image for Embed
        self.icon_url = icon_url

        # Url for embed title
        self.link = link

        # For Tracking Purposes
        self.ratelimit_reset = datetime.now(timezone.utc).replace(tzinfo=None)

        # Default to 1.0
        self.ratelimit_remaining = 1.0

        return

    def send(self, body, title="", notify_type=NotifyType.INFO, **kwargs):
        """Perform Revolt Notification."""

        if len(self.targets) == 0:
            self.logger.warning("There were not Revolt channels to notify.")
            return False

        payload = {}

        # Acquire image_url
        image_url = (
            self.icon_url if self.icon_url else self.image_url(notify_type)
        )

        if self.notify_format == NotifyFormat.MARKDOWN:
            payload["embeds"] = [
                {
                    "title": None
                    if not title
                    else title[0 : self.title_maxlen],
                    "description": body,
                    # Our color associated with our notification
                    "colour": self.color(notify_type),
                    "replies": None,
                }
            ]

            if image_url:
                payload["embeds"][0]["icon_url"] = image_url

            if self.link:
                payload["embeds"][0]["url"] = self.link

        else:
            payload["content"] = body if not title else f"{title}\n{body}"

        has_error = False
        channel_ids = list(self.targets)
        for channel_id in channel_ids:
            # Skip a channel that already accepted this message so
            # a retry does not deliver it twice.
            if self.is_delivered(channel_id):
                continue

            postokay, _response = self._send(payload, channel_id)
            if not postokay:
                # Failed to send message
                has_error = True
                continue

            # Delivered; a retry can safely skip this channel.
            self.mark_delivered(channel_id)

        return not has_error

    def _send(self, payload, channel_id, retries=1, **kwargs):
        """Wrapper to the requests (post) object."""

        headers = {
            "User-Agent": self.app_id,
            "X-Bot-Token": self.bot_token,
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json; charset=utf-8",
        }

        if self.mode == RevoltMode.CLOUD:
            # The official Revolt API
            api_url = self.notify_url

        else:
            # Our self-hosted Revolt server and its API path
            api_url = "{schema}://{host}{port}{path}".format(
                schema="https" if self.secure else "http",
                host=self.host,
                port=f":{self.port}" if isinstance(self.port, int) else "",
                path=self.fullpath,
            )

        notify_url = f"{api_url}channels/{channel_id}/messages"

        self.logger.debug(
            "Revolt POST URL:"
            f" {notify_url} (cert_verify={self.verify_certificate!r})"
        )
        self.logger.debug(f"Revolt Payload: {payload!s}")

        # By default set wait to None
        wait = None

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        if self.ratelimit_remaining <= 0.0 and now < self.ratelimit_reset:
            # Determine how long we should wait for or if we should wait at
            # all. This isn't fool-proof because we can't be sure the client
            # time (calling this script) is completely synced up with the
            # Discord server.  One would hope we're on NTP and our clocks are
            # the same allowing this to role smoothly and set our throttle
            # accordingly
            wait = abs(
                (self.ratelimit_reset - now + self.clock_skew).total_seconds()
            )

        # Default content response object
        content = {}

        # Always call throttle before any remote server i/o is made;
        self.throttle(wait=wait)

        try:
            r = requests.post(
                notify_url,
                data=dumps(payload),
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            try:
                content = loads(r.content)

            except (AttributeError, TypeError, ValueError):
                # ValueError = r.content is Unparsable
                # TypeError = r.content is None
                # AttributeError = r is None
                content = {}
                self.logger.debug(
                    "Failed to parse Revolt JSON response; body: %r",
                    (r.content or b"")[:2000],
                )

            # Handle rate limiting (if specified)
            try:
                # Store our rate limiting (if provided)
                self.ratelimit_remaining = int(
                    r.headers.get("X-RateLimit-Remaining")
                )
                self.ratelimit_reset = now + timedelta(
                    seconds=(
                        int(r.headers.get("X-RateLimit-Reset-After")) / 1000
                    )
                )

            except (TypeError, ValueError, OverflowError):
                # This is returned if we could not retrieve this
                # information gracefully accept this state and move on.
                # A reset time too large to hold is ignored the same way.
                pass

            if r.status_code not in (
                requests.codes.ok,
                requests.codes.no_content,
            ):
                # Some details to debug by
                self.logger.debug(
                    "Response Details:\r\n%r",
                    content if content else (r.content or b"")[:2000],
                )

                # We had a problem
                status_str = NotifyBase.http_response_code_lookup(
                    r.status_code
                )

                if r.status_code == requests.codes.too_many_requests:
                    # Work out the wait the same way the retry below
                    # does, so the log reports the real block time
                    wait_sec = (
                        (
                            self.ratelimit_reset - now + self.clock_skew
                        ).total_seconds()
                        if self.ratelimit_remaining <= 0.0
                        and now < self.ratelimit_reset
                        else 0.0
                    )

                    self.logger.warning(
                        "Revolt rate limiting in effect; "
                        "blocking for %.2f second(s)",
                        wait_sec,
                    )

                    if retries > 0:
                        # Try again
                        return self._send(
                            payload=payload,
                            channel_id=channel_id,
                            retries=retries - 1,
                            **kwargs,
                        )

                self.logger.warning(
                    "Failed to send to Revolt notification: "
                    "{}{}error={}.".format(
                        status_str, ", " if status_str else "", r.status_code
                    )
                )

                # Return; we're done
                return (False, content)

            else:
                self.logger.info("Sent Revolt notification.")

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred posting to Revolt."
            )
            self.logger.debug(f"Socket Exception: {e!s}")
            return (False, content)

        return (True, content)

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        if self.mode == RevoltMode.CLOUD:
            # Every cloud URL reaches the same official API
            return (self.secure_protocol[0], self.mode, self.bot_token)

        # A self-hosted server is identified by where it lives
        return (
            self.secure_protocol[0] if self.secure else self.protocol[0],
            self.mode,
            self.host,
            self.port if self.port else (443 if self.secure else 80),
            self.fullpath.rstrip("/"),
            self.bot_token,
        )

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {
            "mode": self.mode,
        }

        if self.icon_url:
            params["icon_url"] = self.icon_url

        if self.link:
            params["url"] = self.link

        if (
            self.mode == RevoltMode.PRIVATE
            and self.fullpath != self.default_private_notify_path
        ):
            # Only a path other than the /api/ default is written back
            params["path"] = self.fullpath

        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        # Our self-hosted server (if one is set) goes in front of the token
        server = ""
        if self.mode == RevoltMode.PRIVATE:
            default_port = 443 if self.secure else 80
            server = "{host}{port}/".format(
                host=self.host,
                port=(
                    ""
                    if self.port is None or self.port == default_port
                    else f":{self.port}"
                ),
            )

        return "{schema}://{server}{bot_token}/{targets}/?{params}".format(
            # Always write the Stoat name, whichever one was given
            schema=(
                self.secure_protocol[0]
                if self.mode == RevoltMode.PRIVATE and self.secure
                else self.protocol[0]
            ),
            server=server,
            bot_token=self.pprint(self.bot_token, privacy, safe=""),
            targets="/".join(
                [self.pprint(x, privacy, safe="") for x in self.targets]
            ),
            params=NotifyRevolt.urlencode(params),
        )

    def __len__(self):
        """Returns the number of targets associated with this notification."""
        return 1 if not self.targets else len(self.targets)

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Now fetch the Channel IDs
        targets = NotifyRevolt.split_path(results["fullpath"])

        # Mode override
        if "mode" in results["qsd"] and results["qsd"]["mode"]:
            results["mode"] = NotifyRevolt.unquote(
                results["qsd"]["mode"].strip().lower()
            )

        else:
            # A host followed by a bot token and a channel is a self-hosted
            # server.  Real bot tokens are 64 characters long, which is too
            # long to ever pass as a hostname.
            results["mode"] = (
                RevoltMode.PRIVATE
                if len(targets) > 1 and is_hostname(results["host"])
                else RevoltMode.CLOUD
            )

        if results["mode"] == RevoltMode.PRIVATE:
            # The first path entry is our bot token
            results["bot_token"] = targets.pop(0) if targets else None

        else:
            # Store our bot token
            results["bot_token"] = NotifyRevolt.unquote(results["host"])

            # Cloud mode always posts to the official Revolt API, so there
            # is no host of our own; reporting one would read the token twice
            results["host"] = None

        results["targets"] = targets

        # A self-hosted API path is only ever set by path=; the URL's own
        # path holds the bot token and channels
        results["fullpath"] = (
            NotifyRevolt.unquote(results["qsd"]["path"])
            if results["qsd"].get("path")
            else None
        )

        # Support the 'to' variable so that we can support rooms this way too
        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyRevolt.parse_list(results["qsd"]["to"])

        # Support channel id on the URL string (if specified)
        if "channel" in results["qsd"]:
            results["targets"] += NotifyRevolt.parse_list(
                results["qsd"]["channel"]
            )

        # Support bot token on the URL string (if specified)
        if "bot_token" in results["qsd"]:
            results["bot_token"] = NotifyRevolt.unquote(
                results["qsd"]["bot_token"]
            )

        if "icon_url" in results["qsd"]:
            results["icon_url"] = NotifyRevolt.unquote(
                results["qsd"]["icon_url"]
            )

        if "url" in results["qsd"]:
            results["link"] = NotifyRevolt.unquote(results["qsd"]["url"])

        if "format" not in results["qsd"] and (
            "url" in results or "icon_url" in results
        ):
            # Markdown is implied
            results["format"] = NotifyFormat.MARKDOWN

        return results
