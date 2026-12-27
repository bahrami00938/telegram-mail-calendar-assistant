from datetime import datetime, timezone
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


# مسیر پوشهٔ پروژه و فایل توکن حساب گوگل
BASE_DIR = Path(__file__).resolve().parent
TOKEN_FILE = BASE_DIR / "token.json"

# مجوزهای موردنیاز برای قابلیت تقویم
CALENDAR_SCOPES = [
    "https://www.googleapis.com/auth/calendar.events.owned",
    "https://www.googleapis.com/auth/calendar.events.freebusy",
]


def connect_to_calendar():
    """بارگیری مجوز حساب و ساخت کلاینت Google Calendar."""

    # بررسی وجود فایل توکن
    if not TOKEN_FILE.exists():
        raise FileNotFoundError(
            "token.json پیدا نشد؛ ابتدا Gmail.py را اجرا کن."
        )

    # خواندن مجوزهای ذخیره‌شدهٔ حساب گوگل
    credentials = Credentials.from_authorized_user_file(
        str(TOKEN_FILE)
    )

    # بررسی وجود دسترسی‌های تقویم در توکن
    if not credentials.has_scopes(CALENDAR_SCOPES):
        raise RuntimeError(
            "مجوزهای تقویم در توکن وجود ندارند؛ "
            "ورود گوگل باید با SCOPES جدید تکرار شود."
        )

    # تمدید اعتبار در صورت انقضا
    if not credentials.valid:
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())

            # ذخیرهٔ اعتبار تازه برای اجراهای بعدی
            TOKEN_FILE.write_text(
                credentials.to_json(),
                encoding="utf-8",
            )
        else:
            raise RuntimeError(
                "اعتبار گوگل معتبر نیست؛ دوباره وارد حساب شو."
            )

    # ساخت کلاینت تقویم با همان حساب صاحب توکن
    return build(
        "calendar",
        "v3",
        credentials=credentials,
        static_discovery=True,
    )


def main():
    """آزمایش اتصال و نمایش حداکثر پنج رویداد جاری یا آینده."""

    try:
        service = connect_to_calendar()

        # دریافت رویدادها از تقویم اصلی حساب
        result = service.events().list(
            calendarId="primary",
            timeMin=datetime.now(timezone.utc).isoformat(),
            maxResults=5,
            singleEvents=True,
            orderBy="startTime",
            timeZone="Asia/Tehran",
        ).execute(num_retries=2)

        print("اتصال به Google Calendar موفق بود ✅")
        print(
            f"منطقهٔ زمانی خروجی: "
            f"{result.get('timeZone', '')}"
        )

        events = result.get("items", [])

        # نبود رویداد به معنی ناموفق‌بودن اتصال نیست
        if not events:
            print("رویداد جاری یا آینده‌ای پیدا نشد.")
            return

        # نمایش مشخصات رویدادها
        for index, event in enumerate(events, start=1):
            start = event.get("start", {})
            end = event.get("end", {})

            # رویداد زمان‌دار دارای dateTime است؛
            # رویداد تمام‌روز دارای date است.
            start_time = start.get(
                "dateTime",
                start.get("date", ""),
            )
            end_time = end.get(
                "dateTime",
                end.get("date", ""),
            )

            print("-" * 50)
            print(f"رویداد {index}")
            print(
                f"عنوان: "
                f"{event.get('summary', '(بدون عنوان)')}"
            )
            print(f"شروع: {start_time}")
            print(f"پایان: {end_time}")

    except HttpError as error:
        print(f"Calendar API error: {error}")

    except Exception as error:
        print(f"{type(error).__name__}: {error}")


if __name__ == "__main__":
    main()