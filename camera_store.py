from contextlib import contextmanager
import fcntl
import json
import os
import secrets
import stat
import sys
from urllib.parse import urlsplit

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


def read_cameras(directory):
    try:
        fd = os.open(FILENAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    except FileNotFoundError:
        return []
    with os.fdopen(fd, encoding="utf-8") as file:
        private_mode(file.fileno(), stat.S_ISREG, 0o600)
        data = json.load(file)
    if isinstance(data, dict):
        version = data.get("version", 1)
        if type(version) is not int or version != 1:
            raise ValueError("Unsupported camera file version")
        data = data.get("cameras")
    if not isinstance(data, list) or not all(isinstance(record, dict) for record in data):
        raise ValueError("Invalid camera list")
    ids = set()
    for index, record in enumerate(data):
        camera_id = record.get("id") or f"legacy-{index}"
        if not isinstance(camera_id, str):
            if type(camera_id) not in (int, float) or not abs(camera_id) < 2**53 or int(camera_id) != camera_id:
                raise ValueError("Invalid camera ID")
            camera_id = str(int(camera_id))
        if camera_id in ids:
            raise ValueError("Duplicate camera ID")
        ids.add(camera_id)
        record["id"] = camera_id
    return data


def apply(cameras, operations):
    for change in operations:
        action, camera_id = change["op"], change["id"]
        record = next((record for record in cameras if record["id"] == camera_id), None)
        if action == "add":
            if record is None:
                cameras.append(change["record"])
        elif action == "remove":
            if record is not None:
                cameras.remove(record)
        elif action == "update":
            if record is None:
                raise ValueError("Camera was removed")
            fields = change["fields"]
            if record.get("brand") == "custom" and {"user", "password"} & fields.keys() and "url" not in fields:
                address = urlsplit(record.get("url", ""))
                record["url"] = address._replace(netloc=address.netloc.rsplit("@", 1)[-1]).geturl()
            record.update(fields)
        elif action == "move":
            anchor = next((record for record in cameras if record["id"] == change["anchor"]), None)
            if record is not None and anchor is not None and record is not anchor:
                cameras.remove(record)
                cameras.insert(cameras.index(anchor) + int(change["after"]), record)
        else:
            raise ValueError("Unknown camera edit")


@contextmanager
def locked(directory, filename):
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    lock = os.open(filename, flags, 0o600, dir_fd=directory)
    try:
        private_mode(lock, stat.S_ISREG, 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield
    finally:
        os.close(lock)


def edit(directory, operations):
    with locked(directory, ".cameras.lock"):
        cameras = read_cameras(directory)
        apply(cameras, operations)
        content = json.dumps({"version": 1, "cameras": cameras}, indent=2, allow_nan=False)
        save(directory, (content + "\n").encode())


def save(directory, content, filename=FILENAME):
    name = "." + filename + "-" + secrets.token_hex(16)
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "wb") as file:
            private_mode(file.fileno(), stat.S_ISREG, 0o600)
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, filename, src_dir_fd=directory, dst_dir_fd=directory)
    finally:
        try:
            os.unlink(name, dir_fd=directory)
        except FileNotFoundError:
            pass


def edit_settings(directory, job):
    filename = "config.json"
    with locked(directory, ".settings.lock"):
        original = None
        try:
            fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        except FileNotFoundError:
            data = {}
        else:
            with os.fdopen(fd, "rb") as file:
                private_mode(file.fileno(), stat.S_ISREG, 0o600)
                original = file.read()
            data = json.loads(original)
            if not isinstance(data, dict):
                raise ValueError("Invalid settings")
        changed = False
        for operation in job:
            action = operation["op"]
            if action == "create":
                if original is not None:
                    continue
                data = operation["value"]
            elif action == "replace":
                if original is not None:
                    save(directory, original, filename + ".bak")
                data = operation["value"]
            elif action == "set":
                target = data
                path = operation["key"].split(".")
                for key in path[:-1]:
                    if not isinstance(target.get(key), dict):
                        target[key] = {}
                    target = target[key]
                target[path[-1]] = operation["value"]
            else:
                raise ValueError("Unknown settings edit")
            changed = True
        if changed:
            content = json.dumps(data, indent=2, allow_nan=False)
            save(directory, (content + "\n").encode(), filename)


def main(action, path):
    try:
        if action in ("edit", "settings"):
            os.makedirs(path, mode=0o700, exist_ok=True)
        directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if action != "settings":
                private_mode(directory, stat.S_ISDIR, 0o700)
            elif os.fstat(directory).st_uid != os.geteuid():
                raise PermissionError("Unexpected settings directory owner")
            if action == "edit":
                edit(directory, json.loads(sys.stdin.buffer.readline()))
            elif action == "settings":
                edit_settings(directory, json.loads(sys.stdin.buffer.readline()))
            elif action == "secure":
                lock_existing(directory)
            else:
                return 1
        finally:
            os.close(directory)
    except (OSError, ValueError, TypeError, KeyError):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
