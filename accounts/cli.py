"""Command-line administration: `python -m accounts.cli create-admin`.

There is deliberately NO HTTP route that creates an administrator. The password is read from the terminal (never from an
argument or the environment), is checked against the normal password policy, and is stored only as an Argon2id hash.
"""
from __future__ import annotations

import argparse
import getpass
import sys

from . import configure
from .errors import AccountError


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m accounts.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-admin", help="create an administrator account")
    c.add_argument("--email", required=True)
    sub.add_parser("migrate", help="apply pending account-database migrations (backs up first) and print the version")
    args = p.parse_args(argv)
    acc = configure()
    if args.cmd == "migrate":
        from .db import current_version
        print(f"accounts database at {acc.cfg.db_path} is at schema version {current_version(acc.cfg.db_path)}")
        return 0
    pw = getpass.getpass("Password: ")
    if pw != getpass.getpass("Repeat password: "):
        print("Passwords do not match.", file=sys.stderr)
        return 1
    try:
        user = acc.create_admin(args.email, pw)
    except AccountError as e:
        print(f"Could not create the account: {e.detail}", file=sys.stderr)
        return 1
    print(f"Administrator created: {user['email']} (id {user['id']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
