"""Account management from the command line (there is no web sign-up on purpose).

  python manage.py create-user alice --role admin     create an account (asks for a password)
  python manage.py list-users                          show accounts
  python manage.py set-password alice                  change a password (ends all her sessions)
  python manage.py delete-user bob                     remove an account (and its sessions)

Roles: admin can import, sync, scrape, delete and use the AI writer; viewer can only look.
The password is typed at a hidden prompt, so it never appears in your shell history.
"""
import argparse
import getpass
import sys
from contextlib import closing

import config
from cs2pm import auth, db
from cs2pm.errors import AppError, ValidationError


def ask_password():
    first = getpass.getpass("Password (at least 10 characters): ")
    if first != getpass.getpass("Repeat password: "):
        raise ValidationError("The two passwords do not match.")
    return first


def run(argv=None, ask=ask_password, path=None):
    parser = argparse.ArgumentParser(prog="manage.py", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-user")
    create.add_argument("username")
    create.add_argument("--role", choices=auth.ROLES, default="viewer")
    sub.add_parser("list-users")
    sub.add_parser("set-password").add_argument("username")
    sub.add_parser("delete-user").add_argument("username")
    args = parser.parse_args(argv)

    with closing(db.connect(path or config.DB_PATH)) as conn:
        db.init_db(conn)
        try:
            if args.command == "create-user":
                auth.validate_username(args.username)
                auth.create_user(conn, args.username, ask(), args.role)
                print(f"Created {args.role} '{args.username.lower()}'.")
            elif args.command == "list-users":
                users = auth.list_users(conn)
                for u in users:
                    print(f"{u['username']:<20} {u['role']:<8} created {u['created_at'][:10]}")
                if not users:
                    print("No accounts yet. Create one with: python manage.py create-user NAME --role admin")
            elif args.command == "set-password":
                auth.set_password(conn, args.username, ask())
                print("Password changed. All sessions for that account were ended.")
            elif args.command == "delete-user":
                auth.delete_user(conn, args.username)
                print("User deleted.")
        except AppError as exc:
            print(f"Error: {exc.message}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(run())
