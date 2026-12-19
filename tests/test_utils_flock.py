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
import errno
import gc

# Disable logging for a cleaner testing output
import logging
import os
import threading
from unittest import mock

import pytest

from apprise.utils import flock
from apprise.utils.flock import AppriseLockState, FileLock

logging.disable(logging.CRITICAL)

# System file locks are needed to stand in for another process
needs_file_locks = pytest.mark.skipif(
    flock.fcntl is None and flock.msvcrt is None,
    reason="Requires file locks",
)

# Some tests break fcntl itself to see how a failure is handled
needs_fcntl = pytest.mark.skipif(
    flock.fcntl is None, reason="Requires fcntl file locks"
)


def hold_elsewhere(path):
    """Lock ``path`` through a file of its own, like another process."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    if flock.fcntl is not None:
        # A second open file is locked apart from ours, even in this process
        flock.fcntl.flock(fd, flock.fcntl.LOCK_EX)

    else:
        # Windows locks belong to a file handle, so a second handle stands
        # in for another process
        flock.msvcrt.locking(fd, flock.msvcrt.LK_NBLCK, 1)

    return fd


def let_go(fd):
    """Release a lock taken by hold_elsewhere() and close its file."""
    # Windows may free a lock some time after its file closes, so release
    # it first
    flock.FileLock.unlock(fd)


def test_lock_takes_and_frees_the_lock_file(tmpdir):
    """A lock holds its file while taken and lets it go on release."""
    path = os.path.join(str(tmpdir), ".lock")
    lock = FileLock.get(path)
    assert lock.state is AppriseLockState.UNLOCKED

    assert lock.acquire(1) is True
    try:
        assert lock.state is AppriseLockState.HELD
        assert os.path.isfile(path)

        # The holding thread may enter again; the file is locked once
        fd = lock.fd
        assert lock.acquire(1) is True
        assert lock.fd == fd
        lock.release()
        assert lock.fd == fd

    finally:
        lock.release()

    # Fully released; the file stays for the next user
    assert lock.fd is None
    assert lock.state is AppriseLockState.UNLOCKED
    assert lock.depth == 0
    assert os.path.isfile(path)

    # A negative wait is the same as no wait
    assert lock.acquire(-1) is True
    assert lock.state is AppriseLockState.HELD
    lock.release()

    # An endless (or huge) wait is cut to the longest the system allows
    for wait in (float("inf"), 1e300):
        assert lock.acquire(wait) is True
        assert lock.state is AppriseLockState.HELD
        lock.release()


def test_lock_without_a_file_only_holds_off_threads():
    """A lock without a path is held as soon as the thread has it."""
    lock = FileLock()
    assert lock.state is AppriseLockState.UNLOCKED
    assert lock.acquire(1) is True
    assert lock.state is AppriseLockState.HELD
    assert lock.fd is None
    lock.release()
    assert lock.state is AppriseLockState.UNLOCKED


@needs_file_locks
def test_lock_reports_a_busy_process_lock(tmpdir):
    """A lock another process holds past the timeout is reported busy."""
    path = os.path.join(str(tmpdir), ".lock")
    lock = FileLock.get(path)

    fd = hold_elsewhere(path)
    try:
        # It is our turn among threads, but the file stayed locked
        assert lock.acquire(0.05) is True
        assert lock.state is AppriseLockState.BUSY
        lock.release()
        assert lock.state is AppriseLockState.BUSY

    finally:
        let_go(fd)

    # Free again; the busy flag clears on the next attempt
    assert lock.acquire(1) is True
    assert lock.state is AppriseLockState.HELD
    lock.release()


def test_lock_reports_a_busy_thread(tmpdir):
    """A lock another thread holds past the timeout is not taken."""
    lock = FileLock.get(os.path.join(str(tmpdir), ".lock"))
    entered = threading.Event()
    leave = threading.Event()

    def hold():
        assert lock.acquire(10) is True
        entered.set()
        leave.wait(10)
        lock.release()

    holder = threading.Thread(target=hold)
    holder.start()
    try:
        assert entered.wait(10)
        assert lock.acquire(0.05) is False

    finally:
        leave.set()
        holder.join()


def test_lock_relocks_a_replaced_lock_file(tmpdir):
    """A lock file replaced while waiting is let go and the new one locked."""
    lock = FileLock.get(os.path.join(str(tmpdir), ".lock"))

    # The first file locked turns out to be replaced; the second is current
    with mock.patch.object(FileLock, "is_current", side_effect=(False, True)):
        assert lock.acquire(1) is True
        assert lock.state is AppriseLockState.HELD
        lock.release()

    # A file that is always replaced is given up on
    with mock.patch.object(FileLock, "is_current", return_value=False):
        assert lock.acquire(1) is True
        assert lock.state is AppriseLockState.UNSUPPORTED
        lock.release()


@needs_fcntl
def test_lock_continues_when_file_locks_fail(tmpdir):
    """Storage that refuses file locks is reported as not held."""
    lock = FileLock.get(os.path.join(str(tmpdir), ".lock"))
    with mock.patch.object(
        flock.fcntl,
        "flock",
        side_effect=OSError(errno.ENOLCK, "No locks available"),
    ):
        assert lock.acquire(1) is True
        assert lock.state is AppriseLockState.UNSUPPORTED
        lock.release()


def test_lock_continues_when_lock_file_cannot_open(tmpdir):
    """A lock file that can't be opened is reported as not held."""
    path = os.path.join(str(tmpdir), ".lock")
    lock = FileLock.get(path)

    # A folder sits where the lock file belongs
    os.mkdir(path)
    assert lock.acquire(1) is True
    assert lock.state is AppriseLockState.UNSUPPORTED
    lock.release()


@pytest.mark.skipif(
    not hasattr(os, "O_NOFOLLOW"), reason="Requires O_NOFOLLOW"
)
def test_lock_never_follows_a_linked_lock_file(tmpdir):
    """A link in place of the lock file is never opened."""
    path = os.path.join(str(tmpdir), ".lock")
    target = os.path.join(str(tmpdir), "elsewhere")
    os.symlink(target, path)

    lock = FileLock.get(path)
    assert lock.acquire(1) is True
    assert lock.state is AppriseLockState.UNSUPPORTED
    lock.release()

    # Nothing was created through the link
    assert not os.path.exists(target)


def test_lock_recreates_a_removed_folder(tmpdir):
    """A folder removed by a cleanup is put back for the lock file."""
    folder = os.path.join(str(tmpdir), "gone")
    path = os.path.join(folder, ".lock")
    lock = FileLock.get(path)

    assert lock.acquire(1) is True
    try:
        assert lock.state is AppriseLockState.HELD
        assert os.path.isfile(path)

    finally:
        lock.release()

    # When the folder can't be put back, the lock is not held
    os.unlink(path)
    os.rmdir(folder)
    with mock.patch("os.makedirs", side_effect=OSError()):
        assert lock.acquire(1) is True
        assert lock.state is AppriseLockState.UNSUPPORTED
        lock.release()


def test_lock_without_system_file_locks(tmpdir):
    """Without system file locks, only threads in this process take turns."""
    path = os.path.join(str(tmpdir), ".lock")
    lock = FileLock.get(path)
    with (
        mock.patch.object(flock, "fcntl", None),
        mock.patch.object(flock, "msvcrt", None),
    ):
        assert lock.acquire(1) is True
        assert lock.state is AppriseLockState.UNSUPPORTED
        lock.release()

        # No lock file was created, and removing one never needs a lock
        assert not os.path.exists(path)
        with open(path, "w"):
            pass

        assert lock.remove() is True
        assert not os.path.exists(path)


def test_lock_uses_msvcrt_on_windows(tmpdir):
    """Windows locks the first byte of the lock file through msvcrt."""
    lock = FileLock.get(os.path.join(str(tmpdir), ".lock"))
    msvcrt = mock.Mock(LK_NBLCK=2, LK_UNLCK=0)

    # Busy once, then free
    msvcrt.locking.side_effect = (
        OSError(errno.EACCES, "Permission denied"),
        None,
        None,
    )
    with (
        mock.patch.object(flock, "fcntl", None),
        mock.patch.object(flock, "msvcrt", msvcrt),
    ):
        assert lock.acquire(1) is True
        assert lock.state is AppriseLockState.HELD
        lock.release()

    # Tried, waited, took it, then released it
    assert [c.args[1:] for c in msvcrt.locking.call_args_list] == [
        (2, 1),
        (2, 1),
        (0, 1),
    ]


def test_lock_removal_on_windows_closes_before_removing(tmpdir):
    """Windows closes the lock file before removing it."""
    path = os.path.join(str(tmpdir), ".lock")
    with open(path, "w"):
        pass

    msvcrt = mock.Mock(LK_NBLCK=2, LK_UNLCK=0)
    with (
        mock.patch.object(flock, "fcntl", None),
        mock.patch.object(flock, "msvcrt", msvcrt),
    ):
        assert FileLock.get(path).remove() is True

    assert not os.path.exists(path)


def test_try_lock_separates_busy_from_broken(tmpdir):
    """Busy locks return False; any other failure is raised."""
    busy = OSError(errno.EAGAIN, "Resource temporarily unavailable")
    broken = OSError(errno.ENOLCK, "No locks available")
    fd = os.open(os.path.join(str(tmpdir), ".lock"), os.O_RDWR | os.O_CREAT)
    try:
        with (
            mock.patch.object(flock, "fcntl", None),
            mock.patch.object(flock, "msvcrt", mock.Mock()) as ms,
        ):
            ms.locking.side_effect = busy
            assert FileLock.try_lock(fd) is False

            ms.locking.side_effect = broken
            with pytest.raises(OSError):
                FileLock.try_lock(fd)

    finally:
        os.close(fd)


def test_is_current_when_the_lock_file_changes(tmpdir):
    """A missing, other or unreadable file is not current."""
    path = os.path.join(str(tmpdir), ".lock")
    lock = FileLock(path)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        assert lock.is_current(fd) is True

        # It can't be checked, so it's never trusted
        with mock.patch("os.stat", side_effect=OSError(errno.EACCES, "")):
            assert lock.is_current(fd) is False

            # A lock that can't be checked is never reported as held
            with lock.hold(1) as state:
                assert state is False
                assert lock.state is AppriseLockState.UNSUPPORTED

        # Usable again once it can be checked
        with lock.hold(1) as state:
            assert state is True

        # Windows can't remove an open file, so its removal is simulated
        with mock.patch("os.stat", side_effect=FileNotFoundError()):
            assert lock.is_current(fd) is False

    finally:
        os.close(fd)

    # Holding some other file than the one at our path
    fd = os.open(os.path.join(str(tmpdir), "other"), os.O_RDWR | os.O_CREAT)
    try:
        assert lock.is_current(fd) is False

    finally:
        os.close(fd)


def test_locks_are_shared_by_path(tmpdir):
    """Every spelling of the same lock file shares one lock."""
    path = os.path.join(str(tmpdir), ".lock")
    other = os.path.join(str(tmpdir), "x", "..", ".lock")
    assert FileLock.get(path) is FileLock.get(other)


def test_unused_locks_are_forgotten(tmpdir):
    """A lock nobody refers to any more is dropped from the registry."""
    path = os.path.abspath(os.path.join(str(tmpdir), ".lock"))
    lock = FileLock.get(path)
    assert flock.FILE_LOCKS.get(path) is lock

    del lock
    gc.collect()
    assert path not in flock.FILE_LOCKS


def test_forked_child_drops_its_parents_locks(tmpdir):
    """After fork(), the child starts with no locks held."""
    path = os.path.abspath(os.path.join(str(tmpdir), ".lock"))
    lock = FileLock.get(path)
    guard = flock.FILE_LOCKS_GUARD

    # A lock that is not held has nothing to close
    idle = FileLock.get(os.path.join(str(tmpdir), "idle.lock"))
    assert idle.fd is None

    assert lock.acquire(1) is True
    held_fd = lock.fd
    assert held_fd is not None
    lock.synced = object()

    # Locks made without get(): one for threads only, one with a file
    direct = [FileLock(), FileLock(os.path.join(str(tmpdir), "own.lock"))]
    for other in direct:
        assert other.acquire(1) is True

    # What the child runs right after fork()
    flock.reset_file_locks()

    # The same lock, reset where it is, so whoever kept it can use it
    assert FileLock.get(path) is lock
    assert lock.fd is None
    assert lock.depth == 0
    assert lock.state is AppriseLockState.UNLOCKED
    assert lock.synced is None
    assert flock.FILE_LOCKS_GUARD is not guard

    # Our copy of the file was closed, not released
    with pytest.raises(OSError):
        os.fstat(held_fd)

    # The locks made without get() were reset too, so another thread (as
    # if it were the child's) can take them straight away
    def take(lock, taken):
        with lock.hold(0) as state:
            taken.append(state)

    for other in direct:
        assert other.depth == 0
        assert other.fd is None
        taken = []
        thread = threading.Thread(target=take, args=(other, taken))
        thread.start()
        thread.join()
        assert taken == [True]
        assert other.depth == 0
        assert other.fd is None

    # Leaving the block that was open when we forked does nothing
    lock.release()
    assert lock.depth == 0

    # And it can be taken again straight away
    assert lock.acquire(1) is True
    assert lock.state is AppriseLockState.HELD
    lock.release()


@contextlib.contextmanager
def acquired(lock):
    """Hold ``lock`` with plain acquire() and release() calls."""
    assert lock.acquire(1) is True
    try:
        yield

    finally:
        lock.release()


@pytest.mark.parametrize("raw", [False, True])
@pytest.mark.parametrize("name", [None, ".lock"])
def test_stale_release_after_fork_keeps_new_holds(tmpdir, name, raw):
    """A block left after fork() doesn't release what the child took."""
    lock = FileLock(os.path.join(str(tmpdir), name) if name else None)
    entered, leave = threading.Event(), threading.Event()
    seen = []

    def child_thread():
        with lock.hold(1) as state:
            seen.append(state)
            entered.set()
            leave.wait(5)
            seen.append((lock.depth, lock.fd))

    # Entered with hold(), or with plain acquire() and release()
    with acquired(lock) if raw else lock.hold(1):
        # What the child runs right after fork()
        flock.reset_file_locks()

        # A thread in the child takes the lock before we leave our block
        thread = threading.Thread(target=child_thread)
        thread.start()
        assert entered.wait(5)

    # Our block ended without touching the child thread's hold
    held_fd = lock.fd
    assert lock.depth == 1
    assert lock.state is AppriseLockState.HELD

    leave.set()
    thread.join()
    assert seen == [True, (1, held_fd)]

    # It let go normally once done
    assert lock.depth == 0
    assert lock.fd is None
    assert lock.acquire(0) is True
    lock.release()


def test_release_from_another_thread_does_nothing(tmpdir):
    """Only the thread holding the lock can release it."""
    lock = FileLock(os.path.join(str(tmpdir), ".lock"))
    with lock.hold(1):
        thread = threading.Thread(target=lock.release)
        thread.start()
        thread.join()

        # Still ours, with the lock file held
        assert lock.depth == 1
        assert lock.fd is not None

    assert lock.depth == 0
    assert lock.owner is None


def test_remove_leaves_a_lock_file_in_use(tmpdir):
    """remove() never takes away a lock file someone is using."""
    path = os.path.join(str(tmpdir), ".lock")
    lock = FileLock.get(path)

    # Held by this thread right now
    assert lock.acquire(1) is True
    try:
        assert lock.remove() is False

    finally:
        lock.release()

    # Held by another thread
    entered = threading.Event()
    leave = threading.Event()

    def hold():
        assert lock.acquire(10) is True
        entered.set()
        leave.wait(10)
        lock.release()

    holder = threading.Thread(target=hold)
    holder.start()
    try:
        assert entered.wait(10)
        assert lock.remove() is False

    finally:
        leave.set()
        holder.join()

    assert os.path.isfile(path)

    # Idle now, so it goes
    assert lock.remove() is True
    assert not os.path.exists(path)


@needs_file_locks
def test_remove_leaves_a_lock_file_another_process_holds(tmpdir):
    """remove() never takes away a lock file another process holds."""
    path = os.path.join(str(tmpdir), ".lock")
    fd = hold_elsewhere(path)
    try:
        assert FileLock.get(path).remove() is False
        assert os.path.isfile(path)

    finally:
        let_go(fd)


def test_remove_edge_cases(tmpdir):
    """remove() reports what is left behind in unusual cases."""
    path = os.path.join(str(tmpdir), ".lock")
    lock = FileLock(path)

    # Nothing to remove
    assert lock.remove() is True

    # It can't be opened
    with open(path, "w"):
        pass

    with mock.patch("os.open", side_effect=OSError()):
        assert lock.remove() is False

    # It was replaced just before removal
    with mock.patch.object(FileLock, "is_current", return_value=False):
        assert lock.remove() is False

    # It can't be removed
    with mock.patch("os.unlink", side_effect=OSError()):
        assert lock.remove() is False

    assert os.path.isfile(path)


def levels(log):
    """Return the level of every busy report a mocked logger.log received."""
    return [call.args[0] for call in log.call_args_list]


@needs_file_locks
def test_hold_runs_its_block_and_always_lets_go(tmpdir):
    """hold() yields whether others are held off, then releases the lock."""
    path = os.path.join(str(tmpdir), ".lock")
    lock = FileLock.get(path)

    with lock.hold(1) as state:
        assert state is True
        assert lock.depth == 1

    assert lock.depth == 0

    # Let go even when the block raises
    with pytest.raises(ValueError), lock.hold(1):
        raise ValueError()

    assert lock.depth == 0

    # Another process holds it; the block still runs, without the lock
    fd = hold_elsewhere(path)
    try:
        with lock.hold(0.05) as state:
            assert state is False
            assert lock.state is AppriseLockState.BUSY

    finally:
        let_go(fd)

    assert lock.depth == 0


def test_hold_yields_false_while_another_thread_keeps_it():
    """hold() runs its block without the lock when a thread kept it."""
    lock = FileLock()
    entered = threading.Event()
    leave = threading.Event()

    def keep():
        with lock.hold(10):
            entered.set()
            leave.wait(10)

    keeper = threading.Thread(target=keep)
    keeper.start()
    try:
        assert entered.wait(10)
        with lock.hold(0.05) as state:
            assert state is False

        # The keeper still holds it; nothing was released on its behalf
        assert lock.depth == 1

    finally:
        leave.set()
        keeper.join()

    assert lock.depth == 0


@needs_file_locks
def test_a_busy_lock_warns_once_until_taken_again(tmpdir):
    """A lock that stays busy warns once, then logs at debug level."""
    path = os.path.join(str(tmpdir), ".lock")
    lock = FileLock.get(path)

    fd = hold_elsewhere(path)
    try:
        with mock.patch.object(flock.logger, "log") as log:
            for _ in range(3):
                with lock.hold(0.02) as state:
                    assert state is False

        assert levels(log) == [logging.WARNING, logging.DEBUG, logging.DEBUG]
        assert log.call_args.args[-1] == path

    finally:
        let_go(fd)

    # Taken again, so the next busy stretch warns again
    with lock.hold(1) as state:
        assert state is True

    fd = hold_elsewhere(path)
    try:
        with mock.patch.object(flock.logger, "log") as log, lock.hold(0.02):
            pass

        assert levels(log) == [logging.WARNING]

    finally:
        let_go(fd)


@needs_file_locks
def test_a_try_without_waiting_is_never_a_warning(tmpdir):
    """A busy lock tried without waiting is only logged at debug level."""
    path = os.path.join(str(tmpdir), ".lock")
    lock = FileLock.get(path)

    fd = hold_elsewhere(path)
    try:
        with mock.patch.object(flock.logger, "log") as log:
            with lock.hold(0) as state:
                assert state is False

            # It did not count as warned about, so a real wait still warns
            with lock.hold(0.02):
                pass

        assert levels(log) == [logging.DEBUG, logging.WARNING]

    finally:
        let_go(fd)


def test_a_thread_keeping_the_lock_is_reported_busy():
    """A lock another thread keeps past the time limit is reported."""
    lock = FileLock()
    entered = threading.Event()
    leave = threading.Event()

    def keep():
        with lock.hold(10):
            entered.set()
            leave.wait(10)

    keeper = threading.Thread(target=keep)
    keeper.start()
    try:
        assert entered.wait(10)
        with mock.patch.object(flock.logger, "log") as log:
            assert lock.acquire(0.02) is False
            assert lock.acquire(0.02) is False

        # Once as a warning; a lock without a file is named "memory"
        assert levels(log) == [logging.WARNING, logging.DEBUG]
        assert log.call_args.args[-1] == "memory"

    finally:
        leave.set()
        keeper.join()


def test_an_unusable_lock_file_warns_once(tmpdir):
    """A lock file that can't be locked warns once, then logs at debug."""
    path = os.path.join(str(tmpdir), ".lock")

    # A folder sits where the lock file belongs
    os.mkdir(path)
    lock = FileLock.get(path)
    with mock.patch.object(flock.logger, "log") as log:
        for _ in range(2):
            with lock.hold(1) as state:
                assert state is False
                assert lock.state is AppriseLockState.UNSUPPORTED

    assert levels(log) == [logging.WARNING, logging.DEBUG]
    assert log.call_args.args[-1] == path


def test_warning_records_never_grow_past_their_limit(tmpdir):
    """A full record of warned locks starts over instead of growing."""
    path = os.path.join(str(tmpdir), ".lock")
    lock = FileLock(path)
    with (
        mock.patch.object(flock, "MAX_WARNED_LOCKS", 2),
        mock.patch.object(flock, "BUSY_LOCKS", {"a", "b"}),
        mock.patch.object(flock, "UNLOCKABLE_LOCKS", {"a", "b"}),
    ):
        lock.report_busy(1)
        assert {path} == flock.BUSY_LOCKS

        lock.report_unlockable()
        assert {path} == flock.UNLOCKABLE_LOCKS


@pytest.mark.parametrize("raised", [KeyboardInterrupt, SystemExit])
def test_an_interrupted_acquire_leaves_the_lock_free(tmpdir, raised):
    """Ctrl+C while waiting for the lock leaves nothing taken or open."""
    path = os.path.join(str(tmpdir), ".lock")
    lock = FileLock(path)
    fd = hold_elsewhere(path)

    # Note the lock file acquire() opens
    opened = []
    open_file = lock.open_file

    def spy():
        opened.append(open_file())
        return opened[-1]

    try:
        with (
            mock.patch.object(lock, "open_file", side_effect=spy),
            mock.patch("time.sleep", side_effect=raised),
            pytest.raises(raised),
        ):
            lock.acquire(5)

    finally:
        let_go(fd)

    # Nothing is counted as held, and the lock file we opened was closed
    assert lock.depth == 0
    assert lock.owner is None
    assert lock.fd is None
    with pytest.raises(OSError):
        os.fstat(opened[0])

    # Another thread can take it straight away
    taken = []

    def take():
        with lock.hold(0) as state:
            taken.append(state)

    thread = threading.Thread(target=take)
    thread.start()
    thread.join()
    assert taken == [True]
