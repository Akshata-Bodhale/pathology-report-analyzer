"""
send_reminders.py   (NEW in v3, OPTIONAL)
-------------------------------------------------------------------------
Emails a "time for a new blood test?" reminder to every user who is due.

WHY A SEPARATE SCRIPT (viva talking point):
    A Streamlit app only runs while someone has it open. It cannot wake up
    at 9 am and send emails. So reminders are sent by this small script,
    which your computer's scheduler runs once a day:
        Windows : Task Scheduler  -> run  python send_reminders.py  daily
        Mac/Linux: cron           -> 0 9 * * *  python send_reminders.py

WHO GETS AN EMAIL
    Active users whose last report is older than THEIR OWN reminder setting
    (My Profile page) and who have not already been emailed in that period.
    Users who switched reminders off, or who never uploaded a report, are
    skipped.

PRIVACY
    The email contains NO health values -- only "it has been N days". Health
    data never travels by email.

USAGE
    python send_reminders.py --dry-run     # just print who WOULD get an email
    python send_reminders.py               # really send

SETTINGS (.env):  SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM
    For Gmail: SMTP_HOST=smtp.gmail.com, SMTP_PORT=587 and use an "App
    Password" (Google Account -> Security -> 2-Step Verification -> App
    passwords), NOT your normal password.
-------------------------------------------------------------------------
"""

import argparse
import os
import smtplib
from datetime import datetime
from email.message import EmailMessage

from dotenv import load_dotenv

import db

load_dotenv()


def build_email(user: dict, sender: str) -> EmailMessage:
    """Plain, health-data-free reminder email."""
    days = max((datetime.now() - user["last_upload"]).days, 0)
    msg = EmailMessage()
    msg["Subject"] = "Reminder: time for a new blood test report?"
    msg["From"] = sender
    msg["To"] = user["email"]
    msg.set_content(
        f"Hello {user['full_name']},\n\n"
        f"Your last report in Pathology Report Analysis was uploaded {days} days ago, "
        f"and your reminder is set to every {user['reminder_days']} days.\n\n"
        "If you have had a new blood test, log in and upload it to keep your trends "
        "up to date. If you are unsure when to re-test, please ask your doctor.\n\n"
        "You can change or switch off these reminders on the My Profile page.\n\n"
        "This is an automatic message from Pathology Report Analysis. It is not medical advice."
    )
    return msg


def main():
    parser = argparse.ArgumentParser(description="Send re-test reminder emails.")
    parser.add_argument("--dry-run", action="store_true",
                        help="print who would be emailed, but send nothing")
    args = parser.parse_args()

    try:
        due = db.get_users_due_for_reminder()
    except db.DatabaseError as exc:
        print(f"Database problem: {exc}")
        print("Did you run migration_v3.sql (or the new schema.sql)?")
        return

    if not due:
        print("No reminders are due today.")
        return

    print(f"{len(due)} user(s) due for a reminder:")
    for u in due:
        print(f"  - {u['full_name']} <{u['email']}>  (last report {u['last_upload']:%Y-%m-%d}, "
              f"every {u['reminder_days']} days)")

    if args.dry_run:
        print("\n--dry-run: nothing was sent.")
        return

    host = os.getenv("SMTP_HOST")
    port = int(os.getenv("SMTP_PORT", "587"))
    username = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASSWORD")
    sender = os.getenv("SMTP_FROM") or username
    if not host or not sender:
        print("\nEmail is not configured. Add SMTP_HOST, SMTP_PORT, SMTP_USER, "
              "SMTP_PASSWORD and SMTP_FROM to your .env file.")
        return

    sent = failed = 0
    try:
        with smtplib.SMTP(host, port, timeout=30) as server:
            if os.getenv("SMTP_STARTTLS", "1") == "1":
                server.starttls()
            if username and password:
                server.login(username, password)

            for u in due:
                try:
                    server.send_message(build_email(u, sender))
                    # only mark as sent AFTER the server accepted it
                    db.mark_reminder_sent(u["user_id"])
                    db.log_activity(u["user_id"], "reminder_email", "re-test reminder sent")
                    sent += 1
                except Exception as exc:            # one bad address must not stop the rest
                    failed += 1
                    print(f"  ! could not email {u['email']}: {exc}")
    except Exception as exc:
        print(f"\nCould not connect to the email server: {exc}")
        return

    print(f"\nDone. Sent: {sent}, failed: {failed}.")


if __name__ == "__main__":
    main()