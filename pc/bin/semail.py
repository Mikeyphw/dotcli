#!/usr/bin/env python3

import os
import smtplib
import argparse
import tarfile
import tempfile
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication

# --- Constants ---
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587
SENDER_EMAIL = "maykell.pw@gmail.com"
RECIPIENT_EMAIL = "maykell.pw@gmail.com"

# --- CLI Arguments ---
parser = argparse.ArgumentParser(description="Send an email via Gmail with optional subject, body, and multiple attachments.")
parser.add_argument('-s', '--subject', help='Email subject (optional)', default="(No Subject)")
parser.add_argument('-b', '--body', help='Email body text (optional)', default="(No Body)")
parser.add_argument('-a', '--attachment', action='append', help='Path to file to attach (can be used multiple times)')
parser.add_argument('-d', '--directory', action='append', help='Path to folder to compress and attach (can be used multiple times)')
args = parser.parse_args()

# --- Get Password from Environment ---
EMAIL_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")
if not EMAIL_PASSWORD:
    raise EnvironmentError("❌ Environment variable GMAIL_APP_PASSWORD not set.")

# --- Compose Email ---
msg = MIMEMultipart()
msg['From'] = SENDER_EMAIL
msg['To'] = RECIPIENT_EMAIL
msg['Subject'] = args.subject
msg.attach(MIMEText(args.body, 'plain'))

# --- Track Temporary Files for Cleanup ---
temp_files = []

# --- Attach Files ---
if args.attachment:
    for file_path in args.attachment:
        try:
            with open(file_path, 'rb') as f:
                part = MIMEApplication(f.read(), Name=os.path.basename(file_path))
                part['Content-Disposition'] = f'attachment; filename="{os.path.basename(file_path)}"'
                msg.attach(part)
            print(f"📎 Attached file: {file_path}")
        except Exception as e:
            raise FileNotFoundError(f"❌ Failed to attach file '{file_path}': {e}")

# --- Compress and Attach Folders ---
if args.directory:
    for folder_path in args.directory:
        if not os.path.isdir(folder_path):
            raise NotADirectoryError(f"❌ '{folder_path}' is not a valid directory.")
        try:
            archive_name = os.path.join(
                tempfile.gettempdir(),
                os.path.basename(folder_path.rstrip('/')) + '.tar.gz'
            )
            with tarfile.open(archive_name, "w:gz") as tar:
                tar.add(folder_path, arcname=os.path.basename(folder_path))
            with open(archive_name, 'rb') as f:
                part = MIMEApplication(f.read(), Name=os.path.basename(archive_name))
                part['Content-Disposition'] = f'attachment; filename="{os.path.basename(archive_name)}"'
                msg.attach(part)
            temp_files.append(archive_name)
            print(f"📦 Compressed and attached folder: {folder_path} → {archive_name}")
        except Exception as e:
            raise RuntimeError(f"❌ Failed to compress and attach folder '{folder_path}': {e}")

# --- Send Email ---
try:
    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(SENDER_EMAIL, EMAIL_PASSWORD)
        server.send_message(msg)
    print("✅ Email sent successfully.")
except Exception as e:
    print(f"❌ Failed to send email: {e}")

# --- Cleanup Temporary Files ---
for temp_file in temp_files:
    try:
        os.remove(temp_file)
        print(f"🧹 Deleted temporary file: {temp_file}")
    except Exception as e:
        print(f"⚠️ Failed to delete temp file '{temp_file}': {e}")
