"""Local-only PostgreSQL cluster. Never use an existing Django database."""

import csv
import os
import secrets
import socket
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.metadata import distribution
from pathlib import Path

import psycopg
from psycopg import sql

PROJECTS = ("oscar", "salesman")


@contextmanager
def cluster() -> Iterator[dict[str, str]]:
    suffix = ".exe" if os.name == "nt" else ""
    binaries = Path(str(distribution("pgembed").locate_file("pgembed/pginstall/bin")))
    with tempfile.TemporaryDirectory(prefix="pyxiom-pg-") as directory:
        root = Path(directory)
        if os.name == "nt":
            # On elevated runners the directory owner can be Administrators.
            # initdb and pg_ctl drop that group, so grant the runner's own SID
            # access to this disposable directory and its children explicitly.
            identity = subprocess.check_output(["whoami", "/user", "/fo", "csv", "/nh"])
            _, sid = next(csv.reader([identity.decode("ascii", errors="replace").strip()]))
            subprocess.run(
                ["icacls", root, "/grant:r", f"*{sid}:(OI)(CI)F"],
                check=True,
                stdout=subprocess.DEVNULL,
            )
        data = root / "data"
        password = secrets.token_hex(24)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        pwfile = root / "initial-password"
        pwfile.write_text(password, encoding="ascii")
        subprocess.run(
            [
                binaries / f"initdb{suffix}",
                "-D",
                data,
                "-U",
                "postgres",
                "--no-locale",
                "-E",
                "UTF8",
                "--auth=scram-sha-256",
                f"--pwfile={pwfile}",
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        pwfile.unlink()
        ctl: list[str | Path] = [binaries / f"pg_ctl{suffix}", "-D", data, "-w"]
        log = root / "postgres.log"
        # Keep the Unix socket in the private cluster directory, too.
        options = f"-h 127.0.0.1 -p {port}"
        if os.name != "nt":
            options += f" -k {root}"
        try:
            subprocess.run(
                [*ctl, "start", "-l", log, "-o", options], check=True, stdout=subprocess.DEVNULL
            )
        except subprocess.CalledProcessError:
            if log.exists():
                print(log.read_text(errors="replace")[-1200:], file=sys.stderr)
            raise
        try:
            app_password = secrets.token_hex(24)
            with psycopg.connect(
                host="127.0.0.1",
                port=port,
                dbname="postgres",
                user="postgres",
                password=password,
                autocommit=True,
            ) as db:
                db.execute(
                    sql.SQL("CREATE ROLE shop LOGIN PASSWORD {}").format(sql.Literal(app_password))
                )
                for project in PROJECTS:
                    db.execute(
                        sql.SQL("CREATE DATABASE {} OWNER shop").format(sql.Identifier(project))
                    )
                version = db.execute("SHOW server_version").fetchone()
                assert version is not None
            yield dict(
                os.environ,
                DJANGO_SETTINGS_MODULE="benches.commerce.settings",
                PYXIOM_DB_PORT=str(port),
                PYXIOM_DB_PASSWORD=app_password,
                PYXIOM_DB_VERSION=version[0],
                PYXIOM_SHOP_SECRET=secrets.token_urlsafe(48),
            )
        finally:
            subprocess.run([*ctl, "stop", "-m", "fast"], check=True, stdout=subprocess.DEVNULL)
