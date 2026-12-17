import base64
import os
import requests
from email.mime.text import MIMEText
from flask import current_app


def send_outgoing(event, payload):
    url = current_app.config["OUTGOING_WEBHOOK_URL"]
    if not url:
        return
    secret = current_app.config["WEBHOOK_SECRET"]
    requests.post(url, json={"event": event, "data": payload}, headers={"X-LeadFlow-Signature": secret}, timeout=8).raise_for_status()


def send_gmail(recipient, subject, body):
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    scopes = ["https://www.googleapis.com/auth/gmail.send"]
    token = current_app.config["GOOGLE_TOKEN_FILE"]
    creds = Credentials.from_authorized_user_file(token, scopes) if os.path.exists(token) else None
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(current_app.config["GOOGLE_CLIENT_SECRETS"], scopes)
            creds = flow.run_local_server(port=0)
        with open(token, "w", encoding="utf-8") as f:
            f.write(creds.to_json())
    msg = MIMEText(body)
    msg["to"], msg["subject"] = recipient, subject
    result = build("gmail", "v1", credentials=creds).users().messages().send(userId="me", body={"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}).execute()
    return result.get("id")
