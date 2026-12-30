"""Manage Pagely AI user accounts from the server's command line – the recovery path when someone is locked out.

    PAGELY_NEW_PASSWORD='…' python scripts/manage_users.py create asha --role admin     # or omit the variable to be prompted
    python scripts/manage_users.py list
    python scripts/manage_users.py set-role ravi editor
    python scripts/manage_users.py disable ravi            # / enable
    python scripts/manage_users.py reset-password asha     # also clears a lockout
    python scripts/manage_users.py mfa-enroll asha [--code 123456]   # prints the key; with --code it also confirms
    python scripts/manage_users.py mfa-disable asha        # lost phone: removes the second factor
    python scripts/manage_users.py audit --limit 50

Needs access to the data directory (PAGELY_DATA_DIR) – that access is the root of trust. Every action is written to the audit log as "cli:<os user>".
Passwords are read from PAGELY_NEW_PASSWORD or prompted; never pass them as command-line arguments (they would show in `ps` and shell history)."""
import argparse
import getpass
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pagely import auth, db  # noqa: E402
from pagely.config import settings  # noqa: E402


def password(prompt_twice: bool = True) -> str:
    pw = os.getenv("PAGELY_NEW_PASSWORD")
    if pw:
        return pw
    pw = getpass.getpass("Password: ")
    if prompt_twice and pw != getpass.getpass("Password again: "):
        sys.exit("ERROR: the passwords differ.")
    return pw


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create"); c.add_argument("username"); c.add_argument("--role", default="viewer", choices=auth.ROLES)
    sub.add_parser("list")
    r = sub.add_parser("set-role"); r.add_argument("username"); r.add_argument("role", choices=auth.ROLES)
    for name in ("disable", "enable", "reset-password", "mfa-disable"):
        sub.add_parser(name).add_argument("username")
    m = sub.add_parser("mfa-enroll"); m.add_argument("username"); m.add_argument("--code")
    a = sub.add_parser("audit"); a.add_argument("--limit", type=int, default=30)
    args = ap.parse_args()
    db.init_db()
    who = f"cli:{getpass.getuser()}"
    try:
        if args.cmd == "create":
            u = auth.create_user(args.username, password(), args.role, actor=who)
            print(f"Created {u['username']} ({u['role']}). They should turn on MFA under My account.")
        elif args.cmd == "list":
            for u in auth.list_users():
                last = time.strftime("%Y-%m-%d %H:%M", time.localtime(u["last_login"])) if u["last_login"] else "never"
                print(f"{u['username']:<20} {u['role']:<8} MFA {'on ' if u['mfa'] else 'off'} {'DISABLED ' if u['disabled'] else ''}{'LOCKED ' if u['locked'] else ''}last sign-in {last}")
        elif args.cmd == "set-role":
            auth.set_role(args.username, args.role, actor=who); print("Role updated.")
        elif args.cmd in ("disable", "enable"):
            auth.set_disabled(args.username, args.cmd == "disable", actor=who); print(f"Account {args.cmd}d.")
        elif args.cmd == "reset-password":
            auth.reset_password(args.username, password(), actor=who); print("Password reset; any lockout cleared.")
        elif args.cmd == "mfa-enroll":
            secret = args.code and auth.pending_mfa_secret(args.username) or auth.enroll_mfa(args.username, actor=who)
            info = auth.mfa_setup_info(args.username, secret, settings().assistant_name)
            if args.code:
                if not auth.confirm_mfa(args.username, args.code, actor=who):
                    print("ERROR: that code did not match."); return 2
                print("MFA is now on for", args.username)
            else:
                print("Key:", info["secret"]); print("URI:", info["uri"]); print("Now confirm with: mfa-enroll", args.username, "--code <6 digits>")
        elif args.cmd == "mfa-disable":
            auth.disable_mfa(args.username, actor=who); print("MFA removed.")
        elif args.cmd == "audit":
            for e in reversed(auth.list_audit(args.limit)):
                print(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(e['ts']))}  {e['actor']:<16} {e['action']:<18} {e['detail']}")
    except auth.AuthError as e:
        print("ERROR:", e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
