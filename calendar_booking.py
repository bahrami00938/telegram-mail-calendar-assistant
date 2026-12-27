import re
from datetime import datetime, timezone
from uuid import uuid4
from googleapiclient.errors import HttpError

from calendar_check import connect_to_calendar

def booking_result(event, already_created):
    """برگرداندن لینک تقویم، لینک Meet و وضعیت ساخت آن."""

    conference = event.get("conferenceData", {})
    meet_link = event.get("hangoutLink", "")

    # اگر لینک در hangoutLink نبود، ورودی ویدئویی را بررسی می‌کنیم.
    if not meet_link:
        for entry in conference.get("entryPoints", []):
            if entry.get("entryPointType") == "video":
                meet_link = entry.get("uri", "")
                break

    meet_status = (
        conference.get("createRequest", {})
        .get("status", {})
        .get("statusCode", "")
    )

    return {
        "already_created": already_created,
        "event_id": event["id"],
        "calendar_link": event.get("htmlLink", ""),
        "meet_link": meet_link,
        "meet_status": meet_status,
    }

def find_existing_event(service, event_id):
    """بررسی اینکه همین پیش‌نویس قبلاً ثبت شده است یا خیر."""
    try:
        return service.events().get(
            calendarId="primary",
            eventId=event_id,
        ).execute(num_retries=2)

    except HttpError as error:
        if error.resp.status == 404:
            return None

        # خطاهای مجوز یا شبکه نباید «رویداد وجود ندارد» تلقی شوند.
        raise


def validate_existing_event(event, meeting):
    """اطمینان از اینکه شناسه به همان جلسه مربوط است."""
    if event.get("status") == "cancelled":
        raise RuntimeError(
            "این رویداد قبلاً لغو شده است؛ "
            "پیش‌نویس جدیدی آماده شود."
        )

    attendees = {
        item.get("email", "").casefold()
        for item in event.get("attendees", [])
    }

    if (
        event.get("summary", "") != meeting["title"]
        or meeting["attendee_email"].casefold() not in attendees
    ):
        raise RuntimeError(
            "شناسهٔ رویداد با مشخصات پیش‌نویس مطابقت ندارد."
        )

    try:
        existing_start = datetime.fromisoformat(
            event["start"]["dateTime"].replace("Z", "+00:00")
        )
        existing_end = datetime.fromisoformat(
            event["end"]["dateTime"].replace("Z", "+00:00")
        )
    except (KeyError, ValueError) as error:
        raise RuntimeError(
            "زمان رویداد موجود قابل تطبیق نیست."
        ) from error

    requested_start = datetime.fromisoformat(
        meeting["start"].replace("Z", "+00:00")
    )
    requested_end = datetime.fromisoformat(
        meeting["end"].replace("Z", "+00:00")
    )

    if (
        existing_start != requested_start
        or existing_end != requested_end
    ):
        raise RuntimeError(
            "زمان رویداد موجود با پیش‌نویس مطابقت ندارد."
        )


def create_confirmed_meeting(meeting: dict) -> dict:
    """
    ثبت جلسه پس از کلیک کاربر روی دکمهٔ تأیید تلگرام.

    این تابع نباید به فهرست ابزارهای قابل اجرای مدل اضافه شود.
    """

    # ---------- بررسی اطلاعات پیش‌نویس ----------

    required_fields = [
        "event_id",
        "title",
        "start",
        "end",
        "attendee_email",
    ]

    for field in required_fields:
        value = meeting.get(field)

        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                f"فیلد ضروری پیش‌نویس نامعتبر است: {field}"
            )

    # نسخهٔ مستقل برای جلوگیری از تغییر اطلاعات ورودی
    meeting = {
        **meeting,
        "title": meeting["title"].strip(),
        "attendee_email": meeting["attendee_email"].strip(),
    }

    event_id = meeting["event_id"]

    # این شناسه در prepare_meeting با uuid4().hex ساخته می‌شود.
    if not re.fullmatch(r"[0-9a-f]{32}", event_id):
        raise ValueError("شناسهٔ پیش‌نویس معتبر نیست.")

    if not re.fullmatch(
        r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+",
        meeting["attendee_email"],
    ):
        raise ValueError("ساختار ایمیل مخاطب معتبر نیست.")

    description = meeting.get("description", "")

    if not isinstance(description, str):
        raise ValueError("توضیحات جلسه باید متن باشد.")

    # ---------- بررسی زمان‌ها ----------

    start = datetime.fromisoformat(
        meeting["start"].replace("Z", "+00:00")
    )
    end = datetime.fromisoformat(
        meeting["end"].replace("Z", "+00:00")
    )

    if start.utcoffset() is None or end.utcoffset() is None:
        raise ValueError(
            "زمان شروع و پایان باید اختلاف ساعت UTC داشته باشند."
        )

    if end <= start:
        raise ValueError(
            "زمان پایان باید بعد از زمان شروع باشد."
        )

    service = connect_to_calendar()

    # ---------- جلوگیری از ساخت دوبارهٔ همان جلسه ----------

    existing = find_existing_event(service, event_id)

    if existing is not None:
        validate_existing_event(existing, meeting)

        return booking_result(
            existing,
            already_created=True,
        )

    if start <= datetime.now(timezone.utc):
        raise ValueError(
            "زمان شروع جلسه گذشته است؛ "
            "پیش‌نویس جدیدی آماده شود."
        )

    # ---------- بررسی مجدد تداخل تقویم ----------

    availability = service.freebusy().query(
        body={
            "timeMin": start.isoformat(),
            "timeMax": end.isoformat(),
            "items": [{"id": "primary"}],
        }
    ).execute(num_retries=2)

    calendar = availability.get("calendars", {}).get("primary")

    if calendar is None:
        raise RuntimeError(
            "اطلاعات زمان‌های مشغول تقویم دریافت نشد."
        )

    if calendar.get("errors"):
        raise RuntimeError(
            "سرویس گوگل نتوانست وضعیت تقویم را بررسی کند."
        )

    busy_intervals = calendar.get("busy")

    if not isinstance(busy_intervals, list):
        raise RuntimeError(
            "پاسخ بررسی تقویم ناقص است."
        )

    if busy_intervals:
        raise RuntimeError(
            "این بازه دیگر آزاد نیست؛ "
            "زمان دیگری برای جلسه انتخاب شود."
        )

    # ---------- ساخت رویداد از همان پیش‌نویس تأییدشده ----------

       # اطلاعات جلسه همراه با درخواست ساخت Google Meet
    body = {
        "id": event_id,
        "summary": meeting["title"],
        "description": description.strip(),
        "start": {
            "dateTime": start.isoformat(),
        },
        "end": {
            "dateTime": end.isoformat(),
        },
        "attendees": [
            {
                "email": meeting["attendee_email"],
            }
        ],
        "conferenceData": {
            "createRequest": {
                "requestId": uuid4().hex,
                "conferenceSolutionKey": {
                    "type": "hangoutsMeet",
                },
            }
        },
    }

    # ---------- ثبت جلسه و درخواست ارسال دعوت‌نامه ----------
    
    # ثبت جلسه، درخواست ساخت Meet و ارسال دعوت‌نامه
    try:
        event = (
            service.events()
            .insert(
                calendarId="primary",
                body=body,
                conferenceDataVersion=1,
                sendUpdates="all",
            )
            .execute(num_retries=0)
        )        
    except HttpError as error:
        if error.resp.status != 409:
            raise

        # ممکن است همین شناسه قبلاً در گوگل ثبت شده باشد.
        existing = find_existing_event(service, event_id)

        if existing is None:
            raise RuntimeError(
                "شناسهٔ رویداد تکراری گزارش شد، "
                "اما رویداد قابل بازیابی نیست."
            ) from error

        validate_existing_event(existing, meeting)

        return booking_result(
            existing,
            already_created=True,
        )

    return booking_result(
        event,
        already_created=False,
    )