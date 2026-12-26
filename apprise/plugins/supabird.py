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

# SupaBird is a social media scheduler (https://supabird.io).  By default a
# notification is saved as a draft, where it waits for you to review it.
# Nothing is published.
#
# To get your API key:
#  1. Sign in at https://x.supabird.io (a paid app with a free trial; no
#     free plan).
#  2. Open Profile -> API & Apps and create a key.  It is shown only once.
#
# Your Apprise URL is:
#     supabird://{apikey}
#     supabird://{apikey}/{social_set}
#
# Add ?schedule=next_slot to put each notification into the next free posting
# slot instead.  It is then published automatically at that time.  There is
# no option to publish immediately.
#
# API reference: https://api.supabird.io/v1/docs

from __future__ import annotations

from contextlib import suppress
from json import dumps, loads
import time
from typing import Any, Optional

import requests

from ..common import NotifyFormat, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import parse_list, validate_regex
from .base import NotifyBase


class SupaBirdSchedule:
    """Defines what happens to a notification sent to SupaBird."""

    # Save it as a draft (nothing is published)
    OFF = "off"

    # Schedule it into the next free posting slot
    NEXT_SLOT = "next_slot"


SUPABIRD_SCHEDULES = (
    SupaBirdSchedule.OFF,
    SupaBirdSchedule.NEXT_SLOT,
)

# The networks a text only post can be sent to
SUPABIRD_NETWORKS = (
    "x",
    "linkedin",
    "threads",
    "bluesky",
    "facebook",
)


class NotifySupaBird(NotifyBase):
    """A wrapper for SupaBird Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "SupaBird"

    # The services URL
    service_url = "https://supabird.io/"

    # The default secure protocol
    secure_protocol = "supabird"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/supabird/"

    # SupaBird REST API
    api_url = "https://api.supabird.io/v1"

    # Messages are delivered as plain text
    notify_format = NotifyFormat.TEXT

    # The longest text SupaBird accepts
    body_maxlen = 25000

    # There is no title field; any title is placed into the body
    title_maxlen = 0

    # SupaBird answers a request itself for up to about 20 seconds before
    # it hands back a job (202), so wait longer than that
    socket_read_timeout = 30.0

    # SupaBird allows 20 writes a minute per API key (one every 3 seconds)
    request_rate_per_sec = 3.0

    # The longest we will wait out a 429 before giving up
    retry_after_max = 30.0

    # A slow request is answered with a job; how often to check on it, and
    # how many times
    job_poll_interval = 2.0
    job_poll_attempts = 30

    # Define object templates
    templates = (
        "{schema}://{apikey}",
        "{schema}://{apikey}/{social_set}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[a-z0-9_-]{16,128}$", "i"),
            },
            "social_set": {
                "name": _("Social Set"),
                "type": "string",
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
            "apikey": {
                "alias_of": "apikey",
            },
            "set": {
                "alias_of": "social_set",
            },
            "networks": {
                "name": _("Networks"),
                "type": "list:string",
            },
            "schedule": {
                "name": _("Schedule"),
                "type": "choice:string",
                "values": SUPABIRD_SCHEDULES,
                "default": SupaBirdSchedule.OFF,
            },
        },
    )

    def __init__(
        self,
        apikey: str,
        social_set: Optional[str] = None,
        networks: Optional[list[str]] = None,
        schedule: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize SupaBird Object."""
        super().__init__(**kwargs)

        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            # The value is left out so a mistyped key is not logged
            msg = "An invalid SupaBird API Key was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # A social set is named by its name, id or one of its handles
        self.social_set = social_set.strip() if social_set else None

        # Networks the post goes to; SupaBird uses X when none are given
        self.networks = [n.lower() for n in parse_list(networks, sort=False)]
        invalid = [n for n in self.networks if n not in SUPABIRD_NETWORKS]
        if invalid:
            msg = "An invalid SupaBird network was specified: {}".format(
                ", ".join(invalid)
            )
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Scheduling is opt-in.  An unrecognized value is rejected rather than
        # guessed at, since guessing wrong publishes a post.
        if schedule is None or schedule is False:
            # YAML reads a bare "off" as False
            schedule = SupaBirdSchedule.OFF

        self.schedule = str(schedule).strip().lower()
        if self.schedule not in SUPABIRD_SCHEDULES:
            msg = "An invalid SupaBird schedule was specified: {}".format(
                schedule
            )
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform SupaBird Notification."""

        # Prepare our payload
        payload: dict[str, Any] = {"text": body}

        if self.social_set:
            payload["social_set"] = self.social_set

        if self.networks:
            payload["networks"] = self.networks

        if self.schedule == SupaBirdSchedule.NEXT_SLOT:
            url = "{}/posts".format(self.api_url)
            payload["next_slot"] = True

        else:
            url = "{}/drafts".format(self.api_url)

        self.logger.debug("SupaBird Payload: %r", payload)

        # Always call throttle before any remote server i/o is made
        self.throttle()

        status_code, content, retry_after = self._request(url, payload)

        if status_code == requests.codes.too_many_requests:
            if retry_after is None or retry_after > self.retry_after_max:
                self.logger.warning(
                    "SupaBird rate limit reached; the notification was not "
                    "saved. Try again %s.",
                    "later"
                    if retry_after is None
                    else "in {:.0f}s".format(retry_after),
                )
                return False

            # A rate limited request changed nothing, so it is safe to repeat
            self.logger.warning(
                "SupaBird rate limit reached; retrying in %.0fs.", retry_after
            )
            self.throttle(wait=retry_after)
            status_code, content, retry_after = self._request(url, payload)

        if status_code is None:
            return False

        if status_code == requests.codes.accepted:
            return self._wait_for_job(content.get("job_id"))

        if status_code not in (requests.codes.ok, requests.codes.created):
            self._log_error(status_code, content)
            return False

        self._log_success(content)
        return True

    def _request(
        self, url: str, payload: Optional[dict[str, Any]] = None
    ) -> tuple[Optional[int], dict[str, Any], Optional[float]]:
        """Performs a POST (when there is a payload) or a GET.

        Returns the status code (None on a connection problem), the JSON
        response and the number of seconds found in Retry-After.
        """

        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Authorization": "Bearer {}".format(self.apikey),
        }

        if payload is not None:
            headers["Content-Type"] = "application/json"

        self.logger.debug(
            "SupaBird %s URL: %s (cert_verify=%r)",
            "GET" if payload is None else "POST",
            url,
            self.verify_certificate,
        )

        try:
            if payload is None:
                r = requests.get(
                    url,
                    headers=headers,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )

            else:
                r = requests.post(
                    url,
                    data=dumps(payload),
                    headers=headers,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending SupaBird notification."
            )
            if payload is not None:
                self.logger.warning(
                    "SupaBird may still have received it; check your drafts "
                    "and scheduled posts before sending it again."
                )
            self.logger.debug("Socket Exception: %s", str(e))
            return (None, {}, None)

        try:
            content = loads(r.content)

        except (AttributeError, TypeError, ValueError):
            # ValueError = r.content is not valid JSON
            # TypeError = r.content is None
            # AttributeError = r is None
            content = {}

        if not isinstance(content, dict):
            # A JSON value that is not an object carries no details
            content = {}

        retry_after = None
        if r.status_code == requests.codes.too_many_requests:
            # The header may be missing or unreadable
            with suppress(AttributeError, TypeError, ValueError):
                retry_after = max(1.0, float(r.headers.get("Retry-After")))

        if r.status_code >= requests.codes.bad_request:
            self.logger.debug(
                "Response Details:\r\n%r", (r.content or b"")[:2000]
            )

        return (r.status_code, content, retry_after)

    def _wait_for_job(self, job_id: Any) -> bool:
        """Follows a slow request (202 Accepted) until its job has ended."""

        job_id = validate_regex(job_id, r"^[a-z0-9_-]{1,128}$", "i")
        if not job_id:
            self.logger.warning(
                "SupaBird accepted the notification but returned no job id; "
                "check SupaBird before sending it again."
            )
            return False

        url = "{}/jobs/{}".format(self.api_url, job_id)
        wait = self.job_poll_interval

        for _attempt in range(self.job_poll_attempts):
            time.sleep(wait)
            wait = self.job_poll_interval

            status_code, content, retry_after = self._request(url)

            if status_code == requests.codes.too_many_requests:
                wait = min(retry_after or wait, self.retry_after_max)
                continue

            if status_code != requests.codes.ok:
                if status_code is not None:
                    self._log_error(status_code, content)
                break

            status = content.get("status")
            if status == "running":
                continue

            result = content.get("result")
            if not isinstance(result, dict):
                result = {}

            try:
                http_status = int(content.get("http_status"))

            except (TypeError, ValueError):
                http_status = requests.codes.ok

            if status == "completed" and http_status < 300:
                self._log_success(result)
                return True

            error = content.get("error")
            if not result and error:
                result = (
                    error if isinstance(error, dict) else {"message": error}
                )

            self._log_error(http_status, result)
            return False

        self.logger.warning(
            "SupaBird has not confirmed the notification (job %s); check "
            "SupaBird before sending it again.",
            job_id,
        )
        return False

    def _log_success(self, content: dict[str, Any]) -> None:
        """Reports what SupaBird did with the notification."""

        if self.schedule == SupaBirdSchedule.OFF:
            self.logger.info(
                "Saved SupaBird draft %s.", content.get("id", "(no id)")
            )

        else:
            self.logger.info(
                "Scheduled SupaBird post %s for %s.",
                content.get("id", "(no id)"),
                content.get("scheduled_at", "the next free slot"),
            )

        # Networks that could not take the post
        cross_post = content.get("cross_post")
        skipped = (
            cross_post.get("skipped") if isinstance(cross_post, dict) else None
        )
        for entry in (content.get("warnings"), skipped):
            if not isinstance(entry, list):
                continue

            for item in entry:
                if isinstance(item, dict):
                    self.logger.warning(
                        "SupaBird %s: %s",
                        item.get("network", "warning"),
                        item.get("reason")
                        or item.get("message")
                        or "No details given.",
                    )

    def _log_error(self, status_code: int, content: dict[str, Any]) -> None:
        """Logs why SupaBird refused a request."""

        code = content.get("error", "unknown")
        message = content.get("message", "No details given.")
        status_str = NotifySupaBird.http_response_code_lookup(status_code)

        self.logger.warning(
            "Failed to send SupaBird notification: %s%serror=%s, code=%s: %s",
            status_str,
            ", " if status_str else "",
            status_code,
            code,
            message,
        )

        if code == "plan_required":
            self.logger.warning(
                "The SupaBird API needs a paid or trial account."
            )

        elif code == "social_set_required":
            sets = content.get("social_sets")
            names = [
                str(entry.get("name") if isinstance(entry, dict) else entry)
                for entry in (sets if isinstance(sets, list) else [])
            ]
            self.logger.warning(
                "Your SupaBird account has several social sets; name one in "
                "the URL, such as supabird://apikey/SetName%s",
                " (yours: {})".format(", ".join(names)) if names else "",
            )

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.apikey)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params: dict[str, Any] = {}

        if self.networks:
            params["networks"] = ",".join(self.networks)

        if self.schedule != SupaBirdSchedule.OFF:
            params["schedule"] = self.schedule

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        social_set = ""
        if self.social_set:
            social_set = "{}/".format(
                NotifySupaBird.quote(self.social_set, safe="")
            )

        return "{schema}://{apikey}/{social_set}?{params}".format(
            schema=self.secure_protocol,
            apikey=self.pprint(self.apikey, privacy, safe=""),
            social_set=social_set,
            params=NotifySupaBird.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early
            return results

        # Support ?key= and ?apikey= so the key can be set in yaml
        if "key" in results["qsd"] and results["qsd"]["key"]:
            results["apikey"] = NotifySupaBird.unquote(results["qsd"]["key"])

        elif "apikey" in results["qsd"] and results["qsd"]["apikey"]:
            results["apikey"] = NotifySupaBird.unquote(
                results["qsd"]["apikey"]
            )

        else:
            results["apikey"] = NotifySupaBird.unquote(results["host"])

        # The social set is the first path entry, or ?set=
        entries = NotifySupaBird.split_path(results["fullpath"])
        if "set" in results["qsd"] and results["qsd"]["set"]:
            results["social_set"] = NotifySupaBird.unquote(
                results["qsd"]["set"]
            )

        elif entries:
            results["social_set"] = entries[0]

        if "networks" in results["qsd"] and results["qsd"]["networks"]:
            results["networks"] = NotifySupaBird.parse_list(
                results["qsd"]["networks"]
            )

        if "schedule" in results["qsd"] and results["qsd"]["schedule"]:
            results["schedule"] = NotifySupaBird.unquote(
                results["qsd"]["schedule"]
            )

        return results
