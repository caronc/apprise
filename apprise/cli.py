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

import contextlib
import logging
import os
from os.path import exists, isfile
import platform
import re
import shutil
import sys
import tempfile
import textwrap
import time

import click

from . import (
    Apprise,
    AppriseAsset,
    AppriseConfig,
    AppriseResultStatus,
    NotificationManager,
    NotifyTemplate,
    PersistentStore,
    __copyright__,
    __license__,
    __title__,
    __version__,
)
from .apprise import (
    abandoned_call_descriptions,
    any_abandoned_calls_still_running,
)
from .common import (
    NOTIFY_FORMATS,
    NOTIFY_TYPES,
    PERSISTENT_STORE_MODES,
    NotifyFormat,
    NotifyType,
    PersistentStoreMode,
    PersistentStoreState,
)
from .logger import logger
from .utils.disk import bytes_to_str, dir_size, path_decode
from .utils.email import (
    EMAIL_ATTACH_MAX,
    email_attachments,
    email_to_notification,
)
from .utils.parse import GET_SCHEMA_RE, parse_list
from .utils.template import TEMPLATE_NAME_RE, normalize_name

# By default we allow looking 1 level down recursively in Apprise configuration
# files.
DEFAULT_RECURSION_DEPTH = 1

# Defines the environment variable to parse if defined. This is ONLY
# Referenced if:
# - No Configuration Files were found/loaded/specified
# - No URLs were provided directly into the CLI Call
DEFAULT_ENV_APPRISE_URLS = "APPRISE_URLS"

# Defines the override path for the configuration files read
DEFAULT_ENV_APPRISE_CONFIG_PATH = "APPRISE_CONFIG_PATH"

# Defines the override path for the plugins to load
DEFAULT_ENV_APPRISE_PLUGIN_PATH = "APPRISE_PLUGIN_PATH"

# Defines the override path for the persistent storage
DEFAULT_ENV_APPRISE_STORAGE_PATH = "APPRISE_STORAGE_PATH"

# Environment variable controlling the storage retention period
DEFAULT_ENV_APPRISE_STORAGE_PRUNE_DAYS = "APPRISE_STORAGE_PRUNE_DAYS"

# Environment variable controlling generated storage URL ID length
DEFAULT_ENV_APPRISE_STORAGE_UID_LENGTH = "APPRISE_STORAGE_UID_LENGTH"

# Environment variables holding a value that is not a valid number, as
# (name, value).  main() reports them and exits instead of guessing.
INVALID_ENV: list[tuple[str, str]] = []


def _env_int(name: str, default: int) -> int:
    """Return environment variable ``name`` as an int, else ``default``."""
    # An unset or empty variable quietly uses the default
    value = os.environ.get(name, "").strip()
    if not value:
        return default

    try:
        return int(value)

    except ValueError:
        # Let the module load so main() can explain the problem clearly
        INVALID_ENV.append((name, value))
        return default


# Default number of days to prune persistent storage
DEFAULT_STORAGE_PRUNE_DAYS = _env_int(
    DEFAULT_ENV_APPRISE_STORAGE_PRUNE_DAYS, 30
)

# The default URL ID Length
DEFAULT_STORAGE_UID_LENGTH = _env_int(
    DEFAULT_ENV_APPRISE_STORAGE_UID_LENGTH, 8
)

# Grace period for abandoned service calls to finish before forced exit.
# Normal interpreter shutdown would otherwise wait on those threads.
CLI_TIMEOUT_EXIT_GRACE_SECONDS = 5.0

# Poll interval while waiting for abandoned service calls to finish.
CLI_TIMEOUT_EXIT_POLL_INTERVAL = 0.25

# Defines our click context settings adding -h to the additional options that
# can be specified to get the help menu to come up
CONTEXT_SETTINGS = {"help_option_names": ["-h", "--help"]}

# Define our default configuration we use if nothing is otherwise specified
DEFAULT_CONFIG_PATHS = (
    # Legacy Path Support
    "~/.apprise",
    "~/.apprise.conf",
    "~/.apprise.yml",
    "~/.apprise.yaml",
    "~/.config/apprise",
    "~/.config/apprise.conf",
    "~/.config/apprise.yml",
    "~/.config/apprise.yaml",
    # Plugin Support Extended Directory Search Paths
    "~/.apprise/apprise",
    "~/.apprise/apprise.conf",
    "~/.apprise/apprise.yml",
    "~/.apprise/apprise.yaml",
    "~/.config/apprise/apprise",
    "~/.config/apprise/apprise.conf",
    "~/.config/apprise/apprise.yml",
    "~/.config/apprise/apprise.yaml",
    # Global Configuration File Support
    "/etc/apprise",
    "/etc/apprise.yml",
    "/etc/apprise.yaml",
    "/etc/apprise/apprise",
    "/etc/apprise/apprise.conf",
    "/etc/apprise/apprise.yml",
    "/etc/apprise/apprise.yaml",
)

# Define our paths to search for plugins
DEFAULT_PLUGIN_PATHS = (
    "~/.apprise/plugins",
    "~/.config/apprise/plugins",
    # Global Plugin Support
    "/var/lib/apprise/plugins",
)


#
# General Options and Defaults
#
DEFAULT_NOTIFY_TYPE = NotifyType.INFO

NOTIFY_TYPE_CHOICES: tuple[NotifyType, ...] = (
    NotifyType.INFO,
    NotifyType.SUCCESS,
    NotifyType.WARNING,
    NotifyType.FAILURE,
)

DEFAULT_NOTIFY_FORMAT = NotifyFormat.TEXT

NOTIFY_FORMAT_CHOICES: tuple[NotifyFormat, ...] = (
    NotifyFormat.TEXT,
    NotifyFormat.MARKDOWN,
    NotifyFormat.HTML,
)


#
# Exit Codes
#
class ExitCodeMode:
    """How the CLI reports its outcome as an exit code."""

    # Apprise's own exit codes (see AppriseResultStatus)
    APPRISE = "apprise"

    # The <sysexits.h> codes a mail transfer agent acts on
    SYSEXITS = "sysexits"


EXIT_CODE_MODES = (
    ExitCodeMode.APPRISE,
    ExitCodeMode.SYSEXITS,
)

# <sysexits.h>: the message was delivered
EX_OK = 0

# <sysexits.h>: the message itself can not be read, so the mail bounces
EX_DATAERR = 65

# <sysexits.h>: the addressee is unknown, so the mail bounces at once
EX_NOUSER = 67

# <sysexits.h>: a temporary failure, so the mail is deferred and retried
EX_TEMPFAIL = 75

# Added to the body when the email's files could not be sent with it
EMAIL_ATTACH_FAILED = "(The attachments could not be sent.)"

# Apprise cannot tell a temporary delivery failure from a permanent one, so
# a run that delivered nothing asks to be retried later.  A run that matched
# nothing to notify is permanent, since retrying it cannot help.
SYSEXITS_MAP = {
    AppriseResultStatus.SUCCESS: EX_OK,
    AppriseResultStatus.FAILURE: EX_TEMPFAIL,
    AppriseResultStatus.NOMATCH: EX_NOUSER,
    # A retry would notify every service that already has the message again,
    # so a partial delivery counts as sent.
    AppriseResultStatus.PARTIAL: EX_OK,
    AppriseResultStatus.TIMEOUT: EX_TEMPFAIL,
}

#
# Persistent Storage
#
DEFAULT_STORAGE_PATH = "~/.local/share/apprise/cache"

# Storage Mode
DEFAULT_STORAGE_MODE = PersistentStoreMode.AUTO

# Create an ordered list of options (first is default)
PERSISTENT_STORE_MODE_CHOICES: tuple[PersistentStoreMode, ...] = (
    PersistentStoreMode.AUTO,
    PersistentStoreMode.FLUSH,
    PersistentStoreMode.MEMORY,
)

# Detect Windows
if platform.system() == "Windows":
    # Default Config Search Path for Windows Users
    DEFAULT_CONFIG_PATHS = (
        "%APPDATA%\\Apprise\\apprise",
        "%APPDATA%\\Apprise\\apprise.conf",
        "%APPDATA%\\Apprise\\apprise.yml",
        "%APPDATA%\\Apprise\\apprise.yaml",
        "%LOCALAPPDATA%\\Apprise\\apprise",
        "%LOCALAPPDATA%\\Apprise\\apprise.conf",
        "%LOCALAPPDATA%\\Apprise\\apprise.yml",
        "%LOCALAPPDATA%\\Apprise\\apprise.yaml",
        #
        # Global Support
        #
        # C:\ProgramData\Apprise
        "%ALLUSERSPROFILE%\\Apprise\\apprise",
        "%ALLUSERSPROFILE%\\Apprise\\apprise.conf",
        "%ALLUSERSPROFILE%\\Apprise\\apprise.yml",
        "%ALLUSERSPROFILE%\\Apprise\\apprise.yaml",
        # C:\Program Files\Apprise
        "%PROGRAMFILES%\\Apprise\\apprise",
        "%PROGRAMFILES%\\Apprise\\apprise.conf",
        "%PROGRAMFILES%\\Apprise\\apprise.yml",
        "%PROGRAMFILES%\\Apprise\\apprise.yaml",
        # C:\Program Files\Common Files
        "%COMMONPROGRAMFILES%\\Apprise\\apprise",
        "%COMMONPROGRAMFILES%\\Apprise\\apprise.conf",
        "%COMMONPROGRAMFILES%\\Apprise\\apprise.yml",
        "%COMMONPROGRAMFILES%\\Apprise\\apprise.yaml",
    )

    # Default Plugin Search Path for Windows Users
    DEFAULT_PLUGIN_PATHS = (
        "%APPDATA%\\Apprise\\plugins",
        "%LOCALAPPDATA%\\Apprise\\plugins",
        #
        # Global Support
        #
        # C:\ProgramData\Apprise\plugins
        "%ALLUSERSPROFILE%\\Apprise\\plugins",
        # C:\Program Files\Apprise\plugins
        "%PROGRAMFILES%\\Apprise\\plugins",
        # C:\Program Files\Common Files
        "%COMMONPROGRAMFILES%\\Apprise\\plugins",
    )

    #
    # Persistent Storage
    #
    DEFAULT_STORAGE_PATH = "%APPDATA%/Apprise/cache"


class PersistentStorageMode:
    """Persistent Storage Modes."""

    # List all detected configuration loaded
    LIST = "list"

    # Prune persistent storage based on age
    PRUNE = "prune"

    # Reset all (regardless of age)
    CLEAR = "clear"


# Define the types in a list for validation purposes
PERSISTENT_STORAGE_MODES = (
    PersistentStorageMode.LIST,
    PersistentStorageMode.PRUNE,
    PersistentStorageMode.CLEAR,
)

if os.environ.get(DEFAULT_ENV_APPRISE_STORAGE_PATH, "").strip():
    # Override Default Storage Path
    DEFAULT_STORAGE_PATH = os.environ.get(DEFAULT_ENV_APPRISE_STORAGE_PATH)


def _log_runtime_env():
    """Log Python, OS, encoding, and optional-dependency versions.

    Only runs when the logger is at DEBUG level or below.
    """
    # Skip all work when DEBUG output is not enabled
    if not logger.isEnabledFor(logging.DEBUG):
        return

    import contextlib
    import locale

    # One-line environment summary
    logger.debug("Apprise: %s", __version__)
    logger.debug("Python: %s", platform.python_version())
    logger.debug("Platform: %s", platform.platform())
    logger.debug("Encoding: %s", locale.getpreferredencoding(False))

    # Collect unique runtime-dep import names from all enabled plugins
    dep_names = set()
    for module in NotificationManager():
        for plugin in module.get("plugin", ()):
            # Skip disabled plugins
            if not getattr(plugin, "enabled", True):
                continue

            fn = getattr(plugin, "runtime_deps", None)
            if not callable(fn):
                continue

            with contextlib.suppress(Exception):
                dep_names.update(fn())

    # Nothing to report
    if not dep_names:
        return

    # packages_distributions() was added in Python 3.11; on older
    # Python we skip the dep listing but the env summary above is
    # still emitted.
    try:
        from importlib.metadata import (
            PackageNotFoundError,
            packages_distributions,
            version as pkg_version,
        )

    except ImportError:
        return

    # Resolve import names -> pip distribution names, then fetch
    # versions.  packages_distributions() returns:
    #   {import_name: [dist_name, ...]}
    try:
        dist_map = packages_distributions()

    except Exception:
        return

    # Build a sorted list of "name=version" pairs for resolved packages
    resolved = []
    for name in sorted(dep_names):
        dist_names = dist_map.get(name, [])
        if not dist_names:
            # Import name not mapped to any installed distribution
            continue

        try:
            ver = pkg_version(dist_names[0])

        except (PackageNotFoundError, Exception):
            # Package listed but not actually installed; skip silently
            continue

        resolved.append("{}={}".format(dist_names[0], ver))

    if resolved:
        logger.debug("Runtime deps: %s", ", ".join(resolved))


def print_version_msg():
    """Prints version message when -V or --version is specified."""
    result = []
    result.append(f"{__title__} v{__version__}")
    result.append(__copyright__)
    result.append(f"This code is licensed under the {__license__} License.")
    click.echo("\n".join(result))


class CustomHelpCommand(click.Command):
    def format_help(self, ctx, formatter):
        formatter.write_text("Usage:")
        formatter.write_text(
            "   apprise [OPTIONS] [APPRISE_URL [APPRISE_URL2 [APPRISE_URL3]]]"
        )
        formatter.write_text(
            "   apprise storage [OPTIONS] [ACTION] [UID1 [UID2 [UID3]]]"
        )

        # Custom help message
        formatter.write_text("")
        content = (
            ("Send a notification to the services identified by their URLs"),
            (
                "the content provided within the title, body and "
                "notification-type."
            ),
            "",
            (
                "For a list of all of the supported services and information"
                " on how to use "
            ),
            "them, check out https://github.com/caronc/apprise",
        )

        for line in content:
            formatter.write_text(line)

        # Display options and arguments in the default format
        self.format_options(ctx, formatter)
        self.format_epilog(ctx, formatter)

        # Custom 'Actions:' section after the 'Options:'
        formatter.write_text("")
        formatter.write_text("Actions:")

        actions = [
            (
                "storage",
                "Access the persistent storage disk administration",
                [
                    (
                        "list",
                        (
                            "List all URL IDs associated with detected"
                            " URL(s). This is also the default action"
                            " run if nothing is provided"
                        ),
                    ),
                    (
                        "prune",
                        (
                            "Eliminates stale entries found based on "
                            "--storage-prune-days (-SPD)"
                        ),
                    ),
                    (
                        "clean",
                        "Removes any persistent data created by Apprise",
                    ),
                ],
            )
        ]

        #
        # Some variables
        #

        # actions are indented this many spaces
        # sub actions double this value
        action_indent = 2

        # label padding (for alignment)
        action_label_width = 10

        space = " "
        space_re = re.compile(r"\r*\n")
        cols = 80
        indent = 10

        # Format each action and its subactions
        for action, description, sub_actions in actions:
            # Our action indent
            ai = " " * action_indent
            # Format the main action description
            formatted_description = space_re.split(
                textwrap.fill(
                    description,
                    width=(cols - indent - action_indent),
                    initial_indent=space * indent,
                    subsequent_indent=space * indent,
                )
            )
            for no, line in enumerate(formatted_description):
                if not no:
                    formatter.write_text(
                        f"{ai}{action:<{action_label_width}}{line}"
                    )

                else:  # pragma: no cover
                    # Note: no branch is set intentionally since this is not
                    #       tested since in 2025.08.13 when this was set up
                    #       it never entered this area of the code.  But we
                    #       know it works because we repeat this process with
                    #       our sub-options below
                    formatter.write_text(
                        f"{ai}{space:<{action_label_width}}{line}"
                    )

            # Format each subaction
            ai = " " * (action_indent * 2)
            for action, description in sub_actions:
                formatted_description = space_re.split(
                    textwrap.fill(
                        description,
                        width=(cols - indent - (action_indent * 3)),
                        initial_indent=space * (indent - action_indent),
                        subsequent_indent=space * (indent - action_indent),
                    )
                )

                for no, line in enumerate(formatted_description):
                    if not no:
                        formatter.write_text(
                            f"{ai}{action:<{action_label_width}}{line}"
                        )
                    else:
                        formatter.write_text(
                            f"{ai}{space:<{action_label_width}}{line}"
                        )

        # Include any epilog or additional text
        self.format_epilog(ctx, formatter)


def _wait_for_abandoned_calls(timeout: float) -> bool:
    """Wait up to ``timeout`` for abandoned service calls to finish.

    Return ``True`` once no tracked calls remain.
    """
    # Log descriptions with private URL details hidden. Background work owned
    # entirely by a plugin is not tracked here.
    descriptions = abandoned_call_descriptions()
    logger.debug(
        "One or more services timed out. Waiting up to %.1fs more for "
        "these services to finish: %s",
        timeout,
        ", ".join(descriptions)
        if descriptions
        else "(no services are still running)",
    )
    # Count our short waits so the CLI never exceeds the grace period.
    elapsed = 0.0
    while elapsed < timeout:
        # Stop early as soon as every background call is done.
        if not any_abandoned_calls_still_running():
            logger.debug(
                "Timed-out service calls finished after %.2fs.",
                elapsed,
            )
            return True
        # The final sleep may be shorter than the normal polling interval.
        sleep_for = min(CLI_TIMEOUT_EXIT_POLL_INTERVAL, timeout - elapsed)
        time.sleep(sleep_for)
        elapsed += sleep_for

    # Check once more in case the final call ended during the last sleep.
    still_running = any_abandoned_calls_still_running()
    if still_running:
        logger.debug(
            "%.1fs elapsed and some timed-out services are still running; "
            "exiting now.",
            timeout,
        )
    # Tell the caller whether normal shutdown is now safe.
    return not still_running


def _remove_email_folder(folder: str) -> None:
    """Remove the private folder holding an email's files.

    A failure to remove it is only logged, so it can not turn a sent
    notification into an error.
    """
    shutil.rmtree(folder, ignore_errors=True)
    if os.path.exists(folder):
        logger.warning(
            "The email's attachments could not be removed from %s.", folder
        )

    else:
        logger.trace("Removed the email's attachments from %s", folder)


def _force_exit(apobj: Apprise, status: int) -> None:
    """Unconditionally end the process, skipping Python's normal
    shutdown sequence entirely.
    """
    # os._exit() skips normal object cleanup, so flush every store first.
    # A failed flush must not stop the remaining services from trying.
    for service in apobj:
        try:
            logger.trace(
                "Flushing persistent store for service: %s",
                service.url(privacy=True),
            )
            service.flush_store()

        except Exception as e:
            logger.warning(
                "Could not save one service's persistent data before "
                "exiting; continuing with the remaining services."
            )
            logger.debug("Persistent store save error: %s", e)

    # os._exit() skips atexit hooks, so flush logging and stdio manually.
    # Each flush is independent; one failure should not block the others.
    with contextlib.suppress(Exception):
        logging.shutdown()
    with contextlib.suppress(Exception):
        sys.stdout.flush()
    with contextlib.suppress(Exception):
        sys.stderr.flush()

    # Hard-exit last so abandoned worker threads cannot keep the CLI alive.
    os._exit(status)


@click.command(context_settings=CONTEXT_SETTINGS, cls=CustomHelpCommand)
@click.option(
    "--body",
    "-b",
    default=None,
    type=str,
    help=(
        "Specify the message body. If no body is specified then "
        "content is read from <stdin>."
    ),
)
@click.option(
    "--title",
    "-t",
    default=None,
    type=str,
    help="Specify the message title. This field is completely optional.",
)
@click.option(
    "--email-input",
    is_flag=True,
    help=(
        "Read an email message from <stdin>, such as one piped in by a mail "
        "transfer agent. Its subject becomes the title, its sender, date and "
        "text become the body, and its files are attached."
    ),
)
@click.option(
    "--email-attach-max",
    default=EMAIL_ATTACH_MAX,
    type=int,
    metavar="COUNT",
    help=(
        "The most files sent on from an email read with --email-input. "
        "The body notes any that are left out. Setting this to zero (0) "
        f"sends none. By default this value is {EMAIL_ATTACH_MAX}."
    ),
)
@click.option(
    "--exit-codes",
    default=ExitCodeMode.APPRISE,
    type=str,
    metavar="MODE",
    help=(
        "Specify how the outcome is reported as an exit code "
        f"(default={ExitCodeMode.APPRISE}). "
        'Possible values are: "{}". With "{}", a run that sent nothing '
        "exits with {} (retry later) and a run that matched nothing to "
        "notify exits with {}.".format(
            '", "'.join(EXIT_CODE_MODES),
            ExitCodeMode.SYSEXITS,
            EX_TEMPFAIL,
            EX_NOUSER,
        )
    ),
)
@click.option(
    "--plugin-path",
    "-P",
    default=None,
    type=str,
    multiple=True,
    metavar="PATH",
    help="Specify one or more plugin paths to scan.",
)
@click.option(
    "--storage-path",
    "-S",
    default=None,
    type=str,
    metavar="PATH",
    help=(
        "Specify the path to the persistent storage location "
        f"(default={DEFAULT_STORAGE_PATH})."
    ),
)
@click.option(
    "--storage-prune-days",
    "-SPD",
    default=DEFAULT_STORAGE_PRUNE_DAYS,
    type=int,
    help=(
        "Define the number of days the storage prune should run using."
        " Setting this to zero (0) will eliminate all accumulated content. By"
        f" default this value is {DEFAULT_STORAGE_PRUNE_DAYS} days."
    ),
)
@click.option(
    "--storage-uid-length",
    "-SUL",
    default=DEFAULT_STORAGE_UID_LENGTH,
    type=int,
    help=(
        "Define the number of unique characters to store persistent cache in."
        f" By default this value is {DEFAULT_STORAGE_UID_LENGTH} characters."
    ),
)
@click.option(
    "--storage-mode",
    "-SM",
    default=DEFAULT_STORAGE_MODE.value,
    type=str,
    metavar="MODE",
    help=(
        "Specify the persistent storage operational mode "
        f"(default={DEFAULT_STORAGE_MODE.value}). "
        'Possible values are: "{}".'.format(
            '", "'.join(mode.value for mode in PERSISTENT_STORE_MODE_CHOICES)
        )
    ),
)
@click.option(
    "--config",
    "-c",
    default=None,
    type=str,
    multiple=True,
    metavar="CONFIG_URL",
    help="Specify one or more configuration locations.",
)
@click.option(
    "--attach",
    "-a",
    default=None,
    type=str,
    multiple=True,
    metavar="ATTACHMENT_URL",
    help="Specify one or more attachments.",
)
@click.option(
    "--notification-type",
    "-n",
    default=DEFAULT_NOTIFY_TYPE.value,
    type=str,
    metavar="TYPE",
    help=(
        f"Specify the message type (default={DEFAULT_NOTIFY_TYPE.value}). "
        'Possible values are: "{}".'.format(
            '", "'.join(nt.value for nt in NOTIFY_TYPE_CHOICES)
        )
    ),
)
@click.option(
    "--input-format",
    "-i",
    # Left unset so a configuration file can supply its own default.
    default=None,
    type=str,
    metavar="FORMAT",
    help=(
        f"Specify the message input format "
        f"(default={DEFAULT_NOTIFY_FORMAT.value}). "
        'Possible values are: "{}".'.format(
            '", "'.join(fmt.value for fmt in NOTIFY_FORMAT_CHOICES)
        )
    ),
)
@click.option(
    "--theme",
    "-T",
    default="default",
    type=str,
    metavar="THEME",
    help="Specify the default theme.",
)
@click.option(
    "--template-var",
    "-tv",
    "template_var",
    default=None,
    type=str,
    multiple=True,
    metavar="NAME=VALUE",
    help=(
        "Supply a value used by a YAML configuration written with "
        "${NAME}. Use multiple --template-var (-tv) entries for more "
        "than one. A value not given here is looked for in the "
        "configuration's own default and then in "
        "APPRISE_TEMPLATE_<NAME>."
    ),
)
@click.option(
    "--tag",
    "-g",
    default=None,
    type=str,
    multiple=True,
    metavar="TAG",
    help=(
        "Specify one or more tags to filter which services to notify. Use "
        "multiple --tag (-g) entries to match ANY tag. Use comma separators "
        "to require ALL tags (strict match). Omit to notify untagged services "
        'only, or use "all" to notify everything.'
    ),
)
@click.option(
    "--limit",
    "-L",
    default=0,
    type=float,
    metavar="SECONDS",
    help=(
        "Give up on the whole run if it's taking too long, in seconds "
        "(whole number or decimal, e.g. 2.5). By default (0) there is "
        "no limit -- see --service-limit to cap each service on its own "
        "instead."
    ),
)
@click.option(
    "--service-limit",
    "-SL",
    default=None,
    type=float,
    metavar="SECONDS",
    help=(
        "Give up on any single service if it's taking too long, in "
        "seconds (whole number or decimal, e.g. 2.5), or 0 to turn this "
        "off entirely. Leave unset to use Apprise's own default of "
        f"{AppriseAsset._service_timeout:g} seconds."
    ),
)
@click.option(
    "--disable-async",
    "-Da",
    is_flag=True,
    help="Send all notifications sequentially",
)
@click.option(
    "--dry-run",
    "-d",
    is_flag=True,
    help=(
        "Perform a trial run but only prints the notification "
        "services to-be triggered to stdout. Notifications are never "
        "sent using this mode."
    ),
)
@click.option(
    "--details",
    "-l",
    is_flag=True,
    help="Prints details about the current services supported by Apprise.",
)
@click.option(
    "--recursion-depth",
    "-R",
    default=DEFAULT_RECURSION_DEPTH,
    type=int,
    help=(
        "The number of recursive import entries that can be "
        "loaded from within Apprise configuration. By default "
        f"this is set to {DEFAULT_RECURSION_DEPTH}."
    ),
)
@click.option(
    "--verbose",
    "-v",
    count=True,
    help=(
        "Makes the operation more talkative. Use multiple v to "
        "increase the verbosity. I.e.: -vvvv"
    ),
)
@click.option(
    "--interpret-escapes",
    "-e",
    is_flag=True,
    help="Enable interpretation of backslash escapes",
)
@click.option(
    "--interpret-emojis",
    "-j",
    is_flag=True,
    help="Enable interpretation of :emoji: definitions",
)
@click.option("--debug", "-D", is_flag=True, help="Debug mode")
@click.option(
    "--version",
    "-V",
    is_flag=True,
    help="Display the apprise version and exit.",
)
@click.argument(
    "urls",
    nargs=-1,
    metavar="SERVICE_URL [SERVICE_URL2 [SERVICE_URL3]]",
)
@click.pass_context
def main(
    ctx,
    body,
    title,
    email_input,
    email_attach_max,
    exit_codes,
    config,
    attach,
    urls,
    notification_type,
    theme,
    template_var,
    tag,
    input_format,
    dry_run,
    limit,
    service_limit,
    recursion_depth,
    verbose,
    disable_async,
    details,
    interpret_escapes,
    interpret_emojis,
    plugin_path,
    storage_path,
    storage_mode,
    storage_prune_days,
    storage_uid_length,
    debug,
    version,
):
    """Send the supplied title, body, and notification type to the services
    identified by the given URLs or configuration sources.

    For a list of all of the supported services and information on how to use
    them, check out https://github.com/caronc/apprise
    """
    # Note: Click ignores the return values of functions it wraps, If you
    #       want to return a specific error code, you must call ctx.exit()
    #       as you will see below.

    debug = bool(debug)
    if debug:
        # Verbosity must be a minimum of 3
        verbose = 3 if verbose < 3 else verbose

    # Logging
    ch = logging.StreamHandler(sys.stdout)
    if verbose > 3:
        # -vvvv: Most Verbose Debug Logging
        logger.setLevel(logging.TRACE)

    elif verbose > 2:
        # -vvv: Debug Logging
        logger.setLevel(logging.DEBUG)

    elif verbose > 1:
        # -vv: INFO Messages
        logger.setLevel(logging.INFO)

    elif verbose > 0:
        # -v: WARNING Messages
        logger.setLevel(logging.WARNING)

    else:
        # No verbosity means we display ERRORS only AND any deprecation
        # warnings
        logger.setLevel(logging.ERROR)

    # Format our logger
    formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    ch.setFormatter(formatter)
    logger.addHandler(ch)

    # Update our asyncio logger
    asyncio_logger = logging.getLogger("asyncio")
    for handler in logger.handlers:
        asyncio_logger.addHandler(handler)
    asyncio_logger.setLevel(logger.level)

    # Log environment and runtime-dependency versions when debugging
    _log_runtime_env()

    if version:
        print_version_msg()
        ctx.exit(0)

    # Simple Error Checking
    notification_type = notification_type.strip().lower()
    if notification_type not in NOTIFY_TYPES:
        click.echo(
            f"The --notification-type (-n) value of {notification_type} is not"
            " supported."
        )
        click.echo("Try 'apprise --help' for more information.")
        # 2 is the same exit code returned by Click if there is a parameter
        # issue.  For consistency, we also return a 2
        ctx.exit(2)

    # A format given here always wins over one in a configuration file.
    input_format = (
        input_format.strip().lower() if input_format is not None else None
    )
    if input_format is not None and input_format not in NOTIFY_FORMATS:
        click.echo(
            f"The --input-format (-i) value of {input_format} is not"
            " supported."
        )
        click.echo("Try 'apprise --help' for more information.")
        # 2 is the same exit code returned by Click if there is a parameter
        # issue.  For consistency, we also return a 2
        ctx.exit(2)

    exit_codes = exit_codes.strip().lower()
    if exit_codes not in EXIT_CODE_MODES:
        click.echo(f"The --exit-codes value of {exit_codes} is not supported.")
        click.echo("Try 'apprise --help' for more information.")
        # 2 is the same exit code returned by Click if there is a parameter
        # issue.  For consistency, we also return a 2
        ctx.exit(2)

    if email_input and body is not None:
        click.echo(
            "The --email-input and --body (-b) options can not be used"
            " together."
        )
        click.echo("Try 'apprise --help' for more information.")
        # 2 is the same exit code returned by Click if there is a parameter
        # issue.  For consistency, we also return a 2
        ctx.exit(2)

    if email_attach_max < 0:
        click.echo(
            "The --email-attach-max value can not be lower than zero (0)."
        )
        click.echo("Try 'apprise --help' for more information.")
        # 2 is the same exit code returned by Click if there is a parameter
        # issue.  For consistency, we also return a 2
        ctx.exit(2)

    storage_mode = storage_mode.strip().lower()
    if storage_mode not in PERSISTENT_STORE_MODES:
        click.echo(
            f"The --storage-mode (-SM) value of {storage_mode} is not"
            " supported."
        )
        click.echo("Try 'apprise --help' for more information.")
        # 2 is the same exit code returned by Click if there is a parameter
        # issue.  For consistency, we also return a 2
        ctx.exit(2)

    #
    # Apply Environment Overrides if defined
    #
    config_paths = DEFAULT_CONFIG_PATHS
    if DEFAULT_ENV_APPRISE_CONFIG_PATH in os.environ:
        logger.debug(
            f"Loading provided {DEFAULT_ENV_APPRISE_CONFIG_PATH} "
            "environment variable"
        )
        config_paths = re.split(
            r"[\r\n;]+",
            os.environ.get(DEFAULT_ENV_APPRISE_CONFIG_PATH).strip(),
        )

    elif "APPRISE_CONFIG" in os.environ:
        logger.deprecate(
            "The APPRISE_CONFIG environment variable has been renamed to "
            f"{DEFAULT_ENV_APPRISE_CONFIG_PATH}"
        )
        config_paths = re.split(
            r"[\r\n;]+",
            os.environ.get("APPRISE_CONFIG").strip(),
        )

    plugin_paths_ = DEFAULT_PLUGIN_PATHS
    if os.environ.get(DEFAULT_ENV_APPRISE_PLUGIN_PATH, "").strip():
        logger.debug(
            f"Loading provided {DEFAULT_ENV_APPRISE_PLUGIN_PATH} environment "
            "variable"
        )
        plugin_paths_ = re.split(
            r"[\r\n;]+",
            os.environ.get(DEFAULT_ENV_APPRISE_PLUGIN_PATH).strip(),
        )

    # A --storage-path (-S) specified on the CLI always trumps.
    if storage_path is None:
        # Otherwise use the default storage location.
        storage_path = DEFAULT_STORAGE_PATH

        # A blank environment variable is treated as if it was not set.
        if os.environ.get(DEFAULT_ENV_APPRISE_STORAGE_PATH, "").strip():
            logger.debug(
                "Loading provided %s environment variable",
                DEFAULT_ENV_APPRISE_STORAGE_PATH,
            )
            storage_path = os.environ[DEFAULT_ENV_APPRISE_STORAGE_PATH].strip()

    #
    # Continue with initialization process
    #

    # Prepare a default set of plugin paths to scan; anything specified
    # on the CLI always trumps
    plugin_paths = (
        plugin_path
        if plugin_path
        else [
            path
            for path in plugin_paths_
            # An empty entry (such as one left behind by a trailing ;) would
            # otherwise resolve to the current working directory
            if path.strip() and exists(path_decode(path))
        ]
    )

    if INVALID_ENV:
        for name, value in INVALID_ENV:
            click.echo(
                f"The {name} environment variable value of {value!r} is not"
                " a valid number."
            )

        click.echo("Try 'apprise --help' for more information.")

        # 2 is the same exit code returned by Click if there is a
        # parameter issue.  For consistency, we also return a 2
        ctx.exit(2)

    if storage_uid_length < 2:
        click.echo(
            "The --storage-uid-length (-SUL) value can not be lower "
            "than two (2)."
        )
        click.echo("Try 'apprise --help' for more information.")

        # 2 is the same exit code returned by Click if there is a
        # parameter issue.  For consistency, we also return a 2
        ctx.exit(2)

    # Prepare our asset
    asset = AppriseAsset(
        # Our body format
        body_format=input_format,
        # Interpret Escapes
        interpret_escapes=interpret_escapes,
        # Interpret Emojis
        interpret_emojis=None if not interpret_emojis else True,
        # Set the theme
        theme=theme,
        # Async mode allows a user to send all of their notifications
        # asynchronously. This was made an option incase there are problems
        # in the future where it is better that everything runs sequentially/
        # synchronously instead.
        async_mode=disable_async is not True,
        # Load our plugins
        plugin_paths=plugin_paths,
        # Load our persistent storage path
        storage_path=path_decode(storage_path),
        # Our storage URL ID Length
        storage_idlen=storage_uid_length,
        # Define if we flush to disk as soon as possible or not when required
        storage_mode=storage_mode,
        # Apply the optional per-service delivery budget to every plugin.
        service_timeout=service_limit,
    )

    # Create our Apprise object
    a = Apprise(asset=asset, debug=debug)

    # Track if we are performing a storage action.  An empty first entry (such
    # as an unset variable in a script) is a bad URL and not a short form of
    # the storage keyword.
    storage_action = bool(urls and urls[0] and "storage".startswith(urls[0]))

    # Save the original state; the storage block below always needs these.
    _in_storage_mode = storage_action
    _raw_urls = urls

    if storage_action:
        # Scan storage args for URL-filter entries.  If any are found,
        # remap urls to only those entries and flip storage_action so the
        # priority chain (rule #1 below) loads them into 'a' (our Apprise
        # instance).  This mirrors the sending notification process.
        _sfp = list(urls[1:])
        if _sfp and any(
            m.startswith(_sfp[0]) for m in PERSISTENT_STORAGE_MODES
        ):
            # Skip the action word ("list", "prune", "clear")
            _sfp = _sfp[1:]
        _url_filters = [_f for _f in _sfp if GET_SCHEMA_RE.match(_f)]
        if _url_filters:
            # Hand off to rule #1 by replacing urls and clearing the flag.
            urls = _url_filters
            storage_action = False

    if details:
        # Print details and exit
        results = a.details(show_requirements=True, show_disabled=True)

        # Sort our results:
        plugins = sorted(
            results["schemas"], key=lambda i: str(i["service_name"])
        )
        for entry in plugins:
            protocols = (
                []
                if not entry["protocols"]
                else [p for p in entry["protocols"] if isinstance(p, str)]
            )
            protocols.extend(
                []
                if not entry["secure_protocols"]
                else [
                    p for p in entry["secure_protocols"] if isinstance(p, str)
                ]
            )

            if len(protocols) == 1:
                # Simplify view by swapping {schema} with the single
                # protocol value

                # Convert tuple to list
                entry["details"]["templates"] = list(
                    entry["details"]["templates"]
                )

                for x in range(len(entry["details"]["templates"])):
                    entry["details"]["templates"][x] = re.sub(
                        r"^[^}]+}://",
                        f"{protocols[0]}://",
                        entry["details"]["templates"][x],
                    )

            fg = "green" if entry["enabled"] else "red"
            if entry["category"] == "custom":
                # Identify these differently
                fg = "cyan"
                # Flip the enable switch so it forces the requirements
                # to be displayed
                entry["enabled"] = False

            click.echo(
                click.style(
                    "{} {:<30} ".format(
                        "+" if entry["enabled"] else "-",
                        str(entry["service_name"]),
                    ),
                    fg=fg,
                    bold=True,
                ),
                nl=(not entry["enabled"] or len(protocols) == 1),
            )

            if not entry["enabled"]:
                if entry["requirements"]["details"]:
                    click.echo("   " + str(entry["requirements"]["details"]))

                if entry["requirements"]["packages_required"]:
                    click.echo("   Python Packages Required:")
                    for req in entry["requirements"]["packages_required"]:
                        click.echo("     - " + req)

                if entry["requirements"]["packages_recommended"]:
                    click.echo("   Python Packages Recommended:")
                    for req in entry["requirements"]["packages_recommended"]:
                        click.echo("     - " + req)

                # new line padding between entries
                if entry["category"] == "native":
                    click.echo()
                    continue

            if len(protocols) > 1:
                click.echo(
                    "| Schema(s): {}".format(
                        ", ".join(protocols),
                    )
                )

            prefix = "   - "
            click.echo(
                "{}{}".format(
                    prefix, f"\n{prefix}".join(entry["details"]["templates"])
                )
            )

            # new line padding between entries
            click.echo()

        ctx.exit(0)
        # end if details()

    # The priorities of what is accepted are parsed in order below:
    #    1. URLs by command line
    #    2. Configuration by command line
    #    3. URLs by environment variable: APPRISE_URLS
    #    4. Default Configuration File(s)
    #
    elif urls and not storage_action:
        if tag:
            # Ignore any tags specified
            logger.warning(
                "--tag (-g) entries are ignored when using specified URLs"
            )
            tag = None

        # Load our URLs (if any defined)
        for url in urls:
            a.add(url)

        if config:
            # Provide a warning to the end user if they specified both
            logger.warning(
                "You defined both URLs and a --config (-c) entry; "
                "Only the URLs will be referenced."
            )

    elif config:
        # We load our configuration file(s) now only if no URLs were specified
        # Specified config entries trump all
        a.add(
            AppriseConfig(paths=config, asset=asset, recursion=recursion_depth)
        )

    elif os.environ.get(DEFAULT_ENV_APPRISE_URLS, "").strip():
        logger.debug(
            f"Loading provided {DEFAULT_ENV_APPRISE_URLS} environment variable"
        )
        if tag:
            # Ignore any tags specified
            logger.warning(
                "--tag (-g) entries are ignored when using specified URLs"
            )
            tag = None

        # Attempt to use our APPRISE_URLS environment variable (if populated)
        a.add(os.environ[DEFAULT_ENV_APPRISE_URLS].strip())

    else:
        # Load default configuration
        a.add(
            AppriseConfig(
                paths=[f for f in config_paths if isfile(path_decode(f))],
                asset=asset,
                recursion=recursion_depth,
            )
        )

    # Restore storage_action in case it was flipped above to allow URL-
    # filter entries to be loaded via rule #1.
    storage_action = _in_storage_mode

    if not dry_run and not (a or storage_action):
        click.echo(
            "You must specify at least one service URL or populated "
            "configuration file."
        )
        click.echo("Try 'apprise --help' for more information.")
        # A remote configuration may only be unreachable for now, so a mail
        # transfer agent should retry rather than bounce the message.
        ctx.exit(EX_TEMPFAIL if exit_codes == ExitCodeMode.SYSEXITS else 1)

    # Each --tag value is a comma-separated AND group; values are ORed.
    tags = None if not tag else [parse_list(t) for t in tag]

    # Split once so equals signs remain valid inside the value.
    template_vars = {}

    # Names are matched without regard to case, so track what we have seen.
    template_seen = set()
    for entry in template_var:
        name, sep, value = entry.partition("=")
        name = name.strip()
        if not sep or not TEMPLATE_NAME_RE.match(name):
            # Only the name is echoed; the rest of the entry may be a
            # secret and must not reach the screen or a captured log.
            click.echo(
                "The --template-var (-tv) name '{}' is not in the"
                " expected NAME=VALUE format.".format(name)
            )
            click.echo("Try 'apprise --help' for more information.")

            # Match Click's exit code for invalid parameters.
            ctx.exit(2)

        if normalize_name(name) in template_seen:
            click.echo(
                "The --template-var (-tv) name '{}' was provided more than"
                " once.".format(name)
            )
            click.echo("Try 'apprise --help' for more information.")

            # Match Click's exit code for invalid parameters.
            ctx.exit(2)

        template_seen.add(normalize_name(name))
        template_vars[name] = value

    # Determine if we're dealing with URLs or url_ids based on the first
    # entry provided.
    if storage_action:
        #
        # Storage Mode
        #  - urls are now to be interpreted as best matching namespaces
        #
        if storage_prune_days < 0:
            click.echo(
                "The --storage-prune-days (-SPD) value can not be lower "
                "than zero (0)."
            )
            click.echo("Try 'apprise --help' for more information.")

            # 2 is the same exit code returned by Click if there is a
            # parameter issue.  For consistency, we also return a 2
            ctx.exit(2)

        # Number of columns to assume in the terminal.  In future, maybe this
        # can be detected and made dynamic. The actual column count is 80, but
        # 5 characters are already reserved for the counter on the left
        (columns, _) = shutil.get_terminal_size(fallback=(80, 24))

        # Pop 'storage' off of the head of the original url list.
        # _raw_urls always holds the unmodified list even when urls was
        # remapped to URL-filter entries for the priority chain above.
        filter_uids = _raw_urls[1:]

        action = PERSISTENT_STORAGE_MODES[0]
        # An empty entry is not an action; it is kept as an ID below
        if filter_uids and filter_uids[0]:
            action_ = next(  # pragma: no branch
                (
                    a
                    for a in PERSISTENT_STORAGE_MODES
                    if a.startswith(filter_uids[0])
                ),
                None,
            )

            if action_:
                # pop 'action' off the head of our list
                filter_uids = filter_uids[1:]
                action = action_

        # True when URL-filter entries were present in the storage args;
        # detected by whether urls was remapped to a new list object above.
        _had_url_filters = _raw_urls is not urls

        # Build the uid-prefix filter list from non-URL entries only.
        # URL-filter entries were already loaded into 'a' by rule #1.
        uid_filter_list = [
            _f.lower() for _f in filter_uids if not GET_SCHEMA_RE.match(_f)
        ]

        # Single pass: collect plugin uids, applying the uid-prefix filter.
        # An empty prefix (such as an unset variable) matches nothing.
        uids = {}
        for plugin in a if not tags else a.find(tag=tags):
            id_ = plugin.url_id()
            if not id_:
                # No persistent storage uid; skip this plugin
                continue

            if uid_filter_list and not next(
                (u for u in uid_filter_list if u and id_.startswith(u)),
                None,
            ):
                # Plugin uid does not match any uid-prefix filter
                logger.trace(
                    "Storage: plugin uid '%s' excluded by filter %s",
                    id_,
                    uid_filter_list,
                )
                continue

            if id_ not in uids:
                uids[id_] = {
                    "plugins": [plugin],
                    "state": PersistentStoreState.UNUSED.value,
                    "size": 0,
                }

            else:
                # It's possible to have more than one URL point to the same
                # location (thus match against the same url id more than once
                uids[id_]["plugins"].append(plugin)

        if action == PersistentStorageMode.LIST:
            # Scope disk_scan based on what filters were provided:
            #  - URL filters: scope to resolved plugin uids plus any
            #    plain uid-prefix strings; skip scan if none resolved
            #  - Plain-string or no filter: namespace=uid_filter_list
            #    (empty list means return all on-disk directories)
            if _had_url_filters:
                # Derive namespace from the plugins resolved by URL filters
                _disk_ns = list(uids.keys()) + uid_filter_list
                if not _disk_ns:
                    # URL filters yielded no plugins; skip the disk scan
                    detected_uid = {}
                else:
                    detected_uid = PersistentStore.disk_scan(
                        # Use our asset path as already properly parsed
                        path=asset.storage_path,
                        namespace=_disk_ns,
                    )
            else:
                detected_uid = PersistentStore.disk_scan(
                    # Use our asset path as it has already been properly
                    # parsed
                    path=asset.storage_path,
                    # Provide filter if specified; empty = all directories
                    namespace=uid_filter_list,
                )
            for id_ in detected_uid:
                size, _ = dir_size(os.path.join(asset.storage_path, id_))
                if id_ in uids:
                    uids[id_]["state"] = PersistentStoreState.ACTIVE.value
                    uids[id_]["size"] = size

                elif not tags:
                    uids[id_] = {
                        "plugins": [],
                        # No cross reference (wasted space?)
                        "state": PersistentStoreState.STALE.value,
                        # Acquire disk space
                        "size": size,
                    }

            for idx, (uid, meta) in enumerate(uids.items()):
                fg = (
                    "green"
                    if meta["state"] == PersistentStoreState.ACTIVE.value
                    else (
                        "red"
                        if meta["state"] == PersistentStoreState.STALE.value
                        else "white"
                    )
                )

                if idx > 0:
                    # New line
                    click.echo()
                click.echo(f"{idx + 1: 4d}. ", nl=False)
                click.echo(
                    click.style(
                        "{:<52} {:<8} {}".format(
                            uid, bytes_to_str(meta["size"]), meta["state"]
                        ),
                        fg=fg,
                        bold=True,
                    )
                )

                for entry in meta["plugins"]:
                    url = entry.url(privacy=True)
                    click.echo(
                        "{:>7} {}".format(
                            "-",
                            (
                                url
                                if len(url) <= (columns - 8)
                                else f"{url[: columns - 11]}..."
                            ),
                        )
                    )

                    if entry.tags:
                        click.echo(
                            "{:>10}: {}".format(
                                "tags",
                                ", ".join(sorted(str(t) for t in entry.tags)),
                            )
                        )

        else:  # PersistentStorageMode.PRUNE or PersistentStorageMode.CLEAR
            if action == PersistentStorageMode.CLEAR:
                storage_prune_days = 0

            # Match disk-scan filtering when choosing prune namespaces:
            # - URL filters use resolved UIDs plus explicit prefixes.
            # - A tag filter uses resolved UIDs only, which the prefixes have
            #   already narrowed.
            # - An empty filtered result prunes nothing.
            # - Otherwise, pass explicit prefixes or no filter through.
            if _had_url_filters or tags:
                _prune_ns = list(uids.keys())
                if not tags:
                    _prune_ns += uid_filter_list

                # Exit when filters resolve nothing because None prunes all.
                if not _prune_ns:
                    ctx.exit(0)
            else:
                _prune_ns = uid_filter_list or None

            # clean up storage
            results = PersistentStore.disk_prune(
                # Use our asset path as it has already been properly parsed
                path=asset.storage_path,
                # Provide our namespaces if they exist
                namespace=_prune_ns,
                # Convert expiry from days to seconds
                expires=storage_prune_days * 60 * 60 * 24,
                action=not dry_run,
            )

            ctx.exit(0)
            # end if disk_prune()

        ctx.exit(0)
        # end if storage()

    # The private folder holding the email's files while they are sent
    email_folder = None

    if not dry_run:
        # The files an email holds, sent on with its notification
        email_files = []
        if email_input:
            logger.trace("Reading an email message from stdin")
            try:
                email_title, body, email_files = email_to_notification(
                    sys.stdin.buffer.read(), attach_max=email_attach_max
                )

            except (MemoryError, OSError) as e:
                # The message could not be read this time.  A mail transfer
                # agent keeps it and tries again later.  A MemoryError has no
                # text of its own, so its name is shown instead.
                logger.error(
                    "The email message could not be read: %s",
                    str(e) or type(e).__name__,
                )
                ctx.exit(
                    EX_TEMPFAIL
                    if exit_codes == ExitCodeMode.SYSEXITS
                    else AppriseResultStatus.FAILURE
                )

            except Exception as e:
                # Python could not make sense of the message itself, so
                # trying again can not help.  A mail transfer agent returns
                # it to the sender.
                logger.error(
                    "The email message is not valid: %s",
                    str(e) or type(e).__name__,
                )
                ctx.exit(
                    EX_DATAERR
                    if exit_codes == ExitCodeMode.SYSEXITS
                    else AppriseResultStatus.FAILURE
                )

            logger.info(
                "Read the email %r with %d attachment(s) to send.",
                email_title,
                len(email_files),
            )

            # An explicit --title (-t) still wins over the Subject
            title = email_title if title is None else title

        elif body is None:
            logger.trace("No --body (-b) specified; reading from stdin")
            # if no body was specified, then read from STDIN
            body = sys.stdin.read()

        # Fall back to the default input format when neither --input-format
        # nor a loaded configuration file chose one.
        if asset.body_format is None:
            asset.body_format = DEFAULT_NOTIFY_FORMAT

        # Send the notification. AppriseResult.status maps directly to the
        # process exit values handled after the dry-run branch.
        attachments = list(attach or ())
        try:
            if email_files:
                try:
                    # Plugins read files from disk, so the email's files are
                    # saved to a private folder (only this user can open
                    # it).  It is removed just before Apprise exits.
                    email_folder = tempfile.mkdtemp(prefix="apprise-")
                    logger.trace(
                        "Saving the email's attachments in %s", email_folder
                    )
                    attachments += email_attachments(email_folder, email_files)

                except OSError as e:
                    # The text is still sent, saying the files are missing
                    logger.warning(
                        "The email's attachments could not be saved, so only "
                        "its text is sent: %s",
                        str(e),
                    )
                    body += "\n\n" + EMAIL_ATTACH_FAILED
                    email_files = []

            # --limit covers sending, so its clock starts here
            notify_start = time.monotonic()
            result = a.notify(
                body=body,
                title=title,
                notify_type=notification_type,
                tag=tags,
                attach=attachments,
                template=template_vars,
                timeout=limit,
            )

            # Whether any attempt ran out of time, even one a later retry
            # replaced; it may still be sending in the background
            timed_out = any(
                attempt.status == AppriseResultStatus.TIMEOUT
                for service in result
                for attempt in service.attempts
            )

            # The whole run keeps one --limit, so a second try only gets the
            # time that is left (0 means there is no limit)
            left = limit - (time.monotonic() - notify_start) if limit else 0
            if email_files and result.status == AppriseResultStatus.FAILURE:
                if (
                    timed_out
                    or any_abandoned_calls_still_running()
                    or (limit and left <= 0)
                ):
                    # A service still sending (or one given more time) could
                    # deliver the text twice
                    logger.debug(
                        "Not sending again without the email's attachments,"
                        " since a service ran out of time."
                    )

                else:
                    # A service may refuse a file (for example, one too big
                    # for it), so the text is sent once more without the
                    # email's files rather than being held back
                    logger.warning(
                        "Sending again without the email's attachments."
                    )
                    result = a.notify(
                        body=body + "\n\n" + EMAIL_ATTACH_FAILED,
                        title=title,
                        notify_type=notification_type,
                        tag=tags,
                        attach=attach,
                        template=template_vars,
                        timeout=left,
                    )

        except BaseException:
            # Saving or sending was interrupted (for example, with Ctrl+C),
            # so the email's files are removed before the error is passed on
            if email_folder:
                _remove_email_folder(email_folder)

            raise

        status = result.status

        # Status report
        logger.debug(
            "Finished in %.2fs. %d service(s) tried (%s): %d sent / "
            "%d failed / %d timed out.",
            time.monotonic() - notify_start,
            len(result),
            status.name,
            result.success_count,
            result.failed_count,
            result.timeout_count,
        )

    else:
        # Number of columns to assume in the terminal.  In future, maybe this
        # can be detected and made dynamic. The actual column count is 80, but
        # 5 characters are already reserved for the counter on the left
        (columns, _) = shutil.get_terminal_size(fallback=(80, 24))

        # Initialize our URL response;  This is populated within the for/loop
        # below; but plays a factor at the end when we need to determine if
        # we iterated at least once in the loop.
        url = None

        # Count matching entries that a real run would skip.
        unresolved = 0

        # Show pending entries and the values they still need.
        for idx, service in enumerate(a.find(tag=tags, resolve=False)):
            entry = service
            if isinstance(service, NotifyTemplate):
                # Resolve supplied values or display the pending entry.
                built = Apprise._resolve_template(service, template_vars)
                if built is not None:
                    service = built

            url = service.url(privacy=True)
            click.echo(
                "{: 4d}. {}".format(
                    idx + 1,
                    (
                        url
                        if len(url) <= (columns - 8)
                        else f"{url[: columns - 9]}..."
                    ),
                )
            )

            # Share our URL ID
            if service.url_id():
                uid = service.url_id()

            elif isinstance(service, NotifyTemplate):
                # Explain why this pending entry has no identifier.
                uid = "- template; unresolved, would not send -"
                unresolved += 1

            else:
                uid = "- n/a -"

            click.echo("{:>10}: {}".format("uid", uid))

            if service.tags:
                click.echo(
                    "{:>10}: {}".format(
                        "tags",
                        ", ".join(sorted(str(t) for t in service.tags)),
                    )
                )

            names = getattr(entry, "template_names", ())
            if names:
                required = set(getattr(entry, "template_required", ()))
                click.echo(
                    "{:>10}: {}".format(
                        "template",
                        ", ".join(
                            "{} ({})".format(
                                name,
                                "required"
                                if name in required
                                else "has default",
                            )
                            for name in names
                        ),
                    )
                )

        if unresolved:
            click.echo()
            click.echo(
                "{} of {} matched entries could not be resolved and would"
                " not be sent. Check the log for the reason.".format(
                    unresolved, idx + 1
                )
            )

        # Dry-run has no AppriseResult, so map its outcome to the same enum.
        # A missing value maps to the same outcome a real run would give.
        if url is None:
            status = AppriseResultStatus.NOMATCH

        elif not unresolved:
            status = AppriseResultStatus.SUCCESS

        elif unresolved == idx + 1:
            status = AppriseResultStatus.FAILURE

        else:
            status = AppriseResultStatus.PARTIAL

    # AppriseResultStatus values map directly to CLI exit codes.
    # Exit code 2 is left to Click for bad command-line parameters.
    exit_code = (
        SYSEXITS_MAP[status] if exit_codes == ExitCodeMode.SYSEXITS else status
    )

    # A service that ran out of time may still be running in the background,
    # so it gets a short grace period to finish.  That also covers one still
    # reading the email's files, which are only removed afterwards.
    finished = True
    try:
        if status == AppriseResultStatus.TIMEOUT or (
            email_folder and any_abandoned_calls_still_running()
        ):
            finished = _wait_for_abandoned_calls(
                CLI_TIMEOUT_EXIT_GRACE_SECONDS
            )

    finally:
        # Also removed when the wait is interrupted
        if email_folder:
            _remove_email_folder(email_folder)

    if not finished:
        _force_exit(a, exit_code)

    ctx.exit(exit_code)
