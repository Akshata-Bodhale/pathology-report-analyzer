"""
create_admin.py
-------------------------------------------------------------------------
Run this ONCE from the command line to create your first admin account:

        python create_admin.py

WHY A SEPARATE SCRIPT (viva talking point):
    The public "Register" form must NEVER be able to create an admin --
    otherwise anyone on the internet could make themselves one. Admin
    accounts can only be created by someone who already has access to the
    server and the database (you), which is how real systems are
    bootstrapped.

    * If the email does not exist yet -> a new admin account is created.
    * If the email already exists     -> that user is promoted to admin.
-------------------------------------------------------------------------
"""

import getpass

import auth
import db


def main():
    print("=== Create / promote an admin account ===")

    if not db.test_connection():
        print("\n❌ Could not connect to MySQL. Check your .env file "
              "(DB_HOST / DB_USER / DB_PASSWORD / DB_NAME) and that MySQL is running.")
        return

    email = input("Admin email: ").strip().lower()
    if not email:
        print("Email is required.")
        return

    try:
        existing = db.get_user_by_email(email)
    except db.DatabaseError as exc:
        print(f"\n❌ Database error: {exc}")
        print("Did you run migration_admin.sql (or the new schema.sql) first?")
        return

    # ---- Case 1: user already exists -> just promote them ---------------
    if existing:
        db.set_user_role(existing["user_id"], "admin")
        db.set_user_active(existing["user_id"], True)
        db.log_activity(existing["user_id"], "admin_set_role", f"{email} -> admin (create_admin.py)")
        print(f"\n✅ Existing user {email} is now an admin.")
        return

    # ---- Case 2: brand new admin ------------------------------------------
    full_name = input("Full name: ").strip()
    password = getpass.getpass("Password (hidden): ")
    confirm = getpass.getpass("Confirm password: ")

    if not full_name or not password:
        print("Name and password are required.")
        return
    if password != confirm:
        print("Passwords do not match.")
        return
    if len(password) < 6:
        print("Password must be at least 6 characters.")
        return

    try:
        new_id = db.register_user(full_name, email, auth.hash_password(password))
        db.set_user_role(new_id, "admin")
        db.log_activity(new_id, "register", "admin created via create_admin.py")
        print(f"\n✅ Admin account created for {email}. You can now log in.")
    except db.DatabaseError as exc:
        print(f"\n❌ Could not create admin: {exc}")


if __name__ == "__main__":
    main()
