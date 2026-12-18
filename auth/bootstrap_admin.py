"""Create the first administrator account.

There is no public registration and no default password. Run on the server, after `alembic upgrade head`:

    python -m auth.bootstrap_admin --email ops.lead@example.com --name "Ops Lead"

The password is read with a hidden prompt (asked twice). For unattended setup, put it in the
environment variable AUTOINFRA_BOOTSTRAP_PASSWORD for that one command instead of on the command line,
so it does not end up in the shell history or the process list.

By default the command refuses to run once an active administrator exists; further accounts are
created by an administrator on the Users page (or POST /admin/users). `--allow-additional` lifts that,
for an operator with shell and database access who needs to recover a locked-out installation.
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Create the first AutoInfra administrator.")
    ap.add_argument("--email", required=True)
    ap.add_argument("--name", required=True, help="Full name")
    ap.add_argument("--allow-additional", action="store_true",
                    help="Create an administrator even if one already exists (recovery).")
    args = ap.parse_args(argv)

    from auth import service
    from auth.security import PasswordPolicyError, validate_password

    if service.any_admin_exists() and not args.allow_additional:
        print("An active administrator already exists. Ask them to create your account, "
              "or re-run with --allow-additional if you are recovering access.", file=sys.stderr)
        return 2

    password = os.environ.get("AUTOINFRA_BOOTSTRAP_PASSWORD")
    if password is None:
        if not sys.stdin.isatty():
            print("No terminal for the password prompt: set AUTOINFRA_BOOTSTRAP_PASSWORD for this command.", file=sys.stderr)
            return 2
        password = getpass.getpass("New administrator password: ")
        if getpass.getpass("Repeat the password: ") != password:
            print("The passwords do not match.", file=sys.stderr)
            return 2
    try:
        validate_password(password, args.email, args.name)
        user = service.create_user(args.name, args.email, password, "ADMIN")
    except (PasswordPolicyError, service.UserError) as exc:
        print(f"Not created: {exc}", file=sys.stderr)
        return 1
    print(f"Administrator created: {user.email} ({user.user_id}). Sign in at /login.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
