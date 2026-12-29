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

import base64
import contextlib
from importlib import reload
from importlib.metadata import PackageNotFoundError
from inspect import cleandoc
import io
import json

# Disable logging for a cleaner testing output
import logging
import os
from os.path import dirname, join
import quopri
import re
import sys
import time
from typing import ClassVar
from unittest import mock

from click.testing import CliRunner
from helpers import environ
import pytest
import requests

from apprise import (
    Apprise,
    AppriseAsset,
    AppriseResultStatus,
    NotificationManager,
    NotifyBase,
    cli,
)
from apprise.locale import gettext_lazy as _
from apprise.plugins.base import RequirementsSpec
from apprise.result import AppriseResult, NotifyAttempt, NotifyResult
from apprise.utils import email as email_utils
from apprise.utils.disk import path_decode

logging.disable(logging.CRITICAL)

# Grant access to our Notification Manager Singleton
N_MGR = NotificationManager()


def test_apprise_cli_nux_env(tmpdir):
    """
    CLI: Nux Environment

    """

    class GoodNotification(NotifyBase):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)

        def notify(self, **kwargs):
            # Pretend everything is okay (when passing --disable-async)
            return True

        async def async_notify(self, **kwargs):
            # Pretend everything is okay
            return True

        def url(self, *args, **kwargs):
            # Support url()
            return "good://"

    class BadNotification(NotifyBase):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)

        async def async_notify(self, **kwargs):
            # Pretend everything is okay
            return False

        def url(self, *args, **kwargs):
            # Support url()
            return "bad://"

    # Set up our notification types
    N_MGR["good"] = GoodNotification
    N_MGR["bad"] = BadNotification

    runner = CliRunner()
    result = runner.invoke(cli.main)
    # no services specified; we return 1 (non-zero)
    assert result.exit_code == 1

    result = runner.invoke(cli.main, ["-v"])
    assert result.exit_code == 1

    result = runner.invoke(cli.main, ["-vv"])
    assert result.exit_code == 1

    result = runner.invoke(cli.main, ["-vvv"])
    assert result.exit_code == 1

    result = runner.invoke(cli.main, ["-vvvv"])
    assert result.exit_code == 1

    # Display version information and exit
    result = runner.invoke(cli.main, ["-V"])
    assert result.exit_code == 0

    result = runner.invoke(
        cli.main,
        [
            "-t",
            "test title",
            "-b",
            "test body",
            "good://localhost",
        ],
    )
    assert result.exit_code == 0

    with mock.patch("requests.request") as mock_request:
        # Prepare Mock
        mock_request.return_value = requests.Request()
        mock_request.return_value.status_code = requests.codes.ok

        result = runner.invoke(
            cli.main,
            [
                "-t",
                "test title",
                "-b",
                "test body\\nsNewLine",
                # Test using interpret escapes
                "-e",
                # Use our JSON query
                "json://localhost",
            ],
        )
        assert result.exit_code == 0

        # Test our call count
        assert mock_request.call_count == 1
        details = mock_request.call_args_list[0]
        assert details[0][0] == "POST"

        # Our string is now escaped correctly
        assert (
            json.loads(details[1]["data"]).get("message", "")
            == "test body\nsNewLine"
        )

        # Reset
        mock_request.reset_mock()

        result = runner.invoke(
            cli.main,
            [
                "-t",
                "test title",
                "-b",
                "test body\\nsNewLine",
                # No -e switch at all (so we don't escape the above)
                # Use our JSON query
                "json://localhost",
            ],
        )
        assert result.exit_code == 0

        # Test our call count
        assert mock_request.call_count == 1
        details = mock_request.call_args_list[0]
        assert details[0][0] == "POST"

        # Our string is now escaped correctly
        assert (
            json.loads(details[1]["data"]).get("message", "")
            == "test body\\nsNewLine"
        )

    # Run in synchronous mode
    result = runner.invoke(
        cli.main,
        [
            "-t",
            "test title",
            "-b",
            "test body",
            "good://localhost",
            "--disable-async",
        ],
    )
    assert result.exit_code == 0

    # Test Debug Mode (--debug)
    result = runner.invoke(
        cli.main,
        [
            "-t",
            "test title",
            "-b",
            "test body",
            "good://localhost",
            "--debug",
        ],
    )
    assert result.exit_code == 0

    # Test Debug Mode (-D)
    result = runner.invoke(
        cli.main,
        [
            "-t",
            "test title",
            "-b",
            "test body",
            "good://localhost",
            "-D",
        ],
    )
    assert result.exit_code == 0

    result = runner.invoke(
        cli.main,
        [
            "-t",
            "test title",
            "good://localhost",
        ],
        input="test stdin body\n",
    )
    assert result.exit_code == 0

    # Run in synchronous mode
    result = runner.invoke(
        cli.main,
        [
            "-t",
            "test title",
            "good://localhost",
            "--disable-async",
        ],
        input="test stdin body\n",
    )
    assert result.exit_code == 0

    result = runner.invoke(
        cli.main,
        [
            "-t",
            "test title",
            "-b",
            "test body",
            "bad://localhost",
        ],
    )
    assert result.exit_code == 1

    # Run in synchronous mode
    result = runner.invoke(
        cli.main,
        [
            "-t",
            "test title",
            "-b",
            "test body",
            "bad://localhost",
            "-Da",
        ],
    )
    assert result.exit_code == 1

    # Testing with the --dry-run flag reveals a successful response since we
    # don't actually execute the bad:// notification; we only display it
    result = runner.invoke(
        cli.main,
        [
            "-t",
            "test title",
            "-b",
            "test body",
            "bad://localhost",
            "--dry-run",
        ],
    )
    assert result.exit_code == 0

    # Write a simple text based configuration file
    t = tmpdir.mkdir("apprise-obj").join("apprise")
    buf = f"""
    # Include ourselves
    include {t!s}

    taga,tagb=good://localhost
    tagc=good://nuxref.com
    """
    t.write(buf)

    # This will read our configuration and not send any notices at all
    # because we assigned tags to all of our urls and didn't identify
    # a specific match below.

    # 'include' reference in configuration file would have included the file a
    # second time (since recursion default is 1).
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "test config",
            "--config",
            str(t),
        ],
    )
    # Even when recursion take place, tags are all honored
    # so 2 is returned because nothing was notified
    assert result.exit_code == 3

    # This will send out 1 notification because our tag matches
    # one of the entries above
    # translation: has taga
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "has taga",
            "--config",
            str(t),
            "--tag",
            "taga",
        ],
    )
    assert result.exit_code == 0

    # Test recursion
    result = runner.invoke(
        cli.main,
        [
            "-t",
            "test title",
            "-b",
            "test body",
            "--config",
            str(t),
            "--tag",
            "tagc",
            # Invalid entry specified for recursion
            "-R",
            "invalid",
        ],
    )
    assert result.exit_code == 2

    result = runner.invoke(
        cli.main,
        [
            "-t",
            "test title",
            "-b",
            "test body",
            "--config",
            str(t),
            "--tag",
            "tagc",
            # missing entry specified for recursion
            "--recursive-depth",
        ],
    )
    assert result.exit_code == 2

    result = runner.invoke(
        cli.main,
        [
            "-t",
            "test title",
            "-b",
            "test body",
            "--config",
            str(t),
            "--tag",
            "tagc",
            # Disable recursion (thus inclusion will be ignored)
            "-R",
            "0",
        ],
    )
    assert result.exit_code == 0

    # Test recursion
    result = runner.invoke(
        cli.main,
        [
            "-t",
            "test title",
            "-b",
            "test body",
            "--config",
            str(t),
            "--tag",
            "tagc",
            # Recurse up to 5 times
            "--recursion-depth",
            "5",
        ],
    )
    assert result.exit_code == 0

    # This will send out 2 notifications because by specifying 2 tag
    # entries, we 'or' them together:
    # translation: has taga or tagb or tagd
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "has taga OR tagc OR tagd",
            "--config",
            str(t),
            "--tag",
            "taga",
            "--tag",
            "tagc",
            "--tag",
            "tagd",
        ],
    )
    assert result.exit_code == 0

    # Write a simple text based configuration file
    t = tmpdir.mkdir("apprise-obj2").join("apprise-test2")
    buf = """
    good://localhost/1
    good://localhost/2
    good://localhost/3
    good://localhost/4
    good://localhost/5
    myTag=good://localhost/6
    """
    t.write(buf)

    # This will read our configuration and send a notification to
    # the first 5 entries in the list, but not the one that has
    # the tag associated with it
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "test config",
            "--config",
            str(t),
        ],
    )
    assert result.exit_code == 0

    # Test our notification type switch (it defaults to info) so we want to
    # try it as a different value. Should return without a problem
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "# test config",
            "--config",
            str(t),
            "-n",
            "success",
        ],
    )
    assert result.exit_code == 0

    # Test our notification type switch when set to something unsupported
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "test config",
            "--config",
            str(t),
            "--notification-type",
            "invalid",
        ],
    )
    # An error code of 2 is returned if invalid input is specified on the
    # command line
    assert result.exit_code == 2

    # The notification type switch is case-insensitive
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "test config",
            "--config",
            str(t),
            "--notification-type",
            "WARNING",
        ],
    )
    assert result.exit_code == 0

    # Test our formatting switch (it defaults to text) so we want to try it as
    # a different value. Should return without a problem
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "# test config",
            "--config",
            str(t),
            "-i",
            "markdown",
        ],
    )
    assert result.exit_code == 0

    # Test our formatting switch when set to something unsupported
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "test config",
            "--config",
            str(t),
            "--input-format",
            "invalid",
        ],
    )
    # An error code of 2 is returned if invalid input is specified on the
    # command line
    assert result.exit_code == 2

    # The formatting switch is not case sensitive
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "# test config",
            "--config",
            str(t),
            "--input-format",
            "HTML",
        ],
    )
    assert result.exit_code == 0

    # As a way of ensuring we match the first 5 entries, we can run a
    # --dry-run against the same result set above and verify the output
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "test config",
            "--config",
            str(t),
            "--dry-run",
        ],
    )
    assert result.exit_code == 0
    lines = re.split(r"[\r\n]", result.output.strip())
    # 5 lines of all good:// entries matched + url id underneath
    assert len(lines) == 10
    # Verify we match against the remaining good:// entries
    for i in range(0, 10, 2):
        assert lines[i].endswith("good://")

    # Tags are case-insensitive; mytag matches myTag
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "has mytag",
            "--config",
            str(t),
            "--tag",
            "mytag",
        ],
    )
    assert result.exit_code == 0

    # Same command with --dry-run; one entry matches so exit code is 0
    result = runner.invoke(
        cli.main,
        ["-b", "has mytag", "--config", str(t), "--tag", "mytag", "--dry-run"],
    )
    assert result.exit_code == 0

    # A tag that does not exist in the config produces no matches; the live
    # run returns exit code 3 to signal "no services found".
    result = runner.invoke(
        cli.main,
        ["-b", "no match", "--config", str(t), "--tag", "nonexistent"],
    )
    assert result.exit_code == 3

    # --dry-run must mirror the live result: a non-matching tag also returns
    # exit code 3, not 0.  This guards against dry-run masking "no services
    # found" by always reporting success.
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "no match",
            "--config",
            str(t),
            "--tag",
            "nonexistent",
            "--dry-run",
        ],
    )
    assert result.exit_code == 3

    # Here is a case where we get what was expected; we also attach a file
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "has myTag",
            "--config",
            str(t),
            "--attach",
            join(dirname(__file__), "var", "apprise-test.gif"),
            "--tag",
            "myTag",
        ],
    )
    assert result.exit_code == 0

    # Testing with the --dry-run flag reveals the same positive results
    # because there was at least one match
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "has myTag",
            "--config",
            str(t),
            "--tag",
            "myTag",
            "--dry-run",
        ],
    )
    assert result.exit_code == 0

    #
    # Test environment variables
    #
    # Write a simple text based configuration file
    t2 = tmpdir.mkdir("apprise-obj-env").join("apprise")
    buf = """
    # A general one
    good://localhost

    # A failure (if we use the fail tag)
    fail=bad://localhost

    # A normal one tied to myTag
    myTag=good://nuxref.com
    """
    t2.write(buf)

    with environ(APPRISE_URLS="good://localhost"):
        # This will load okay because we defined the environment
        # variable with a valid URL
        result = runner.invoke(
            cli.main,
            [
                "-b",
                "test environment",
                # Test that we ignore our tag
                "--tag",
                "mytag",
            ],
        )
        assert result.exit_code == 0

        # Same action but without --tag
        result = runner.invoke(
            cli.main,
            [
                "-b",
                "test environment",
            ],
        )
        assert result.exit_code == 0

    with (
        mock.patch("apprise.cli.DEFAULT_CONFIG_PATHS", []),
        environ(APPRISE_URLS="      "),
    ):
        # An empty string is not valid and therefore not loaded so the below
        # fails. We override the DEFAULT_CONFIG_PATHS because we don't want to
        # detect ones loaded on the machine running the unit tests
        result = runner.invoke(
            cli.main,
            [
                "-b",
                "test environment",
            ],
        )
        assert result.exit_code == 1

    with environ(APPRISE_URLS="bad://localhost"):
        result = runner.invoke(
            cli.main,
            [
                "-b",
                "test environment",
            ],
        )
        assert result.exit_code == 1

        # An inline URL overrides the environment.
        # variable
        result = runner.invoke(
            cli.main,
            [
                "-t",
                "test title",
                "-b",
                "test body",
                "good://localhost",
            ],
        )
        assert result.exit_code == 0

        # A Config file also over-rides the environment variable if
        # specified on the command line:
        result = runner.invoke(
            cli.main,
            [
                "-b",
                "has myTag",
                "--config",
                str(t2),
                "--tag",
                "myTag",
            ],
        )
        assert result.exit_code == 0

    with environ(APPRISE_CONFIG_PATH=str(t2)):
        # Load the configuration from the current environment variable.
        result = runner.invoke(
            cli.main,
            [
                "-b",
                "has myTag",
                "--tag",
                "myTag",
            ],
        )
        assert result.exit_code == 0

    with environ(APPRISE_CONFIG=str(t2)):
        # The deprecated name still works and emits a notice.
        result = runner.invoke(
            cli.main,
            [
                "-b",
                "has myTag",
                "--tag",
                "myTag",
            ],
        )
        assert result.exit_code == 0

    with environ(
        APPRISE_CONFIG_PATH=str(t2),
        APPRISE_CONFIG="garbage/file/path.yaml",
    ):
        # Prefer APPRISE_CONFIG_PATH when both names are defined.
        result = runner.invoke(
            cli.main,
            [
                "-b",
                "has myTag",
                "--tag",
                "myTag",
            ],
        )
        assert result.exit_code == 0

    with environ(APPRISE_CONFIG_PATH=str(t2) + ";/another/path"):
        # The current variable accepts multiple configuration paths.
        result = runner.invoke(
            cli.main,
            [
                "-b",
                "has myTag",
                "--tag",
                "myTag",
            ],
        )
        assert result.exit_code == 0

    with (
        mock.patch("apprise.cli.DEFAULT_CONFIG_PATHS", []),
        environ(APPRISE_CONFIG_PATH="      "),
    ):
        # We will fail to send the notification as no path was specified.
        # We override the DEFAULT_CONFIG_PATHS because we don't want to detect
        # ones loaded on the machine running the unit tests
        result = runner.invoke(
            cli.main,
            [
                "-b",
                "my message",
            ],
        )
        assert result.exit_code == 1

    with environ(APPRISE_CONFIG_PATH="garbage/file/path.yaml"):
        # We will fail to send the notification as the path
        # specified is not loadable
        result = runner.invoke(
            cli.main,
            [
                "-b",
                "my message",
            ],
        )
        assert result.exit_code == 1

        # A command-line configuration overrides the invalid environment path.
        result = runner.invoke(
            cli.main,
            [
                "-b",
                "has myTag",
                "--config",
                str(t2),
                "--tag",
                "myTag",
            ],
        )
        assert result.exit_code == 0

    # Explicit URLs take priority over --config.
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "has myTag",
            "--config",
            str(t2),
            "good://localhost",
            "--tag",
            "fail",
        ],
    )
    # Tags are ignored, URL specified, so it trump config
    assert result.exit_code == 0

    # we just repeat the test as a proof that it only executes
    # the urls despite the fact the --config was specified
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "reads the url entry only",
            "--config",
            str(t2),
            "good://localhost",
            "--tag",
            "fail",
        ],
    )
    # Tags are ignored, URL specified, so it trump config
    assert result.exit_code == 0

    # once agian, but we call bad://
    result = runner.invoke(
        cli.main,
        [
            "-b",
            "reads the url entry only",
            "--config",
            str(t2),
            "bad://localhost",
            "--tag",
            "myTag",
        ],
    )
    assert result.exit_code == 1

    # Test Escaping:
    result = runner.invoke(
        cli.main,
        [
            "-e",
            "-t",
            "test\ntitle",
            "-b",
            "test\nbody",
            "good://localhost",
        ],
    )
    assert result.exit_code == 0

    # Test Escaping (without title)
    result = runner.invoke(
        cli.main,
        [
            "--interpret-escapes",
            "-b",
            "test\nbody",
            "good://localhost",
        ],
    )
    assert result.exit_code == 0

    # Test Emojis:
    result = runner.invoke(
        cli.main,
        [
            "-j",
            "-t",
            ":smile:",
            "-b",
            ":grin:",
            "good://localhost",
        ],
    )
    assert result.exit_code == 0

    result = runner.invoke(
        cli.main,
        [
            "--interpret-emojis",
            "-t",
            ":smile:",
            "-b",
            ":grin:",
            "good://localhost",
        ],
    )
    assert result.exit_code == 0


def test_apprise_cli_modules(tmpdir):
    """
    CLI: --plugin (-P)

    """

    runner = CliRunner()

    #
    # Loading of modules works correctly
    #
    notify_cmod_base = tmpdir.mkdir("cli_modules")
    notify_cmod = notify_cmod_base.join("hook.py")
    notify_cmod.write(
        cleandoc("""
    from apprise.decorators import notify

    @notify(on="climod")
    def mywrapper(body, title, notify_type, *args, **kwargs):
        pass
    """)
    )

    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            str(notify_cmod),
            "-t",
            "title",
            "-b",
            "body",
            "climod://",
        ],
    )

    assert result.exit_code == 0

    # Test -P
    result = runner.invoke(
        cli.main,
        [
            "-P",
            str(notify_cmod),
            "-t",
            "title",
            "-b",
            "body",
            "climod://",
        ],
    )

    assert result.exit_code == 0

    # Test double hooks
    notify_cmod2 = notify_cmod_base.join("hook2.py")
    notify_cmod2.write(
        cleandoc("""
    from apprise.decorators import notify

    @notify(on="climod2")
    def mywrapper(body, title, notify_type, *args, **kwargs):
        pass
    """)
    )

    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            str(notify_cmod),
            "--plugin-path",
            str(notify_cmod2),
            "-t",
            "title",
            "-b",
            "body",
            "climod://",
            "climod2://",
        ],
    )

    assert result.exit_code == 0

    with environ(
        APPRISE_PLUGIN_PATH=str(notify_cmod) + ";" + str(notify_cmod2)
    ):
        # Leverage our environment variables to specify the plugin path
        result = runner.invoke(
            cli.main,
            [
                "-b",
                "body",
                "climod://",
                "climod2://",
            ],
        )

        assert result.exit_code == 0


def test_apprise_cli_plugin_path_env_empty_entries(tmpdir, monkeypatch):
    """
    CLI: an empty APPRISE_PLUGIN_PATH entry does not load plugins from the
    current working directory

    """
    # The plugin directory our environment variable points to
    plugin_dir = tmpdir.mkdir("plugins")
    plugin_dir.join("envhook.py").write(
        cleandoc("""
    from apprise.decorators import notify

    @notify(on="envhook")
    def mywrapper(body, title, notify_type, *args, **kwargs):
        pass
    """)
    )

    # The directory we run from; nothing in it should ever be loaded
    cwd = tmpdir.mkdir("cwd")
    cwd.join("cwdhook.py").write(
        cleandoc("""
    from apprise.decorators import notify

    @notify(on="cwdhook")
    def mywrapper(body, title, notify_type, *args, **kwargs):
        pass
    """)
    )
    monkeypatch.chdir(str(cwd))

    runner = CliRunner()
    try:
        # A leading or trailing delimiter leaves an empty entry behind
        for value in (f"{plugin_dir};", f";{plugin_dir}"):
            with environ(APPRISE_PLUGIN_PATH=value):
                result = runner.invoke(cli.main, ["-b", "body", "envhook://"])
                assert result.exit_code == 0

            # Our plugin directory was scanned, the working directory was not
            assert "envhook" in N_MGR
            assert "cwdhook" not in N_MGR

        # A blank variable falls back to the default plugin paths
        for value in ("", "   "):
            with (
                environ(APPRISE_PLUGIN_PATH=value),
                mock.patch.object(
                    cli, "DEFAULT_PLUGIN_PATHS", (str(plugin_dir),)
                ),
                mock.patch.object(
                    cli, "AppriseAsset", side_effect=AppriseAsset
                ) as mock_asset,
            ):
                result = runner.invoke(
                    cli.main, ["-b", "body", "--dry-run", "json://localhost"]
                )
                assert result.exit_code == 0

            # Only the default plugin path was handed to Apprise
            assert mock_asset.call_args.kwargs["plugin_paths"] == [
                str(plugin_dir)
            ]
            assert "cwdhook" not in N_MGR

    finally:
        # Clear loaded modules
        N_MGR.unload_modules()


@pytest.mark.skipif(
    sys.platform == "win32", reason="Unreliable results to be determined"
)
def test_apprise_cli_persistent_storage(tmpdir):
    """
    CLI: test persistent storage

    """

    # This is a made up class that is just used to verify
    class NoURLIDNotification(NotifyBase):
        """A no URL ID."""

        # Update URL identifier
        url_identifier = False

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)

        def send(self, **kwargs):

            # Pretend everything is okay
            return True

        def url(self, *args, **kwargs):
            # Support URL
            return "noper://"

        def parse_url(self, *args, **kwargs):
            # parse our url
            return {"schema": "noper"}

    # This is a made up class that is just used to verify
    class TestNotification(NotifyBase):
        """A Testing Script."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)

        def send(self, **kwargs):

            # Test our persistent settings
            self.store.set("key", "value")
            assert self.store.get("key") == "value"

            # Pretend everything is okay
            return True

        def url(self, *args, **kwargs):
            # Support URL
            return "test://"

        def parse_url(self, *args, **kwargs):
            # parse our url
            return {"schema": "test"}

    # assign test:// to our  notification defined above
    N_MGR["test"] = TestNotification
    N_MGR["noper"] = NoURLIDNotification

    # Write a simple text based configuration file
    config = tmpdir.join("apprise.cfg")
    buf = cleandoc("""
    # Create a config file we can source easily
    test=test://
    noper=noper://

    # Define a second test URL that will
    two-urls=test://

    # Create another entry that has no tag associatd with it
    test://?entry=2
    """)
    config.write(buf)

    runner = CliRunner()

    # Generate notification that creates persistent data
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "storage",
            "list",
        ],
    )
    # list our entries
    assert result.exit_code == 0

    # our persist storage has not been created yet
    stdout = result.stdout.strip()

    # Click output can wrap based on terminal width, and storage backend
    # sizes are not stable across Python/OS variations. Validate semantics.
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+unused\b",
        stdout,
        re.MULTILINE,
    )
    assert re.search(r"(?m)^\s*-\s+test://\s*$", stdout)

    # An invalid mode specified
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--storage-mode",
            "invalid",
            "--config",
            str(config),
            "-g",
            "test",
            "-t",
            "title",
            "-b",
            "body",
        ],
    )
    # Bad mode specified
    assert result.exit_code == 2

    # Invalid uid lenth specified
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--storage-mode",
            "flush",
            "--storage-uid-length",
            1,
            "--config",
            str(config),
            "-g",
            "test",
            "-t",
            "title",
            "-b",
            "body",
        ],
    )
    # storage uid length to small
    assert result.exit_code == 2

    # No files written yet; just config file exists
    dir_content = os.listdir(str(tmpdir))
    assert len(dir_content) == 1
    assert "apprise.cfg" in dir_content

    # Generate notification that creates persistent data
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--storage-mode",
            "flush",
            "--config",
            str(config),
            "-t",
            "title",
            "-b",
            "body",
            "-g",
            "test",
        ],
    )
    # We parsed our data accordingly
    assert result.exit_code == 0

    dir_content = os.listdir(str(tmpdir))
    assert len(dir_content) == 2
    assert "apprise.cfg" in dir_content
    assert "ea482db7" in dir_content

    # Have a look at our storage listings
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "storage",
            "list",
        ],
    )
    # list our entries
    assert result.exit_code == 0

    stdout = result.stdout.strip()
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+active\b",
        stdout,
        re.MULTILINE,
    )

    # keyword list is not required
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "storage",
        ],
    )
    # list our entries
    assert result.exit_code == 0

    stdout = result.stdout.strip()
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+active\b",
        stdout,
        re.MULTILINE,
    )

    # search on something that won't match
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "storage",
            "list",
            "nomatch",
        ],
    )
    # list our entries
    assert result.exit_code == 0

    assert not result.stdout.strip()

    # closest match search
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "storage",
            "list",
            # Closest match will hit a result
            "ea",
        ],
    )
    # list our entries
    assert result.exit_code == 0

    stdout = result.stdout.strip()
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+active\b",
        stdout,
        re.MULTILINE,
    )

    # list is the presumed option if no match
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "storage",
            # Closest match will hit a result
            "ea",
        ],
    )
    # list our entries successfully again..
    assert result.exit_code == 0

    stdout = result.stdout.strip()
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+active\b",
        stdout,
        re.MULTILINE,
    )

    # Search based on tag
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "storage",
            "list",
            # We can match by tags too
            "-g",
            "test",
        ],
    )
    # list our entries
    assert result.exit_code == 0

    stdout = result.stdout.strip()
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+active\b",
        stdout,
        re.MULTILINE,
    )

    # Create a stale 8-char namespace on disk that belongs to a different
    # URL — it must NOT appear in the output when filtering by URL.
    tmpdir.mkdir("aaaaaaaa")

    # Filter by URL directly — no config file required; the URL is loaded
    # inline and its uid is used to match storage entries.
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "storage",
            "list",
            # Pass the raw URL instead of an 8-char UID prefix
            "test://",
        ],
    )
    # Should produce exactly one entry (the url's namespace); the
    # unrelated stale directory 'aaaaaaaa' must not bleed into output.
    assert result.exit_code == 0

    stdout = result.stdout.strip()
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+active\b",
        stdout,
        re.MULTILINE,
    )
    # Confirm only one entry — stale 'aaaaaaaa' must be absent
    assert not re.search(r"aaaaaaaa", stdout)

    # URL filter alongside --config: URL filters trump all other sources,
    # including --config.  'a' is reset and only the URL-filter plugin
    # is loaded.  Its storage was already created, so exactly one active
    # entry should appear.
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "storage",
            "list",
            "test://",
        ],
    )
    assert result.exit_code == 0
    stdout = result.stdout.strip()
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+active\b",
        stdout,
        re.MULTILINE,
    )

    # Duplicate URL filter: the same URL specified twice.  Both entries
    # are added to the fresh Apprise instance; the uids dict groups them
    # under one uid key, so only a single storage entry should appear.
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "storage",
            "list",
            "test://",
            "test://",
        ],
    )
    assert result.exit_code == 0
    stdout = result.stdout.strip()
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+active\b",
        stdout,
        re.MULTILINE,
    )
    # Only one numbered entry should appear despite two URL arguments
    assert len(re.findall(r"^\d+\.", stdout, re.MULTILINE)) == 1

    # URL filter with an unrecognised schema: a.add() silently rejects the
    # URL, leaving the Apprise instance empty.  With no plugin uids resolved,
    # disk_scan is skipped entirely and the output is empty.
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "storage",
            "list",
            "nosuchschema://filter",
        ],
    )
    assert result.exit_code == 0
    assert not result.stdout.strip()

    # URL filter with --tag: URL filter fires rule #1 which clears the tag
    # (same as sending a notification — URLs trump all, including tags).
    # The test:// plugin's storage is shown; the stale dirs are absent
    # because disk_scan is scoped to the URL-filter plugin's uid.
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--tag",
            "test",
            "storage",
            "list",
            "test://",
        ],
    )
    assert result.exit_code == 0
    stdout = result.stdout.strip()
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+active\b",
        stdout,
        re.MULTILINE,
    )
    # Stale dirs must not bleed into output when URL filter is active
    assert not re.search(r"aaaaaaaa", stdout)

    # URL filter scopes PRUNE too: only the test:// plugin's storage
    # directory is eligible; stale dirs like 'aaaaaaaa' are left alone.
    # Use --dry-run so we exercise the _had_url_filters namespace-scoping
    # branch without actually modifying disk (keeping ea482db7 active for
    # the assertions that follow).
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--storage-prune-days",
            0,
            "--dry-run",
            "storage",
            "prune",
            "test://",
        ],
    )
    assert result.exit_code == 0
    # The stale 'aaaaaaaa' directory must still exist after the URL-scoped
    # prune because it was outside the test:// namespace.
    assert os.path.isdir(os.path.join(str(tmpdir), "aaaaaaaa"))

    # URL filter scopes CLEAR too: only the test:// plugin's namespace is
    # cleared; unrelated stale directories are untouched.
    # Use --dry-run so we exercise the _had_url_filters scoping path
    # without wiping ea482db7 contents (subsequent tests expect it active).
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--dry-run",
            "storage",
            "clear",
            "test://",
        ],
    )
    assert result.exit_code == 0
    # 'aaaaaaaa' must still be present — it was outside the cleared scope
    assert os.path.isdir(os.path.join(str(tmpdir), "aaaaaaaa"))

    # Tag-scoped PRUNE: --tag limits the prune namespace to only the uids
    # that matched the tag filter.  The stale 'aaaaaaaa' directory is
    # outside that namespace and must not be removed.
    # Use --dry-run so the test is non-destructive and ea482db7 stays active.
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "--tag",
            "test",
            "--storage-prune-days",
            0,
            "--dry-run",
            "storage",
            "prune",
        ],
    )
    assert result.exit_code == 0
    # The stale 'aaaaaaaa' directory must be untouched — it was outside the
    # tag-scoped prune namespace.
    assert os.path.isdir(os.path.join(str(tmpdir), "aaaaaaaa"))

    # Tag-scoped CLEAR: same principle — only the tagged plugin's namespace
    # is eligible for clearing; everything else is left alone.
    # Use --dry-run to keep ea482db7 active for subsequent assertions.
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "--tag",
            "test",
            "--dry-run",
            "storage",
            "clear",
        ],
    )
    assert result.exit_code == 0
    # The stale 'aaaaaaaa' directory must survive — it was not in scope
    assert os.path.isdir(os.path.join(str(tmpdir), "aaaaaaaa"))

    # When a tag or URL filter is specified but resolves to nothing,
    # disk_prune() must NOT be called. The tests below confirm that ea482db7
    # survives each no-match check.

    # Tag-scoped PRUNE with a tag that matches no loaded plugin: nothing
    # resolves so disk_prune() must be skipped entirely.
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "--tag",
            "no-such-tag",
            "--storage-prune-days",
            0,
            "storage",
            "prune",
        ],
    )
    assert result.exit_code == 0
    # A prune with no matches must leave existing storage intact.
    assert os.path.isdir(os.path.join(str(tmpdir), "ea482db7"))

    # Tag-scoped CLEAR with the same unmatchable tag: same guard must fire.
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "--tag",
            "no-such-tag",
            "storage",
            "clear",
        ],
    )
    assert result.exit_code == 0
    # A clear with no matches must leave existing storage intact.
    assert os.path.isdir(os.path.join(str(tmpdir), "ea482db7"))

    # URL filter that fails to load (unknown schema): _had_url_filters is
    # True but no uid resolves, so disk_prune() must not be called.
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--storage-prune-days",
            0,
            "storage",
            "prune",
            "nosuchschema://",
        ],
    )
    assert result.exit_code == 0
    assert os.path.isdir(os.path.join(str(tmpdir), "ea482db7"))

    # Same guard applies to clear when the URL filter resolves nothing.
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "storage",
            "clear",
            "nosuchschema://",
        ],
    )
    assert result.exit_code == 0
    assert os.path.isdir(os.path.join(str(tmpdir), "ea482db7"))

    # Prune call but prune-days set incorrectly
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--storage-prune-days",
            -1,
            "storage",
            "prune",
        ],
    )
    # storage prune days is invalid
    assert result.exit_code == 2

    # Create a tmporary namespace
    tmpdir.mkdir("namespace")

    # Generates another listing
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "storage",
        ],
    )

    # list our entries
    assert result.exit_code == 0

    stdout = result.stdout.strip()
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+active\b",
        stdout,
        re.MULTILINE,
    )
    assert re.match(
        r".*\s*[0-9]\.\s+namespace\s+0\.00B\s+stale.*",
        stdout,
        (re.MULTILINE | re.DOTALL),
    )

    # Generates another listing but utilize the tag
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "--tag",
            "test",
            "storage",
        ],
    )

    # list our entries
    assert result.exit_code == 0

    stdout = result.stdout.strip()
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+active\b",
        stdout,
        re.MULTILINE,
    )
    assert (
        re.match(
            r".*\s*[0-9]\.\s+namespace\s+0\.00B\s+stale.*",
            stdout,
            (re.MULTILINE | re.DOTALL),
        )
        is None
    )

    # Clear all of our accumulated disk space
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "storage",
            "clear",
        ],
    )

    # successful
    assert result.exit_code == 0

    # Generate another listing
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "storage",
        ],
    )

    # list our entries
    assert result.exit_code == 0

    stdout = result.stdout.strip()
    # back to unused state and 0 bytes
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+unused\b",
        stdout,
        re.MULTILINE,
    )
    # namespace is gone now
    assert (
        re.match(
            r".*\s*[0-9]\.\s+namespace\s+0\.00B\s+stale.*",
            stdout,
            (re.MULTILINE | re.DOTALL),
        )
        is None
    )

    # Provide both tags and uid
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "storage",
            "ea",
            "-g",
            "test",
        ],
    )

    # list our entries
    assert result.exit_code == 0

    stdout = result.stdout.strip()
    # back to unused state and 0 bytes
    assert re.match(
        r"^[0-9]\.\s+[a-z0-9_-]{8}\s+0\.00B\s+unused\s+-\s+test://$",
        stdout,
        re.MULTILINE,
    )

    # Generate notification that creates persistent data
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--storage-mode",
            "flush",
            "--config",
            str(config),
            "-t",
            "title",
            "-b",
            "body",
            "-g",
            "test",
        ],
    )
    # We parsed our data accordingly
    assert result.exit_code == 0

    # Have a look at our storage listings
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "storage",
            "list",
        ],
    )
    # list our entries
    assert result.exit_code == 0

    stdout = result.stdout.strip()
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+active\b",
        stdout,
        re.MULTILINE,
    )

    # Prune call but prune-days set incorrectly
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "storage",
            "prune",
        ],
    )

    # Run our prune successfully
    assert result.exit_code == 0

    # Have a look at our storage listings (expected no change in output)
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "storage",
            "list",
        ],
    )
    # list our entries
    assert result.exit_code == 0

    stdout = result.stdout.strip()
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+active\b",
        stdout,
        re.MULTILINE,
    )

    # Prune call but prune-days set incorrectly
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            # zero simulates a full clean
            "--storage-prune-days",
            0,
            "storage",
            "prune",
        ],
    )

    # Run our prune successfully
    assert result.exit_code == 0

    # Have a look at our storage listings (expected no change in output)
    result = runner.invoke(
        cli.main,
        [
            "--storage-path",
            str(tmpdir),
            "--config",
            str(config),
            "storage",
            "list",
        ],
    )
    # list our entries
    assert result.exit_code == 0

    # Note: An prune/expiry of zero gets everything except for MS Windows
    # during testing only.
    # Until this can be resolved, this is the section of the test that
    # caused us to disable it in MS Windows
    stdout = result.stdout.strip()
    assert re.search(
        r"^1\.\s+[a-z0-9_-]{8}\s+\d+(?:\.\d{2})?[KMGT]?B\s+unused\b",
        stdout,
        re.MULTILINE,
    )

    # New Temporary namespace
    new_persistent_base = tmpdir.mkdir("namespace")
    with environ(APPRISE_STORAGE_PATH=str(new_persistent_base)):
        # Reload our module
        reload(cli)

        # Nothing in our directory yet
        dir_content = os.listdir(str(new_persistent_base))
        assert len(dir_content) == 0

        # Generate notification that creates persistent data
        # storage path is pulled out of our environment variable
        result = runner.invoke(
            cli.main,
            [
                "--storage-mode",
                "flush",
                "--config",
                str(config),
                "-t",
                "title",
                "-b",
                "body",
                "-g",
                "test",
            ],
        )
        # We parsed our data accordingly
        assert result.exit_code == 0

        # Now content exists
        dir_content = os.listdir(str(new_persistent_base))
        assert len(dir_content) == 1

    # Reload our module with our environment variable gone
    reload(cli)

    # Clear loaded modules
    N_MGR.unload_modules()


@mock.patch("apprise.cli.DEFAULT_CONFIG_PATHS", [])
@mock.patch("requests.request")
def test_apprise_cli_empty_url(mock_request, tmpdir):
    """CLI: An empty URL is not a short form of the storage keyword."""
    mock_request.return_value = requests.Request()
    mock_request.return_value.status_code = requests.codes.ok

    runner = CliRunner()
    base = ["--storage-path", str(tmpdir), "-b", "test body"]

    # An unset variable in a script leaves an empty URL behind; nothing can be
    # sent, so this must not be reported as a success
    result = runner.invoke(cli.main, [*base, ""])
    assert result.exit_code == 1
    assert "You must specify at least one service URL" in result.output
    assert mock_request.call_count == 0

    # The other URLs are still notified, whatever the order they are in
    for urls in (["", "json://localhost"], ["json://localhost", ""]):
        mock_request.reset_mock()
        result = runner.invoke(cli.main, [*base, *urls])
        assert result.exit_code == 0
        assert mock_request.call_count == 1

    # The storage keyword can still be shortened
    for keyword in ("storage", "stor", "s"):
        mock_request.reset_mock()
        result = runner.invoke(cli.main, [*base, keyword, "list"])
        assert result.exit_code == 0
        assert result.output.strip() == ""
        assert mock_request.call_count == 0


@mock.patch("apprise.cli.DEFAULT_CONFIG_PATHS", [])
def test_apprise_cli_storage_empty_id(tmpdir):
    """CLI: An empty storage ID matches nothing, like any unknown ID."""
    runner = CliRunner()
    config = tmpdir.join("apprise.cfg")
    config.write("json://localhost")
    storage = tmpdir.mkdir("storage")
    base = ["--storage-path", str(storage), "--config", str(config)]

    # Prepare two storage entries
    for uid in ("aaaaaaaa", "bbbbbbbb"):
        storage.mkdir(uid).join("cache.psdata").write("data")

    # An empty ID gets the same answer as an unknown one
    for uid in ("", "zzzz"):
        # Nothing is listed, with or without the action
        for args in (["list", uid], [uid]):
            result = runner.invoke(cli.main, [*base, "storage", *args])
            assert result.exit_code == 0
            assert result.output.strip() == ""

        # Nothing is removed
        for args in (["clear"], ["prune", "--storage-prune-days", "0"]):
            result = runner.invoke(cli.main, [*base, "storage", *args, uid])
            assert result.exit_code == 0
            assert len(storage.listdir()) == 2

    # Only the ID that was named is removed when an empty one is beside it
    result = runner.invoke(cli.main, [*base, "storage", "clear", "", "aaaa"])
    assert result.exit_code == 0
    assert [entry.basename for entry in storage.listdir()] == ["bbbbbbbb"]

    # No ID at all still lists and clears everything
    result = runner.invoke(cli.main, [*base, "storage", "list"])
    assert result.exit_code == 0
    assert "bbbbbbbb" in result.output
    assert "json://localhost" in result.output

    result = runner.invoke(cli.main, [*base, "storage", "clear"])
    assert result.exit_code == 0
    assert storage.listdir() == []


@pytest.mark.parametrize(
    "prune_days, uid_length, expected",
    [
        ("", "", (30, 8)),
        ("   ", "abc", (30, 8)),
        ("not-a-number", "", (30, 8)),
        ("45", " 12 ", (45, 12)),
    ],
)
def test_apprise_cli_storage_env_defaults(prune_days, uid_length, expected):
    """
    CLI: an empty or invalid storage environment variable no longer breaks
    loading the CLI or --help

    """
    try:
        with environ(
            APPRISE_STORAGE_PRUNE_DAYS=prune_days,
            APPRISE_STORAGE_UID_LENGTH=uid_length,
        ):
            reload(cli)
            assert expected == (
                cli.DEFAULT_STORAGE_PRUNE_DAYS,
                cli.DEFAULT_STORAGE_UID_LENGTH,
            )

            result = CliRunner().invoke(cli.main, ["--help"])
            assert result.exit_code == 0
    finally:
        reload(cli)


def test_apprise_cli_storage_env_invalid():
    """CLI: a non-numeric storage environment variable stops the CLI."""
    try:
        with environ(APPRISE_STORAGE_PRUNE_DAYS="abc"):
            reload(cli)
            assert cli.INVALID_ENV == [("APPRISE_STORAGE_PRUNE_DAYS", "abc")]

            # --help still works so the user can find the right value
            result = CliRunner().invoke(cli.main, ["--help"])
            assert result.exit_code == 0

            # Anything else stops with a message naming the variable
            result = CliRunner().invoke(cli.main, ["-b", "test"])
            assert result.exit_code == 2
            assert "APPRISE_STORAGE_PRUNE_DAYS" in result.output
    finally:
        reload(cli)


def test_apprise_cli_storage_path_env_priority(tmpdir):
    """CLI: --storage-path beats APPRISE_STORAGE_PATH, and blank is unset."""
    env_path = str(tmpdir.mkdir("env"))
    cli_path = str(tmpdir.mkdir("cli"))

    def storage_path_used(*args, **env):
        """Returns the storage path the CLI handed to AppriseAsset."""
        with (
            environ(**env),
            mock.patch.object(
                cli, "AppriseAsset", wraps=AppriseAsset
            ) as mock_asset,
        ):
            result = CliRunner().invoke(
                cli.main,
                [*args, "-b", "body", "--dry-run", "json://localhost"],
            )
            assert result.exit_code == 0
            assert mock_asset.call_count == 1
            return mock_asset.call_args.kwargs["storage_path"]

    # The environment variable is used when no --storage-path is given
    assert storage_path_used(APPRISE_STORAGE_PATH=env_path) == path_decode(
        env_path
    )

    # An explicit --storage-path always wins over the environment variable
    assert storage_path_used(
        "--storage-path", cli_path, APPRISE_STORAGE_PATH=env_path
    ) == path_decode(cli_path)

    # A blank environment variable is ignored instead of pointing the
    # storage at the current working directory
    for value in ("", "   "):
        assert storage_path_used(APPRISE_STORAGE_PATH=value) == path_decode(
            cli.DEFAULT_STORAGE_PATH
        )


def test_apprise_cli_details(tmpdir):
    """
    CLI: --details (-l)

    """

    runner = CliRunner()

    #
    # Testing the printout of our details
    #   --details or -l
    #
    result = runner.invoke(
        cli.main,
        [
            "--details",
        ],
    )
    assert result.exit_code == 0

    result = runner.invoke(
        cli.main,
        [
            "-l",
        ],
    )
    assert result.exit_code == 0

    # Clear loaded modules
    N_MGR.unload_modules()

    # This is a made up class that is just used to verify
    class TestReq01Notification(NotifyBase):
        """This class is used to test various requirement configurations."""

        # Set some requirements
        requirements: ClassVar[RequirementsSpec] = {
            "packages_required": [
                "cryptography <= 3.4",
                "ultrasync",
            ],
            "packages_recommended": "django",
        }

        def url(self, **kwargs):
            # Support URL
            return ""

        def send(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["req01"] = TestReq01Notification

    # This is a made up class that is just used to verify
    class TestReq02Notification(NotifyBase):
        """This class is used to test various requirement configurations."""

        # Just not enabled at all
        enabled = False

        # Set some requirements
        requirements: ClassVar[RequirementsSpec] = {
            # None and/or [] is implied, but jsut to show that the code won't
            # crash if explicitly set this way:
            "packages_required": None,
            "packages_recommended": [
                "cryptography <= 3.4",
            ],
        }

        def url(self, **kwargs):
            # Support URL
            return ""

        def send(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["req02"] = TestReq02Notification

    # This is a made up class that is just used to verify
    class TestReq03Notification(NotifyBase):
        """This class is used to test various requirement configurations."""

        # Set requirements with a custom details value.
        requirements: ClassVar[RequirementsSpec] = {
            # Allow callers to override the plugin's default details.
            "details": _("some specified requirement details"),
            # We can set a string value as well (it does not have to be a list)
            "packages_recommended": "cryptography <= 3.4",
        }

        def url(self, **kwargs):
            # Support URL
            return ""

        def send(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["req03"] = TestReq03Notification

    # This is a made up class that is just used to verify
    class TestReq04Notification(NotifyBase):
        """This class is used to test a case where our requirements is fixed to
        a None."""

        # This is the same as saying there are no requirements
        requirements = None

        def url(self, **kwargs):
            # Support URL
            return ""

        def send(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["req04"] = TestReq04Notification

    # This is a made up class that is just used to verify
    class TestReq05Notification(NotifyBase):
        """This class is used to test a case where only packages_recommended is
        identified."""

        requirements: ClassVar[RequirementsSpec] = {
            "packages_recommended": "cryptography <= 3.4"
        }

        def url(self, **kwargs):
            # Support URL
            return ""

        def send(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["req05"] = TestReq05Notification

    class TestDisabled01Notification(NotifyBase):
        """This class is used to test a pre-disabled state."""

        # Just flat out disable our service
        enabled = False

        # we'll use this as a key to make our service easier to find
        # in the next part of the testing
        service_name = "na01"

        def url(self, **kwargs):
            # Support URL
            return ""

        def notify(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["na01"] = TestDisabled01Notification

    class TestDisabled02Notification(NotifyBase):
        """This class is used to test a post-disabled state."""

        # we'll use this as a key to make our service easier to find
        # in the next part of the testing
        service_name = "na02"

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

            # enable state changes **AFTER** we initialize
            self.enabled = False

        def url(self, **kwargs):
            # Support URL
            return ""

        def notify(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["na02"] = TestDisabled02Notification

    # We'll add a good notification to our list
    class TesEnabled01Notification(NotifyBase):
        """This class is just a simple enabled one."""

        # we'll use this as a key to make our service easier to find
        # in the next part of the testing
        service_name = "good"

        def url(self, **kwargs):
            # Support URL
            return ""

        def send(self, **kwargs):
            # Pretend everything is okay (so we don't break other tests)
            return True

    N_MGR["good"] = TesEnabled01Notification

    # Verify that we can pass through all of our different details
    result = runner.invoke(
        cli.main,
        [
            "--details",
        ],
    )
    assert result.exit_code == 0

    result = runner.invoke(
        cli.main,
        [
            "-l",
        ],
    )
    assert result.exit_code == 0

    # Clear loaded modules
    N_MGR.unload_modules()


def test_apprise_cli_print_help():
    """
    CLI: --help (-h)

    """
    runner = CliRunner()

    # Clear our working variables so they don't obstruct the next test
    # This simulates an actual call from the CLI.  Unfortunately through
    # testing were occupying the same memory space so our singleton's
    # have already been populated
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()

    # Print help and exit
    result = runner.invoke(cli.main, ["--help"])
    assert result.exit_code == 0

    result = runner.invoke(cli.main, ["-h"])
    assert result.exit_code == 0


@mock.patch("requests.request")
def test_apprise_cli_plugin_loading(mock_request, tmpdir):
    """
    CLI: --plugin-path (-P)

    """
    # Prepare Mock
    mock_request.return_value = requests.Request()
    mock_request.return_value.status_code = requests.codes.ok

    runner = CliRunner()

    # Clear our working variables so they don't obstruct the next test
    # This simulates an actual call from the CLI.  Unfortunately through
    # testing were occupying the same memory space so our singleton's
    # have already been populated
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()

    # Test a path that has no files to load in it
    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            join(str(tmpdir), "invalid_path"),
            "-b",
            "test\nbody",
            "json://localhost",
        ],
    )
    # The valid notification still loads despite the invalid path.
    assert result.exit_code == 0

    # Directories that don't exist passed in by the CLI aren't even scanned
    assert len(N_MGR._paths_previously_scanned) == 0
    assert len(N_MGR._custom_module_map) == 0

    # Test our current existing path that has no entries in it
    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            str(tmpdir.mkdir("empty")),
            "-b",
            "test\nbody",
            "json://localhost",
        ],
    )
    # The valid notification still loads despite the invalid path.
    assert result.exit_code == 0
    assert len(N_MGR._paths_previously_scanned) == 1
    assert join(str(tmpdir), "empty") in N_MGR._paths_previously_scanned

    # However there was nothing to load
    assert len(N_MGR._custom_module_map) == 0

    # Clear our working variables so they don't obstruct the next test
    # This simulates an actual call from the CLI.  Unfortunately through
    # testing were occupying the same memory space so our singleton's
    # have already been populated
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()

    # Prepare ourselves a file to work with
    notify_hook_a_base = tmpdir.mkdir("random")
    notify_hook_a = notify_hook_a_base.join("myhook01.py")
    notify_hook_a.write(
        cleandoc("""
    raise ImportError
    """)
    )

    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            str(notify_hook_a),
            "-b",
            "test\nbody",
            # A custom hook:
            "clihook://",
        ],
    )
    # It doesn't exist so it will fail
    # meanwhile we would have failed to load the myhook path
    assert result.exit_code == 1

    # The valid notification still loads despite the invalid path.
    assert len(N_MGR._paths_previously_scanned) == 1
    assert str(notify_hook_a) in N_MGR._paths_previously_scanned
    # However there was nothing to load
    assert len(N_MGR._custom_module_map) == 0

    # Prepare ourselves a file to work with
    notify_hook_aa = notify_hook_a_base.join("myhook02.py")
    notify_hook_aa.write(
        cleandoc("""
    garbage entry
    """)
    )

    N_MGR.plugins()
    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            str(notify_hook_aa),
            "-b",
            "test\nbody",
            # A custom hook:
            "clihook://custom",
        ],
    )
    # It doesn't exist so it will fail
    # meanwhile we would have failed to load the myhook path
    assert result.exit_code == 1

    # The path is silently loaded but fails...
    # as a result the path stacks with the last
    assert len(N_MGR._paths_previously_scanned) == 2
    assert str(notify_hook_a) in N_MGR._paths_previously_scanned
    assert str(notify_hook_aa) in N_MGR._paths_previously_scanned
    # However there was nothing to load
    assert len(N_MGR._custom_module_map) == 0

    # Clear our working variables so they don't obstruct the next test
    # This simulates an actual call from the CLI.  Unfortunately through
    # testing were occupying the same memory space so our singleton's
    # have already been populated
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()

    # Prepare ourselves a file to work with
    notify_hook_b = tmpdir.mkdir("goodmodule").join("__init__.py")
    notify_hook_b.write(
        cleandoc("""
    from apprise.decorators import notify

    # We want to trigger on anyone who configures a call to clihook://
    @notify(on="clihook")
    def mywrapper(body, title, notify_type, *args, **kwargs):
        # A simple test - print to screen
        print("{}: {} - {}".format(notify_type, title, body))

        # No return (so a return of None) get's translated to True

    # Define another in the same file
    @notify(on="clihookA")
    def mywrapper(body, title, notify_type, *args, **kwargs):
        # A simple test - print to screen
        print("!! {}: {} - {}".format(notify_type, title, body))

        # No return (so a return of None) get's translated to True
    """)
    )

    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            str(tmpdir),
            "-b",
            "test body",
            # A custom hook:
            "clihook://still/valid",
        ],
    )

    # We can detect the goodmodule (which has an __init__.py in it)
    # so we'll load okay
    assert result.exit_code == 0

    # Let's see how things got loaded:
    assert len(N_MGR._paths_previously_scanned) == 2
    assert str(tmpdir) in N_MGR._paths_previously_scanned
    # absolute path to detected module is also added
    assert (
        join(str(tmpdir), "goodmodule", "__init__.py")
        in N_MGR._paths_previously_scanned
    )

    # We also loaded our clihook properly
    assert len(N_MGR._custom_module_map) == 1

    # We can find our new hook loaded in our schema map now...
    assert "clihook" in N_MGR

    # Capture our key for reference
    key = next(iter(N_MGR._custom_module_map.keys()))

    # We loaded 2 entries from the same file
    assert len(N_MGR._custom_module_map[key]["notify"]) == 2
    assert "clihook" in N_MGR._custom_module_map[key]["notify"]
    # Converted to lower case
    assert "clihooka" in N_MGR._custom_module_map[key]["notify"]

    # Our function name
    assert (
        N_MGR._custom_module_map[key]["notify"]["clihook"]["fn_name"]
        == "mywrapper"
    )
    # What we parsed from the `on` keyword in the @notify decorator
    assert (
        N_MGR._custom_module_map[key]["notify"]["clihook"]["url"]
        == "clihook://"
    )
    # our default name Assignment.  This can be-overridden on the @notify
    # decorator by just adding a name= to the parameter list
    assert N_MGR["clihook"].service_name == "Custom - clihook"

    # Our Base Notification object when initialized:
    assert (
        len(N_MGR._module_map[N_MGR._custom_module_map[key]["name"]]["plugin"])
        == 2
    )
    for plugin in N_MGR._module_map[N_MGR._custom_module_map[key]["name"]][
        "plugin"
    ]:
        assert isinstance(plugin(), NotifyBase)

    # Clear our working variables so they don't obstruct the next test
    # This simulates an actual call from the CLI.  Unfortunately through
    # testing were occupying the same memory space so our singleton's
    # have already been populated
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()
    del N_MGR["clihook"]

    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            str(notify_hook_b),
            "-b",
            "test body",
            # A custom hook:
            "clihook://",
        ],
    )

    # Absolute path to __init__.py is okay
    assert result.exit_code == 0

    # we can verify that it prepares our message
    assert result.stdout.strip() == "info:  - test body"

    # Clear our working variables so they don't obstruct the next test
    # This simulates an actual call from the CLI.  Unfortunately through
    # testing were occupying the same memory space so our singleton's
    # have already been populated
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()
    del N_MGR["clihook"]

    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            dirname(str(notify_hook_b)),
            "-b",
            "test body",
            # A custom hook:
            "clihook://",
        ],
    )

    # Now we succeed to load our module when pointed to it only because
    # an __init__.py is found on the inside of it
    assert result.exit_code == 0

    # we can verify that it prepares our message
    assert result.stdout.strip() == "info:  - test body"

    # Test double paths that are the same; this ensures we only
    # load the plugin once
    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            dirname(str(notify_hook_b)),
            "--plugin-path",
            str(notify_hook_b),
            "--details",
        ],
    )

    # Now we succeed to load our module when pointed to it only because
    # an __init__.py is found on the inside of it
    assert result.exit_code == 0

    # Clear our working variables so they don't obstruct the next test
    # This simulates an actual call from the CLI.  Unfortunately through
    # testing were occupying the same memory space so our singleton's
    # have already been populated
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()
    del N_MGR["clihook"]

    # Prepare ourselves a file to work with
    notify_hook_b = tmpdir.mkdir("complex").join("complex.py")
    notify_hook_b.write(
        cleandoc("""
    from apprise.decorators import notify

    # Existing elements cannot be overridden.
    # in this case json://
    @notify(on="json")
    def mywrapper_01(body, title, notify_type, *args, **kwargs):
        # Return True (same as None)
        return True

    @notify(on="willfail", name="always failing...")
    def mywrapper_02(body, title, notify_type, *args, **kwargs):
        # Simply fail
        return False

    @notify(on="clihook1", name="the original clihook entry")
    def mywrapper_03(body, title, notify_type, *args, **kwargs):
        # Return True
        return True

    # A duplicate schema cannot be loaded.
    @notify(on="clihook1", name="a duplicate of the clihook entry")
    def mywrapper_04(body, title, notify_type, *args, **kwargs):
        # Return True
        return True

    # A schema URL may also provide defaults for the wrapper.
    @notify(on="clihook2://localhost")
    def mywrapper_05(body, title, notify_type, *args, **kwargs):
        # Return True
        return True


    # This can't load because of the defined schema/on definition
    @notify(on="", name="an invalid schema was specified")
    def mywrapper_06(body, title, notify_type, *args, **kwargs):
        return True
    """)
    )

    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            join(str(tmpdir), "complex"),
            "-b",
            "test body",
            # A custom hook that does not exist
            "clihook://",
        ],
    )

    # Since clihook:// isn't in our complex listing, this will fail
    assert result.exit_code == 1

    # Let's see how things got loaded
    assert len(N_MGR._paths_previously_scanned) == 2
    # Our path we specified on the CLI...
    assert join(str(tmpdir), "complex") in N_MGR._paths_previously_scanned

    # absolute path to detected module is also added
    assert (
        join(str(tmpdir), "complex", "complex.py")
        in N_MGR._paths_previously_scanned
    )

    # We loaded our one module successfuly
    assert len(N_MGR._custom_module_map) == 1

    # We can find our new hook loaded in our SCHEMA_MAP now...
    assert "willfail" in N_MGR
    assert "clihook1" in N_MGR
    assert "clihook2" in N_MGR

    # Capture our key for reference
    key = next(iter(N_MGR._custom_module_map.keys()))

    assert len(N_MGR._custom_module_map[key]["notify"]) == 3
    assert "willfail" in N_MGR._custom_module_map[key]["notify"]
    assert "clihook1" in N_MGR._custom_module_map[key]["notify"]
    # We only load 1 instance of the clihook2, the second will fail
    assert "clihook2" in N_MGR._custom_module_map[key]["notify"]
    # We can never load previously created notifications
    assert "json" not in N_MGR._custom_module_map[key]["notify"]

    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            join(str(tmpdir), "complex"),
            "-b",
            "test body",
            # A custom notification set up for failure
            "willfail://",
        ],
    )
    # Note that the failure of the decorator carries all the way back
    # to the CLI
    assert result.exit_code == 1

    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            join(str(tmpdir), "complex"),
            "-b",
            "test body",
            # our clihook that returns true
            "clihook1://",
            # our other loaded clihook
            "clihook2://",
        ],
    )
    # Note that the failure of the decorator carries all the way back
    # to the CLI
    assert result.exit_code == 0

    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            join(str(tmpdir), "complex"),
            "--notification-type",
            "invalid",
            "-b",
            "test body",
            # our clihook that returns true
            "clihook1://",
        ],
    )
    # Bad notification type specified
    assert result.exit_code == 2

    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            join(str(tmpdir), "complex"),
            "-b",
            "-i",
            "warningtest body",
            # our clihook that returns true
            "clihook1://",
        ],
    )
    # Bad notification type specified
    assert result.exit_code == 0

    result = runner.invoke(
        cli.main,
        [
            "--plugin-path",
            join(str(tmpdir), "complex"),
            # Print our custom details to the screen
            "--details",
        ],
    )
    assert "willfail" in result.stdout
    assert "always failing..." in result.stdout

    assert "clihook1" in result.stdout
    assert "the original clihook entry" in result.stdout
    assert "a duplicate of the clihook entry" not in result.stdout

    assert "clihook2" in result.stdout
    assert "Custom - clihook2" in result.stdout

    # Note that the failure of the decorator carries all the way back
    # to the CLI
    assert result.exit_code == 0


@mock.patch("platform.system")
def test_apprise_cli_windows_env(mock_system):
    """
    CLI: Windows Environment

    """
    # Force a windows environment
    mock_system.return_value = "Windows"

    # Reload our module
    reload(cli)


@mock.patch("apprise.cli.NotificationManager")
@mock.patch("importlib.metadata.packages_distributions", create=True)
@mock.patch("importlib.metadata.version")
@mock.patch("apprise.cli.logger")
def test_apprise_cli_runtime_env_skip_when_not_debug(
    mock_logger, mock_ver, mock_dist, mock_mgr
):
    """
    CLI: _log_runtime_env() exits immediately when not at DEBUG level.
    """
    # Simulate a logger that is not at DEBUG level
    mock_logger.isEnabledFor.return_value = False

    cli._log_runtime_env()

    # Nothing should be computed or logged
    mock_logger.debug.assert_not_called()
    mock_mgr.assert_not_called()
    mock_dist.assert_not_called()
    mock_ver.assert_not_called()


@mock.patch("apprise.cli.NotificationManager")
@mock.patch("importlib.metadata.packages_distributions", create=True)
@mock.patch("importlib.metadata.version")
@mock.patch("apprise.cli.logger")
def test_apprise_cli_runtime_env_logging(
    mock_logger, mock_ver, mock_dist, mock_mgr
):
    """
    CLI: _log_runtime_env() summary
    """
    # Simulate a DEBUG-level logger
    mock_logger.isEnabledFor.return_value = True

    # Plugin whose dep should appear in output
    class EnabledPlugin:
        enabled = True

        @staticmethod
        def runtime_deps():
            return ("testpkg",)

    # Dependencies from disabled plugins must not appear.
    class DisabledPlugin:
        enabled = False

        @staticmethod
        def runtime_deps():
            return ("disabled-dep",)

    # Plugins without runtime_deps are skipped.
    class NoRuntimeDepsPlugin:
        enabled = True

    mock_mgr.return_value = [
        {
            "plugin": {
                EnabledPlugin,
                DisabledPlugin,
                NoRuntimeDepsPlugin,
            },
        },
    ]
    mock_dist.return_value = {"testpkg": ["test-package"]}
    mock_ver.return_value = "9.9.9"

    cli._log_runtime_env()

    # Collect positional-arg tuples from each debug() call
    calls = [a for a, _ in mock_logger.debug.call_args_list]

    # Environment summary lines must be present
    assert any(a[0] == "Apprise: %s" for a in calls)
    assert any(a[0] == "Python: %s" for a in calls)
    assert any(a[0] == "Platform: %s" for a in calls)
    assert any(a[0] == "Encoding: %s" for a in calls)

    # Resolved deps emitted as a single inline line
    assert any(
        a[0] == "Runtime deps: %s" and a[1] == "test-package=9.9.9"
        for a in calls
    )

    # Disabled plugin dep must not be logged
    assert not any("disabled-dep" in str(a) for a in calls)


@mock.patch("apprise.cli.NotificationManager")
@mock.patch("importlib.metadata.packages_distributions", create=True)
@mock.patch("importlib.metadata.version")
@mock.patch("apprise.cli.logger")
def test_apprise_cli_runtime_env_no_runtime_deps(
    mock_logger, mock_ver, mock_dist, mock_mgr
):
    """
    CLI: _log_runtime_env()
    """
    mock_logger.isEnabledFor.return_value = True

    # Plugin that declares no deps
    class NoDepsPlugin:
        enabled = True

        @staticmethod
        def runtime_deps():
            return ()

    mock_mgr.return_value = [{"plugin": {NoDepsPlugin}}]

    cli._log_runtime_env()

    # Environment header was still logged
    calls = [a for a, _ in mock_logger.debug.call_args_list]
    assert any(a[0] == "Apprise: %s" for a in calls)

    # Package-metadata scan must not have been attempted
    mock_dist.assert_not_called()
    mock_ver.assert_not_called()

    # No "  pkg: ver" lines
    assert not any(a[0] == "Runtime deps: %s" for a in calls)


@mock.patch("apprise.cli.NotificationManager")
@mock.patch("importlib.metadata.packages_distributions", create=True)
@mock.patch("importlib.metadata.version")
@mock.patch("apprise.cli.logger")
def test_apprise_cli_runtime_env_dist_map_exception(
    mock_logger, mock_ver, mock_dist, mock_mgr
):
    """
    CLI: _log_runtime_env() handles packages_distributions() failures.
    """
    mock_logger.isEnabledFor.return_value = True

    class DepPlugin:
        enabled = True

        @staticmethod
        def runtime_deps():
            return ("somepkg",)

    mock_mgr.return_value = [{"plugin": {DepPlugin}}]
    mock_dist.side_effect = Exception("metadata unavailable")

    # Must not raise
    cli._log_runtime_env()

    # pkg_version should never be reached
    mock_ver.assert_not_called()

    # No "  pkg: ver" lines
    calls = [a for a, _ in mock_logger.debug.call_args_list]
    assert not any(a[0] == "Runtime deps: %s" for a in calls)


@mock.patch("apprise.cli.NotificationManager")
@mock.patch("importlib.metadata.packages_distributions", create=True)
@mock.patch("importlib.metadata.version")
@mock.patch("apprise.cli.logger")
def test_apprise_cli_runtime_env_lookup_errors(
    mock_logger, mock_ver, mock_dist, mock_mgr
):
    """
    CLI: _log_runtime_env() silently skips packages exception raised.
    """
    mock_logger.isEnabledFor.return_value = True

    # Plugin whose runtime_deps() raises
    class BrokenPlugin:
        enabled = True

        @staticmethod
        def runtime_deps():
            raise RuntimeError("plugin error")

    # Plugin whose dep import name is not in the dist map
    class UnmappedPlugin:
        enabled = True

        @staticmethod
        def runtime_deps():
            return ("notmapped",)

    # Plugin whose dep maps to a dist but the version lookup fails
    class VersionlessPlugin:
        enabled = True

        @staticmethod
        def runtime_deps():
            return ("verpkg",)

    mock_mgr.return_value = [
        {
            "plugin": {
                BrokenPlugin,
                UnmappedPlugin,
                VersionlessPlugin,
            },
        },
    ]

    # "notmapped" absent from map; "verpkg" present but ver raises
    mock_dist.return_value = {"verpkg": ["ver-package"]}
    mock_ver.side_effect = PackageNotFoundError("ver-package")

    # Must not raise
    cli._log_runtime_env()

    # None of the error paths should produce a "  pkg: ver" line
    calls = [a for a, _ in mock_logger.debug.call_args_list]
    assert not any(a[0] == "Runtime deps: %s" for a in calls)


@pytest.mark.skipif(
    sys.version_info < (3, 11),
    reason="packages_distributions requires Python 3.11+",
)
@mock.patch("apprise.cli.NotificationManager")
@mock.patch("apprise.cli.logger")
def test_apprise_cli_runtime_env_no_packages_distributions(
    mock_logger, mock_mgr
):
    """
    CLI: _log_runtime_env() gracefully skips dep listing when
    packages_distributions() is missing (ImportError path).
    Simulates the Python < 3.11 scenario on Python 3.11+ by temporarily
    removing packages_distributions from importlib.metadata.
    """
    import importlib.metadata as _meta

    mock_logger.isEnabledFor.return_value = True

    class DepPlugin:
        enabled = True

        @staticmethod
        def runtime_deps():
            return ("somepkg",)

    mock_mgr.return_value = [{"plugin": {DepPlugin}}]

    # Temporarily hide packages_distributions to trigger the ImportError
    _pd = _meta.packages_distributions
    del _meta.packages_distributions
    try:
        cli._log_runtime_env()
    finally:
        _meta.packages_distributions = _pd

    # Env summary was still logged despite the missing function
    calls = [a for a, _ in mock_logger.debug.call_args_list]
    assert any(a[0] == "Apprise: %s" for a in calls)

    # No dependency list is logged without packages_distributions.
    assert not any(a[0] == "Runtime deps: %s" for a in calls)


# Remove this test when Python 3.9 support is dropped.
@pytest.mark.skipif(
    sys.version_info >= (3, 11),
    reason="packages_distributions exists on Python 3.11+",
)
@mock.patch("apprise.cli.NotificationManager")
@mock.patch("apprise.cli.logger")
def test_apprise_cli_runtime_env_py39_no_packages_distributions(
    mock_logger, mock_mgr
):
    """
    CLI: _log_runtime_env() gracefully skips dep listing on Python < 3.11
    where packages_distributions() is genuinely absent.
    """
    mock_logger.isEnabledFor.return_value = True

    class DepPlugin:
        enabled = True

        @staticmethod
        def runtime_deps():
            return ("somepkg",)

    mock_mgr.return_value = [{"plugin": {DepPlugin}}]

    # This Python version lacks packages_distributions natively.
    cli._log_runtime_env()

    # Env summary was still logged despite the missing function
    calls = [a for a, _ in mock_logger.debug.call_args_list]
    assert any(a[0] == "Apprise: %s" for a in calls)

    # No dependency list is logged without packages_distributions.
    assert not any(a[0] == "Runtime deps: %s" for a in calls)


def test_apprise_cli_limit_option_in_help():
    """
    CLI: --limit (-L) appears in --help output
    """
    runner = CliRunner()
    result = runner.invoke(cli.main, ["--help"])
    assert result.exit_code == 0
    assert "--limit" in result.output
    assert "-L" in result.output


@mock.patch("requests.request")
def test_apprise_cli_notify_runtime_stat_log(mock_request):
    """CLI: log runtime, counts, and overall status after notification.

    Patch only ``logger.debug`` because setup also uses the logger's level.
    """
    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = b""
    mock_request.return_value = response

    runner = CliRunner()
    with mock.patch.object(cli.logger, "debug") as mock_debug:
        result = runner.invoke(
            cli.main,
            ["-t", "title", "-b", "body", "json://good"],
        )
    assert result.exit_code == 0

    calls = [a for a, _ in mock_debug.call_args_list]
    assert any(
        a[0]
        == (
            "Finished in %.2fs. %d service(s) tried (%s): %d sent / "
            "%d failed / %d timed out."
        )
        # The elapsed-seconds value is the first substitution.
        and a[2:] == (1, "SUCCESS", 1, 0, 0)
        for a in calls
    )


@mock.patch("requests.request")
def test_apprise_cli_config_body_format(mock_request, tmpdir):
    """CLI: a configuration file may supply the default input format."""
    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = b""
    mock_request.return_value = response

    # Record the input format each notification is sent with
    seen = []
    notify = Apprise.notify

    def spy(self, *args, **kwargs):
        seen.append(self.asset.body_format)
        return notify(self, *args, **kwargs)

    with_format = tmpdir.join("with-format.yml")
    with_format.write(
        cleandoc("""
        asset:
          body_format: markdown
        urls:
          - json://localhost
        """)
    )
    without_format = tmpdir.join("without-format.yml")
    without_format.write("urls:\n  - json://localhost\n")

    runner = CliRunner()
    with mock.patch.object(Apprise, "notify", spy):
        # The configuration file chooses the format
        result = runner.invoke(
            cli.main, ["-b", "body", "--config", str(with_format)]
        )
        assert result.exit_code == 0

        # --input-format always wins over the configuration file
        result = runner.invoke(
            cli.main,
            ["-b", "body", "--config", str(with_format), "-i", "html"],
        )
        assert result.exit_code == 0

        # With neither, text is used as before
        result = runner.invoke(
            cli.main, ["-b", "body", "--config", str(without_format)]
        )
        assert result.exit_code == 0

    assert seen == ["markdown", "html", "text"]


@mock.patch("apprise.cli._force_exit")
@mock.patch("requests.request")
def test_apprise_cli_limit_option_times_out_service(
    mock_request, mock_force_exit
):
    """CLI: ``--limit`` reports TIMEOUT without requiring a hard exit.

    The long service delay avoids timing races. Mock ``_force_exit`` because
    its real ``os._exit`` would stop the in-process test runner.
    """
    import time

    def _slow_failure(*args, **kwargs):
        """Return a delayed HTTP failure to force the CLI timeout path."""
        time.sleep(2.0)
        response = mock.Mock()
        response.status_code = requests.codes.internal_server_error
        response.content = b""
        response.text = ""
        return response

    mock_request.side_effect = _slow_failure

    runner = CliRunner()
    result = runner.invoke(
        cli.main,
        [
            "-t",
            "title",
            "-b",
            "body",
            "--limit",
            "0.05",
            "json://good?retry=3",
        ],
    )

    # A lone timeout produces the TIMEOUT exit code, not generic FAILURE.
    # Its diagnostic uses logging and is tested separately.
    assert result.exit_code == AppriseResultStatus.TIMEOUT

    # The service finishes during the grace period, avoiding a hard exit.
    mock_force_exit.assert_not_called()


@mock.patch("apprise.cli._force_exit")
@mock.patch("requests.request")
def test_apprise_cli_limit_hard_exit(mock_request, mock_force_exit):
    """Force exit when a call outlives the timeout grace period.

    The call stays blocked until the CLI returns, so it is always still
    running when the grace period ends. ``_force_exit()`` is mocked so the
    test process stays alive.
    """
    import threading

    # Holds the service call open until the CLI has given up on it.
    release = threading.Event()

    def _blocked_failure(*args, **kwargs):
        """Block until released, then return an HTTP failure."""
        release.wait(10)
        response = mock.Mock()
        response.status_code = requests.codes.internal_server_error
        response.content = b""
        response.text = ""
        return response

    mock_request.side_effect = _blocked_failure

    try:
        with mock.patch("apprise.cli.CLI_TIMEOUT_EXIT_GRACE_SECONDS", 0.05):
            runner = CliRunner()
            # The limit leaves a busy runner time to start the call.  A call
            # that starts after the limit is skipped and never forces an exit.
            result = runner.invoke(
                cli.main,
                [
                    "-t",
                    "title",
                    "-b",
                    "body",
                    "--limit",
                    "0.5",
                    "json://good?retry=3",
                ],
            )

    finally:
        # Let the abandoned call finish so it does not hold a pool thread.
        release.set()

    assert result.exit_code == AppriseResultStatus.TIMEOUT
    mock_force_exit.assert_called_once()
    assert mock_force_exit.call_args.args[1] == AppriseResultStatus.TIMEOUT


def test_wait_for_abandoned_calls_polls_full_grace_period():
    """Poll in short intervals until the full grace period expires."""
    with (
        mock.patch("apprise.cli.time.sleep") as mock_sleep,
        mock.patch(
            "apprise.cli.any_abandoned_calls_still_running",
            return_value=True,
        ) as mock_still_running,
    ):
        result = cli._wait_for_abandoned_calls(
            cli.CLI_TIMEOUT_EXIT_GRACE_SECONDS
        )

    assert result is False
    assert mock_still_running.called
    total_slept = sum(call.args[0] for call in mock_sleep.call_args_list)
    assert total_slept == pytest.approx(cli.CLI_TIMEOUT_EXIT_GRACE_SECONDS)
    for call in mock_sleep.call_args_list:
        assert call.args[0] <= cli.CLI_TIMEOUT_EXIT_POLL_INTERVAL


def test_wait_for_abandoned_calls_logs_masked_services():
    """Log masked descriptions for unfinished calls at DEBUG once."""
    with (
        mock.patch("apprise.cli.time.sleep"),
        mock.patch(
            "apprise.cli.any_abandoned_calls_still_running",
            return_value=False,
        ),
        mock.patch(
            "apprise.cli.abandoned_call_descriptions",
            return_value=["dummy (dummy://masked@host)"],
        ),
        mock.patch("apprise.cli.logger.debug") as mock_debug,
    ):
        cli._wait_for_abandoned_calls(cli.CLI_TIMEOUT_EXIT_GRACE_SECONDS)

    first_call_message = mock_debug.call_args_list[0].args
    assert "dummy (dummy://masked@host)" in first_call_message


def test_wait_for_abandoned_calls_exits_early_when_calls_finish():
    """Stop polling as soon as every abandoned call finishes."""
    # Two busy checks produce two short sleeps before completion.
    with (
        mock.patch("apprise.cli.time.sleep") as mock_sleep,
        mock.patch(
            "apprise.cli.any_abandoned_calls_still_running",
            side_effect=[True, True, False],
        ) as mock_still_running,
    ):
        result = cli._wait_for_abandoned_calls(
            cli.CLI_TIMEOUT_EXIT_GRACE_SECONDS
        )

    assert result is True
    assert mock_still_running.call_count == 3
    assert mock_sleep.call_count == 2
    for call in mock_sleep.call_args_list:
        assert call.args[0] == cli.CLI_TIMEOUT_EXIT_POLL_INTERVAL


def test_wait_for_abandoned_calls_finishes_right_as_grace_period_ends():
    """A final post-loop check can catch work that just finished."""
    with (
        mock.patch("apprise.cli.time.sleep"),
        mock.patch(
            "apprise.cli.any_abandoned_calls_still_running",
            # Four in-loop polls still report running. The final check
            # sees that the abandoned work has just finished.
            side_effect=[True, True, True, True, False],
        ) as mock_still_running,
    ):
        result = cli._wait_for_abandoned_calls(1.0)

    assert result is True
    assert mock_still_running.call_count == 5


def test_force_exit_sequence():
    """Flush stores and output before forcing the process to exit.

    All external effects are mocked so the sequence is tested safely.
    """
    a = Apprise()
    services = [mock.Mock(spec=NotifyBase) for _ in range(3)]
    for service in services:
        a.add(service)

    with (
        mock.patch("apprise.cli.logging.shutdown") as mock_shutdown,
        mock.patch("apprise.cli.sys.stdout.flush") as mock_stdout_flush,
        mock.patch("apprise.cli.sys.stderr.flush") as mock_stderr_flush,
        mock.patch("apprise.cli.os._exit") as mock_os_exit,
    ):
        cli._force_exit(a, AppriseResultStatus.TIMEOUT)

    for service in services:
        service.flush_store.assert_called_once()
    mock_shutdown.assert_called_once()
    mock_stdout_flush.assert_called_once()
    mock_stderr_flush.assert_called_once()
    mock_os_exit.assert_called_once_with(AppriseResultStatus.TIMEOUT)


def test_force_exit_flush_failure_does_not_skip_others():
    """A failed store flush does not skip other stores or the hard exit.

    The broken service comes first to exercise the remaining flushes.
    """
    a = Apprise()
    broken_service = mock.Mock(spec=NotifyBase)
    broken_service.flush_store.side_effect = RuntimeError("disk full")
    ok_service = mock.Mock(spec=NotifyBase)
    a.add(broken_service)
    a.add(ok_service)

    with (
        mock.patch("apprise.cli.logging.shutdown") as mock_shutdown,
        mock.patch("apprise.cli.os._exit") as mock_os_exit,
    ):
        cli._force_exit(a, AppriseResultStatus.TIMEOUT)

    # The service after the broken one in iteration order still got
    # its own flush attempt.
    ok_service.flush_store.assert_called_once()
    mock_os_exit.assert_called_once_with(AppriseResultStatus.TIMEOUT)
    # logging.shutdown() is unrelated to the failing store and should
    # still run normally afterward.
    mock_shutdown.assert_called_once()


def test_force_exit_reaches_exit_despite_logging_failure():
    """A logging shutdown failure does not prevent output flushes or exit."""
    a = Apprise()
    service = mock.Mock(spec=NotifyBase)
    a.add(service)

    with (
        mock.patch(
            "apprise.cli.logging.shutdown",
            side_effect=RuntimeError("logging is broken"),
        ),
        mock.patch("apprise.cli.sys.stdout.flush") as mock_stdout_flush,
        mock.patch("apprise.cli.sys.stderr.flush") as mock_stderr_flush,
        mock.patch("apprise.cli.os._exit") as mock_os_exit,
    ):
        cli._force_exit(a, AppriseResultStatus.TIMEOUT)

    service.flush_store.assert_called_once()
    mock_stdout_flush.assert_called_once()
    mock_stderr_flush.assert_called_once()
    mock_os_exit.assert_called_once_with(AppriseResultStatus.TIMEOUT)


def test_apprise_cli_limit_option_negative_value_errors():
    """
    CLI: --limit (-L) rejects a negative value the same way notify()
    and AppriseAsset(service_timeout=...) do.
    """
    runner = CliRunner()
    result = runner.invoke(
        cli.main,
        ["-t", "title", "-b", "body", "--limit", "-5", "json://good"],
    )
    assert result.exit_code != 0


def test_apprise_cli_service_limit_option_in_help():
    """
    CLI: --service-limit (-SL) appears in --help output
    """
    runner = CliRunner()
    result = runner.invoke(cli.main, ["--help"])
    assert result.exit_code == 0
    assert "--service-limit" in result.output
    assert "-SL" in result.output


def test_apprise_cli_service_limit_option_negative_value_errors():
    """
    CLI: --service-limit (-SL) rejects a negative value the same way
    AppriseAsset(service_timeout=...) does.
    """
    runner = CliRunner()
    result = runner.invoke(
        cli.main,
        [
            "-t",
            "title",
            "-b",
            "body",
            "--service-limit",
            "-5",
            "json://good",
        ],
    )
    assert result.exit_code != 0


@mock.patch("apprise.cli.AppriseAsset")
@mock.patch("requests.request")
def test_apprise_cli_service_limit_option_passed_to_asset(
    mock_request, mock_asset_cls
):
    """
    CLI: --service-limit (-SL), when specified, is passed into
    AppriseAsset(service_timeout=...) independently of --limit.
    """
    mock_asset_cls.side_effect = AppriseAsset
    mock_request.return_value = requests.Request()
    mock_request.return_value.status_code = requests.codes.ok

    runner = CliRunner()
    result = runner.invoke(
        cli.main,
        [
            "-t",
            "title",
            "-b",
            "body",
            "--limit",
            "30",
            "--service-limit",
            "5",
            "json://localhost",
        ],
    )
    assert result.exit_code == 0

    # --service-limit is independently set on the AppriseAsset, no
    # matter what --limit was also set to.
    assert mock_asset_cls.call_args.kwargs.get("service_timeout") == 5.0


@mock.patch("apprise.cli.AppriseAsset")
@mock.patch("requests.request")
def test_apprise_cli_service_limit_option_omitted(
    mock_request, mock_asset_cls
):
    """
    CLI: when --service-limit is not specified, AppriseAsset() receives
    service_timeout=None -- its own built-in default remains in effect,
    even if --limit was specified.
    """
    mock_asset_cls.side_effect = AppriseAsset
    mock_request.return_value = requests.Request()
    mock_request.return_value.status_code = requests.codes.ok

    runner = CliRunner()
    result = runner.invoke(
        cli.main,
        [
            "-t",
            "title",
            "-b",
            "body",
            "--limit",
            "30",
            "json://localhost",
        ],
    )
    assert result.exit_code == 0
    assert mock_asset_cls.call_args.kwargs.get("service_timeout") is None


@mock.patch("requests.request")
def test_apprise_cli_email_input(mock_request, tmpdir):
    """CLI: --email-input reads the title and body from an email."""
    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = b""
    mock_request.return_value = response

    runner = CliRunner()

    def sent(raw, *args):
        """Return the title and message the email produced."""
        mock_request.reset_mock()
        result = runner.invoke(
            cli.main, ["--email-input", *args, "json://localhost"], input=raw
        )
        assert result.exit_code == 0
        assert mock_request.call_count == 1
        payload = json.loads(mock_request.call_args_list[0][1]["data"])
        return payload["title"], payload["message"]

    # A simple message, as cron sends it
    title, body = sent(
        b"From: Cron Daemon <root@example.com>\r\n"
        b"Date: Mon, 23 Nov 2026 03:10:01 +0000\r\n"
        b"Subject: Cron <root@host> run-parts /etc/cron.daily\r\n"
        b"\r\n"
        b"logrotate failed\r\n"
    )
    assert title == "Cron <root@host> run-parts /etc/cron.daily"
    assert body == (
        "From: Cron Daemon <root@example.com>\n"
        "Date: Mon, 23 Nov 2026 03:10:01 +0000\n\n"
        "logrotate failed"
    )

    # An encoded subject and a multipart message with a non UTF-8 charset
    title, body = sent(
        b"From: smartd <root@example.com>\r\n"
        b"Subject: =?utf-8?q?Disk_warning_=E2=9A=A0?=\r\n"
        b"MIME-Version: 1.0\r\n"
        b'Content-Type: multipart/alternative; boundary="b"\r\n'
        b"\r\n"
        b"--b\r\n"
        b"Content-Type: text/html; charset=utf-8\r\n"
        b"\r\n"
        b"<p>ignored</p>\r\n"
        b"--b\r\n"
        b"Content-Type: text/plain; charset=iso-8859-1\r\n"
        b"Content-Transfer-Encoding: quoted-printable\r\n"
        b"\r\n"
        b"Temp=E9rature high\r\n"
        b"--b--\r\n"
    )
    assert title == "Disk warning ⚠"
    assert body == "From: smartd <root@example.com>\n\nTemp\xe9rature high"

    # A message without headers
    title, body = sent(b"\r\n")
    assert title == "(no subject)"
    assert body == "From: (unknown sender)\n\n(empty body)"

    # A message without a plain text part keeps its HTML
    title, body = sent(
        b"Subject: html only\r\n"
        b"MIME-Version: 1.0\r\n"
        b'Content-Type: multipart/alternative; boundary="b"\r\n'
        b"\r\n"
        b"--b\r\n"
        b"Content-Type: text/html\r\n"
        b"\r\n"
        b"<p>only html</p>\r\n"
        b"--b--\r\n"
    )
    assert title == "html only"
    assert body == "From: (unknown sender)\n\n<p>only html</p>"

    # A message with no text at all
    title, body = sent(
        b"Subject: attachment only\r\n"
        b"MIME-Version: 1.0\r\n"
        b'Content-Type: multipart/mixed; boundary="b"\r\n'
        b"\r\n"
        b"--b\r\n"
        b"Content-Type: application/pdf\r\n"
        b"Content-Disposition: attachment\r\n"
        b"\r\n"
        b"%PDF\r\n"
        b"--b--\r\n"
    )
    assert title == "attachment only"
    assert body == "From: (unknown sender)\n\n(empty body)"

    # A charset Python does not know falls back to UTF-8
    title, body = sent(
        b"Subject: odd charset\r\n"
        b"Content-Type: text/plain; charset=x-unknown\r\n"
        b"\r\n"
        b"caf\xc3\xa9\r\n"
    )
    assert body == "From: (unknown sender)\n\ncaf\xe9"

    # So does one that can not replace bad bytes, or a broken charset name
    for charset in (b"idna", b"undefined", b"utf\x00"):
        _, body = sent(
            b"Content-Type: text/plain; charset=" + charset + b"\r\n"
            b"\r\n"
            b"caf\xc3\xa9 \xff\r\n"
        )
        assert body == "From: (unknown sender)\n\ncaf\xe9 \ufffd"

    # A decoded Subject that holds line breaks stays on one line
    title, _ = sent(
        b"Subject: =?utf-8?q?Hi=0D=0ABcc:_x@example.com?=\r\n\r\nbody\r\n"
    )
    assert title == "Hi Bcc: x@example.com"

    # Indented output keeps its layout
    _, body = sent(
        b"Subject: df\r\n\r\n  /dev/sda1   91%\r\n  /dev/sdb1    4%\r\n"
    )
    assert body == (
        "From: (unknown sender)\n\n  /dev/sda1   91%\n  /dev/sdb1    4%"
    )

    # A sender in a charset Python does not know falls back to UTF-8
    _, body = sent(b"From: =?x-bogus?q?Cron?= <root@host>\r\n\r\nok\r\n")
    assert body == "From: Cron <root@host>\n\nok"

    # Folded headers stay on one line
    _, body = sent(
        b"From: Cron Daemon\r\n <root@host>\r\n"
        b"Date: Mon, 23 Nov 2026\r\n 03:10:01 +0000\r\n"
        b"\r\n"
        b"ok\r\n"
    )
    assert body == (
        "From: Cron Daemon <root@host>\n"
        "Date: Mon, 23 Nov 2026 03:10:01 +0000\n\nok"
    )

    # So does a sender whose decoded name holds a line break
    _, body = sent(
        b"From: =?utf-8?q?Cron=0ADate:_forged?= <root@host>\r\n\r\nok\r\n"
    )
    assert body == "From: Cron Date: forged <root@host>\n\nok"

    # Headers written in raw UTF-8 keep their characters
    title, body = sent(
        "Subject: Résumé\r\nFrom: José <j@host>\r\n\r\nok\r\n".encode()
    )
    assert title == "Résumé"
    assert body == "From: José <j@host>\n\nok"

    # A message that is only an attachment, or only binary, has no text
    for raw in (
        b"Content-Type: text/plain\r\n"
        b"Content-Disposition: attachment\r\n\r\nsecret\r\n",
        b"Content-Type: application/octet-stream\r\n\r\n\x00\xff\r\n",
    ):
        _, body = sent(raw)
        assert body == "From: (unknown sender)\n\n(empty body)"

    # A forwarded email inside the message never replaces its own text
    _, body = sent(
        b'Content-Type: multipart/mixed; boundary="b"\r\n'
        b"\r\n"
        b"--b\r\n"
        b"Content-Type: text/html\r\n\r\n<p>outer</p>\r\n"
        b"--b\r\n"
        b"Content-Type: message/rfc822\r\n"
        b"\r\n"
        b"Subject: inner\r\n\r\ninner text\r\n"
        b"--b--\r\n"
    )
    assert body == "From: (unknown sender)\n\n<p>outer</p>"

    # Plain text that mentions MIME settings is still just text
    report = b"Content-Type: multipart/mixed; boundary=x\r\n" * 200
    _, body = sent(b"Subject: config\r\n\r\n" + report)
    assert body.count("boundary=x") == 200

    # An empty plain text part gives way to the HTML beside it
    _, body = sent(
        b'Content-Type: multipart/alternative; boundary="b"\r\n'
        b"\r\n"
        b"--b\r\n"
        b"Content-Type: text/plain\r\n\r\n\r\n"
        b"--b\r\n"
        b"Content-Type: text/html\r\n\r\n<p>html</p>\r\n"
        b"--b--\r\n"
    )
    assert body == "From: (unknown sender)\n\n<p>html</p>"

    # So does an empty plain text part to the next plain text part
    _, body = sent(
        b'Content-Type: multipart/mixed; boundary="b"\r\n'
        b"\r\n"
        b"--b\r\n"
        b"Content-Type: text/plain\r\n\r\n \r\n"
        b"--b\r\n"
        b"Content-Type: text/plain\r\n\r\nsecond\r\n"
        b"--b--\r\n"
    )
    assert body == "From: (unknown sender)\n\nsecond"

    # A part with no headers of its own is plain text
    _, body = sent(
        b'Content-Type: multipart/alternative; boundary="b"\r\n'
        b"\r\n"
        b"--b\r\n"
        b"\r\n"
        b"plain\r\n"
        b"--b\r\n"
        b"Content-Type: text/html\r\n\r\n<p>html</p>\r\n"
        b"--b--\r\n"
    )
    assert body == "From: (unknown sender)\n\nplain"

    # Any other kind of text is used when there is no plain text or HTML
    _, body = sent(
        b'Content-Type: multipart/mixed; boundary="b"\r\n'
        b"\r\n"
        b"--b\r\n"
        b"Content-Type: image/png\r\n\r\n\x89PNG\r\n"
        b"--b\r\n"
        b"Content-Type: text/csv\r\n\r\na,b\r\n"
        b"--b--\r\n"
    )
    assert body == "From: (unknown sender)\n\na,b"

    # Plain text beside an encoded word is kept exactly as written
    title, _ = sent(
        b"Subject: C:\\u1234 =?utf-8?q?caf=C3=A9?=\r\n\r\nbody\r\n"
    )
    assert title == "C:\\u1234 café"

    # An encoded word that can not be decoded is shown as written
    title, _ = sent(b"Subject: =?utf-8?b?Q?=\r\n\r\nbody\r\n")
    assert title == "=?utf-8?b?Q?="

    # An explicit title still wins over the Subject
    title, _ = sent(b"Subject: from the mail\r\n\r\nbody\r\n", "-t", "mine")
    assert title == "mine"

    # The body can not come from both the email and --body (-b)
    mock_request.reset_mock()
    result = runner.invoke(
        cli.main,
        ["--email-input", "-b", "body", "json://localhost"],
        input=b"Subject: test\r\n\r\nbody\r\n",
    )
    assert result.exit_code == 2
    assert mock_request.call_count == 0

    # A dry run never reads the message
    result = runner.invoke(
        cli.main, ["--email-input", "--dry-run", "json://localhost"], input=b""
    )
    assert result.exit_code == 0
    assert mock_request.call_count == 0


@mock.patch("requests.request")
def test_apprise_cli_email_attachments(mock_request, tmpdir):
    """CLI: --email-input sends the files an email holds."""
    ok = mock.Mock(status_code=requests.codes.ok, content=b"")
    mock_request.return_value = ok
    runner = CliRunner()

    def sent(raw, *args):
        """Return the message and files of each request sent."""
        mock_request.reset_mock()
        result = runner.invoke(
            cli.main,
            ["--email-input", "--exit-codes=sysexits", *args],
            input=raw,
        )
        calls = []
        for call in mock_request.call_args_list:
            if isinstance(call[1]["data"], dict):
                # A form upload is checked by the test itself
                continue

            payload = json.loads(call[1]["data"])
            calls.append(
                (
                    payload["message"],
                    [
                        (
                            f["filename"],
                            f["mimetype"],
                            base64.b64decode(f["base64"]),
                        )
                        for f in payload.get("attachments") or []
                    ],
                )
            )

        return result.exit_code, calls

    # Attachments, inline images and forwarded emails are sent, while the
    # HTML copy of the text is not
    raw = (
        b'Content-Type: multipart/mixed; boundary="m"\r\n'
        b"\r\n"
        b"--m\r\n"
        b'Content-Type: multipart/related; boundary="r"\r\n'
        b"\r\n"
        b"--r\r\n"
        b'Content-Type: multipart/alternative; boundary="a"\r\n'
        b"\r\n"
        b"--a\r\n"
        b"Content-Type: text/plain\r\n\r\nsee attached\r\n"
        b"--a\r\n"
        b"Content-Type: text/html\r\n\r\n<img src=cid:logo>\r\n"
        b"--a--\r\n"
        b"--r\r\n"
        b"Content-Type: image/png\r\n"
        b"Content-ID: <logo>\r\n"
        b"Content-Transfer-Encoding: base64\r\n"
        b"\r\n"
        b"iVBORw==\r\n"
        b"--r--\r\n"
        b"--m\r\n"
        b"Content-Type: application/pdf\r\n"
        b'Content-Disposition: attachment; filename="report.pdf"\r\n'
        b"\r\n"
        b"%PDF-1.4\r\n"
        b"--m\r\n"
        b"Content-Type: text/plain\r\n"
        b"Content-Disposition: attachment;"
        b' filename="=?utf-8?q?r=C3=A9sum=C3=A9.txt?="\r\n'
        b"\r\n"
        b"notes\r\n"
        b"--m\r\n"
        b"Content-Type: message/rfc822\r\n"
        b"Content-Disposition: attachment\r\n"
        b"\r\n"
        b"Subject: forwarded\r\n\r\ninner\r\n"
        b"--m--\r\n"
    )
    code, calls = sent(raw, "json://localhost")
    assert code == 0
    assert len(calls) == 1
    message, files = calls[0]
    assert message == "From: (unknown sender)\n\nsee attached"
    assert files == [
        ("attachment-1.png", "image/png", b"\x89PNG"),
        ("report.pdf", "application/pdf", b"%PDF-1.4"),
        ("résumé.txt", "text/plain", b"notes"),
        (
            "attachment-4.eml",
            "message/rfc822",
            b"Subject: forwarded\n\ninner",
        ),
    ]

    # A message that is only a file is sent as one, and an empty file or a
    # multipart section marked as an attachment is handled too.  An empty
    # file is left out, and the body says so.
    _, calls = sent(
        b"Content-Type: application/pdf\r\n\r\n%PDF\r\n", "json://localhost"
    )
    assert calls[0] == (
        "From: (unknown sender)\n\n(empty body)",
        [("attachment-1.pdf", "application/pdf", b"%PDF\r\n")],
    )
    _, calls = sent(
        b'Content-Type: multipart/mixed; boundary="m"\r\n'
        b"\r\n"
        b"--m\r\n"
        b"Content-Type: image/png\r\n\r\n"
        b"--m\r\n"
        b'Content-Type: multipart/mixed; boundary="i"\r\n'
        b"Content-Disposition: attachment\r\n"
        b"\r\n"
        b"--i\r\n\r\nx\r\n--i--\r\n"
        b"--m--\r\n",
        "json://localhost",
    )
    assert calls[0][0] == (
        "From: (unknown sender)\n\n(empty body)\n\n"
        "(1 more attachment was not sent.)"
    )
    ((name, ctype, content),) = calls[0][1]
    assert (name, ctype) == ("attachment-1.dat", "application/octet-stream")
    assert content.startswith(b"Content-Type: multipart/mixed")

    # A forwarded email encoded for sending is saved exactly as it was
    # written, even where the encoding wraps a long line (here, inside a
    # UTF-8 character of the Subject) or its name has a comment
    inner = (
        "From: Zo\u00eb <z@example.com>\r\n"
        "Subject: " + "\u00e9" * 40 + "\r\n"
        "\r\n"
        "h\u00e9llo\r\n"
    ).encode()
    for ctype, cte, encoded in (
        ("message/global", "base64", base64.encodebytes(inner)),
        ("message/rfc822", "quoted-printable", quopri.encodestring(inner)),
        ("message/global", "Base64 (note)", base64.encodebytes(inner)),
        ("message/global", "((a) \\)) base64", base64.encodebytes(inner)),
    ):
        _, calls = sent(
            b'Content-Type: multipart/mixed; boundary="m"\r\n'
            b"\r\n"
            b"--m\r\n"
            b"Content-Type: " + ctype.encode() + b"\r\n"
            b"Content-Transfer-Encoding: " + cte.encode() + b"\r\n"
            b"\r\n" + encoded + b"\r\n"
            b"--m--\r\n",
            "json://localhost",
        )
        assert [(t, c) for _, t, c in calls[0][1]] == [(ctype, inner)]

    # A text part that names a file is sent as a file, never as the body
    _, calls = sent(
        b'Content-Type: multipart/mixed; boundary="m"\r\n'
        b"\r\n"
        b"--m\r\n"
        b"Content-Type: text/plain\r\n"
        b'Content-Disposition: inline; filename="report.txt"\r\n'
        b"\r\n"
        b"disk report\r\n"
        b"--m\r\n"
        b"Content-Type: text/html\r\n\r\n<p>the message</p>\r\n"
        b"--m--\r\n",
        "json://localhost",
    )
    assert calls[0] == (
        "From: (unknown sender)\n\n<p>the message</p>",
        [("report.txt", "text/plain", b"disk report")],
    )

    # So is a part with a disposition mail programs do not know, while one
    # shown inline (in any case, and with any comment) can still be the body
    for disposition, body, files in (
        (b"x-unknown", "<p>the message</p>", ["attachment-1.txt"]),
        (b"INLINE; x=y", "disk report", []),
        (b"inline (display note)", "disk report", []),
        (b"((a) \\)) inline", "disk report", []),
    ):
        _, calls = sent(
            b'Content-Type: multipart/mixed; boundary="m"\r\n'
            b"\r\n"
            b"--m\r\n"
            b"Content-Type: text/plain\r\n"
            b"Content-Disposition: " + disposition + b"\r\n"
            b"\r\n"
            b"disk report\r\n"
            b"--m\r\n"
            b"Content-Type: text/html\r\n\r\n<p>the message</p>\r\n"
            b"--m--\r\n",
            "json://localhost",
        )
        assert calls[0][0] == "From: (unknown sender)\n\n" + body
        assert [name for name, _, _ in calls[0][1]] == files

    # A type Apprise does not know is guessed from the file name
    _, calls = sent(
        b"Content-Type: application/x-unheard-of\r\n"
        b'Content-Disposition: attachment; filename="data.csv"\r\n'
        b"\r\n"
        b"a,b\r\n",
        "json://localhost",
    )
    assert calls[0][1] == [("data.csv", "text/csv", b"a,b\r\n")]

    # Files past --email-attach-max are left out, and the body says so
    image = b"--m\r\nContent-Type: image/gif\r\n\r\nGIF\r\n"
    raw = (
        b'Content-Type: multipart/mixed; boundary="m"\r\n\r\n'
        + image * 12
        + b"--m--\r\n"
    )
    _, calls = sent(raw, "--email-attach-max=10", "json://localhost")
    message, files = calls[0]
    assert len(files) == 10
    assert message.endswith("\n\n(2 more attachments were not sent.)")
    _, calls = sent(raw, "--email-attach-max=11", "json://localhost")
    assert calls[0][0].endswith("\n\n(1 more attachment was not sent.)")

    # The default limit sends every file of a normal email
    assert email_utils.EMAIL_ATTACH_MAX > 12
    _, calls = sent(raw, "json://localhost")
    message, files = calls[0]
    assert len(files) == 12
    assert "not sent" not in message

    # Zero sends no files at all, and the body says so
    exit_code, calls = sent(raw, "--email-attach-max=0", "json://localhost")
    assert exit_code == 0
    message, files = calls[0]
    assert not files
    assert message.endswith("\n\n(12 attachments were not sent.)")

    # A negative limit is refused
    exit_code, calls = sent(raw, "--email-attach-max=-1", "json://localhost")
    assert exit_code == 2
    assert not calls

    # Only the names of the files sent on are decoded, since a hostile name
    # is slow to decode and an email can name thousands of files
    raw = (
        b'Content-Type: multipart/mixed; boundary="m"\r\n\r\n'
        + b"".join(
            b"--m\r\nContent-Type: image/gif\r\nContent-Disposition: "
            b'attachment; filename="file%02d.gif"\r\n\r\nGIF\r\n' % no
            for no in range(1, 13)
        )
        + b"--m--\r\n"
    )
    with mock.patch(
        "apprise.utils.email.email_text", wraps=email_utils.email_text
    ) as spy:
        _, calls = sent(raw, "--email-attach-max=10", "json://localhost")

    decoded = [c.args[0] for c in spy.call_args_list if c.kwargs.get("spaces")]
    assert decoded == [f"file{no:02d}.gif" for no in range(1, 11)]
    assert [name for name, _, _ in calls[0][1]] == decoded

    # File names are safe to show: raw UTF-8 keeps its characters, only
    # the last part of a path is kept, and control characters and text
    # direction marks (and Unicode line breaks) are taken out.  A name with
    # nothing left is replaced.
    # The spaces in a name are kept, even when its header is folded.
    dispositions = [
        'filename="r\xc3\xa9sum\xc3\xa9.pdf"'.encode("latin-1"),
        b'filename="../../etc/passwd"',
        b'filename="C:\\Users\\a\\x.pdf"',
        b"filename*=utf-8''invoice%E2%80%AEfdp.exe",
        b'filename="a\x00b.pdf"',
        b'filename=".."',
        b'filename="dir/"',
        b'filename="Q4  Report  (Final).pdf"',
        b'filename="a long\r\n name.pdf"',
        'filename="line\u2028para\u2029.pdf"'.encode(),
    ]
    raw = (
        b'Content-Type: multipart/mixed; boundary="m"\r\n\r\n'
        + b"".join(
            b"--m\r\nContent-Type: application/pdf\r\n"
            b"Content-Disposition: attachment; " + d + b"\r\n\r\n%PDF\r\n"
            for d in dispositions
        )
        + b"--m--\r\n"
    )
    _, calls = sent(raw, "json://localhost")
    assert [name for name, _, _ in calls[0][1]] == [
        "résumé.pdf",
        "passwd",
        "x.pdf",
        "invoicefdp.exe",
        "ab.pdf",
        "attachment-6.pdf",
        "attachment-7.pdf",
        "Q4  Report  (Final).pdf",
        "a long name.pdf",
        "linepara.pdf",
    ]

    # A forwarded email Python will not write out again is left out.  Not
    # every Python refuses the same headers, so the refusal is forced.
    with mock.patch.object(
        email_utils.EmailPart,
        "as_bytes",
        side_effect=email_utils.MessageError("broken header"),
    ):
        _, calls = sent(
            b'Content-Type: multipart/mixed; boundary="m"\r\n'
            b"\r\n"
            b"--m\r\n"
            b"Content-Type: message/rfc822\r\n"
            b"\r\n"
            b"X-Odd: a\r\n\r\ninner\r\n"
            b"--m--\r\n",
            "json://localhost",
        )

    assert calls[0] == (
        "From: (unknown sender)\n\n(empty body)\n\n"
        "(1 attachment was not sent.)",
        [],
    )

    # A forwarded email keeps its own headers as written
    _, calls = sent(
        b'Content-Type: multipart/mixed; boundary="m"\r\n'
        b"\r\n"
        b"--m\r\n"
        b"Content-Type: message/rfc822\r\n"
        b"\r\n"
        b"Content-Type: application/pdf\r\n"
        b"Content-Transfer-Encoding: base64 (encoding note)\r\n"
        b"\r\n"
        b"JVBERg==\r\n"
        b"--m--\r\n",
        "json://localhost",
    )
    assert b"base64 (encoding note)" in calls[0][1][0][2]

    # Any other file whose encoding has a comment is decoded too
    _, calls = sent(
        b"Content-Type: application/pdf\r\n"
        b"Content-Transfer-Encoding: base64 (encoding note)\r\n"
        b"\r\n"
        b"JVBERg==\r\n",
        "json://localhost",
    )
    assert calls[0][1] == [("attachment-1.pdf", "application/pdf", b"%PDF")]

    # A file name Python can not read gives the file a plain name
    _, calls = sent(
        b"Content-Type: application/pdf\r\n"
        b"Content-Disposition: attachment; filename*" + b"9" * 5000 + b"=a\r\n"
        b"\r\n"
        b"%PDF\r\n",
        "json://localhost",
    )
    assert calls[0][1] == [
        ("attachment-1.pdf", "application/pdf", b"%PDF\r\n")
    ]

    # A multipart section or text part that names a file is sent as one,
    # even when nothing usable is left of its name, and never becomes the
    # body
    _, calls = sent(
        b'Content-Type: multipart/mixed; boundary="m"\r\n'
        b"\r\n"
        b"--m\r\n"
        b"Content-Type: text/html\r\n"
        b"\r\n"
        b"<b>Hi</b>\r\n"
        b"--m\r\n"
        b'Content-Type: multipart/mixed; boundary="n"\r\n'
        b'Content-Disposition: inline; filename="bundle"\r\n'
        b"\r\n"
        b"--n\r\n"
        b"Content-Type: text/plain\r\n"
        b"\r\n"
        b"inner\r\n"
        b"--n--\r\n"
        b"--m\r\n"
        b"Content-Type: text/plain\r\n"
        b'Content-Disposition: inline; filename=".."\r\n'
        b"\r\n"
        b"notes\r\n"
        b"--m--\r\n",
        "json://localhost",
    )
    assert calls[0][0] == "From: (unknown sender)\n\n<b>Hi</b>"
    assert [(n, t) for n, t, _ in calls[0][1]] == [
        ("bundle", "application/octet-stream"),
        ("attachment-2.txt", "text/plain"),
    ]
    assert b"inner" in calls[0][1][0][2]

    # A file name Python 3.9 can not read gives the file a plain name
    with mock.patch.object(
        email_utils.Message, "get_filename", side_effect=TypeError
    ):
        _, calls = sent(
            b"Content-Type: application/pdf\r\n"
            b'Content-Disposition: attachment; filename*0="a"; filename*\r\n'
            b"\r\n"
            b"%PDF\r\n",
            "json://localhost",
        )
    assert calls[0][1] == [
        ("attachment-1.pdf", "application/pdf", b"%PDF\r\n")
    ]

    # A file name chosen by the sender never decides what is read from
    # disk, even for plugins that open the file by its path
    uploads = []

    def upload(*args, **kwargs):
        """Note the name and content of each uploaded file."""
        for _, (name, fp, _) in kwargs["files"]:
            uploads.append((name, fp.read()))

        return ok

    mock_request.side_effect = upload
    folders = []
    real_save = cli.email_attachments

    def save(folder, files):
        """Note the folder the files are saved in."""
        folders.append(folder)
        return real_save(folder, files)

    with mock.patch("apprise.cli.email_attachments", side_effect=save):
        code, _ = sent(
            b"Content-Type: text/plain\r\n"
            b"Content-Disposition: attachment;"
            b' filename="../../../../etc/hostname"\r\n'
            b"\r\n"
            b"mine\r\n",
            "form://localhost",
        )
    mock_request.side_effect = None
    assert code == 0
    assert uploads == [("hostname", b"mine\r\n")]

    # The saved files are removed once sent
    assert len(folders) == 1
    assert not os.path.exists(folders[0])

    # Nothing sent with the files: the text goes out once more without
    # them (keeping any given with --attach)
    extra = tmpdir.join("extra.txt")
    extra.write("extra")
    raw = b"Subject: s\r\nContent-Type: application/pdf\r\n\r\n%PDF\r\n"
    fail = mock.Mock(status_code=500, content=b"")
    mock_request.side_effect = [fail, ok]
    code, calls = sent(raw, "--attach", str(extra), "json://localhost")
    assert code == 0
    assert [len(files) for _, files in calls] == [2, 1]
    assert calls[1][1] == [("extra.txt", "text/plain", b"extra")]
    assert calls[1][0].endswith("\n\n" + cli.EMAIL_ATTACH_FAILED)

    # When that fails too, the mail server tries again later
    mock_request.side_effect = [fail, fail]
    code, calls = sent(raw, "json://localhost")
    assert code == cli.EX_TEMPFAIL
    assert len(calls) == 2

    # Files that can not be saved are left out, and the body says so
    mock_request.side_effect = None
    with mock.patch(
        "apprise.cli.email_attachments", side_effect=OSError("disk full")
    ):
        code, calls = sent(raw, "json://localhost")
    assert code == 0
    assert calls == [
        (
            "From: (unknown sender)\n\n(empty body)\n\n"
            + cli.EMAIL_ATTACH_FAILED,
            [],
        )
    ]


def notify_result(status, *attempts):
    """Return a real notify() result for one service.

    - ``status`` is the overall outcome.
    - ``attempts`` are the outcomes of each try (``status`` by default).
    """
    return AppriseResult(
        status=status,
        results=[
            NotifyResult(
                "JSON",
                "json://localhost",
                attempts=[NotifyAttempt(a) for a in attempts or (status,)],
            )
        ],
    )


@mock.patch("requests.request")
def test_apprise_cli_email_folder_left_behind(mock_request, tmpdir):
    """CLI: a folder of files that can not be removed is only a warning."""
    mock_request.return_value = mock.Mock(
        status_code=requests.codes.ok, content=b""
    )
    folder = str(tmpdir.mkdir("files"))
    raw = (
        b'Content-Type: multipart/mixed; boundary="m"\r\n\r\n'
        b"--m\r\nContent-Type: image/gif\r\n\r\nGIF\r\n--m--\r\n"
    )
    with (
        mock.patch("apprise.cli.tempfile.mkdtemp", return_value=folder),
        mock.patch("apprise.cli.shutil.rmtree"),
        mock.patch("apprise.cli.logger.warning") as warning,
    ):
        result = CliRunner().invoke(
            cli.main, ["--email-input", "json://localhost"], input=raw
        )

    # The notification still counts as sent
    assert result.exit_code == 0
    warning.assert_called_once_with(
        "The email's attachments could not be removed from %s.", folder
    )


@mock.patch("requests.request")
def test_apprise_cli_email_content_type_comments(mock_request):
    """CLI: comments in a content type do not change how it is read."""
    mock_request.return_value = mock.Mock(
        status_code=requests.codes.ok, content=b""
    )
    runner = CliRunner()

    def sent(raw):
        """Return the message and file names of the request sent."""
        mock_request.reset_mock()
        result = runner.invoke(
            cli.main, ["--email-input", "json://localhost"], input=raw
        )
        assert result.exit_code == 0
        payload = json.loads(mock_request.call_args[1]["data"])
        return payload["message"].split("\n\n", 1)[1], [
            f["filename"] for f in payload.get("attachments") or []
        ]

    # After a boundary without quotes
    assert sent(
        b"Content-Type: multipart/alternative; boundary=m (note)\r\n"
        b"\r\n"
        b"--m\r\n"
        b"Content-Type: text/plain\r\n\r\nplain\r\n"
        b"--m\r\n"
        b"Content-Type: text/html\r\n\r\n<b>html</b>\r\n"
        b"--m--\r\n"
    ) == ("plain", [])

    # After a charset
    assert sent(
        b"Content-Type: text/plain; charset=iso-8859-1 (Latin)\r\n"
        b"\r\n"
        b"Caf\xe9\r\n"
    ) == ("Caf\u00e9", [])

    # Around the "/" of the type
    assert sent(
        b"Content-Type: multipart (note)/alternative; boundary=m\r\n"
        b"\r\n"
        b"--m\r\n"
        b"Content-Type: text (note) / plain\r\n\r\nplain\r\n"
        b"--m\r\n"
        b"Content-Type: text/html\r\n\r\n<b>html</b>\r\n"
        b"--m--\r\n"
    ) == ("plain", [])

    # Before the type
    assert sent(
        b'Content-Type: multipart/mixed; boundary="m"\r\n'
        b"\r\n"
        b"--m\r\n"
        b"Content-Type: (note) text/plain\r\n\r\nplain\r\n"
        b"--m\r\n"
        b"Content-Type: text/html\r\n\r\n<b>html</b>\r\n"
        b"--m--\r\n"
    ) == ("plain", [])

    # A boundary or file name in quotes keeps its brackets, while one
    # without quotes ends at a comment
    assert sent(
        b'Content-Type: multipart/mixed; boundary="(m)"\r\n'
        b"\r\n"
        b"--(m)\r\n"
        b"Content-Type: text/plain\r\n\r\nplain\r\n"
        b"--(m)\r\n"
        b"Content-Type: application/pdf\r\n"
        b'Content-Disposition: attachment; filename="report (1).pdf"\r\n'
        b"\r\n"
        b"%PDF\r\n"
        b"--(m)\r\n"
        b"Content-Type: application/pdf; name=a.pdf (note)\r\n"
        b"\r\n"
        b"%PDF\r\n"
        b"--(m)--\r\n"
    ) == ("plain", ["report (1).pdf", "a.pdf"])


def test_apprise_cli_email_retry_without_attachments():
    """CLI: the text is resent without the email's files only when safe."""
    runner = CliRunner()
    raw = b"Content-Type: application/pdf\r\n\r\n%PDF\r\n"
    args = ["--email-input", "--exit-codes=sysexits", "json://localhost"]
    failure = AppriseResultStatus.FAILURE
    timeout = AppriseResultStatus.TIMEOUT
    failed = notify_result(failure)

    # A service that ran out of time on any try may still be sending, so
    # nothing is sent again, even when a later try failed outright
    for attempts in ((timeout,), (failure, timeout), (timeout, failure)):
        with mock.patch.object(
            cli.Apprise,
            "notify",
            return_value=notify_result(failure, *attempts),
        ) as notify:
            result = runner.invoke(cli.main, args, input=raw)
        assert result.exit_code == cli.EX_TEMPFAIL
        assert notify.call_count == 1

    # So is one still running in the background from an earlier call
    with (
        mock.patch.object(
            cli.Apprise, "notify", return_value=failed
        ) as notify,
        mock.patch(
            "apprise.cli.any_abandoned_calls_still_running", return_value=True
        ),
        mock.patch("apprise.cli._wait_for_abandoned_calls", return_value=True),
    ):
        result = runner.invoke(cli.main, args, input=raw)
    assert result.exit_code == cli.EX_TEMPFAIL
    assert notify.call_count == 1

    # The second try only gets the time left under --limit
    with mock.patch.object(
        cli.Apprise,
        "notify",
        side_effect=[failed, notify_result(AppriseResultStatus.SUCCESS)],
    ) as notify:
        result = runner.invoke(cli.main, [*args, "--limit=60"], input=raw)
    assert result.exit_code == 0
    assert notify.call_count == 2
    assert notify.call_args_list[0][1]["timeout"] == 60
    assert 0 < notify.call_args_list[1][1]["timeout"] < 60

    # Saving the files is not counted against --limit
    real = cli.email_attachments

    def slow_save(*args):
        """Take longer than the whole time limit to save the files."""
        time.sleep(0.3)
        return real(*args)

    with (
        mock.patch.object(
            cli.Apprise,
            "notify",
            side_effect=[failed, notify_result(AppriseResultStatus.SUCCESS)],
        ) as notify,
        mock.patch("apprise.cli.email_attachments", side_effect=slow_save),
    ):
        result = runner.invoke(cli.main, [*args, "--limit=0.2"], input=raw)
    assert result.exit_code == 0
    assert notify.call_count == 2

    # With no time left, there is no second try
    def slow(*args, **kwargs):
        """Use up the whole time limit, then fail."""
        time.sleep(0.05)
        return failed

    with mock.patch.object(cli.Apprise, "notify", side_effect=slow) as notify:
        result = runner.invoke(cli.main, [*args, "--limit=0.01"], input=raw)
    assert result.exit_code == cli.EX_TEMPFAIL
    assert notify.call_count == 1


def test_apprise_cli_email_files_kept_while_sending():
    """CLI: the email's files stay until timed-out services finish."""
    runner = CliRunner()
    raw = b"Content-Type: application/pdf\r\n\r\n%PDF\r\n"
    args = ["--email-input", "--exit-codes=sysexits", "json://localhost"]
    folders = []

    def send(*args, **kwargs):
        """Note the folder the email's files were saved in."""
        folders.append(os.path.dirname(kwargs["attach"][0].path))
        return notify_result(AppriseResultStatus.SUCCESS)

    seen = []

    def wait(timeout):
        """Note whether the files still exist while waiting."""
        seen.append(os.path.isdir(folders[-1]))
        return outcome

    for outcome in (True, False):
        with (
            mock.patch.object(cli.Apprise, "notify", side_effect=send),
            mock.patch(
                "apprise.cli.any_abandoned_calls_still_running",
                return_value=True,
            ),
            mock.patch(
                "apprise.cli._wait_for_abandoned_calls", side_effect=wait
            ),
            mock.patch("apprise.cli._force_exit") as force_exit,
        ):
            result = runner.invoke(cli.main, args, input=raw)

        assert result.exit_code == 0
        assert seen[-1] is True
        assert not os.path.exists(folders[-1])
        # A service still running after the grace period ends the process
        assert force_exit.call_count == (0 if outcome else 1)


def test_apprise_cli_email_files_removed_when_interrupted():
    """CLI: the email's files are removed when Apprise is interrupted.

    - While the files are being saved.
    - While sending.
    - While waiting for services that ran out of time.
    """
    real = cli.email_attachments
    folders = []

    def interrupt_save(folder, files):
        """Save the files, then stop as Ctrl+C would."""
        folders.append(folder)
        real(folder, files)
        raise KeyboardInterrupt

    def interrupt_send(*args, **kwargs):
        """Note the folder, then stop as Ctrl+C would."""
        folders.append(os.path.dirname(kwargs["attach"][0].path))
        raise KeyboardInterrupt

    def interrupt_wait(timeout):
        """Stop as Ctrl+C would while waiting."""
        raise KeyboardInterrupt

    def send(*args, **kwargs):
        """Note the folder, then report a timeout."""
        folders.append(os.path.dirname(kwargs["attach"][0].path))
        return notify_result(
            AppriseResultStatus.TIMEOUT, AppriseResultStatus.TIMEOUT
        )

    for patches in (
        (mock.patch("apprise.cli.email_attachments", interrupt_save),),
        (mock.patch.object(cli.Apprise, "notify", interrupt_send),),
        (
            mock.patch.object(cli.Apprise, "notify", send),
            mock.patch(
                "apprise.cli._wait_for_abandoned_calls", interrupt_wait
            ),
        ),
    ):
        folders.clear()
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)

            result = CliRunner().invoke(
                cli.main,
                ["--email-input", "json://localhost"],
                input=b"Content-Type: application/pdf\r\n\r\n%PDF\r\n",
            )
        assert isinstance(result.exception, (KeyboardInterrupt, SystemExit))
        assert len(folders) == 1
        assert not os.path.exists(folders[0])


@mock.patch("requests.request")
def test_apprise_cli_email_bad_headers(mock_request):
    """CLI: malformed email headers never stop the notification."""
    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = b""
    mock_request.return_value = response

    # Python 3.9 can not read this From or Date header
    result = CliRunner().invoke(
        cli.main,
        ["--email-input", "--exit-codes=sysexits", "json://localhost"],
        input=(
            b"From: <root@\r\n"
            b"Date: 23 Nov 2026\r\n"
            b"Subject: bad headers\r\n"
            b"\r\n"
            b"disk failing\r\n"
        ),
    )
    assert result.exit_code == 0
    assert mock_request.call_count == 1
    payload = json.loads(mock_request.call_args_list[0][1]["data"])
    assert payload["title"] == "bad headers"
    assert payload["message"].endswith("\n\ndisk failing")


@mock.patch("requests.request")
def test_apprise_cli_email_hostile(mock_request):
    """CLI: hostile but readable email is still delivered, and quickly."""
    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = b""
    mock_request.return_value = response

    raw = (
        # A Subject too long to decode counts as missing
        b"Subject: " + b"=?utf-8?q?a?= " * 2000 + b"\r\n"
        b"MIME-Version: 1.0\r\n"
        b'Content-Type: multipart/mixed; boundary="b"\r\n'
        b"\r\n"
        # A forwarded email is an attachment, so its text is never used
        b"--b\r\n"
        b"Content-Type: message/rfc822\r\n"
        b"Content-Disposition: attachment\r\n"
        b"\r\n"
        b"Subject: forwarded\r\n\r\nnot this text\r\n"
        # A huge Content-Type that slows down Python's newer header parser
        b"--b\r\n"
        b"Content-Type: text/plain" + b";" * 200000 + b"\r\n"
        b"\r\n"
        b"the real text\r\n"
        b"--b--\r\n"
    )

    start = time.process_time()
    result = CliRunner().invoke(
        cli.main, ["--email-input", "json://localhost"], input=raw
    )
    assert time.process_time() - start < 5
    assert result.exit_code == 0
    payload = json.loads(mock_request.call_args_list[0][1]["data"])
    assert payload["title"] == "(no subject)"
    assert payload["message"] == "From: (unknown sender)\n\nthe real text"

    # Nested as deeply as allowed, followed by many short lines
    raw = b"".join(
        b"Content-Type: multipart/mixed; boundary=n%d\r\n\r\n--n%d\r\n"
        % (n, n)
        for n in range(email_utils.EMAIL_NESTING_MAX)
    )
    raw += b"\r\n" + b"x\r\n" * 20000
    mock_request.reset_mock()
    start = time.process_time()
    result = CliRunner().invoke(
        cli.main, ["--email-input", "json://localhost"], input=raw
    )
    assert time.process_time() - start < 5
    assert result.exit_code == 0
    payload = json.loads(mock_request.call_args_list[0][1]["data"])
    assert payload["message"].endswith("\nx\nx")

    # As many parts as allowed, side by side
    raw = (
        b'Content-Type: multipart/mixed; boundary="b"\r\n\r\n'
        + b"--b\r\n\r\nx\r\n" * email_utils.EMAIL_PARTS_MAX
        + b"--b--\r\n"
    )
    mock_request.reset_mock()
    result = CliRunner().invoke(
        cli.main, ["--email-input", "json://localhost"], input=raw
    )
    assert result.exit_code == 0
    payload = json.loads(mock_request.call_args_list[0][1]["data"])
    assert payload["message"] == "From: (unknown sender)\n\nx"


@mock.patch("requests.request")
def test_apprise_cli_email_unreadable(mock_request):
    """CLI: an email that can not be read is refused, never sent."""
    runner = CliRunner()

    # Nested far deeper than real mail, so a mail transfer agent returns it
    # to the sender
    raw = b"Content-Type: message/rfc822\r\n\r\n" * 3000 + b"\r\nx\r\n"
    result = runner.invoke(
        cli.main,
        ["--email-input", "--exit-codes=sysexits", "json://localhost"],
        input=raw,
    )
    assert result.exit_code == cli.EX_DATAERR
    result = runner.invoke(
        cli.main, ["--email-input", "json://localhost"], input=raw
    )
    assert result.exit_code == AppriseResultStatus.FAILURE

    # One level too deep is refused before the slow reading starts, so the
    # many short lines that follow cost almost nothing
    raw = b"".join(
        b"Content-Type: multipart/mixed; boundary=n%d\r\n\r\n--n%d\r\n"
        % (n, n)
        for n in range(email_utils.EMAIL_NESTING_MAX + 1)
    )
    raw += b"\r\n" + b"x\r\n" * 1000000
    start = time.process_time()
    result = runner.invoke(
        cli.main,
        ["--email-input", "--exit-codes=sysexits", "json://localhost"],
        input=raw,
    )
    assert time.process_time() - start < 1
    assert result.exit_code == cli.EX_DATAERR

    # One part too many is refused before the rest are read, so the tiny
    # parts that follow cost almost nothing
    raw = (
        b'Content-Type: multipart/mixed; boundary="b"\r\n\r\n'
        + b"--b\r\n\r\n\r\n" * (email_utils.EMAIL_PARTS_MAX * 50)
        + b"--b--\r\n"
    )
    start = time.process_time()
    result = runner.invoke(
        cli.main,
        ["--email-input", "--exit-codes=sysexits", "json://localhost"],
        input=raw,
    )
    assert time.process_time() - start < 1
    assert result.exit_code == cli.EX_DATAERR

    class BrokenStream(io.BytesIO):
        """Standard input that fails when read."""

        def read(self, size=-1):
            if size == 0:
                # Click checks the stream by reading nothing from it
                return b""

            raise OSError("read failed")

    # Failing to read standard input is temporary, so a mail transfer agent
    # keeps the message and tries again later
    result = runner.invoke(
        cli.main,
        ["--email-input", "--exit-codes=sysexits", "json://localhost"],
        input=BrokenStream(),
    )
    assert result.exit_code == cli.EX_TEMPFAIL
    result = runner.invoke(
        cli.main, ["--email-input", "json://localhost"], input=BrokenStream()
    )
    assert result.exit_code == AppriseResultStatus.FAILURE

    # So is running out of memory while reading the message
    with mock.patch(
        "apprise.cli.email_to_notification", side_effect=MemoryError
    ):
        result = runner.invoke(
            cli.main,
            ["--email-input", "--exit-codes=sysexits", "json://localhost"],
        )
        assert result.exit_code == cli.EX_TEMPFAIL
        result = runner.invoke(cli.main, ["--email-input", "json://localhost"])
        assert result.exit_code == AppriseResultStatus.FAILURE

    assert mock_request.call_count == 0


@pytest.mark.parametrize(
    "status, apprise_code, sysexits_code",
    [
        (AppriseResultStatus.SUCCESS, 0, 0),
        (AppriseResultStatus.FAILURE, 1, 75),
        (AppriseResultStatus.NOMATCH, 3, 67),
        (AppriseResultStatus.PARTIAL, 4, 0),
        (AppriseResultStatus.TIMEOUT, 5, 75),
    ],
)
@mock.patch("apprise.cli._wait_for_abandoned_calls", return_value=True)
def test_apprise_cli_exit_codes_map(
    mock_wait, status, apprise_code, sysexits_code
):
    """CLI: --exit-codes maps every result status."""
    runner = CliRunner()
    result_ = mock.MagicMock()
    result_.status = status

    with mock.patch.object(Apprise, "notify", return_value=result_):
        result = runner.invoke(cli.main, ["-b", "body", "json://localhost"])
        assert result.exit_code == apprise_code

        result = runner.invoke(
            cli.main,
            ["--exit-codes=apprise", "-b", "body", "json://localhost"],
        )
        assert result.exit_code == apprise_code

        result = runner.invoke(
            cli.main,
            ["--exit-codes", "SYSEXITS", "-b", "body", "json://localhost"],
        )
        assert result.exit_code == sysexits_code


@mock.patch("apprise.cli._force_exit")
@mock.patch("apprise.cli._wait_for_abandoned_calls", return_value=False)
def test_apprise_cli_exit_codes_hard_exit(mock_wait, mock_force_exit):
    """CLI: a forced exit after a timeout uses the chosen exit code."""
    runner = CliRunner()
    result_ = mock.MagicMock()
    result_.status = AppriseResultStatus.TIMEOUT

    with mock.patch.object(Apprise, "notify", return_value=result_):
        runner.invoke(
            cli.main,
            ["--exit-codes=sysexits", "-b", "body", "json://localhost"],
        )

    mock_force_exit.assert_called_once_with(mock.ANY, cli.EX_TEMPFAIL)


@mock.patch("requests.request")
def test_apprise_cli_exit_codes_sysexits(mock_request, tmpdir):
    """CLI: --exit-codes=sysexits tells a mail transfer agent what to do."""
    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = b""
    mock_request.return_value = response

    runner = CliRunner()
    raw = b"Subject: test\r\n\r\nbody\r\n"

    # Delivered
    result = runner.invoke(
        cli.main,
        ["--email-input", "--exit-codes=sysexits", "json://localhost"],
        input=raw,
    )
    assert result.exit_code == cli.EX_OK

    # The service failed, so the message should be retried later
    response.status_code = requests.codes.internal_server_error
    result = runner.invoke(
        cli.main,
        ["--email-input", "--exit-codes=sysexits", "json://localhost"],
        input=raw,
    )
    assert result.exit_code == cli.EX_TEMPFAIL

    # Nothing matched the tag, so retrying can not help
    config = tmpdir.join("apprise.cfg")
    config.write("tagged=json://localhost")
    result = runner.invoke(
        cli.main,
        [
            "--email-input",
            "--exit-codes=sysexits",
            "-c",
            str(config),
            "-g",
            "missing",
        ],
        input=raw,
    )
    assert result.exit_code == cli.EX_NOUSER

    # No services loaded (perhaps an unreachable remote configuration)
    result = runner.invoke(
        cli.main,
        [
            "--email-input",
            "--exit-codes=sysexits",
            "-c",
            str(tmpdir.join("missing.cfg")),
        ],
        input=raw,
    )
    assert result.exit_code == cli.EX_TEMPFAIL

    # Without sysexits the old exit code is kept
    result = runner.invoke(
        cli.main,
        ["--email-input", "-c", str(tmpdir.join("missing.cfg"))],
        input=raw,
    )
    assert result.exit_code == 1

    # An unsupported mode
    result = runner.invoke(
        cli.main, ["--exit-codes=invalid", "-b", "body", "json://localhost"]
    )
    assert result.exit_code == 2


@pytest.mark.parametrize("action", ["prune", "clear"])
def test_apprise_cli_storage_tag_with_uid_prefix(tmpdir, action):
    """A uid prefix can not widen the reach of a --tag filter."""
    runner = CliRunner()
    store = tmpdir.join("store")
    config = tmpdir.join("apprise.txt")
    config.write(
        "alpha=json://alpha.example.com\nbeta=json://beta.example.com"
    )
    args = ["--storage-path", str(store), "--config", str(config)]

    data = {}
    for tag in ("alpha", "beta"):
        uid = next(iter(Apprise(f"json://{tag}.example.com"))).url_id()
        data[tag] = store.join(uid).join("var").join("x.psdata")
        data[tag].write("x", ensure=True)
        data[tag].setmtime(0)

    beta_uid = os.path.basename(data["beta"].dirpath().dirname)

    # The beta uid is not tagged alpha, so nothing matches
    result = runner.invoke(
        cli.main, [*args, "--tag", "alpha", "storage", action, beta_uid]
    )
    assert result.exit_code == 0
    assert data["alpha"].check()
    assert data["beta"].check()

    # A matching tag and uid still works
    result = runner.invoke(
        cli.main, [*args, "--tag", "beta", "storage", action, beta_uid]
    )
    assert result.exit_code == 0
    assert data["alpha"].check()
    assert not data["beta"].check()
