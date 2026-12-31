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

# Join URL: http://joaoapps.com/join/
# To use this plugin, you need to first access (make sure your browser allows
#  popups): https://joinjoaomgcd.appspot.com/
#
# To register you just need to allow it to connect to your Google Profile but
# the good news is it doesn't ask for anything too personal.
#
# You can download the app for your phone here:
#   https://play.google.com/store/apps/details?id=com.joaomgcd.join

import re

import requests

from ..common import NotifyImageSize, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.json import requests_json_payload
from ..utils.parse import parse_bool, parse_list, validate_regex
from .base import NotifyBase

# Extend HTTP Error Messages
JOIN_HTTP_ERROR_MAP = {
    401: "Unauthorized - Invalid Token.",
}

# Used to detect a device
IS_DEVICE_RE = re.compile(r"^[a-z0-9]{32}$", re.I)

# Used to detect a device
IS_GROUP_RE = re.compile(
    r"(group\.)?(?P<name>(all|android|chrome|windows10|phone|tablet|pc))",
    re.IGNORECASE,
)

# Image Support (72x72)
JOIN_IMAGE_XY = NotifyImageSize.XY_72


# Priorities
class JoinPriority:
    LOW = -2
    MODERATE = -1
    NORMAL = 0
    HIGH = 1
    EMERGENCY = 2


JOIN_PRIORITIES = {
    # Note: This also acts as a reverse lookup mapping
    JoinPriority.LOW: "low",
    JoinPriority.MODERATE: "moderate",
    JoinPriority.NORMAL: "normal",
    JoinPriority.HIGH: "high",
    JoinPriority.EMERGENCY: "emergency",
}

JOIN_PRIORITY_MAP = {
    # Maps against string 'low'
    "l": JoinPriority.LOW,
    # Maps against string 'moderate'
    "m": JoinPriority.MODERATE,
    # Maps against string 'normal'
    "n": JoinPriority.NORMAL,
    # Maps against string 'high'
    "h": JoinPriority.HIGH,
    # Maps against string 'emergency'
    "e": JoinPriority.EMERGENCY,
    # Entries to additionally support (so more like Join's API)
    "-2": JoinPriority.LOW,
    "-1": JoinPriority.MODERATE,
    "0": JoinPriority.NORMAL,
    "1": JoinPriority.HIGH,
    "2": JoinPriority.EMERGENCY,
}


class NotifyJoin(NotifyBase):
    """A wrapper for Join Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Join"

    # The services URL
    service_url = "https://joaoapps.com/join/"

    # The default protocol
    secure_protocol = "join"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/join/"

    # Join uses the http protocol with JSON requests
    notify_url = (
        "https://joinjoaomgcd.appspot.com/_ah/api/messaging/v1/sendPush"
    )

    # Allows the user to specify the NotifyImageSize object
    image_size = NotifyImageSize.XY_72

    # The maximum allowable characters allowed in the body per message
    body_maxlen = 1000

    # The default group to use if none is specified
    default_join_group = "group.all"

    # Define object templates
    templates = ("{schema}://{apikey}/{targets}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "regex": (r"^[a-z0-9]{32}$", "i"),
                "private": True,
                "required": True,
            },
            "device": {
                "name": _("Device ID"),
                "type": "string",
                "regex": (r"^[a-z0-9]{32}$", "i"),
                "map_to": "targets",
            },
            "device_name": {
                "name": _("Device Name"),
                "type": "string",
                "map_to": "targets",
            },
            "group": {
                "name": _("Group"),
                "type": "choice:string",
                "values": (
                    "all",
                    "android",
                    "chrome",
                    "windows10",
                    "phone",
                    "tablet",
                    "pc",
                ),
                "map_to": "targets",
            },
            "targets": {
                "name": _("Targets"),
                "type": "list:string",
                "required": True,
            },
        },
    )

    template_args = dict(
        NotifyBase.template_args,
        **{
            "image": {
                "name": _("Include Image"),
                "type": "bool",
                "default": True,
                "map_to": "include_image",
            },
            "priority": {
                "name": _("Priority"),
                "type": "choice:int",
                "values": JOIN_PRIORITIES,
                "default": JoinPriority.NORMAL,
            },
            "to": {
                "alias_of": "targets",
            },
        },
    )

    def __init__(
        self, apikey, targets=None, include_image=True, priority=None, **kwargs
    ):
        """Initialize Join Object."""
        super().__init__(**kwargs)

        # Track whether or not we want to send an image with our notification
        # or not.
        self.include_image = include_image

        # API Key (associated with project)
        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            msg = "An invalid Join API Key was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The Priority of the message
        self.priority = int(
            NotifyJoin.template_args["priority"]["default"]
            if priority is None
            else next(
                (
                    v
                    for k, v in JOIN_PRIORITY_MAP.items()
                    if str(priority).lower().startswith(k)
                ),
                NotifyJoin.template_args["priority"]["default"],
            )
        )

        # Prepare a list of targets to store entries into
        self.targets = []

        # Prepare a parsed list of targets
        targets = parse_list(targets)
        if len(targets) == 0:
            # Default to everyone if our list was empty
            self.targets.append(self.default_join_group)
            return

        # If we reach here we have some targets to parse
        while len(targets):
            # Parse our targets
            target = targets.pop(0)

            group_re = IS_GROUP_RE.match(target)
            if group_re:
                self.targets.append(
                    "group.{}".format(group_re.group("name").lower())
                )
                continue

            self.targets.append(target)

        return

    def send(self, body, title="", notify_type=NotifyType.INFO, **kwargs):
        """Perform Join Notification."""

        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/x-www-form-urlencoded",
        }

        # error tracking (used for function return)
        has_error = False

        # Capture a list of our targets to notify
        targets = list(self.targets)

        while len(targets):
            # Pop the first element off of our list
            target = targets.pop(0)

            # Skip a target that already accepted this message so
            # a retry does not deliver it twice.
            if self.is_delivered(target):
                continue

            url_args = {
                "apikey": self.apikey,
                "priority": str(self.priority),
                "title": title,
                "text": body,
            }

            if IS_GROUP_RE.match(target) or IS_DEVICE_RE.match(target):
                url_args["deviceId"] = target

            else:
                # Support Device Names
                url_args["deviceNames"] = target

            # prepare our image for display if configured to do so
            image_url = (
                None if not self.include_image else self.image_url(notify_type)
            )

            if image_url:
                url_args["icon"] = image_url

            # prepare payload
            payload = {}

            # Prepare the URL
            url = f"{self.notify_url}?{NotifyJoin.urlencode(url_args)}"

            self.logger.debug(
                "Join POST URL:"
                f" {url} (cert_verify={self.verify_certificate!r})"
            )
            self.logger.debug(f"Join Payload: {payload!s}")

            # Always call throttle before any remote server i/o is made
            self.throttle()

            try:
                r = requests.post(
                    url,
                    data=payload,
                    headers=headers,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )

                if r.status_code != requests.codes.ok:
                    # We had a problem
                    status_str = NotifyJoin.http_response_code_lookup(
                        r.status_code, JOIN_HTTP_ERROR_MAP
                    )

                    self.logger.warning(
                        "Failed to send Join notification to {}: "
                        "{}{}error={}.".format(
                            target,
                            status_str,
                            ", " if status_str else "",
                            r.status_code,
                        )
                    )

                    self.logger.debug(
                        "Response Details:\r\n%r", (r.content or b"")[:2000]
                    )

                    # Mark our failure
                    has_error = True
                    continue

                # A refused message also comes back as HTTP 200, e.g.
                # {"success": false, "errorMessage": "User Not Authenticated"}
                # Only a clear refusal is a failure.  Any other reply still
                # counts as sent.
                if requests_json_payload(r).get("success") is False:
                    self.logger.warning(
                        f"Join refused the notification to {target}."
                    )

                    self.logger.debug(
                        "Response Details:\r\n%r", (r.content or b"")[:2000]
                    )

                    # Mark our failure
                    has_error = True
                    continue

                self.logger.info(f"Sent Join notification to {target}.")

            except requests.RequestException as e:
                self.logger.warning(
                    f"A Connection error occurred sending Join:{target} "
                    "notification."
                )
                self.logger.debug(f"Socket Exception: {e!s}")

                # Mark our failure
                has_error = True
                continue

            # Delivered; a retry can safely skip this target.
            self.mark_delivered(target)

        return not has_error

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.apikey)

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""
        # Define any URL parameters
        params = {
            "priority": (
                JOIN_PRIORITIES[self.template_args["priority"]["default"]]
                if self.priority not in JOIN_PRIORITIES
                else JOIN_PRIORITIES[self.priority]
            ),
            "image": "yes" if self.include_image else "no",
        }

        # Return our constructed URL
        return self.construct_url(
            host=self.pprint(self.apikey, privacy, quote=False),
            targets=self.targets,
            params=params,
            privacy=privacy,
        )

    def __len__(self):
        """Returns the number of targets associated with this notification."""
        return len(self.targets)

    @staticmethod
    def parse_url(url):
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Our API Key is the hostname if no user is specified
        results["apikey"] = (
            results["user"] if results["user"] else results["host"]
        )

        # Set our priority
        if "priority" in results["qsd"] and len(results["qsd"]["priority"]):
            results["priority"] = results["qsd"]["priority"]

        # Our Devices
        results["targets"] = []
        if results["user"]:
            # If a user was defined, then the hostname is actually a target
            # too
            results["targets"].append(results["host"])

        # Now fetch the remaining tokens
        results["targets"].extend(NotifyJoin.split_path(results["fullpath"]))

        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += parse_list(results["qsd"]["to"])

        # Include images with our message
        results["include_image"] = parse_bool(
            results["qsd"].get(
                "image", NotifyJoin.template_args["image"]["default"]
            )
        )

        return results
