# BSD 2-Clause License
#
# Apprise - Push Notification Library.
# Copyright (c) 2027, Chris Caron <lead2gold@gmail.com>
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

import builtins
import logging
import ntpath
import os
from pathlib import PureWindowsPath
import pickle
import sys
from types import SimpleNamespace
import unicodedata
from unittest import mock

from click.testing import CliRunner
import pytest

from apprise import (
    Apprise,
    AppriseAsset,
    AppriseAttachment,
    AppriseConfig,
    cli,
)
from apprise.attachment.file import AttachFile
from apprise.exception import AppriseImproperlyConfigured
from apprise.logger import LogCapture
from apprise.utils import pathfilter
from apprise.utils.pathfilter import ApprisePathFilter
from apprise.utils.pem import PEM_SUPPORT, ApprisePEMController
from apprise.utils.pgp import PGP_SUPPORT

# Symbolic links can be made on this system
SYMLINKS = hasattr(os, "symlink") and sys.platform != "win32"


@pytest.fixture
def folders(tmpdir):
    """Build an allowed folder with a secret folder inside, and one outside.

    - allowed/ok.txt and allowed/secret/key.txt
    - allowed/.config/app.conf
    - outside/data.txt
    """
    allowed = tmpdir.mkdir("allowed")
    allowed.join("ok.txt").write("ok")
    allowed.mkdir("secret").join("key.txt").write("key")
    allowed.mkdir(".config").join("app.conf").write("conf")
    tmpdir.mkdir("outside").join("data.txt").write("data")
    return tmpdir


def test_paths_inside_allowed_folders(folders):
    """Paths in an allowed folder pass; everything else is refused."""
    allowed = str(folders.join("allowed"))
    pf = ApprisePathFilter(allowed, "")

    real_path = os.path.realpath(os.path.join(allowed, "ok.txt"))
    assert pf.resolve(os.path.join(allowed, "ok.txt")) == real_path
    assert pf.resolve(allowed)

    # A file that does not exist yet is still judged by where it would be
    assert pf.resolve(os.path.join(allowed, "missing.txt"))

    # Outside the folder, or a neighbour sharing the start of its name
    outside = str(folders.join("outside", "data.txt"))
    assert pf.resolve(outside) is None
    assert pf.resolve(allowed + "2") is None

    # Nothing is allowed by an empty list, everything by *
    assert ApprisePathFilter("", "").resolve(outside) is None
    assert ApprisePathFilter("*", "").resolve(outside)


def test_reject_list_always_wins(folders):
    """The reject list is applied last and overrides the allow list.

    - A rejected folder inside an allowed one is refused
    - * in the reject list refuses everything, even with * allowed
    """
    allowed = str(folders.join("allowed"))
    secret = str(folders.join("allowed", "secret"))
    pf = ApprisePathFilter(allowed, secret)

    assert pf.resolve(os.path.join(secret, "key.txt")) is None
    assert pf.resolve(os.path.join(allowed, "ok.txt"))

    pf = ApprisePathFilter("*", "*")
    assert pf.resolve(os.path.join(allowed, "ok.txt")) is None


def test_reject_names_match_anywhere(folders):
    """A plain name in the reject list refuses any path passing through it.

    - The folder itself and everything below it are refused
    - A name that only starts the same way is not
    - A name with a folder in it matches that pair of names
    """
    allowed = folders.join("allowed")
    allowed.mkdir(".configs").join("x.txt").write("x")
    pf = ApprisePathFilter("*", ".config, .git")

    assert pf.resolve(str(allowed.join(".config"))) is None
    assert pf.resolve(str(allowed.join(".config", "app.conf"))) is None
    assert pf.resolve(str(allowed.join(".config", "deeper", "f"))) is None
    assert pf.resolve(str(allowed.join(".git", "config"))) is None
    assert pf.resolve(str(allowed.join(".configs", "x.txt")))
    assert pf.resolve(str(allowed.join("ok.txt")))

    pf = ApprisePathFilter("*", ".config/app.conf")
    assert pf.resolve(str(allowed.join(".config", "app.conf"))) is None
    assert pf.resolve(str(allowed.join(".config", "other.conf")))


def test_is_allowed_logs_the_reason(folders):
    """is_allowed() answers True or False and logs why a path was refused.

    - It takes the path as text, or a PathCandidate already worked out
    """
    allowed = folders.join("allowed")
    pf = ApprisePathFilter(str(allowed), ".config")

    # Remove the global test-suite log suppression for this check
    logging.disable(logging.NOTSET)
    try:
        with LogCapture(level=logging.DEBUG) as stream:
            assert pf.is_allowed("/bad\x00path") is False
            assert (
                pf.is_allowed(str(allowed.join(".config", "app.conf")))
                is False
            )
            assert (
                pf.is_allowed(str(folders.join("outside", "data.txt")))
                is False
            )
            logs = stream.getvalue()

    finally:
        # Restore log suppression for the remainder of the test suite
        logging.disable(logging.CRITICAL)

    assert "not a valid path" in logs
    assert "matches the reject list" in logs
    assert "not in an allowed folder" in logs

    assert pf.is_allowed(str(allowed.join("ok.txt"))) is True
    candidate = pathfilter.PathCandidate(str(allowed.join("ok.txt")))
    assert pf.is_allowed(candidate) is True


def test_deep_paths_checked_quickly(monkeypatch):
    """Very deep or overly long paths can't slow the reject rules down."""
    pf = ApprisePathFilter("*", "**/.git, .config/apprise, *.pem")

    # A path nearly as deep as a system allows, with room left for a file
    # name, is still checked by the reject rules in one pass
    deep = "/a" * ((pathfilter.MAX_PATH_LENGTH - 32) // 2)
    assert pf.resolve(deep + "/b/config") == os.path.realpath(
        deep + "/b/config"
    )
    assert pf.resolve(deep + "/.git/config") is None
    assert pf.resolve(deep + "/.config/apprise/x.yml") is None

    # Anything longer than a system allows is refused before it is read
    def never_called(*args, **kwargs):
        pytest.fail("an over-long path was read")

    monkeypatch.setattr(os.path, "abspath", never_called)
    monkeypatch.setattr(os.path, "realpath", never_called)

    too_long = "/a" * (pathfilter.MAX_PATH_LENGTH // 2 + 1)
    assert pf.is_allowed(too_long) is False
    assert pf.resolve(too_long) is None


def test_unusable_rules_are_skipped(folders):
    """Rules that can't be used are skipped with a warning.

    - An allowed path that is relative, or that steps up with ..
    - A rejected name that steps up or names the current folder
    - The usable rules beside them still apply
    """
    base = str(folders.join("allowed"))
    for allow, reject in (
        (f"relative/folder, {base}", ""),
        (f"~/../.., {base}", ""),
        (f"{base}/apprise/../.., {base}", ""),
        (base, "../escape"),
        (base, "a/../../b"),
        (base, "."),
    ):
        # Other tests turn logging off; turn it back on to read the warning
        logging.disable(logging.NOTSET)
        try:
            with LogCapture(level=logging.WARNING) as stream:
                pf = ApprisePathFilter(allow, reject)

        finally:
            # Restore log suppression for the remainder of the test suite
            logging.disable(logging.CRITICAL)

        assert [rule.pattern for rule in pf.allow_rules] == [
            pathfilter.fold(os.path.realpath(base))
        ]
        assert pf.deny_rules == ()
        assert "was skipped" in stream.getvalue()

    # A rejected folder spelled with .. refuses the folder it names
    pf = ApprisePathFilter("*", f"{base}/apprise/../keys")
    assert [rule.pattern for rule in pf.deny_rules] == [
        pathfilter.fold(os.path.realpath(f"{base}/keys"), caseless=True)
    ]


def test_broken_rules_are_refused():
    """A rule no path can hold stops with a clear error."""
    for allow, reject in (
        (["/ok", "/bad\x00path"], ""),
        ("*", "/bad\x00path"),
    ):
        with pytest.raises(AppriseImproperlyConfigured):
            ApprisePathFilter(allow, reject)

    # A path no file can have is refused, not raised
    assert ApprisePathFilter("*", "").resolve("bad\x00path") is None


def test_allowed_folder_is_a_whole_name(folders):
    """An allowed folder covers itself and all below it, nothing more.

    - /x/apprise allows the folder, its files and any depth beneath it
    - It never allows /x/apprise00 or /x/apprisefile; apprise* would
    """
    base = folders.mkdir("chris")
    deep = base.mkdir("apprise").mkdir("dir1").mkdir("dir2")
    deep.join("file").write("x")
    base.join("apprise", "file").write("x")
    base.mkdir("apprise00").join("file").write("x")
    base.join("apprisefile").write("x")

    for rule in (f"{base}/apprise", f"{base}/apprise/"):
        pf = ApprisePathFilter(rule, "")
        assert pf.resolve(str(base.join("apprise")))
        assert pf.resolve(f"{base.join('apprise')}/")
        assert pf.resolve(str(base.join("apprise", "file")))
        assert pf.resolve(str(deep.join("file")))
        assert pf.resolve(str(base.join("apprise00"))) is None
        assert pf.resolve(str(base.join("apprise00", "file"))) is None
        assert pf.resolve(str(base.join("apprisefile"))) is None
        assert pf.resolve(str(base)) is None

    # Reaching the neighbours takes a wildcard
    pf = ApprisePathFilter(f"{base}/apprise*", "")
    assert pf.resolve(str(base.join("apprise", "file")))
    assert pf.resolve(str(base.join("apprise00", "file")))
    assert pf.resolve(str(base.join("apprisefile")))
    assert pf.resolve(str(base)) is None


def test_wildcards_match_one_name(folders):
    """A * in a rule matches within one folder or file name.

    - /home/*/apprise allows every user's apprise folder, and nothing else
    - Rejected folders and names may use it too, such as *.pem
    - ? is one character; [ is just a letter
    """
    home = folders.mkdir("home")
    for user in ("jason", "amy"):
        home.mkdir(user).mkdir("apprise").join("a.txt").write("x")

    home.join("amy").mkdir(".config").join("c.txt").write("x")
    home.join("amy").join("apprise").join("key.pem").write("x")
    home.join("amy").join("notes.txt").write("x")

    pf = ApprisePathFilter(
        f"{home}/*/apprise, {home}/*",
        f"{home}/jason, {home}/*/.config, *.pem",
    )
    assert pf.resolve(str(home.join("amy", "apprise", "a.txt")))
    assert pf.resolve(str(home.join("amy", "notes.txt")))
    assert pf.resolve(str(home.join("jason", "apprise", "a.txt"))) is None
    assert pf.resolve(str(home.join("amy", ".config", "c.txt"))) is None
    assert pf.resolve(str(home.join("amy", "apprise", "key.pem"))) is None

    # The * stands for one name, never the folder above it
    assert (
        ApprisePathFilter(f"{home}/*/apprise", "").resolve(
            str(home.join("amy", "notes.txt"))
        )
        is None
    )

    # A * may be part of a name too
    pf = ApprisePathFilter(f"{home}/a*/apprise", "")
    assert pf.resolve(str(home.join("amy", "apprise", "a.txt")))
    assert pf.resolve(str(home.join("jason", "apprise", "a.txt"))) is None

    # A lone ** is every path
    assert ApprisePathFilter("**", "").allow_rules == (None,)

    # ? stands for one character, and [ only for itself
    home.join("amy", "apprise", "[x]1.txt").write("x")
    home.join("amy", "apprise", "[x]12.txt").write("x")
    home.join("amy", "apprise", "x1.txt").write("x")
    pf = ApprisePathFilter(f"{home}/amy/apprise/[x]?.txt", "")
    assert pf.resolve(str(home.join("amy", "apprise", "[x]1.txt")))
    assert pf.resolve(str(home.join("amy", "apprise", "[x]12.txt"))) is None
    assert pf.resolve(str(home.join("amy", "apprise", "x1.txt"))) is None
    assert pf.resolve(str(home.join("amy", "apprise", "a.txt"))) is None

    # A ? in a folder name works the same, and is never followed as a link
    pf = ApprisePathFilter(f"{home}/a?y/apprise", "?.pem")
    assert [rule.pattern for rule in pf.allow_rules] == [
        pathfilter.fold(f"{os.path.realpath(home)}/a?y/apprise"),
    ]
    assert pf.resolve(str(home.join("amy", "apprise", "a.txt")))
    assert pf.resolve(str(home.join("jason", "apprise", "a.txt"))) is None


def test_double_star_matches_any_depth(folders):
    """A whole name of ** matches any number of folders, even none.

    - /home/**/apprise finds apprise at any depth, /home/*/apprise at one
    - ** inside a name means the same as *
    - A rejected .git/** or a/**/c works the same way
    - Three or more * in a row are refused
    """
    home = folders.mkdir("home")
    for path in ("apprise", "a/b/apprise", "a/b/c", "x/.git/deep"):
        home.ensure(*path.split("/"), "f.txt")

    def allowed(allow, reject=""):
        """The test files the rules let through."""
        pf = ApprisePathFilter(allow, reject)
        return [
            path
            for path in ("apprise", "a/b/apprise", "a/b/c", "x/.git/deep")
            if pf.resolve(str(home.join(*path.split("/"), "f.txt")))
        ]

    assert allowed(f"{home}/**/apprise") == ["apprise", "a/b/apprise"]
    assert allowed(f"{home}/*/apprise") == []
    assert allowed(f"{home}/a/**") == ["a/b/apprise", "a/b/c"]
    assert allowed(f"{home}/a**") == ["apprise", "a/b/apprise", "a/b/c"]
    assert allowed(f"{home}/**", ".git/**, a/**/c") == [
        "apprise",
        "a/b/apprise",
    ]

    for rule in ("***", f"{home}/***", f"{home}/b***c"):
        with pytest.raises(AppriseImproperlyConfigured):
            ApprisePathFilter(rule, "")

        with pytest.raises(AppriseImproperlyConfigured):
            ApprisePathFilter("*", rule)


def test_rule_lists(folders):
    """Rules can be a separated string or a list.

    - A folder name holding a space stays whole either way
    - In the reject list it does not break into a stray name rule
    """
    spaced = folders.mkdir("with space")
    spaced.join("f.txt").write("x")
    target = str(spaced.join("f.txt"))
    allowed = str(folders.join("allowed"))

    # A list keeps a folder name containing a space whole
    assert ApprisePathFilter([str(spaced)], []).resolve(target)

    # So does a string, next to another folder
    pf = ApprisePathFilter(f"{spaced} {allowed}", "")
    assert len(pf.allow_rules) == 2
    assert pf.resolve(target)

    # Rejecting it refuses only that folder; "space" is not a name rule
    pf = ApprisePathFilter("*", f"{spaced}, .git")
    assert len(pf.deny_rules) == 2
    assert pf.resolve(target) is None
    assert pf.resolve(str(folders.mkdir("space").join("f.txt")))

    # Commas and whitespace separate a string
    pf = ApprisePathFilter(
        f" ,{folders.join('allowed')} , {folders.join('outside')}  ", ""
    )
    assert len(pf.allow_rules) == 2

    # ~ names the home folder
    home = os.path.expanduser("~")
    assert ApprisePathFilter("~", "").resolve(os.path.join(home, "x"))


def test_tricks_cannot_leave_allowed_folder(folders, monkeypatch):
    """Paths that try to step outside the allowed folder are refused.

    - .. written plainly, percent-encoded, or between extra slashes
    - ~ (or %USERPROFILE% on Windows) naming a home folder
    - A relative path from the current folder
    - A neighbouring folder whose name starts the same way
    - A link inside the allowed folder that points outside it
    - A link named like a rejected name that points somewhere allowed
    """
    allowed = folders.join("allowed")
    asset = AppriseAsset(allow_path=str(allowed), reject_path=".config")
    folders.mkdir("allowed2").join("x.txt").write("x")

    # Run from inside the allowed folder, so relative paths start there
    monkeypatch.chdir(str(allowed))

    tricks = [
        f"{allowed}/../outside/data.txt",
        f"{allowed}/./secret/../../outside/data.txt",
        f"file://{allowed}/%2e%2e/outside/data.txt",
        f"file://{allowed}/%2E%2E%2Foutside%2Fdata.txt",
        f"file://{allowed}//..//..//outside/data.txt",
        f"{allowed}/secret/../.config/app.conf",
        "../outside/data.txt",
        # Windows expands %VARS% in a path rather than ~
        "%USERPROFILE%/.bashrc" if os.name == "nt" else "~/.bashrc",
        str(folders.join("allowed2", "x.txt")),
    ]

    if SYMLINKS:
        # A folder link placed inside the allowed folder
        os.symlink(str(folders.join("outside")), str(allowed.join("door")))
        tricks.extend((f"{allowed}/door/data.txt", "door/data.txt"))

        # A link reaching the rejected folder under another name, and one
        # wearing the rejected name while pointing somewhere allowed
        os.symlink(str(allowed.join(".config")), str(allowed.join("cfg")))
        os.symlink(
            str(allowed.join("secret")),
            str(allowed.join("secret", ".config")),
        )
        tricks.extend(("cfg/app.conf", f"{allowed}/secret/.config/key.txt"))

    for trick in tricks:
        attach = AppriseAttachment(asset=asset)
        assert attach.add(trick) is False, trick
        assert len(attach) == 0, trick

    # A relative path that stays inside is still fine, and is read from its
    # real location
    attach = AppriseAttachment(asset=asset)
    assert attach.add("ok.txt") is True
    real_path = os.path.realpath(str(allowed.join("ok.txt")))
    assert attach[0].dirty_path == real_path
    assert attach[0].download()


@pytest.mark.skipif(not SYMLINKS, reason="Requires symbolic links")
def test_allowed_folder_reached_through_a_link(folders):
    """A rule naming a link to a folder covers the folder it points to."""
    alias = folders.join("alias")
    os.symlink(str(folders.join("allowed")), str(alias))
    pf = ApprisePathFilter(str(alias), "")
    assert pf.resolve(str(folders.join("allowed", "ok.txt")))


def test_asset_path_settings(folders):
    """AppriseAsset builds, shares and checks its path rules.

    - By default any folder is allowed, even with a reject list set
    - An empty allow list allows nothing
    - Invalid values raise AppriseImproperlyConfigured
    - The asset can still be pickled
    """
    outside = str(folders.join("outside", "data.txt"))
    assert AppriseAsset().path_filter.allow_rules == (None,)
    assert AppriseAsset().path_filter.resolve(outside)

    assert AppriseAsset(reject_path=".git").path_filter.allow_rules == (None,)

    assert AppriseAsset(allow_path="").path_filter.allow_rules == ()

    # Clearing the only list set is the same as never setting one
    asset = AppriseAsset(reject_path=".git").copy(reject_path="")
    assert asset.path_filter is AppriseAsset().path_filter

    # An allow list is kept
    asset = AppriseAsset(allow_path="/srv", reject_path=".git")
    assert asset.copy(reject_path="").path_filter.allow_list == "/srv"
    assert AppriseAsset(allow_path="").path_filter.resolve(outside) is None

    # The same rules are parsed once and shared
    allowed = str(folders.join("allowed"))
    assert (
        AppriseAsset(allow_path=[allowed]).path_filter
        is AppriseAsset(allow_path=[allowed]).path_filter
    )

    for value in (42, [42], "/bad\x00path"):
        with pytest.raises(AppriseImproperlyConfigured):
            AppriseAsset(allow_path=value)

    copied = pickle.loads(pickle.dumps(AppriseAsset(allow_path=allowed)))
    assert copied.path_filter.resolve(os.path.join(allowed, "ok.txt"))


def test_text_paths_are_checked_but_objects_are_not(folders):
    """The path rules cover files named as text, not the program's objects.

    - A path outside the allowed folder is refused, with or without file://
    - A file object the program built itself is accepted
    """
    asset = AppriseAsset(allow_path=str(folders.join("allowed")))
    outside = str(folders.join("outside", "data.txt"))

    attach = AppriseAttachment(asset=asset)
    assert attach.add(outside) is False
    assert attach.add(f"file://{outside}") is False
    assert len(attach) == 0

    # The program's own attachment object
    assert attach.add(AttachFile(outside, asset=asset)) is True
    assert len(attach) == 1


def test_template_named_in_url(folders):
    """A template= is only read from an allowed folder."""
    folders.join("outside", "template.json").write("{}")
    url = (
        "workflows://host:443/wf/sig/?template=file://"
        f"{folders.join('outside', 'template.json')}"
    )

    # Any folder is allowed by default
    assert Apprise().add(url) is True

    # Unless the program narrows or empties the list
    asset = AppriseAsset(allow_path=str(folders.join("allowed")))
    assert Apprise(asset=asset).add(url) is False
    assert Apprise(asset=AppriseAsset(allow_path="")).add(url) is False


@pytest.mark.parametrize(
    "url, supported",
    (
        ("workflows://host:443/wf/sig/?template=", True),
        (f"discord://{'A' * 24}/{'B' * 64}/?template=", True),
        (f"slack://T1JJ3T3L2/A1BRTD4JD/{'c' * 24}/?template=", True),
        ("tgram://123456789:abcdefg_hijklmnop/12345/?template=", True),
        ("fcm://project/device/?mode=oauth2&keyfile=", PEM_SUPPORT),
        ("vapid://user@example.com/user@example.com?keyfile=", PEM_SUPPORT),
        ("vapid://user@example.com/user@example.com?subfile=", PEM_SUPPORT),
        ("mailto://user:pass@example.com?pgp=encrypt&pgppub=", PGP_SUPPORT),
        ("mailto://user:pass@example.com?pgp=sign&pgpprv=", PGP_SUPPORT),
    ),
)
def test_every_file_option_follows_path_rules(
    folders, monkeypatch, url, supported
):
    """Each URL option naming a local file is held to the path rules.

    - A file outside the allowed folders, or in a rejected one, is not opened
    - A file in an allowed folder is opened
    """
    if not supported:
        pytest.skip("Requires an optional library")

    outside = folders.join("outside")
    target = outside.join("named.json")
    target.write("{}")

    # Note every file that is opened
    opened = []
    real_open = builtins.open

    def recording_open(file, *args, **kwargs):
        opened.append(str(file))
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", recording_open)

    for rules, expected in (
        ({"allow_path": ""}, False),
        ({"allow_path": str(folders.join("allowed"))}, False),
        ({"allow_path": "*", "reject_path": str(outside)}, False),
        ({"allow_path": str(outside)}, True),
    ):
        for path in (str(target), f"file://{target}"):
            opened.clear()
            # Storage holds the signing key Vapid needs before its subfile=
            apobj = Apprise(
                asset=AppriseAsset(
                    storage_path=str(folders.join("store")),
                    storage_mode="flush",
                    **rules,
                )
            )
            # Nothing may leave this computer
            with (
                mock.patch("requests.Session.request"),
                mock.patch("smtplib.SMTP"),
            ):
                apobj.add(f"{url}{path}")
                apobj.notify(title="title", body="body")
            assert (str(target) in opened) is expected


def test_plugins_can_check_a_path(folders):
    """is_allowed_path() tells any plugin whether a file may be read."""
    inside = str(folders.join("allowed", "ok.txt"))
    secret = str(folders.join("allowed", "secret", "key.txt"))
    outside = str(folders.join("outside", "data.txt"))
    asset = AppriseAsset(
        allow_path=str(folders.join("allowed")), reject_path="secret"
    )

    # Notification, configuration and attachment plugins all share it
    for plugin in (
        Apprise.instantiate("json://localhost", asset=asset),
        AppriseConfig.instantiate(inside, asset=asset),
        AttachFile(inside, asset=asset),
    ):
        assert plugin.is_allowed_path(inside) is True
        assert plugin.is_allowed_path(secret) is False
        assert plugin.is_allowed_path(outside) is False

    # Any file is allowed by default
    plugin = Apprise.instantiate("json://localhost")
    assert plugin.is_allowed_path(outside) is True


def test_path_checks_read_a_path_as_it_is_opened(folders, monkeypatch):
    """A ~ is expanded before a path is checked, as it is when opened."""
    home = folders.join("allowed")
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))

    # path_decode() expands variables instead of ~ on Windows
    path = (
        "%USERPROFILE%/secret/key.txt"
        if sys.platform == "win32"
        else "~/secret/key.txt"
    )
    plugin = Apprise.instantiate(
        "json://localhost",
        asset=AppriseAsset(reject_path=str(home.join("secret"))),
    )
    assert plugin.is_allowed_path(path) is False
    assert AppriseAttachment(asset=plugin.asset).add(path) is False


@pytest.mark.parametrize(
    "path",
    (
        # Nothing was named, or it is not text
        None,
        42,
        b"/etc/passwd",
        "",
        # An address, not a path
        "file:///etc/passwd",
        "http://localhost/file",
        # Characters no path or user name can hold
        "/srv/a\x00b",
        "~\x00/a",
        pytest.param(
            "/srv/\ud800",
            marks=pytest.mark.skipif(
                sys.platform == "win32", reason="Valid in a Windows name"
            ),
        ),
    ),
)
def test_unusable_paths_are_refused(path):
    """is_allowed_path() refuses what is not a path instead of raising."""
    plugin = Apprise.instantiate("json://localhost")
    assert plugin.is_allowed_path(path) is False


def test_includes_follow_path_rules(folders):
    """An include outside the allowed folders is skipped."""
    allowed = folders.join("allowed")
    allowed.join("inner.txt").write("json://localhost/inner")
    folders.join("outside", "outer.txt").write("json://localhost/outer")

    for include, expected in (
        ("inner.txt", 1),
        (str(folders.join("outside", "outer.txt")), 0),
        ("../outside/outer.txt", 0),
    ):
        allowed.join("main.txt").write(f"include {include}")
        config = AppriseConfig(
            asset=AppriseAsset(allow_path=str(allowed)), recursion=1
        )
        assert config.add(str(allowed.join("main.txt"))) is True
        assert len(config.services()) == expected


def test_cli_may_name_any_local_file(folders):
    """The command line reads the files its user names, as before."""
    folders.join("outside", "inner.txt").write("json://localhost")
    main = folders.join("main.txt")
    main.write(f"include {folders.join('outside', 'inner.txt')}")

    result = CliRunner().invoke(
        cli.main, ["-b", "x", "--dry-run", f"--config={main}"]
    )
    assert result.exit_code == 0
    assert "json://localhost" in result.output


def test_own_storage_ignores_path_rules(tmpdir):
    """A URL's own storage is read and written whatever the rules say."""
    asset = AppriseAsset(
        storage_path=str(tmpdir),
        storage_mode="flush",
        allow_path="",
        reject_path="*",
    )
    obj = Apprise.instantiate("json://localhost", asset=asset)
    assert obj.store.set("key", "value") is True

    # A fresh object reads it back from disk
    obj = Apprise.instantiate("json://localhost", asset=asset)
    assert obj.store.get("key") == "value"


@pytest.mark.skipif(not PEM_SUPPORT, reason="Requires cryptography")
def test_keys_apprise_stored_still_load(tmpdir):
    """Keys Apprise wrote to its own storage load whatever the rules say."""
    asset = AppriseAsset(allow_path="", reject_path="*")
    pem = ApprisePEMController(path=str(tmpdir), asset=asset)
    if not pem.keygen():
        pytest.skip("Key generation is not available")

    # A fresh controller finds and reads the stored keys
    pem = ApprisePEMController(path=str(tmpdir), asset=asset)
    assert pem.private_key() is not None

    # The same file named as text is refused
    assert pem.load_private_key(pem.private_keyfile()) is False


@pytest.fixture
def windows_paths(monkeypatch):
    """Check paths the way Windows does, on any system."""
    monkeypatch.setattr(
        pathfilter,
        "os",
        SimpleNamespace(path=ntpath, name="nt", pardir=ntpath.pardir),
    )
    monkeypatch.setattr(pathfilter, "PurePath", PureWindowsPath)


@pytest.mark.parametrize(
    "path, allowed",
    (
        # Inside the allowed folder, written any way Windows accepts
        (r"C:\Apprise\ok.txt", True),
        (r"c:/APPRISE/./ok.txt", True),
        (r"C:\Apprise\sub\..\ok.txt", True),
        # Outside it, or a neighbour sharing the start of its name
        (r"C:\Apprise\..\Windows\win.ini", False),
        (r"C:\Apprise2\ok.txt", False),
        (r"D:\Apprise\ok.txt", False),
        # Rejected folders and names, in any case
        (r"C:\Apprise\Secret\key.txt", False),
        (r"C:\APPRISE\SECRET\key.txt", False),
        (r"C:\Apprise\.GIT\config", False),
        # File streams, device paths and shares reaching the same file
        (r"C:\Apprise\ok.txt::$DATA", False),
        (r"C:\Apprise\ok.txt:hidden", False),
        (r"\\?\C:\Apprise\ok.txt", False),
        # Windows itself turns \\.\C:\ into C:\ before the check, so the
        # normal rules then apply; elsewhere it stays a device path
        (r"\\.\C:\Apprise\ok.txt", os.name == "nt"),
        (r"\\localhost\C$\Apprise\ok.txt", False),
    ),
)
def test_windows_paths(windows_paths, path, allowed):
    """Windows drives, cases, streams and shares follow the rules."""
    pf = ApprisePathFilter(r"C:\Apprise", r".git, C:\Apprise\Secret")
    assert (pf.resolve(path) is not None) is allowed


def test_windows_paths_with_spaces(windows_paths):
    """Spaces in Windows folders and shares are kept in both lists."""
    pf = ApprisePathFilter(
        r"C:\Program Files\My App D:/My Data, \\Server\My Share",
        r"C:\Program Files\My App\Top Secret, private keys",
    )
    assert pf.resolve(r"C:\Program Files\My App\a b.txt")
    assert pf.resolve("c:/program files/my app/a.txt")
    assert pf.resolve(r"D:\My Data\a.txt")
    assert pf.resolve(r"\\server\my share\a b.txt")
    assert pf.resolve(r"C:\Program Files\My App2\a.txt") is None
    assert pf.resolve(r"C:\Program Files\a.txt") is None
    assert pf.resolve(r"C:\Program Files\My App\Top Secret\a.txt") is None
    assert pf.resolve(r"D:\My Data\Private Keys\a.txt") is None
    assert pf.resolve(r"\\server\my other\a.txt") is None


def test_windows_any_path_skips_network_shares(windows_paths):
    """* covers every drive, but a network share has to be listed.

    - A share or device path can't reach a rejected folder under * alone
    - A listed share is allowed, and only that share
    """
    pf = ApprisePathFilter("*", r"C:\Apprise\Secret")
    assert pf.resolve(r"D:\data\file.txt")
    assert pf.resolve(r"C:\Apprise\Secret\key.txt") is None
    assert pf.resolve(r"\\localhost\C$\Apprise\Secret\key.txt") is None
    assert pf.resolve(r"\\?\C:\Apprise\Secret\key.txt") is None

    pf = ApprisePathFilter(r"\\Server\Share, D:\\", "")
    assert pf.resolve(r"\\server\share\docs\a.txt")
    assert pf.resolve(r"\\server\share\..\..\other\a.txt")
    assert pf.resolve(r"\\server\share2\a.txt") is None
    assert pf.resolve(r"\\server\other\a.txt") is None
    assert pf.resolve(r"D:\anything\at\all.txt")
    assert pf.resolve(r"C:\Windows\win.ini") is None


def test_windows_unlisted_share_is_never_looked_up(windows_paths, monkeypatch):
    """A share no allow rule names is refused before anything looks it up.

    - On Windows, following a share's links already contacts its server
    - A share an allow rule names, and a local drive, are still looked up
    """
    looked_up = []
    realpath = ntpath.realpath

    def tracked_realpath(path, *args, **kwargs):
        looked_up.append(path)
        return realpath(path, *args, **kwargs)

    monkeypatch.setattr(ntpath, "realpath", tracked_realpath)

    pf = ApprisePathFilter("*", "")
    for path in (
        r"\\attacker\share\x.txt",
        r"\\?\UNC\attacker\share\x.txt",
        r"//attacker/share/x.txt",
    ):
        assert pf.resolve(path) is None
        assert pf.is_allowed(path) is False

    assert looked_up == []

    # A share path too long for any system is refused before it is read
    read = []
    abspath = ntpath.abspath
    monkeypatch.setattr(
        ntpath, "abspath", lambda path: read.append(path) or abspath(path)
    )
    too_long = r"\\attacker\share" + "\\a" * pathfilter.MAX_PATH_LENGTH
    assert pf.resolve(too_long) is None
    assert pf.is_allowed(too_long) is False
    assert read == []
    assert looked_up == []

    # A named share and a local drive are looked up as before
    pf = ApprisePathFilter(r"\\Server\Share", "")
    del looked_up[:]
    assert pf.resolve(r"\\server\share\a.txt")
    assert pf.resolve(r"\\?\C:\a.txt") is None
    assert len(looked_up) == 2


def test_windows_unclear_rules(windows_paths):
    """Windows rules that can't be read clearly are skipped or refused.

    - An allowed drive with no folder, or a relative folder, is skipped
    - A rejected name stepping up with .. is skipped; it matches nothing
    - A rejected name with a drive or a root stops, since skipping it could
      let that folder through
    """
    for allow, reject in (("D:", ""), ("Apprise", ""), ("*", r"..\secret")):
        pf = ApprisePathFilter(allow, reject)
        assert pf.allow_rules in ((), (None,))
        assert pf.deny_rules == ()

    for reject in ("C:secret", r"\secret"):
        with pytest.raises(AppriseImproperlyConfigured):
            ApprisePathFilter("*", reject)


def test_windows_wildcard_rules(windows_paths):
    """A * works the same in Windows rules, in any case."""
    pf = ApprisePathFilter(r"C:\Users\*\Apprise", r"C:\Users\Jason, *.PEM")
    assert pf.resolve(r"c:\users\AMY\apprise\a.txt")
    assert pf.resolve(r"C:\Users\Jason\Apprise\a.txt") is None
    assert pf.resolve(r"C:\Users\Amy\Apprise\key.pem") is None
    assert pf.resolve(r"C:\Users\Amy\Other\a.txt") is None


def test_unusual_names_are_supported(folders):
    """Any character a file name may hold works in rules and paths.

    - $, spaces, commas (in a list) and other languages
    - An allowed accented name only matches the way it is stored, since the
      other spelling can be a different folder
    - A rejected accented name is refused however it is stored
    - A trailing slash on a rule changes nothing
    """
    allowed = folders.join("allowed")
    for name in ("C$", "données", "日本語", "a b", "x,y", "$HOME"):
        allowed.mkdir(name).join("f.txt").write("x")

    pf = ApprisePathFilter([f"{allowed}/"], [])
    for name in ("C$", "données", "日本語", "a b", "x,y", "$HOME"):
        assert pf.resolve(str(allowed.join(name, "f.txt"))), name

    # The same accented name written two ways
    composed = unicodedata.normalize("NFC", "café")
    decomposed = unicodedata.normalize("NFD", "café")
    pf = ApprisePathFilter(
        f"{allowed}/{composed}", f"{allowed}/{decomposed}/x, {decomposed}.pem"
    )
    assert pf.resolve(f"{allowed}/{composed}/f.txt")
    assert pf.resolve(f"{allowed}/{decomposed}/f.txt") is None

    # Reject rules are written decomposed; the composed paths still match
    assert pf.resolve(f"{allowed}/{composed}/x/f.txt") is None
    assert pf.resolve(f"{allowed}/{composed}/{composed}.pem") is None


def test_reject_rules_ignore_case(folders):
    """A reject rule refuses its folder whatever case a path uses."""
    allowed = folders.join("allowed")
    pf = ApprisePathFilter(str(allowed), f"{allowed}/Secret, .Config")
    assert pf.resolve(str(allowed.join("SECRET", "key.txt"))) is None
    assert pf.resolve(str(allowed.join(".config", "app.conf"))) is None
    assert pf.resolve(str(allowed.join("ok.txt")))


def test_single_files_and_whole_disks(folders):
    """A rule can allow one file, or a whole disk.

    - Allowing a file allows only that file
    - Allowing / allows every path on it
    - A doubled leading slash can't step around a reject rule
    """
    ok = str(folders.join("allowed", "ok.txt"))
    pf = ApprisePathFilter(ok, "")
    assert pf.resolve(ok)
    assert pf.resolve(str(folders.join("allowed", "other.txt"))) is None

    pf = ApprisePathFilter(os.path.abspath(os.sep), str(folders))
    assert pf.resolve(os.path.abspath(__file__))
    assert pf.resolve(ok) is None
    assert pf.resolve("/" + ok) is None


def test_empty_lists(folders):
    """Empty or blank lists allow and reject nothing."""
    ok = str(folders.join("allowed", "ok.txt"))
    for rules in ("", "  ", " , ,", [], ["", " "]):
        pf = ApprisePathFilter(rules, rules)
        assert pf.allow_rules == ()
        assert pf.deny_rules == ()
        assert pf.resolve(ok) is None

    assert ApprisePathFilter("*", " , ").resolve(ok)
