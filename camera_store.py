import os
import secrets
import stat
import sys

FILENAME = "cameras.json"


def private_mode(fd, kind, mode):
    info = os.fstat(fd)
    if not kind(info.st_mode) or info.st_uid != os.geteuid():
        raise PermissionError("Unexpected camera store owner or file type")
    if stat.S_IMODE(info.st_mode) != mode:
        os.fchmod(fd, mode)


def lock_existing(directory):
    try:
        fd = os.open(FILENAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    except FileNotFoundError:
        return
    try:
        private_mode(fd, stat.S_ISREG, 0o600)
    finally:
        os.close(fd)


def save(directory, content):
    name = ".cameras-" + secrets.token_hex(16)
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "wb") as file:
            private_mode(file.fileno(), stat.S_ISREG, 0o600)
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, FILENAME, src_dir_fd=directory, dst_dir_fd=directory)
    finally:
        try:
            os.unlink(name, dir_fd=directory)
        except FileNotFoundError:
            pass


def main(action, path):
    try:
        if action == "save":
            os.makedirs(path, mode=0o700, exist_ok=True)
        directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            private_mode(directory, stat.S_ISDIR, 0o700)
            lock_existing(directory)
            if action == "save":
                content = sys.stdin.buffer.readline()
                if not content.endswith(b"\n"):
                    return 1
                save(directory, content)
        finally:
            os.close(directory)
    except OSError:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
