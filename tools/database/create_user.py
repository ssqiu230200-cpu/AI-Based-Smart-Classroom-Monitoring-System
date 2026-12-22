# ============================================================
# SMART CLASSROOM - add an account (and optionally a class) from the command line
#
#   python tools\database\create_user.py --name "Ms Sarah Lee" --email sarah@school.edu --password secret123
#   python tools\database\create_user.py --name "Dr Omar" --email omar@school.edu --password secret123 --admin
#   python tools\database\create_user.py --email sarah@school.edu --class-code CSC584 --class-name "Artificial Intelligence" --room "Lab 2"
#
# The first form adds a teacher, --admin adds a head of department (Administrator),
# the last form adds a class to an existing teacher.
# ============================================================

import argparse
import os
import sys

# Lets this script find config.py and web/ in the project folder
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from database import db


def main():
    parser = argparse.ArgumentParser(description="Add a teacher / head of department, or a class.")
    parser.add_argument("--name", help="full name (for a new account)")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", help="at least 8 characters (for a new account)")
    parser.add_argument("--admin", action="store_true", help="head of department (Administrator)")
    parser.add_argument("--class-code", help="add a class, e.g. CSC584")
    parser.add_argument("--class-name", help="e.g. Artificial Intelligence")
    parser.add_argument("--room", default="")
    args = parser.parse_args()

    db.init_db()
    user = db.get_user_by_email(args.email)
    if args.name or args.password:
        if user:
            sys.exit(f"An account with {args.email} already exists.")
        if not args.name or not args.password or len(args.password) < 8:
            sys.exit("A new account needs --name and --password (at least 8 characters).")
        role = "Administrator" if args.admin else "Teacher"
        db.create_user(args.name, args.email, args.password, role)
        user = db.get_user_by_email(args.email)
        print(f"Added {role}: {args.name} ({args.email})")

    if args.class_code:
        if not user:
            sys.exit(f"No account with {args.email}. Create the teacher first.")
        if not args.class_name:
            sys.exit("Please also give --class-name.")
        db.create_class(user["id"], args.class_code, args.class_name, args.room)
        print(f"Added class {args.class_code} · {args.class_name} for {user['name']}")


if __name__ == "__main__":
    main()
