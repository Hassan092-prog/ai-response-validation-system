"""Manage who can sign in (invite-only).

Run inside the container, e.g.:
  docker exec -it ai-validation python -m backend.manage_users add you@example.com --name "Your Name" --password
  docker exec -it ai-validation python -m backend.manage_users list

Passwords are typed at a hidden prompt, never passed on the command line.
"""
import argparse
import getpass
import re
import sys

from backend.api import database, models, security

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _prompt_password() -> str:
    for _ in range(3):
        pw = getpass.getpass("New password (12+ characters): ")
        if len(pw) < security.MIN_PASSWORD_LENGTH:
            print(f"Too short: use at least {security.MIN_PASSWORD_LENGTH} characters.")
            continue
        if getpass.getpass("Repeat password: ") != pw:
            print("The passwords don't match.")
            continue
        return pw
    sys.exit("No password set.")


def _get(db, email: str) -> models.User:
    user = db.query(models.User).filter(models.User.email == security.normalize_email(email)).first()
    if user is None:
        sys.exit(f"No invited user with email {email}.")
    return user


def cmd_add(db, args):
    email = security.normalize_email(args.email)
    if not _EMAIL_RE.match(email):
        sys.exit("That doesn't look like an email address.")
    if db.query(models.User).filter(models.User.email == email).first():
        sys.exit(f"{email} is already invited.")
    user = models.User(email=email, name=args.name, is_active=True)
    if args.password:
        user.password_hash = security.hash_password(_prompt_password())
    db.add(user)
    db.commit()
    how = "password or Google" if args.password else "Google (no password set)"
    print(f"Invited {email}. They can sign in with {how}.")


def cmd_set_password(db, args):
    user = _get(db, args.email)
    user.password_hash = security.hash_password(_prompt_password())
    user.failed_logins = 0
    user.locked_until = None
    db.commit()
    n = security.revoke_user_sessions(db, user)
    print(f"Password updated for {user.email}. Signed out {n} existing session(s).")


def cmd_remove_password(db, args):
    user = _get(db, args.email)
    user.password_hash = None
    db.commit()
    print(f"{user.email} can now sign in with Google only.")


def cmd_set_active(db, args, active: bool):
    user = _get(db, args.email)
    user.is_active = active
    db.commit()
    if not active:
        security.revoke_user_sessions(db, user)
    print(f"{user.email} is now {'enabled' if active else 'disabled and signed out'}.")


def cmd_remove(db, args):
    user = _get(db, args.email)
    security.revoke_user_sessions(db, user)
    db.delete(user)
    db.commit()
    print(f"Removed {user.email} from the invite list.")


def cmd_signout(db, args):
    user = _get(db, args.email)
    print(f"Signed out {security.revoke_user_sessions(db, user)} session(s) for {user.email}.")


def cmd_list(db, args):
    users = db.query(models.User).order_by(models.User.email).all()
    if not users:
        print("No invited users yet.")
        return
    print(f"{'EMAIL':40} {'NAME':22} {'ACTIVE':6} {'PASSWORD':8} {'GOOGLE':6} LAST SIGN-IN")
    for u in users:
        last = u.last_login_at.strftime("%Y-%m-%d %H:%M") if u.last_login_at else "-"
        print(f"{u.email:40} {(u.name or '-')[:22]:22} {'yes' if u.is_active else 'no':6} "
              f"{'yes' if u.password_hash else 'no':8} {'linked' if u.google_sub else '-':6} {last}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m backend.manage_users", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("add", help="invite someone")
    p.add_argument("email")
    p.add_argument("--name")
    p.add_argument("--password", action="store_true", help="also set a password (prompted)")
    for name, help_text in [("set-password", "set or reset a password (prompted)"),
                            ("remove-password", "Google sign-in only"),
                            ("disable", "block sign-in and end sessions"),
                            ("enable", "allow sign-in again"),
                            ("remove", "delete from the invite list"),
                            ("signout", "end all of their sessions")]:
        sub.add_parser(name, help=help_text).add_argument("email")
    sub.add_parser("list", help="show invited users")
    args = parser.parse_args(argv)

    models.Base.metadata.create_all(bind=database.engine)
    db = database.SessionLocal()
    try:
        {
            "add": cmd_add,
            "set-password": cmd_set_password,
            "remove-password": cmd_remove_password,
            "disable": lambda d, a: cmd_set_active(d, a, False),
            "enable": lambda d, a: cmd_set_active(d, a, True),
            "remove": cmd_remove,
            "signout": cmd_signout,
            "list": cmd_list,
        }[args.command](db, args)
    finally:
        db.close()


if __name__ == "__main__":
    main()
