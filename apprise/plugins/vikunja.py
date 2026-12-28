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

# Vikunja is a to-do list and task manager.  You can host it yourself or
# use Vikunja Cloud (https://vikunja.cloud).
#
#  1. Sign in to Vikunja and open Settings > API Tokens.
#  2. Create a token and click the Task Management preset.  It covers
#     everything below except Projects: Projectusers, which you also tick
#     when using ?assignees=.  Or tick only the permissions you use, as
#     they are named on that page:
#     - Tasks: Create (to create a new task in a project)
#     - Projects: Read All (to find a project by its name)
#     - Tasks Comments: Create (to comment on an existing task)
#     - Tasks: Read One and Update (when using ?update=append, timestamp
#       or replace)
#     - Labels: Read All and Create, and Tasks Labels: Update Bulk
#       (when using ?labels=)
#     - Projects: Projectusers, and Tasks Assignees: Update Bulk
#       (when using ?assignees=)
#     - Tasks Attachments: Create (to upload attachments)
#  3. Copy the token; it starts with tk_
#
#  Each notification can go to one or more places:
#  - A project, by its name or ID with a # in front (#Home or #5), gets a
#    new task.  The # is optional for a name.
#  - A task, by its ID alone (42), gets a new comment, or with ?update=
#    the message is added to (or replaces) its description instead.  A
#    task ID is the number at the end of the task's web address
#    (https://vikunja.example.com/tasks/42).
#
#  Your Apprise URL should be assembled as:
#     vikunjas://{token}/#{project}/{task}           (Vikunja Cloud)
#     vikunjas://{token}@{host}/#{project}/{task}    (your own server)
#
# Resources:
# - https://vikunja.io/docs/api-tokens/
# - https://try.vikunja.io/api/v1/docs

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
from json import dumps, loads
import re
from typing import Any, Optional

import requests

from ..attachment.base import AttachBase
from ..common import NotifyFormat, NotifyType, PersistentStoreMode
from ..conversion import html_to_text
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import (
    is_hostname,
    parse_bool,
    parse_choice,
    parse_list,
    validate_regex,
)
from .base import NotifyBase

# Vikunja priorities, as shown in its web interface
VIKUNJA_PRIORITIES = {
    "low": 1,
    "medium": 2,
    "high": 3,
    "urgent": 4,
    "now": 5,
}

# Our priorities by name, by the number Vikunja's API uses, or as "DO NOW"
# (how Vikunja shows the highest one; spaces and dashes are dropped first)
VIKUNJA_PRIORITY_MAP = dict(
    VIKUNJA_PRIORITIES,
    donow=VIKUNJA_PRIORITIES["now"],
    **{str(v): v for v in VIKUNJA_PRIORITIES.values()},
)

# The priority a new task gets when ?priority= is not set
VIKUNJA_PRIORITY_BY_TYPE = {
    NotifyType.INFO: VIKUNJA_PRIORITIES["low"],
    NotifyType.SUCCESS: VIKUNJA_PRIORITIES["low"],
    NotifyType.WARNING: VIKUNJA_PRIORITIES["high"],
    NotifyType.FAILURE: VIKUNJA_PRIORITIES["urgent"],
}

# A time span such as 30m, 2h, 1d or 1w.  A plain number is in minutes.
# Surrounding spaces are stripped before it is matched.
IS_TIME_SPAN = re.compile(
    r"^(?P<value>[0-9]{1,4})\s*(?P<unit>[smhdw]?)$", re.I
)

# The seconds in one of each time span unit
TIME_SPAN_UNITS = {
    "s": 1,
    "m": 60,
    "h": 60 * 60,
    "d": 60 * 60 * 24,
    "w": 60 * 60 * 24 * 7,
}

# A Vikunja project or task ID
IS_ID = re.compile(r"^[1-9][0-9]{0,18}$")

# HTML that starts with a block of its own (a paragraph, heading, list...)
IS_HTML_BLOCK = re.compile(
    r"^\s*<(p|h[1-6]|ul|ol|pre|blockquote|table|div|hr)\b", re.I
)


def split_names(value: Any) -> list[str]:
    """Return the names in ``value``, split on commas only.

    - Spaces, brackets and semicolons stay part of a name.
    - A list (even one inside another, as YAML can give) is read entry by
      entry.
    """
    if value is None:
        return []

    if isinstance(value, (list, tuple, set)):
        # Read each entry in turn
        return [name for entry in value for name in split_names(entry)]

    # Split on commas and drop the blank names
    return [x.strip() for x in str(value).split(",") if x.strip()]


# The kinds of places a notification can go
TARGET_PROJECT = "project"
TARGET_TASK = "task"

# The address of Vikunja Cloud
VIKUNJA_CLOUD_HOST = "app.vikunja.cloud"


class VikunjaMode:
    """Tracks where the Vikunja plugin sends to."""

    # Vikunja Cloud, the hosted service
    CLOUD = "cloud"

    # A Vikunja server of your own
    PRIVATE = "private"


# Define our Vikunja Modes
VIKUNJA_MODES = (
    VikunjaMode.CLOUD,
    VikunjaMode.PRIVATE,
)


class VikunjaUpdate:
    """How a notification changes a task that already exists."""

    # Add the message as a new comment
    COMMENT = "comment"

    # Add the message to the end of the task description
    APPEND = "append"

    # The same, with the date and time written above it
    TIMESTAMP = "timestamp"

    # Use the message as the task's new title and description
    REPLACE = "replace"


# Define our ways of updating a task
VIKUNJA_UPDATES = (
    VikunjaUpdate.COMMENT,
    VikunjaUpdate.APPEND,
    VikunjaUpdate.TIMESTAMP,
    VikunjaUpdate.REPLACE,
)


class NotifyVikunja(NotifyBase):
    """A wrapper for Vikunja Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Vikunja"

    # The services URL
    service_url = "https://vikunja.io/"

    # The default protocol
    protocol = "vikunja"

    # The default secure protocol
    secure_protocol = "vikunjas"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/vikunja/"

    # Files are uploaded to the task as task attachments
    attachment_support = True

    # Task descriptions and comments are shown as HTML
    notify_format = NotifyFormat.HTML

    # Descriptions and comments are kept in a TEXT column (64 KiB on
    # MySQL), so stay well below it to leave room for multi-byte text.
    body_maxlen = 32768

    # Keep the project, label and user IDs we looked up so they are not
    # fetched every time
    storage_mode = PersistentStoreMode.AUTO

    # How long a looked up ID (or a refused look up) is kept.  Projects
    # are added and renamed now and then, so this stays fairly short.
    default_cache_expiry_sec = 60 * 60 * 6

    # Define object templates
    templates = (
        # Vikunja Cloud
        "{schema}://{token}/{targets}",
        # A Vikunja server of your own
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
            "token": {
                "name": _("API Token"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[a-z0-9_.-]{8,1024}$", "i"),
            },
            "target_project": {
                "name": _("Project"),
                "type": "string",
                "prefix": "#",
                "map_to": "targets",
            },
            "target_task": {
                "name": _("Task ID"),
                "type": "int",
                "min": 1,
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
            "token": {
                "alias_of": "token",
            },
            "to": {
                "alias_of": "targets",
            },
            "mode": {
                "name": _("Mode"),
                "type": "choice:string",
                "values": VIKUNJA_MODES,
                "default": VikunjaMode.PRIVATE,
            },
            "update": {
                "name": _("Update Mode"),
                "type": "choice:string",
                "values": VIKUNJA_UPDATES,
                "default": VikunjaUpdate.COMMENT,
            },
            "priority": {
                "name": _("Priority"),
                "type": "choice:string",
                "values": tuple(VIKUNJA_PRIORITIES.keys()),
            },
            "due": {
                "name": _("Due In"),
                "type": "string",
            },
            "remind": {
                "name": _("Remind In"),
                "type": "list:string",
            },
            "labels": {
                "name": _("Labels"),
                "type": "list:string",
            },
            "assignees": {
                "name": _("Assignees"),
                "type": "list:string",
            },
            "assign": {
                "alias_of": "assignees",
            },
            "color": {
                "name": _("Color"),
                "type": "bool",
                "default": True,
            },
        },
    )

    def __init__(
        self,
        token: str,
        targets: Optional[Any] = None,
        mode: Optional[str] = None,
        update: Optional[str] = None,
        priority: Optional[Any] = None,
        due: Optional[str] = None,
        remind: Optional[Any] = None,
        labels: Optional[Any] = None,
        assignees: Optional[Any] = None,
        color: Optional[bool] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Vikunja Object."""
        super().__init__(**kwargs)

        # How a task that already exists is changed; first letters are
        # enough (c, a, t or r)
        self.update = (
            parse_choice(update, VIKUNJA_UPDATES)
            if update is not None and str(update).strip()
            else self.template_args["update"]["default"]
        )
        if not self.update:
            msg = f"The Vikunja update mode specified ({update}) is invalid."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # A server of our own is used whenever one was given
        self.mode = (
            parse_choice(mode, VIKUNJA_MODES)
            if mode is not None
            else (
                self.template_args["mode"]["default"]
                if self.host
                else VikunjaMode.CLOUD
            )
        )
        if not self.mode:
            msg = f"The Vikunja mode specified ({mode}) is invalid."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        if self.mode == VikunjaMode.PRIVATE and not self.host:
            # Our own server can not be reached without its address
            msg = "A Vikunja server of your own requires a host."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Our API token
        self.token = validate_regex(
            token, *self.template_tokens["token"]["regex"]
        )
        if not self.token:
            msg = "An invalid Vikunja API token was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Our projects and tasks as (kind, name or ID) pairs
        self.targets = []

        # Targets that are not valid, kept so url() writes them back
        self.invalid_targets = []

        # Project names can hold spaces and brackets, so only split on
        # commas.  A task ID may also be given as a plain number.
        for target in split_names(targets):
            if IS_ID.match(target):
                # A number on its own is a task
                self.targets.append((TARGET_TASK, int(target)))
                continue

            # Anything else is a project; the # that marks it is not part
            # of its name
            name = (target[1:] if target.startswith("#") else target).strip()
            if not name:
                self.logger.warning(
                    "Dropped invalid Vikunja project/task (%s) specified.",
                    target,
                )
                self.invalid_targets.append(target)
                continue

            self.targets.append((TARGET_PROJECT, name))

        # The priority of new tasks; None follows the message type
        self.priority = None
        if priority is not None and str(priority).strip():
            self.priority = VIKUNJA_PRIORITY_MAP.get(
                parse_choice(
                    re.sub(r"[\s_-]+", "", str(priority)),
                    VIKUNJA_PRIORITY_MAP,
                )
            )
            if not self.priority:
                msg = (
                    f"The Vikunja priority specified ({priority}) is invalid."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # How long from now a new task is due (such as 1d)
        self.due = None
        if due is not None and str(due).strip():
            self.due = self.time_span(due)
            if not self.due:
                msg = f"The Vikunja due time specified ({due}) is invalid."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # How long from now each reminder of a new task goes off
        self.remind = []
        for entry in parse_list(remind, sort=False):
            span = self.time_span(entry)
            # Vikunja checks for reminders once a minute and skips any that
            # are already in the past, so a reminder needs a minute or more.
            if not span or self.time_span_sec(span) < 60:
                msg = (
                    f"The Vikunja reminder specified ({entry}) is invalid;"
                    " use 1 minute or more."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            self.remind.append(span)

        # The names of the labels to add to new tasks
        self.labels = split_names(labels)

        # The users to assign new tasks to; a leading @ is optional and a
        # full name keeps its spaces
        self.assignees = [
            x[1:] if x.startswith("@") else x for x in split_names(assignees)
        ]

        # Color new tasks by message type
        self.color_by_type = (
            self.template_args["color"]["default"]
            if color is None
            else parse_bool(color)
        )

    @staticmethod
    def time_span(value: Any) -> Optional[str]:
        """Return ``value`` as a tidy time span (such as 30m), or None."""
        # Read the number and its unit
        result = IS_TIME_SPAN.match(str(value).strip())
        if not result or not int(result.group("value")):
            return None

        # A plain number is in minutes
        return "{}{}".format(
            int(result.group("value")),
            (result.group("unit") or "m").lower(),
        )

    @staticmethod
    def time_span_sec(span: str) -> int:
        """Return the seconds in a span made by ``time_span()``."""
        # The last character is always the unit
        return int(span[:-1]) * TIME_SPAN_UNITS[span[-1]]

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        attach: Optional[list[AttachBase]] = None,
        **kwargs: Any,
    ) -> bool:
        """Perform Vikunja Notification."""

        if not self.targets:
            # There is nowhere to send our notification
            self.logger.warning(
                "There are no Vikunja projects or tasks to notify."
            )
            return False

        # Initialize our has_error flag
        has_error = False

        for target in self.targets:
            # Skip a target that already accepted this message so a retry
            # does not deliver it twice.
            if self.is_delivered(target):
                continue

            # Update a task, or create a new one in a project
            task_id = (
                self._update_task(target, body, title)
                if target[0] == TARGET_TASK
                else self._new_task(target, body, title, notify_type)
            )

            if task_id is None or (
                attach
                and self.attachment_support
                and not self._attach(task_id, target, attach)
            ):
                # Mark our failure
                has_error = True
                continue

            # Delivered; a retry can safely skip this target.
            self.mark_delivered(target)
            self.logger.info(
                "Sent Vikunja notification to %s %s.", target[0], target[1]
            )

        return not has_error

    def _update_task(
        self, target: tuple[str, Any], body: str, title: str
    ) -> Optional[int]:
        """Update the task ``target`` with our message; return its ID, or
        None."""

        # Skip the update if an earlier attempt already made it
        task_id = target[1]
        key = ("update", target)
        if self.is_delivered(key):
            return task_id

        if not (title.strip() or body.strip()):
            # There is nothing to write (Vikunja refuses an empty comment);
            # a message that only sends attachments goes straight to them.
            return task_id

        # Vikunja refuses an update to a task that does not exist
        if not (
            self._send(
                "put",
                f"tasks/{task_id}/comments",
                {"comment": self._with_title(body, title)},
            )[0]
            if self.update == VikunjaUpdate.COMMENT
            else self._edit_task(task_id, body, title)
        ):
            return None

        self.mark_delivered(key)
        return task_id

    def _edit_task(self, task_id: int, body: str, title: str) -> bool:
        """Change the description of ``task_id`` (and its title when
        replacing it); return True if it was saved."""

        # Vikunja empties every field an update leaves out, so start from
        # the whole task as it is now and only change what we must.
        ok, task, _ = self._send("get", f"tasks/{task_id}", throttle=False)
        if not ok or not isinstance(task, dict):
            return False

        if self.update == VikunjaUpdate.REPLACE:
            # Only replace what the message has, so a message without a
            # title keeps the task's own
            if title:
                task["title"] = title[: self.title_maxlen]

            if body:
                task["description"] = body

        else:
            # The time it was added goes above the message, in our timezone
            stamp = (
                "<p><strong>{}:</strong></p>".format(
                    datetime.now(self.tzinfo).strftime("%Y-%m-%d %H:%M:%S")
                )
                if self.update == VikunjaUpdate.TIMESTAMP
                else ""
            )

            # The message starts on a new line below what is there; plain
            # text has no paragraph of its own, so it is given one
            message = self._with_title(body, title)
            if not IS_HTML_BLOCK.match(message):
                message = f"<p>{message}</p>"

            task["description"] = "{}{}{}".format(
                task.get("description") or "", stamp, message
            )

        # Save the task
        return self._send("post", f"tasks/{task_id}", task)[0]

    def _with_title(self, body: str, title: str) -> str:
        """Return ``body`` led by ``title`` in bold, as a comment or a
        description has no title field of its own."""
        return (
            "<p><strong>{}</strong></p>{}".format(
                self.escape_html(title, whitespace=False), body
            )
            if title
            else body
        )

    def _new_task(
        self,
        target: tuple[str, Any],
        body: str,
        title: str,
        notify_type: NotifyType,
    ) -> Optional[int]:
        """Create a task in the project ``target``; return its ID, or None.

        A retry reuses the task an earlier attempt created.
        """

        # Find our project, labels and assignees before making anything,
        # so a failed lookup leaves no half-finished task behind.
        name = target[1]
        project_id = self._project_id(name)
        if project_id is None:
            # We could not find our project
            return None

        # Skip the labels if an earlier attempt already added them
        label_ids = []
        if self.labels and not self.is_delivered(("labels", target)):
            label_ids = self._label_ids()
            if label_ids is None:
                # We could not find or create our labels
                return None

        # Skip the assignees if an earlier attempt already added them
        user_ids = []
        if self.assignees and not self.is_delivered(("assignees", target)):
            user_ids = self._user_ids(project_id)
            if user_ids is None:
                # We could not find everyone to assign
                return None

        # Reuse a task an earlier attempt already created, so a retry only
        # finishes its labels, assignees and attachments.
        task_id = self.recall(target)
        if task_id is None:
            task_id = self._create_task(
                project_id, name, body, title, notify_type
            )
            if task_id is None:
                # We could not create our task
                return None

            self.remember(target, task_id)

        for key, ids, stale in (
            (
                "labels",
                label_ids,
                [self._cache_key("label", x) for x in self.labels],
            ),
            (
                "assignees",
                user_ids,
                [f"users_{project_id}"]
                + [self._cache_key("user", x) for x in self.assignees],
            ),
        ):
            if not ids:
                # There is nothing (left) to add
                continue

            # Add them all at once
            if not self._send(
                "post",
                f"tasks/{task_id}/{key}/bulk",
                {key: [{"id": x} for x in ids]},
            )[0]:
                # One may have been deleted or lost access since we cached
                # it, so look them all up again next time.
                self.store.clear(*stale)
                return None

            # These are on the task now; a retry can skip them
            self.mark_delivered((key, target))

        return task_id

    def _create_task(
        self,
        project_id: int,
        name: str,
        body: str,
        title: str,
        notify_type: NotifyType,
    ) -> Optional[int]:
        """Create a task in ``project_id`` and return its ID, or None."""

        # A task needs a title; fall back to the first line of the body
        task_title = title or next(
            (
                line.strip()
                for line in html_to_text(body).splitlines()
                if line.strip()
            ),
            self.app_desc,
        )

        # All times are sent in UTC
        now = datetime.now(timezone.utc)
        fmt = "%Y-%m-%dT%H:%M:%SZ"

        # Prepare the new task
        task = {
            "title": task_title[: self.title_maxlen],
            "description": body,
            "priority": self.priority or VIKUNJA_PRIORITY_BY_TYPE[notify_type],
        }

        if self.color_by_type:
            # Vikunja stores the color without its leading #
            task["hex_color"] = self.color(notify_type).lstrip("#")

        if self.due:
            # The due date is a set time from now
            task["due_date"] = (
                now + timedelta(seconds=self.time_span_sec(self.due))
            ).strftime(fmt)

        if self.remind:
            # Each reminder is a set time from now
            task["reminders"] = [
                {
                    "reminder": (
                        now + timedelta(seconds=self.time_span_sec(span))
                    ).strftime(fmt)
                }
                for span in self.remind
            ]

        # Create our task
        ok, content, _ = self._send(
            "put", f"projects/{project_id}/tasks", task
        )
        task_id = (
            content.get("id") if ok and isinstance(content, dict) else None
        )
        if not task_id:
            # The project may have been renamed or deleted since we cached
            # it, so look it up again next time.
            self.store.clear(self._cache_key("project", name))
            return None

        return task_id

    def _project_id(self, name: str) -> Optional[int]:
        """Return the ID of the project ``name``, looking it up if needed."""

        # A number is already a project ID
        if IS_ID.match(name):
            return int(name)

        # Match the title first, then the short project identifier
        ok, project_id = self._find_id(
            "project", name, "projects", ("title", "identifier")
        )
        if ok and not project_id:
            self.logger.warning("The Vikunja project %s was not found.", name)

        return project_id

    def _user_ids(self, project_id: int) -> Optional[list[int]]:
        """Return the IDs of our assignees, or None if one is missing.

        An assignee that can not be looked up at all is left off.
        """

        # Only users who can see the project can be assigned, so only they
        # are listed; None when the token may not list them.
        path = f"projects/{project_id}/projectusers"
        users = self._project_users(project_id)

        user_ids = []
        for name in self.assignees:
            # Vikunja hides the emails in its user list, but shows one that
            # is searched for exactly, so an email is searched on its own.
            # Otherwise the username wins over the full name.
            ok, user_id = (
                self._find_id("user", name, path, ("email",))
                if "@" in name
                else (
                    users is not None,
                    self._match(users or [], name, ("username", "name")),
                )
            )

            if not user_id and IS_ID.match(name):
                # A number is passed on as a user ID for Vikunja to check
                user_id = int(name)

            if not user_id:
                if ok:
                    self.logger.warning(
                        "The Vikunja user %s was not found, or can not see"
                        " the project.",
                        name,
                    )

                    # They may have been given access since we fetched the
                    # list, so fetch it again next time.
                    self.store.clear(f"users_{project_id}")
                    return None

                # Without the user list there is no telling who this is
                self.logger.debug(
                    "Skipped Vikunja assignee %s; users could not be listed.",
                    name,
                )
                continue

            user_ids.append(user_id)

        return user_ids

    def _project_users(
        self, project_id: int
    ) -> Optional[list[dict[str, Any]]]:
        """Return everyone who can see ``project_id``, or None if they can
        not be listed."""

        # Use the list we fetched before when we have it
        key = f"users_{project_id}"
        users = self.store.get(key)
        if users is not None:
            return users

        # Without a search, Vikunja lists them all at once
        users = self._list("user", f"projects/{project_id}/projectusers")
        if users is None:
            return None

        # Only keep what we match on, and remember it for next time
        users = [
            {field: x.get(field) for field in ("id", "username", "name")}
            for x in users
        ]
        self.store.set(key, users, expires=self.default_cache_expiry_sec)
        return users

    def _label_ids(self) -> Optional[list[int]]:
        """Return the IDs of our labels, creating any that are missing.

        A label that can not be looked up is left off.
        """

        label_ids = []
        for name in self.labels:
            # Look for the label by its title
            ok, label_id = self._find_id("label", name, "labels", ("title",))
            if not ok:
                # Without the lookup we can not tell if it exists already
                self.logger.debug(
                    "Skipped Vikunja label %s; labels could not be listed.",
                    name,
                )
                continue

            if not label_id:
                # The label does not exist yet, so create it
                ok, content, _ = self._send(
                    "put", "labels", {"title": name}, throttle=False
                )
                label_id = (
                    content.get("id")
                    if ok and isinstance(content, dict)
                    else None
                )
                if not label_id:
                    self.logger.warning(
                        "Could not create the Vikunja label %s.", name
                    )
                    return None

                # Remember this label for next time
                self.store.set(
                    self._cache_key("label", name),
                    label_id,
                    expires=self.default_cache_expiry_sec,
                )

            label_ids.append(label_id)

        return label_ids

    def _find_id(
        self, kind: str, name: str, path: str, fields: tuple[str, ...]
    ) -> tuple[bool, Optional[int]]:
        """Find the ``kind`` called ``name``; return the search's success
        and its ID (None when nothing matched)."""

        # Use the ID we found before when we have it
        key = self._cache_key(kind, name)
        found = self.store.get(key)
        if found is not None:
            return (True, found)

        # Search for it; the search also returns entries that only contain
        # our name, so look for an exact match.
        entries = self._list(kind, path, name)
        if entries is None:
            return (False, None)

        found = self._match(entries, name, fields)
        if found:
            # Remember it for next time
            self.store.set(key, found, expires=self.default_cache_expiry_sec)

        return (True, found)

    def _list(
        self, kind: str, path: str, search: Optional[str] = None
    ) -> Optional[list[dict[str, Any]]]:
        """Return the entries Vikunja lists at ``path``, or None if it
        would not list them."""

        # Do not ask again while our token is known to be refused
        denied = f"{kind}_denied"
        if self.store.get(denied):
            self.logger.debug(
                "Skipped Vikunja %s lookup; the API token was refused.", kind
            )
            return None

        # A failed lookup is not an error of its own, so it is kept quiet
        ok, content, status = self._send(
            "get",
            path,
            params={"s": search} if search else None,
            throttle=False,
            quiet=True,
        )
        if not ok:
            if status == requests.codes.unauthorized:
                # Vikunja answers 401 when the token lacks the permission,
                # so remember that instead of asking every time.
                self.store.set(
                    denied, True, expires=self.default_cache_expiry_sec
                )

            return None

        # Only keep the entries we can read
        return [
            x
            for x in (content if isinstance(content, list) else [])
            if isinstance(x, dict)
        ]

    @staticmethod
    def _match(
        entries: list[dict[str, Any]], name: str, fields: tuple[str, ...]
    ) -> Optional[int]:
        """Return the ID of the first entry with ``name`` in ``fields``."""
        # Check each field in turn, ignoring case
        return next(
            (
                x.get("id")
                for field in fields
                for x in entries
                if str(x.get(field) or "").lower() == name.lower()
            ),
            None,
        )

    def _attach(
        self,
        task_id: int,
        target: tuple[str, Any],
        attach: list[AttachBase],
    ) -> bool:
        """Upload each attachment to ``task_id``; return True if all were."""

        for no, attachment in enumerate(attach, start=1):
            # Skip a file an earlier attempt already uploaded
            key = ("attach", target, no)
            if self.is_delivered(key):
                continue

            # Perform some simple error checking
            if not attachment:
                # We could not access the attachment
                self.logger.warning(
                    "Could not access Vikunja attachment %s.",
                    attachment.url(privacy=True),
                )
                return False

            try:
                # Open our attachment
                handle = attachment.open()

            except OSError as e:
                # We could not read the attachment
                self.logger.warning(
                    "An I/O error occurred while reading %s.",
                    attachment.name or "attachment",
                )
                self.logger.debug("I/O Exception: %s", str(e))
                return False

            try:
                # Upload our file; _send() handles connection errors
                ok, content, _ = self._send(
                    "put",
                    f"tasks/{task_id}/attachments",
                    files={
                        "files": (
                            attachment.name or f"file{no:03}.dat",
                            handle,
                            attachment.mimetype,
                        ),
                    },
                )

            finally:
                # Close our file whether we succeeded or failed
                handle.close()

            # Vikunja answers 200 even when a file was refused, and lists
            # the refusal under "errors".
            errors = content.get("errors") if isinstance(content, dict) else []
            if not ok or errors:
                if errors:
                    self.logger.warning(
                        "Vikunja refused attachment %s: %s",
                        attachment.name or "attachment",
                        errors[0].get("message")
                        if isinstance(errors[0], dict)
                        else errors[0],
                    )
                return False

            # This file is on the task now
            self.mark_delivered(key)

        return True

    @staticmethod
    def _cache_key(kind: str, name: str) -> str:
        """Return the persistent store key for a ``kind`` called ``name``."""
        # Names can hold any character, so hash them
        return "{}_{}".format(
            kind,
            hashlib.sha256(name.lower().encode("utf-8")).hexdigest()[:20],
        )

    def _send(
        self,
        method: str,
        path: str,
        payload: Optional[dict[str, Any]] = None,
        params: Optional[dict[str, str]] = None,
        files: Optional[dict[str, Any]] = None,
        throttle: bool = True,
        quiet: bool = False,
    ) -> tuple[bool, Any, Optional[int]]:
        """Call the Vikunja API; return its success, its parsed reply and
        its status code (None when it could not be reached).

        A ``quiet`` failure is only written to the debug log.
        """

        # Where our failures are written
        log = self.logger.debug if quiet else self.logger.warning

        # Prepare our URL; Vikunja Cloud is only reached over https
        url = (
            f"https://{VIKUNJA_CLOUD_HOST}/api/v1/{path}"
            if self.mode == VikunjaMode.CLOUD
            else "{schema}://{host}{port}/api/v1/{path}".format(
                schema="https" if self.secure else "http",
                host=self.host,
                port=f":{self.port}" if self.port else "",
                path=path,
            )
        )

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Authorization": f"Bearer {self.token}",
        }

        if files is None:
            # requests sets its own Content-Type when uploading a file
            headers["Content-Type"] = "application/json"

        self.logger.debug(
            "Vikunja %s URL: %s (cert_verify=%r)",
            method.upper(),
            url,
            self.verify_certificate,
        )
        self.logger.debug("Vikunja Payload: %s", payload)

        if throttle:
            # Lookups skip this; everything that delivers waits its turn
            self.throttle()

        # Initialize our response object
        content = {}

        try:
            r = getattr(requests, method)(
                url,
                data=dumps(payload) if payload is not None else None,
                params=params,
                headers=headers,
                files=files,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            try:
                content = loads(r.content)

            except (AttributeError, RecursionError, TypeError, ValueError):
                # ValueError = r.content is Unparsable
                # TypeError = r.content is None
                # AttributeError = r is None
                # RecursionError = r.content is nested too deeply
                content = {}

            if r.status_code not in (
                requests.codes.ok,
                requests.codes.created,
            ):
                # An error response looks like:
                # {"code": 4001, "message": "The task title cannot be empty."}
                message = (
                    content.get("message")
                    if isinstance(content, dict)
                    else None
                )

                # Prefer Vikunja's own explanation when it gave one
                status_str = (
                    message
                    if isinstance(message, str) and message
                    else NotifyVikunja.http_response_code_lookup(r.status_code)
                )

                log(
                    "Failed to send Vikunja request (%s): %s%serror=%s.",
                    path,
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )
                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return (False, content, r.status_code)

        except requests.RequestException as e:
            log(
                "A Connection error occurred sending Vikunja request (%s).",
                path,
            )
            self.logger.debug("Socket Exception: %s", str(e))
            return (False, content, None)

        # We were successful
        return (True, content, r.status_code)

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""
        # Always return at least 1 so the framework counts this instance
        return len(self.targets) if self.targets else 1

    @property
    def request_rate_per_sec(self) -> float:
        """Seconds to wait between requests for the active mode."""
        # Vikunja's rate limit allows 100 requests a minute per user, so
        # pace ourselves on the shared cloud service.  A server of our own
        # is the user's to manage and needs no pause.
        return 0.6 if self.mode == VikunjaMode.CLOUD else 0.0

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        # The server and the token identify the Vikunja account
        if self.mode == VikunjaMode.CLOUD:
            return (self.secure_protocol, self.mode, self.token)

        return (
            self.secure_protocol if self.secure else self.protocol,
            self.mode,
            self.host,
            self.port if self.port else (443 if self.secure else 80),
            self.token,
        )

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Our URL parameters
        params = {"mode": self.mode}

        if self.update != self.template_args["update"]["default"]:
            params["update"] = self.update

        if self.priority:
            # Write the priority by name
            params["priority"] = next(
                k for k, v in VIKUNJA_PRIORITIES.items() if v == self.priority
            )

        if self.due:
            params["due"] = self.due

        if self.remind:
            params["remind"] = ",".join(self.remind)

        if self.labels:
            params["labels"] = ",".join(self.labels)

        if self.assignees:
            params["assignees"] = ",".join(self.assignees)

        if self.color_by_type != self.template_args["color"]["default"]:
            params["color"] = "yes" if self.color_by_type else "no"

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        # A task is a number on its own and a project has a # in front.
        # The # and any slash in a name are encoded so they survive a
        # reload.
        targets = "/".join(
            [
                str(value)
                if kind == TARGET_TASK
                else NotifyVikunja.quote(f"#{value}", safe="")
                for kind, value in self.targets
            ]
            + [NotifyVikunja.quote(x, safe="") for x in self.invalid_targets]
        )

        if self.mode == VikunjaMode.CLOUD:
            # The token takes the place of the host
            return "{schema}://{token}/{targets}?{params}".format(
                schema=self.secure_protocol,
                token=self.pprint(self.token, privacy, safe=""),
                targets=targets,
                params=NotifyVikunja.urlencode(params),
            )

        return "{schema}://{token}@{host}{port}/{targets}?{params}".format(
            schema=self.secure_protocol if self.secure else self.protocol,
            token=self.pprint(self.token, privacy, safe=""),
            host=self.host,
            port=f":{self.port}" if self.port else "",
            targets=targets,
            params=NotifyVikunja.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Our projects and tasks are in the path
        results["targets"] = NotifyVikunja.split_path(results["fullpath"])

        # Support ?to= for targets; project names can hold spaces and
        # brackets, so only split on commas
        if results["qsd"].get("to"):
            results["targets"] += split_names(
                NotifyVikunja.unquote(results["qsd"]["to"])
            )

        # The API token is placed before the host; it is kept on its own
        # so it is not read twice
        results["token"] = (
            NotifyVikunja.unquote(results["user"]) if results["user"] else None
        )
        results["user"] = None

        # Allow the API token to be given as ?token= instead
        if results["qsd"].get("token"):
            results["token"] = NotifyVikunja.unquote(results["qsd"]["token"])

        # Allow our own server to be given as ?host= and ?port=, so a URL
        # (or a YAML entry) can be built from options alone
        if results["qsd"].get("host"):
            if not results.get("token") and results["host"]:
                # What sits in the host spot is really the token
                results["token"] = NotifyVikunja.unquote(results["host"])

            results["host"] = NotifyVikunja.unquote(results["qsd"]["host"])

        if results["qsd"].get("port"):
            results["port"] = NotifyVikunja.unquote(results["qsd"]["port"])

        if results["qsd"].get("mode"):
            # An explicit mode always wins
            results["mode"] = parse_choice(
                NotifyVikunja.unquote(results["qsd"]["mode"]),
                VIKUNJA_MODES,
                default=results["qsd"]["mode"],
            )

        # A token given apart from the host means our own server; otherwise
        # the host is really the token for Vikunja Cloud.  Unless it was
        # set, the mode is left for __init__() to work out from the host,
        # so a host added later (as YAML can) is still honored.
        mode = results.get("mode") or (
            VikunjaMode.PRIVATE
            if results.get("token") and results["host"]
            else VikunjaMode.CLOUD
        )

        if mode == VikunjaMode.CLOUD:
            if not results.get("token"):
                # The token was written in place of the host
                results["token"] = NotifyVikunja.unquote(results["host"])

            # Vikunja Cloud has a fixed address of its own
            results["host"] = None
            results["port"] = None

        elif mode == VikunjaMode.PRIVATE and not is_hostname(results["host"]):
            # Invalid host (or IP address) for our own server
            return None

        # How a task that exists is updated, and the options used when
        # creating a new task
        for key in (
            "update",
            "priority",
            "due",
            "remind",
            "labels",
            "assignees",
        ):
            if results["qsd"].get(key):
                results[key] = NotifyVikunja.unquote(results["qsd"][key])

        # Allow ?assign= as a short form of ?assignees=
        if results["qsd"].get("assign"):
            results["assignees"] = split_names(
                results.get("assignees")
            ) + split_names(NotifyVikunja.unquote(results["qsd"]["assign"]))

        if "color" in results["qsd"]:
            results["color"] = parse_bool(results["qsd"]["color"])

        return results
