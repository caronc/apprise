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

# A lock that lets one thread or process at a time work on something shared,
# such as a folder of saved data.
#
# - Threads in one process take turns through a re-entrant lock.
# - Separate processes take turns through a system lock on a lock file
#   (fcntl on Linux, macOS and other Unix systems; msvcrt on Windows).
#   The system releases it by itself when a process ends or crashes, so a
#   held lock is never left behind.
# - Every wait has a time limit, so nothing hangs.  The caller is told
#   whether the lock was taken and decides what to do when it was not.
#
# Usage:
#
#   lock = FileLock.get("/path/to/folder/.lock")
#   with lock.hold(timeout=10) as held:
#       if held:
#           ...  # Other threads and processes are held off

from collections.abc import Iterator
import contextlib
from enum import Enum
import errno
import logging
import os
import threading
import time
from typing import Optional
import weakref

try:
    # Linux, macOS and other Unix systems lock files with fcntl
    import fcntl

except ImportError:  # pragma: no cover
    # Windows has no fcntl; msvcrt is used there instead
    fcntl = None

try:
    # Windows locks files with msvcrt
    import msvcrt

except ImportError:
    # Only Windows has msvcrt
    msvcrt = None

from ..logger import logger

# Every lock this process is using, keyed by lock file path, so everything
# using the same file shares one lock.  Entries are weak references, so a
# lock nobody uses any more is freed instead of piling up in a
# long-running program.
FILE_LOCKS: "weakref.WeakValueDictionary[str, FileLock]" = (
    weakref.WeakValueDictionary()
)

# The locks (by path, or by id when they have none) that stayed busy and were
# warned about, until they are taken again
BUSY_LOCKS: "set[object]" = set()

# The lock files that could not be locked at all and were warned about
UNLOCKABLE_LOCKS: "set[str]" = set()

# The most entries each set above keeps.  A long-running program (such as
# Apprise API) can touch a lot of paths, so a full set is emptied rather
# than left to grow.  At worst, a warning shows up again.
MAX_WARNED_LOCKS = 1024

# Guards FILE_LOCKS.  It is re-entrant because something being cleaned up
# while this is held may need a lock of its own.
FILE_LOCKS_GUARD = threading.RLock()

# Every lock made in this process, including ones not in FILE_LOCKS (such as
# a memory store's lock, which has no file).  A forked child resets them all.
# It holds weak references, so it never keeps a lock alive.
ALL_LOCKS: "weakref.WeakSet[FileLock]" = weakref.WeakSet()


class AppriseLockState(str, Enum):
    """What the last attempt to take a FileLock got."""

    # Not taken yet, or let go since
    UNLOCKED = "unlocked"

    # Taken; other threads and processes are held off
    HELD = "held"

    # Another thread or process kept it past the time limit
    BUSY = "busy"

    # File locks don't work here (such as on some network shares, or a lock
    # file that can't be opened).  Only threads in this process take turns.
    UNSUPPORTED = "unsupported"


class FileLock:
    """Lets one thread or process at a time work on what a file guards.

    - Threads in this process take turns through a re-entrant lock.  The
      thread holding it may enter again without waiting on itself.
    - Other processes are held off with a system lock on the lock file.
      The system releases it by itself when the process ends or crashes.
    - Every wait has a time limit. ``state`` then tells what the attempt
      got, and the caller decides whether to carry on without the lock.
    - A lock that stays busy is logged as a warning once, then at debug
      level until it is taken again, so the log is not flooded.
    - A lock file that can't be locked at all (such as on a network share
      without file locks) is warned about once, then logged at debug.
    - The lock file stays in place between uses.  Removing it while
      another process waits on it would let two processes in at once, so
      only remove() takes it away, and only when nobody is using it.
    """

    # The first pause, in seconds, while another process holds the lock
    poll_min = 0.01

    # The longest pause, in seconds, between attempts
    poll_max = 0.25

    # How many times we'll find the lock file replaced before giving up.
    # remove() only takes away an idle one, so more than this means
    # something else keeps deleting it.
    max_swaps = 3

    def __init__(self, path: Optional[str] = None) -> None:
        """Prepare a lock for ``path``; None for threads only."""

        # The lock file.  Without one, only threads in this process take
        # turns, which is fine for anything other processes can't see.
        self.path = path

        # Lets threads in this process take turns.  It's re-entrant, so the
        # thread holding it can enter again (such as a nested call).
        self.thread_lock = threading.RLock()

        # How many times the holding thread has entered
        self.depth = 0

        # The open lock file while the system lock is held
        self.fd = None

        # What the last attempt got.  Only the thread holding the lock
        # should rely on it while the lock is in use.
        self.state = AppriseLockState.UNLOCKED

        # Whoever last matched its copy to what this lock guards while
        # holding it.  Cleared on the final release, since other processes
        # may change things from then on.
        self.synced = None

        # The thread holding the lock, so only it can let go.  A thread
        # that forks inside a block then can't release, in the child, a
        # lock another thread there has taken since.
        self.owner = None

        # Let a forked child find us to reset
        ALL_LOCKS.add(self)

    @staticmethod
    def get(path: str) -> "FileLock":
        """Return the lock this process uses for the lock file at ``path``.

        Everything in this process locking the same file shares one lock,
        so they take turns with each other as well as with other processes.
        """
        # The same file can be reached by more than one spelling
        path = os.path.abspath(path)

        with FILE_LOCKS_GUARD:
            # Create it the first time this file is locked
            lock = FILE_LOCKS.get(path)
            if lock is None:
                lock = FileLock(path)
                FILE_LOCKS[path] = lock

            return lock

    def acquire(self, timeout: float) -> bool:
        """Wait up to ``timeout`` seconds for the lock.

        - Returns True once this thread is in; call release() after, from
          the same thread.
          ``state`` then says whether other processes are held off
          (``HELD``), one of them kept the lock (``BUSY``), or file locks
          don't work here (``UNSUPPORTED``).
        - Returns False when another thread in this process kept it past
          the time limit.  Nothing is held, so do not call release().
        """
        # A negative wait is treated as no wait at all, and an endless (or
        # huge) one as the longest wait the system allows
        timeout = min(max(0.0, timeout), threading.TIMEOUT_MAX)

        # Note the start time, so the file lock only gets what time is left
        started = time.monotonic()

        # Wait our turn among the threads of this process
        if not self.thread_lock.acquire(timeout=timeout):
            self.report_busy(timeout)
            return False

        # Count this entry before taking the file lock, so a nested call
        # made meanwhile (such as a store saving itself while being cleaned
        # up) doesn't try to take it twice.
        self.depth += 1
        if self.depth == 1:
            # This thread holds it now
            self.owner = threading.get_ident()

            try:
                # Fresh attempt.  Without a lock file, only threads take
                # turns, so having the thread lock is all it takes.
                self.fd, self.state = (
                    # Hold off other processes with whatever time is left
                    self.lock_file(timeout - (time.monotonic() - started))
                    if self.path
                    else (None, AppriseLockState.HELD)
                )

            except BaseException:
                # Interrupted (such as by Ctrl+C) while waiting.  Undo our
                # entry, so the lock isn't left taken by nobody.
                self.depth = 0
                self.owner = None
                self.thread_lock.release()
                raise

            if self.state is AppriseLockState.BUSY:
                self.report_busy(timeout)

            else:
                # Not busy, so the next busy spell warns again
                BUSY_LOCKS.discard(self.path or id(self))

                if self.state is AppriseLockState.UNSUPPORTED:
                    # The lock file could not be locked at all
                    self.report_unlockable()

                elif self.path:
                    # Other processes are held off from here on
                    logger.trace(
                        "Lock taken after %.2fs: %s",
                        time.monotonic() - started,
                        self.path,
                    )

        return True

    @contextlib.contextmanager
    def hold(self, timeout: float) -> Iterator[bool]:
        """Hold the lock for a ``with`` block; wait up to ``timeout`` seconds.

        - Yields True while every other thread and process is held off.
        - Yields False when that could not be done.  The block still runs
          and decides what to do; the reason was logged already.
        """
        if not self.acquire(timeout):
            # Another thread kept it.  Our state belongs to that thread, so
            # it's left alone.
            yield False
            return

        try:
            # A real bool, since every state is a non-empty string and so
            # would always count as true in an ``if``
            yield self.state is AppriseLockState.HELD

        finally:
            self.release()

    def report_busy(self, timeout: float) -> None:
        """Log that someone else kept the lock for all of ``timeout`` seconds.

        - A warning the first time, then debug until the lock is taken again.
        - A try that did not wait at all is only logged at debug level.
        """
        key = self.path or id(self)
        quiet = timeout <= 0 or key in BUSY_LOCKS
        if timeout > 0:
            if len(BUSY_LOCKS) >= MAX_WARNED_LOCKS:
                # Start over rather than grow without end
                BUSY_LOCKS.clear()

            # Warned about until it is taken again
            BUSY_LOCKS.add(key)

        logger.log(
            logging.DEBUG if quiet else logging.WARNING,
            "Lock stayed busy for %.1fs: %s",
            timeout,
            self.path or "memory",
        )

    def report_unlockable(self) -> None:
        """Log that other processes can't be held off through our file.

        - Such as a network share without file locks, or a lock file that
          can't be opened.  The exact reason was logged at debug level.
        - A warning the first time for each lock file, then debug, since
          it will not change while the program runs.
        """
        quiet = self.path in UNLOCKABLE_LOCKS
        if len(UNLOCKABLE_LOCKS) >= MAX_WARNED_LOCKS:
            # Start over rather than grow without end
            UNLOCKABLE_LOCKS.clear()

        # Warned about from here on
        UNLOCKABLE_LOCKS.add(self.path)

        logger.log(
            logging.DEBUG if quiet else logging.WARNING,
            "File locks can't be used, so other processes are not held "
            "off: %s",
            self.path,
        )

    def release(self) -> None:
        """Let go of one entry; the last one frees the lock for others.

        - A call from a thread that doesn't hold the lock does nothing.
        - So after a fork, a block entered in the parent can end without
          releasing what a thread in the child has taken since.
        """
        if self.depth == 0 or self.owner != threading.get_ident():
            # Nothing of ours is held.  This happens when a thread forks
            # while holding the lock: the child's copy was reset, but the
            # thread still leaves its block, perhaps while another thread
            # in the child has taken the lock since.
            return

        # Count this exit
        self.depth -= 1
        if self.depth == 0:
            # Others may change what we guard from here on
            self.synced = None

            # No thread holds it any more
            self.owner = None

            if self.state is AppriseLockState.HELD:
                # Let go.  A BUSY or UNSUPPORTED state is kept, so the next
                # caller can tell how the last attempt went.
                self.state = AppriseLockState.UNLOCKED

            if self.fd is not None:
                # Release the system lock so other processes can take it
                fd, self.fd = self.fd, None
                self.unlock(fd)
                logger.trace("Lock released: %s", self.path)

        # Let the next thread in this process take its turn
        self.thread_lock.release()

    def lock_file(
        self, timeout: float
    ) -> tuple[Optional[int], AppriseLockState]:
        """Take the system lock on our lock file; return it open and our state.

        - ``(fd, HELD)`` once taken.  Keep the file open until release.
        - ``(None, BUSY)`` when another process kept it past ``timeout``.
        - ``(None, UNSUPPORTED)`` when it can't be locked at all.  The reason
          is logged at debug level.
        """
        if fcntl is None and msvcrt is None:
            # This system offers no file locks; threads still take turns
            logger.debug("File locks are not supported here: %s", self.path)
            return None, AppriseLockState.UNSUPPORTED

        # Stop waiting at this time
        deadline = time.monotonic() + max(0.0, timeout)

        # Start with a short pause and let it grow while we wait
        delay = self.poll_min

        # Times the lock file was found replaced after we locked it
        swaps = 0

        # Open the lock file, creating it when it is missing
        fd = self.open_file()
        try:
            while fd is not None:
                try:
                    # Try to take the system lock without blocking
                    locked = self.try_lock(fd)

                except OSError as e:
                    # Such as a network share that does not support file
                    # locks
                    logger.debug("Could not lock %s: %s", self.path, str(e))
                    return None, AppriseLockState.UNSUPPORTED

                if locked:
                    if self.is_current(fd):
                        # We hold the same file every other process opens.
                        # It's the caller's to close from here on.
                        held, fd = fd, None
                        return held, AppriseLockState.HELD

                    # remove() deleted the file while we waited on it, so it
                    # no longer protects anything.  Let it go and lock the
                    # new one.  Forget it before closing it, so it's never
                    # closed twice.
                    old, fd = fd, None
                    self.unlock(old)
                    logger.trace(
                        "Lock file was replaced; locking the new one: %s",
                        self.path,
                    )
                    swaps += 1
                    if swaps > self.max_swaps:
                        logger.debug(
                            "Lock file keeps being replaced: %s", self.path
                        )
                        return None, AppriseLockState.UNSUPPORTED

                    # Open (and create) the replacement
                    fd = self.open_file()
                    continue

                # Another process holds it; stop once our time runs out
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    # acquire() reports it
                    return None, AppriseLockState.BUSY

                if delay == self.poll_min:
                    # The first time we find it taken
                    logger.trace(
                        "Lock held by another process; waiting up to "
                        "%.2fs: %s",
                        remaining,
                        self.path,
                    )

                # Pause before trying again, never past the deadline
                time.sleep(min(delay, remaining))
                delay = min(delay * 2, self.poll_max)

            # The lock file could not be opened; the reason was logged
            return None, AppriseLockState.UNSUPPORTED

        finally:
            if fd is not None:
                # We're not keeping it, even if interrupted (such as by
                # Ctrl+C) while waiting; close it
                self.unlock(fd)

    def open_file(self) -> Optional[int]:
        """Open the lock file, creating it (and its folder) when missing."""

        # Never follow a link; the lock file must be a plain file of ours
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)

        try:
            # Readable and writable by this user only
            return os.open(self.path, flags, 0o600)

        except FileNotFoundError:
            # Its folder was removed (such as by a cleanup); we recreate it
            # below
            pass

        except OSError as e:
            # Such as a read-only folder, or a link in place of the file
            logger.debug("Could not open %s: %s", self.path, str(e))
            return None

        try:
            # Recreate the folder, readable by this user and group only
            os.makedirs(os.path.dirname(self.path), mode=0o770, exist_ok=True)
            logger.debug("Recreated the folder of lock file: %s", self.path)
            return os.open(self.path, flags, 0o600)

        except OSError as e:
            # The folder could not be put back
            logger.debug("Could not open %s: %s", self.path, str(e))
            return None

    @staticmethod
    def try_lock(fd: int) -> bool:
        """Try once to take the system lock; False when another holds it.

        Any other failure is raised, since it means locking does not work.
        """
        try:
            if fcntl is not None:
                # An exclusive lock that fails at once when already taken
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

            elif msvcrt is not None:
                # Windows locks a byte range from the current position, so
                # always lock the first byte
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

        except OSError as e:
            if e.errno in (
                errno.EACCES,
                errno.EAGAIN,
                errno.EWOULDBLOCK,
                errno.EDEADLK,
            ):
                # Another thread or process holds it
                return False

            # Anything else means file locks do not work here
            raise

        return True

    @staticmethod
    def unlock(fd: int) -> None:
        """Release any system lock on ``fd`` and close it; never raises."""

        with contextlib.suppress(OSError):
            if fcntl is not None:
                # Release the lock (a no-op if it was never taken)
                fcntl.flock(fd, fcntl.LOCK_UN)

            elif msvcrt is not None:
                # Release the first byte locked by try_lock()
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

        with contextlib.suppress(OSError):
            # Closing the file frees the lock too, in case the step above
            # failed
            os.close(fd)

    def is_current(self, fd: int) -> bool:
        """Return whether the locked file is still the one at our path.

        remove() may take an idle lock file away.  A process already
        waiting on the old file then locks one nobody else will open, so it
        must notice and lock the new file instead.
        """
        try:
            # Compare the file we hold with the file at our path
            held = os.fstat(fd)
            current = os.stat(self.path)

        except FileNotFoundError:
            # Removed and not created again yet
            return False

        except OSError as e:
            # We can't tell, so it can't be trusted to hold everyone off
            logger.debug("Could not check lock file %s: %s", self.path, str(e))
            return False

        return (held.st_dev, held.st_ino) == (current.st_dev, current.st_ino)

    def remove(self) -> bool:
        """Remove the lock file when no thread or process is using it.

        Used to tidy up once what the lock guarded is gone.  Returns True
        when the file is gone afterwards.
        """
        # Don't wait; if the lock is in use, it's still needed
        if not self.thread_lock.acquire(blocking=False):
            return False

        try:
            if self.depth:
                # This same thread is inside the lock right now
                return False

            try:
                # Open without creating it, and never through a link
                fd = os.open(
                    self.path, os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
                )

            except FileNotFoundError:
                # Already gone
                return True

            except OSError:
                # Such as a link in place of the file; leave it be
                return False

            try:
                if not (self.try_lock(fd) and self.is_current(fd)):
                    # Another process holds it, or it was just replaced
                    logger.trace(
                        "Lock file in use; left in place: %s", self.path
                    )
                    return False

                if fcntl is None:
                    # Windows can't delete an open file, so close it first.
                    # If another process opens it in between, the delete
                    # below just fails and the file stays.
                    self.unlock(fd)
                    fd = None

                # Elsewhere, delete it while it's still locked.  Anyone
                # waiting on it will notice and lock the new one instead.
                os.unlink(self.path)
                logger.debug("Removed idle lock file: %s", self.path)
                return True

            except OSError as e:
                # It could not be locked or removed; leave it in place
                logger.debug(
                    "Could not remove lock file %s: %s", self.path, str(e)
                )
                return False

            finally:
                if fd is not None:
                    # Release and close it
                    self.unlock(fd)

        finally:
            # Let other threads use this lock again
            self.thread_lock.release()


def reset_file_locks() -> None:
    """Forget the locks a forked child copied from its parent.

    - The child is a new process.  It holds none of its parent's locks, and
      a thread that held one in the parent does not exist in the child, so
      every lock starts over with nothing held.
    - Each lock is reset where it is, since stores keep hold of theirs.
      New ones would leave a store waiting on a lock nobody will release.
    - Every lock is reset, including ones made without ``get()``.
    """
    global ALL_LOCKS, FILE_LOCKS, FILE_LOCKS_GUARD

    locks = list(ALL_LOCKS)
    for lock in locks:
        if lock.fd is not None:
            # Only close our copy.  Releasing it would also release the
            # parent's lock, since both share the same open file.
            with contextlib.suppress(OSError):
                os.close(lock.fd)

        # Start over with nothing held
        lock.thread_lock = threading.RLock()
        lock.depth = 0
        lock.fd = None
        lock.state = AppriseLockState.UNLOCKED
        lock.synced = None
        lock.owner = None

    # The same locks in fresh sets and a fresh guard, in case another thread
    # was using them when we forked
    ALL_LOCKS = weakref.WeakSet(locks)
    FILE_LOCKS = weakref.WeakValueDictionary(list(FILE_LOCKS.items()))
    FILE_LOCKS_GUARD = threading.RLock()


if hasattr(os, "register_at_fork"):  # pragma: no branch
    # Windows has no fork(), so there is nothing to reset there
    os.register_at_fork(after_in_child=reset_file_locks)
