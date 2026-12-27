from pathlib import Path
from html import unescape

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


BASE_DIR = Path(__file__).resolve().parent
CREDENTIALS_FILE = BASE_DIR / "credentials.json"
TOKEN_FILE = BASE_DIR / "token.json"

# This program only reads emails.
SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar.events.owned",
    "https://www.googleapis.com/auth/calendar.events.freebusy",
]


def connect_to_gmail():
    credentials = None

    if TOKEN_FILE.exists():
        credentials = Credentials.from_authorized_user_file(
            str(TOKEN_FILE), SCOPES
        )

    if not credentials or not credentials.valid:
        if (
            credentials
            and credentials.expired
            and credentials.refresh_token
        ):
            credentials.refresh(Request())
        else:
            if not CREDENTIALS_FILE.exists():
                raise FileNotFoundError(
                    "Place credentials.json next to main.py."
                )

            flow = InstalledAppFlow.from_client_secrets_file(
                str(CREDENTIALS_FILE), SCOPES
            )
            credentials = flow.run_local_server(port=0)

        TOKEN_FILE.write_text(
            credentials.to_json(),
            encoding="utf-8",
        )

    return build("gmail", "v1", credentials=credentials)


def show_latest_emails(service, count=10):
    result = service.users().messages().list(
        userId="me",
        labelIds=["INBOX"],
        maxResults=count,
    ).execute()

    messages = result.get("messages", [])

    if not messages:
        print("No messages found in your inbox.")
        return

    for index, item in enumerate(messages, start=1):
        message = service.users().messages().get(
            userId="me",
            id=item["id"],
            format="metadata",
            metadataHeaders=["From", "Subject", "Date"],
        ).execute()

        headers = {
            header["name"].lower(): header["value"]
            for header in message.get("payload", {}).get("headers", [])
        }

        unread = "UNREAD" in message.get("labelIds", [])

        print("=" * 65)
        print(f"Email {index} | {'Unread' if unread else 'Read'}")
        print(f"From: {headers.get('from', '(Unknown)')}")
        print(f"Subject: {headers.get('subject', '(No subject)')}")
        print(f"Date: {headers.get('date', '')}")
        print(f"Preview: {unescape(message.get('snippet', ''))}")
        print(
            "Link: https://mail.google.com/mail/u/0/#inbox/"
            + message["id"]
        )
        print()


def main():
    try:
        service = connect_to_gmail()
        show_latest_emails(service, count=10)
    except FileNotFoundError as error:
        print(error)
    except HttpError as error:
        print(f"Gmail API error: {error}")
    except Exception as error:
        print(f"Connection failed: {error}")


if __name__ == "__main__":
    main()