import base64
from pathlib import Path
from email.message import EmailMessage

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


BASE_DIR = Path(__file__).resolve().parent
CREDENTIALS_FILE = BASE_DIR / "credentials.json"
TOKEN_FILE = BASE_DIR / "token.json"

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
]


def connect_to_gmail():
    credentials = None

    if TOKEN_FILE.exists():
        credentials = Credentials.from_authorized_user_file(
            str(TOKEN_FILE)
        )

        # Request authorization again if sending was not granted.
        if not credentials.has_scopes(SCOPES):
            credentials = None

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
                    "Place credentials.json next to send.py."
                )

            flow = InstalledAppFlow.from_client_secrets_file(
                str(CREDENTIALS_FILE),
                SCOPES,
            )
            credentials = flow.run_local_server(port=0)

        TOKEN_FILE.write_text(
            credentials.to_json(),
            encoding="utf-8",
        )

    return build("gmail", "v1", credentials=credentials)


def send_email(service, recipient, subject, body):
    message = EmailMessage()
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)

    encoded_message = base64.urlsafe_b64encode(
        message.as_bytes()
    ).decode("ascii")

    result = service.users().messages().send(
        userId="me",
        body={"raw": encoded_message},
    ).execute()

    print(f"Email sent successfully. ID: {result['id']}")


def main():
    try:
        recipient = input("Recipient email: ").strip()
        subject = input("Subject: ").strip()

        if not recipient or not subject:
            print("Recipient and subject are required.")
            return

        print("Enter your message. Type END on a separate line to finish:")

        lines = []
        while True:
            line = input()
            if line == "END":
                break
            lines.append(line)

        body = "\n".join(lines)

        if not body.strip():
            print("Message cannot be empty.")
            return

        print("\n--- Email preview ---")
        print(f"To: {recipient}")
        print(f"Subject: {subject}")
        print(f"\n{body}")

        confirm = input("\nType SEND to send this email: ").strip()

        if confirm != "SEND":
            print("Sending cancelled.")
            return

        service = connect_to_gmail()
        send_email(service, recipient, subject, body)

    except HttpError as error:
        print(f"Gmail API error: {error}")
    except (KeyboardInterrupt, EOFError):
        print("\nSending cancelled.")
    except Exception as error:
        print(f"Error: {error}")


if __name__ == "__main__":
    main()