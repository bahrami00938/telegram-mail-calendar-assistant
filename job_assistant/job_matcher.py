import re

from .job_preferences import JOB_TITLES, SKILLS, WORK_MODES
from .job_storage import initialize_database, list_jobs


def normalize(text: str) -> str:
    """یکسان‌کردن حروف و فاصله‌ها برای مقایسه متن."""
    text = text.casefold()
    text = text.replace("ي", "ی").replace("ك", "ک")
    text = text.replace("\u200c", " ")
    return re.sub(r"\s+", " ", text).strip()


def contains_phrase(text: str, phrase: str) -> bool:
    """جست‌وجوی عبارت با مرز کلمه برای کاهش تطبیق اشتباه."""
    phrase = normalize(phrase)

    if not phrase:
        return False

    pattern = r"(?<!\w)" + re.escape(phrase) + r"(?!\w)"
    return re.search(pattern, text) is not None


def analyze_job(job: dict) -> dict:
    """بررسی کلمات موجود در عنوان و توضیحات آگهی."""
    title = normalize(job["title"])
    description = normalize(job["description"])
    print("Description:", job["description"])
    full_text = f"{title} {description}"

    matched_titles = [
        item for item in JOB_TITLES
        if contains_phrase(title, item)
    ]

    matched_skills = [
        item for item in SKILLS
        if contains_phrase(full_text, item)
    ]

    matched_work_modes = [
        item for item in WORK_MODES
        if contains_phrase(full_text, item)
    ]

    return {
        "matched_titles": matched_titles,
        "matched_skills": matched_skills,
        "matched_work_modes": matched_work_modes,
    }


def main():
    initialize_database()
    jobs = list_jobs()

    if not jobs:
        print("No jobs found. Add a job first.")
        return

    for job in jobs:
        result = analyze_job(job)

        print("\n" + "-" * 50)
        print("Title:", job["title"])
        print("Company:", job["company"])
        print("URL:", job["url"])

        print(
            "Matching titles:",
            ", ".join(result["matched_titles"]) or "Not found",
        )

        print(
            "Skills mentioned:",
            ", ".join(result["matched_skills"]) or "Not found",
        )

        print(
            "Work mode keywords:",
            ", ".join(result["matched_work_modes"]) or "Not found",
        )


if __name__ == "__main__":
    main()