"""Account and data upkeep from the command line (there is no web sign-up on purpose).

  python manage.py create-user alice --role admin     create an account (asks for a password)
  python manage.py list-users                          show accounts
  python manage.py set-password alice                  change a password (ends all her sessions)
  python manage.py delete-user bob                     remove an account (and its sessions)

Data upkeep:
  python manage.py list-duplicate-teams                teams whose names differ only by capitalisation
  python manage.py merge-teams KEEP DROP               fold DROP into KEEP (maps and roster changes move over)
  python manage.py backup                              copy the database to instance/backups/
  python manage.py convert-csv IN OUT --played-on COL --map-name COL --team-a COL --team-b COL \\
                               --score-a COL --score-b COL [--match-id COL] [--event COL] [--date-format FMT]
                                                       reshape another dataset (one row per map) for import

Roles: admin can import, sync, scrape, delete and use the AI writer; viewer can only look.
The password is typed at a hidden prompt, so it never appears in your shell history.
"""
import argparse
import getpass
import sys
from contextlib import closing

import pandas as pd

import config
from cs2pm import auth, db, importers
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
    sub.add_parser("list-duplicate-teams")
    merge = sub.add_parser("merge-teams")
    merge.add_argument("keep")
    merge.add_argument("drop")
    sub.add_parser("backup")
    conv = sub.add_parser("convert-csv")
    conv.add_argument("source")
    conv.add_argument("target")
    for flag in ("played-on", "map-name", "team-a", "team-b", "score-a", "score-b", "match-id", "event"):
        conv.add_argument(f"--{flag}")
    conv.add_argument("--date-format", help="for example %%d/%%m/%%Y; omit to let pandas guess")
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
            elif args.command == "list-duplicate-teams":
                groups = db.find_name_duplicates(conn)
                for names in groups:
                    print(" | ".join(names))
                print("No duplicate team names." if not groups else
                      "Fix with: python manage.py merge-teams KEEP DROP")
            elif args.command == "merge-teams":
                kept, dropped = db.merge_teams(conn, args.keep, args.drop)
                print(f"Merged '{dropped}' into '{kept}'.")
            elif args.command == "backup":
                print(f"Backup written to {db.backup_database(path or config.DB_PATH, config.INSTANCE_DIR / 'backups')}")
            elif args.command == "convert-csv":
                names = ("match_id", "played_on", "map_name", "team_a", "team_b", "score_a", "score_b", "event")
                columns = {n: getattr(args, n) for n in names}
                try:
                    source = pd.read_csv(args.source, dtype=str, keep_default_na=False)
                except (OSError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
                    raise ValidationError(f"Could not read {args.source}: {exc}") from exc
                converted, dropped = importers.convert_map_csv(source, columns, args.date_format)
                converted.to_csv(args.target, index=False)
                print(f"Wrote {len(converted)} rows to {args.target}; dropped {dropped} with a missing value or unreadable date.")
                print("Now import it on the Data page (Map results).")
        except AppError as exc:
            print(f"Error: {exc.message}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(run())
