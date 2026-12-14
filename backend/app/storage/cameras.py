# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""One remembered RTSP profile; password ciphertext never leaves this module."""

import os
import stat
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from pydantic import SecretStr

from app.inference.area import IP_CAMERA_AREA, IP_DETECTOR_SIZE
from app.schemas_live import CameraProfile, CameraProfileWrite, LiveStart
from app.storage.database import Database
from app.storage.jobs import now


def valid_detector_size(size: int) -> bool:
    return 320 <= size <= 1920 and size % 32 == 0


def same_camera(old: str, new: str) -> bool:
    """Same scheme, host and port (default 554 for RTSP and 322 for RTSPS when unwritten)."""
    default = {"rtsp": 554, "rtsps": 322}
    try:
        a, b = urlsplit(old), urlsplit(new)  # a malformed bracket host raises here
        return (a.scheme == b.scheme and (a.hostname or "").lower() == (b.hostname or "").lower()
                and (a.port or default.get(a.scheme)) == (b.port or default.get(b.scheme)))
    except ValueError:
        return False


class CameraSecretError(ValueError):
    """Safe error message suitable for the local UI."""


class CameraStore:
    def __init__(self, database: Database, key_path: Path):
        self.database = database
        self.key_path = key_path

    def _cipher(self, create: bool = False) -> Fernet:
        if not self.key_path.exists():
            if not create:
                raise CameraSecretError(
                    "The local camera key is missing. Enter and save the camera password again."
                )
            self.key_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.key_path.parent.chmod(0o700)
            try:
                descriptor = os.open(
                    self.key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
                )
            except FileExistsError:
                pass
            else:
                with os.fdopen(descriptor, "wb") as file:
                    file.write(Fernet.generate_key())
                    file.flush()
                    os.fsync(file.fileno())
        # Never follow a replacement link or accept a key visible to other local users.
        information = self.key_path.lstat()
        if not stat.S_ISREG(information.st_mode) or information.st_uid != os.getuid():
            raise CameraSecretError("The local camera key is not a private regular file.")
        self.key_path.chmod(0o600)
        self.key_path.parent.chmod(0o700)
        try:
            return Fernet(self.key_path.read_bytes())
        except (ValueError, OSError) as exc:
            raise CameraSecretError("The local camera key could not be opened.") from exc

    def cipher(self, create: bool = False) -> Fernet:
        """The device's local secret key, shared with sensor-node pairing keys."""
        return self._cipher(create)

    def public(self) -> CameraProfile:
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT name,url,username,password_ciphertext,audio_enabled,updated_at "
                "FROM camera_profiles WHERE profile_id='default'"
            ).fetchone()
        if row is None:
            return CameraProfile()
        return CameraProfile(
            saved=True,
            name=row["name"],
            url=row["url"],
            username=row["username"],
            has_password=bool(row["password_ciphertext"]),
            audio_enabled=bool(row["audio_enabled"]),
            updated_at=row["updated_at"],
            area=self.area(),
            detector_size=self.detector_size(),
        )

    def area(self) -> tuple[float, float, float, float]:
        """The IP camera's detection area: the stored one, else the whole picture."""
        with self.database.connection() as connection:
            row = connection.execute("SELECT area FROM camera_areas WHERE profile_id='default'").fetchone()
        if row is not None:
            try:
                x0, y0, x1, y1 = (float(v) for v in str(row["area"]).split(","))
                if 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1:
                    return (x0, y0, x1, y1)
            except ValueError:
                pass
        return IP_CAMERA_AREA

    def set_area(self, area: tuple[float, float, float, float]) -> None:
        """Store an area chosen from the camera's real picture (the command at the end)."""
        x0, y0, x1, y1 = area
        if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
            raise ValueError("The detection area must lie inside the frame")
        with self.database.connection() as connection:
            connection.execute(
                "INSERT INTO camera_areas (profile_id, area) VALUES ('default', ?) "
                "ON CONFLICT(profile_id) DO UPDATE SET area=excluded.area",
                (",".join(f"{v:.4f}" for v in area),),
            )

    def detector_size(self) -> int:
        """The IP camera's detector input size: the stored one, else IP_DETECTOR_SIZE."""
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT detector_size FROM camera_areas WHERE profile_id='default'"
            ).fetchone()
        stored = row["detector_size"] if row is not None else None
        size = int(stored) if stored is not None else IP_DETECTOR_SIZE
        return size if valid_detector_size(size) else IP_DETECTOR_SIZE

    def set_detector_size(self, size: int) -> None:
        """Store the detector's input size for the IP camera (320 to 1920, a multiple of 32)."""
        if not valid_detector_size(size):
            raise ValueError("The detector size must be 320 to 1920 and a multiple of 32")
        with self.database.connection() as connection:
            connection.execute(
                "INSERT INTO camera_areas (profile_id, area, detector_size) VALUES ('default', ?, ?) "
                "ON CONFLICT(profile_id) DO UPDATE SET detector_size=excluded.detector_size",
                (",".join(f"{v:.4f}" for v in self.area()), size),
            )

    def save(self, request: CameraProfileWrite) -> CameraProfile:
        url = request.url.get_secret_value()
        username = request.username.get_secret_value() if request.username else ""
        with self.database.connection() as connection:
            previous = connection.execute(
                "SELECT url,username,password_ciphertext FROM camera_profiles WHERE profile_id='default'"
            ).fetchone()
            ciphertext: bytes | None = None
            raw = request.password.get_secret_value() if request.password is not None else ""
            if raw and not request.clear_password:
                ciphertext = self._cipher(create=True).encrypt(raw.encode())
            elif (not request.clear_password and previous and previous["username"] == username
                    and same_camera(previous["url"], url)):
                # An empty Password field keeps the saved one, also when only the path or
                # query changed (rig 2: /cam/realmonitor -> /video/live). A different
                # camera (scheme, host or port) or account never inherits it: the
                # password would be sent to whatever the new address points at.
                ciphertext = previous["password_ciphertext"]
            connection.execute(
                "INSERT OR REPLACE INTO camera_profiles VALUES ('default', ?, ?, ?, ?, ?, ?)",
                (request.name, url, username, ciphertext, int(request.audio_enabled), now()),
            )
        return self.public()

    def resolve(self, request: LiveStart) -> LiveStart:
        if not request.use_saved_credentials:
            return request
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT url,username,password_ciphertext FROM camera_profiles WHERE profile_id='default'"
            ).fetchone()
        username = request.username.get_secret_value() if request.username else ""
        if row is None or row["url"] != request.url.get_secret_value():
            raise CameraSecretError("No saved credentials match this camera address.")
        if username and username != row["username"]:
            raise CameraSecretError("The camera username differs from the saved profile.")
        password: SecretStr | None = None
        if row["password_ciphertext"]:
            try:
                password = SecretStr(self._cipher().decrypt(row["password_ciphertext"]).decode())
            except (InvalidToken, UnicodeDecodeError) as exc:
                raise CameraSecretError(
                    "The saved camera password could not be unlocked. Enter it again."
                ) from exc
        return request.model_copy(
            update={
                "username": SecretStr(row["username"]) if row["username"] else None,
                "password": password,
            }
        )

    def delete(self) -> None:
        with self.database.connection() as connection:
            connection.execute("DELETE FROM camera_profiles WHERE profile_id='default'")
            # TRUNCATE removes old encrypted pages from the WAL after a forgotten profile.
        with self.database.connection() as connection:
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def main(argv: list[str] | None = None) -> int:
    """The IP camera's detection area and detector size, from the command line:

        python -m app.storage.cameras show
        python -m app.storage.cameras area 0.10,0.10,0.90,0.85
        python -m app.storage.cameras size 1280

    The area is four shares of the whole frame: left, top, right, bottom. Start observing
    again (Stop, then Start observing on Live) for a new area or size to apply."""
    import argparse

    from app.inference.area import WHOLE

    parser = argparse.ArgumentParser(description="The IP camera's detection area and detector size.")
    parser.add_argument("command", choices=["show", "area", "size"])
    parser.add_argument("value", nargs="?", help="area: X0,Y0,X1,Y1 (or 'whole'); size: a number")
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[3] / "data")
    args = parser.parse_args(argv)
    store = CameraStore(Database(args.data / "falcon.sqlite3"), args.data / "private" / "camera.key")
    try:
        if args.command == "area":
            if args.value is None:
                parser.error("area needs X0,Y0,X1,Y1 or 'whole'")
            area = WHOLE if args.value == "whole" else tuple(float(v) for v in args.value.split(","))
            if len(area) != 4:
                parser.error("area needs four numbers: X0,Y0,X1,Y1")
            store.set_area(area)  # type: ignore[arg-type]
        elif args.command == "size":
            if args.value is None:
                parser.error("size needs a number")
            store.set_detector_size(int(args.value))
    except ValueError as exc:
        print(exc)
        return 1
    print(f"area {','.join(f'{v:.4f}' for v in store.area())}, detector size {store.detector_size()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
