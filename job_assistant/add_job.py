from urllib.parse import urlparse
from .job_storage import initialize_database, save_job

def main():
    # آماده‌کردن دیتابیس
    initialize_database()

    # دریافت اطلاعات یک آگهی واقعی
    url = input("Job URL: ").strip()

    # بررسی اولیه ساختار لینک
    parsed_url = urlparse(url)

    if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
        print("Invalid URL. Enter a complete http/https URL.")
        return

    title = input("Job title: ").strip()
    company = input("Company: ").strip()

    if not title:
        print("Job title is required.")
        return

    print("Paste the job description.")
    print("Type END on a separate line to finish:")

    # متن آگهی ممکن است چند خط داشته باشد.
    lines = []

    while True:
        line = input()

        if line.strip() == "END":
            break

        lines.append(line)

    description = "\n".join(lines).strip()

    if not description:
        print("Job description is required.")
        return

    # حذف بخش # از لینک برای کاهش بعضی موارد تکراری
    clean_url = parsed_url._replace(fragment="").geturl()

    # نام سایت از روی دامنه لینک استخراج می‌شود.
    source = parsed_url.hostname.lower()

    created = save_job(
        source=source,
        url=clean_url,
        title=title,
        company=company,
        description=description,
    )

    if created:
        print("Job saved successfully.")
    else:
        print("This URL already exists. No duplicate was added.")


if __name__ == "__main__":
    main()