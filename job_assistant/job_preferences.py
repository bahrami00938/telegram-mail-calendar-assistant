# عنوان‌های شغلی موردنظر
JOB_TITLES = [
    "AI Engineer",
    "AI Software Engineer",
    "Python Developer",
    "LLM Engineer",
    "مهندس هوش مصنوعی",
    "کارشناس هوش مصنوعی",
    "متخصص هوش مصنوعی",
    "توسعه‌دهنده پایتون",
]

# مهارت‌ها برای مقایسه با متن آگهی
# این فهرست را مطابق رزومه واقعی خودت اصلاح کن.
SKILLS = [
    "Python",
    "FastAPI",
    "SQL",
    "LLM",
    "RAG",
    "MCP",
    "Git",
    "Docker",
]

# شیوه‌های همکاری موردنظر
WORK_MODES = [
    "remote",
    "hybrid",
    "دورکاری",
    "هیبرید",
    "ترکیبی",
]

# اولین سایت مورد بررسی
JOB_SITES = [
    "https://jobvision.ir",
]

# در نسخه اولیه، ارسال رزومه نیازمند تأیید در تلگرام است.
REQUIRE_APPROVAL = True

# مسیر رزومه روی کامپیوتر
# فایل رزومه را با همین نام در پوشه پروژه قرار بده.
RESUME_PATH = "resume.pdf"


# این قسمت فقط هنگام اجرای مستقیم همین فایل اجرا می‌شود.
if __name__ == "__main__":
    from pathlib import Path

    # مسیر رزومه نسبت به پوشه همین فایل محاسبه می‌شود.
    project_dir = Path(__file__).resolve().parent
    resume_file = project_dir / RESUME_PATH

    print("Job preferences loaded successfully.")
    print("Job titles:", ", ".join(JOB_TITLES))
    print("Work modes:", ", ".join(WORK_MODES))
    print("Resume found:", resume_file.is_file())