"""CareerFlow dashboard. Run with Streamlit; opening the page never starts applications."""
import ast
import csv
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
SCRIPTS = ("collect_jobs.py", "read_jobs.py", "analyze_jobs.py")
STATUS = {
    "confirmed": ("Confirmed submission", "green"),
    "confirmed_by_user": ("Confirmed by you", "green"),
    "already_sent": ("Previously submitted", "blue"),
    "unconfirmed": ("Unverified", "amber"),
    "attempt_started": ("Pending verification", "amber"),
    "error": ("Action error", "red"),
    "not_submitted": ("No submission recorded", "gray"),
    "no_record": ("Not attempted", "gray"),
    "irrelevant": ("Not submitted · unrelated", "gray"),
    "analysis_only": ("Analysis only", "gray"),
}
DECISIONS = {"apply": "Relevant", "skip": "Not relevant", "review": "Needs review"}

# These helpers use only local files and standard-library operations.
# Project scripts are launched as child processes ONLY after Start Agent.
def read_state(directory=BASE_DIR):
    try:
        value = json.loads((directory / "last_pipeline_run.json").read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}

def write_state(state, directory=BASE_DIR):
    path = directory / "last_pipeline_run.json"
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)

def is_running(directory=BASE_DIR):
    """Use the OS lock, not the presence of the lock file, to detect execution."""
    try:
        with pipeline_lock(directory / ".pipeline.lock"):
            state = read_state(directory)
            return (state.get("status") == "launching"
                    and time.time() - float(state.get("launch_epoch", 0)) < 30)
    except RuntimeError:
        return True

def start_pipeline(limit=5, directory=BASE_DIR):
    """Called only by the dashboard's explicit Start Agent button."""
    if limit not in range(1, 6):
        raise ValueError("Choose 1 to 5 jobs.")
    problems = preflight(directory)
    if problems:
        raise ValueError("\n".join(problems))
    with pipeline_lock(directory / ".pipeline.lock"):
        previous = read_state(directory)
        if (previous.get("status") == "launching"
                and time.time() - float(previous.get("launch_epoch", 0)) < 30):
            raise RuntimeError("A launch is already in progress.")
        run_id = uuid4().hex
        logs = directory / "logs"
        logs.mkdir(exist_ok=True)
        launch_log = logs / f"launcher_{run_id}.log"
        state = {"status": "launching", "run_id": run_id, "launch_epoch": time.time(),
                 "started_at": datetime.now(timezone.utc).isoformat(), "steps": [],
                 "log_file": str(launch_log)}
        write_state(state, directory)
        environment = os.environ.copy()
        environment.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        kwargs = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        try:
            with launch_log.open("w", encoding="utf-8") as log:
                process = subprocess.Popen(
                    [sys.executable, "-u", str(directory / "run_pipeline.py"),
                     "--limit", str(limit), "--run-id", run_id],
                    cwd=directory, env=environment, stdin=subprocess.DEVNULL,
                    stdout=log, stderr=subprocess.STDOUT, **kwargs)
            state["pid"] = process.pid
            write_state(state, directory)
        except Exception:
            state["status"] = "process_failed"
            write_state(state, directory)
            raise
    return run_id

def preflight(directory=BASE_DIR):
    """Check local files without opening browsers or sending requests."""
    problems = []
    for name in SCRIPTS:
        path = directory / name
        if not path.is_file():
            problems.append(f"Missing file: {name}")
            continue
        try:
            ast.parse(path.read_text(encoding="utf-8-sig"))
        except (OSError, SyntaxError, UnicodeError):
            problems.append(f"Could not parse: {name}")
    for name in (".env", "geckodriver.exe"):
        if not (directory / name).is_file():
            problems.append(f"Missing file: {name}")
    if not (directory / "firefox_profile_selenium").is_dir():
        problems.append("Missing saved Firefox profile. Complete browser_login.py first.")
    analyzer = directory / "analyze_jobs.py"
    if analyzer.exists() and "--gmail-login" not in analyzer.read_text(encoding="utf-8-sig"):
        problems.append("Update analyze_jobs.py to the Gmail-enabled version.")
    return problems

@contextmanager
def pipeline_lock(path, wait_seconds=0):
    """Prevent two scheduled pipeline processes from running together."""
    handle = path.open("a+b")
    locked = False
    try:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        deadline = time.monotonic() + wait_seconds
        while not locked:
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
            except OSError as error:
                if time.monotonic() >= deadline:
                    raise RuntimeError("Another pipeline is already running.") from error
                time.sleep(0.1)
        yield
    finally:
        if locked:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()

def read_list(directory, name, warnings):
    path = directory / name
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
            raise ValueError()
        return data
    except (OSError, ValueError):
        warnings.append(f"Could not read {name}. It may be updating; refresh shortly.")
        return []

def load_data(directory):
    """Read saved state without modifying applications or job records."""
    warnings = []
    report = {str(row.get("job_id", "")): row
              for row in read_list(directory, "last_application_report.json", warnings)
              if str(row.get("job_id", "")).isdigit()}
    state = read_state(directory)
    report_is_current = True
    try:
        started = datetime.fromisoformat(state.get("started_at", "").replace("Z", "+00:00")).timestamp()
        report_is_current = (directory / "last_application_report.json").stat().st_mtime >= started
    except (ValueError, OSError):
        pass
    jobs = {}
    for name in ("job_links.json", "job_details.json"):
        for row in read_list(directory, name, warnings):
            job_id = str(row.get("job_id", ""))
            if job_id.isdigit():
                jobs[job_id] = {**jobs.get(job_id, {}), **row, "job_id": job_id}

    decisions = {}
    for row in read_list(directory, "job_decisions.json", warnings):
        job_id = str(row.get("job_id", ""))
        if job_id.isdigit():
            decisions[job_id] = row
            jobs.setdefault(job_id, {"job_id": job_id})

    applications = {}
    for job_id in report:
        jobs.setdefault(job_id, {"job_id": job_id})
    db_path = directory / "applications.db"
    if db_path.exists():
        try:
            # Read-only mode never creates or modifies the application database.
            db = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
            try:
                for job_id, status, detail, updated in db.execute(
                    "SELECT job_id, status, detail, updated_at FROM applications"
                ):
                    job_id = str(job_id)
                    applications[job_id] = dict(status=status, detail=detail, updated_at=updated)
                    jobs.setdefault(job_id, {"job_id": job_id})
            finally:
                db.close()
        except sqlite3.Error:
            warnings.append("Application database unavailable. Status counts may be incomplete.")

    rows = []
    for job_id, job in jobs.items():
        stored = decisions.get(job_id, {})
        assessment = stored.get("assessment", {})
        if not isinstance(assessment, dict):
            assessment = {}
        application = applications.get(job_id, {})
        outcome = report.get(job_id, {})
        status = application.get("status") or outcome.get("status", "no_record")
        classification = {"related": "Relevant", "unrelated": "Not relevant", "unknown": "Needs review"}
        decision = classification.get(outcome.get("classification")) or DECISIONS.get(assessment.get("decision"), "Not analyzed")
        is_latest = job_id in report and report_is_current
        rows.append({
            "job_id": job_id,
            "title": job.get("page_title") or outcome.get("title") or assessment.get("title") or job.get("link_text") or f"Job {job_id}",
            "company": outcome.get("company") or assessment.get("company") or job.get("company") or "Company not available",
            "url": f"https://jobvision.ir/jobs/{job_id}",
            "decision": decision,
            "status": status,
            "status_label": STATUS.get(status, ("Needs review", "gray"))[0],
            "color": STATUS.get(status, ("", "gray"))[1],
            "reason": str(assessment.get("reason", "No assessment recorded yet.")),
            "detail": str(application.get("detail") or outcome.get("detail", "")),
            "updated_at": str(application.get("updated_at") or outcome.get("processed_at") or outcome.get("updated_at") or stored.get("analyzed_at", "")),
            "latest_run": is_latest,
            "matched_keywords": outcome.get("matched_keywords") or assessment.get("matched_keywords", []),
            "page_text": str(job.get("page_text", "")),
            "analysis_status": str(stored.get("status", "")),
        })
    rows.sort(key=lambda x: (x["latest_run"], bool(x["updated_at"]), x["updated_at"], int(x["job_id"])), reverse=True)
    return rows, warnings

def export_csv(rows):
    output = io.StringIO()
    columns = {"job_id": "Job ID", "title": "Job title", "company": "Company",
               "decision": "Relevance", "status_label": "Application status",
               "updated_at": "Updated at", "url": "URL", "detail": "Details"}
    writer = csv.writer(output)
    writer.writerow(columns.values())
    for row in rows:
        values = [str(row.get(key, "")) for key in columns]
        # Prevent spreadsheet formula execution when opening exported CSV.
        writer.writerow(["'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value
                         for value in values])
    return output.getvalue().encode("utf-8-sig")

def short_date(value):
    if not value:
        return "No activity yet"
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone().strftime("%d %b · %H:%M")
    except ValueError:
        return "Time unavailable"


def runner_problems():
    """Inspect the runner source without importing or executing it."""
    path = BASE_DIR / "run_pipeline.py"
    if not path.is_file():
        return ["Missing run_pipeline.py. Place the updated runner beside dashboard.py."]
    try:
        source = path.read_text(encoding="utf-8-sig")
        ast.parse(source)
    except (OSError, SyntaxError, UnicodeError):
        return ["run_pipeline.py could not be read or parsed."]
    if "--run-id" not in source:
        return ["Update run_pipeline.py to the dashboard-enabled version."]
    return []


def show_workflow():
    state = read_state(BASE_DIR)
    try:
        busy = is_running(BASE_DIR)
    except (OSError, ValueError):
        st.warning("Could not check the workflow lock. Start is disabled.")
        busy = True
    problems = runner_problems()
    with st.container(border=True):
        st.subheader("Agent workspace")
        st.write("Find technical roles, assess their responsibilities, and submit your selected JobVision resume.")
        st.caption("AI Software · Data Science · Data Analysis · Data Engineering · Machine Learning · Python & Software")
        for problem in problems:
            st.warning(problem)
        notice = st.session_state.pop("agent_notice", None)
        if notice:
            (st.success if notice[0] else st.error)(notice[1])
        options, action = st.columns([1, 2])
        limit = options.selectbox("Jobs to assess", [1, 2, 3, 4, 5], index=4,
                                  key="run_limit", disabled=busy)
        action.write(" ")
        if action.button("Agent running" if busy else "Start Agent",
                         key="start_agent", type="primary",
                         disabled=busy or bool(problems), use_container_width=True):
            try:
                start_pipeline(limit, BASE_DIR)
                st.session_state["agent_notice"] = (True, "Agent started. Real application attempts are enabled.")
            except Exception as error:
                st.session_state["agent_notice"] = (False, str(error))
            st.rerun()
        st.caption("Only Start Agent launches applications. Refreshing this page does not submit anything.")
        if busy:
            steps = state.get("steps", [])
            st.info("Running · " + str(state.get("current_step", "Preparing workflow")))
            st.progress(min(len(steps) / 3, 0.95))
        elif state.get("status") == "processes_finished":
            st.success("Workflow finished. Check the actual application and Gmail outcomes.")
        elif state.get("status") in {"interrupted", "process_failed"}:
            st.error("Workflow stopped. Completed work remains saved; check the activity log.")
        elif state.get("status") in {"running", "launching"}:
            st.warning("No active process lock found. The last process may have stopped.")
        if state.get("started_at"):
            st.caption("Last started · " + short_date(state["started_at"]))
        email = state.get("email", {})
        try:
            data = json.loads((BASE_DIR / "email_report_log.json").read_text(encoding="utf-8"))
            latest = data.get("_latest", {})
            if latest.get("run_id") == state.get("run_id"):
                email = latest
        except (OSError, ValueError, AttributeError):
            pass
        status = email.get("status", "not_run")
        if status == "sent":
            st.success("Gmail accepted the report. Inbox delivery is not independently verified.")
        elif status in {"failed", "not_configured", "unconfirmed"}:
            st.warning("Gmail · " + status + " · " + str(email.get("detail", "")))
        else:
            st.caption("Gmail · " + ("Sending report" if status == "sending" else "No email outcome for this run yet"))
        if state.get("log_file"):
            with st.expander("Activity log"):
                path = BASE_DIR / "logs" / Path(state["log_file"]).name
                try:
                    with path.open("rb") as handle:
                        handle.seek(0, 2)
                        handle.seek(max(0, handle.tell() - 14000))
                        text = handle.read().decode("utf-8", errors="replace")
                    st.code(text or "Preparing workflow", language="text")
                except OSError:
                    st.caption("The log is not available yet.")


def show_jobs(view):
    rows, warnings = load_data(BASE_DIR)
    for warning in warnings:
        st.warning(warning)
    scope = [row for row in rows if row["latest_run"]] if view == "Latest run" else rows
    st.subheader("Latest run" if view == "Latest run" else "Saved opportunities")
    st.caption("Results updated at " + datetime.now().strftime("%H:%M:%S"))
    metrics = [
        ("Opportunities", len(scope)),
        ("Relevant", sum(r["decision"] == "Relevant" for r in scope)),
        ("Confirmed", sum(r["status"] in {"confirmed", "confirmed_by_user"} for r in scope)),
        ("Previously sent", sum(r["status"] == "already_sent" for r in scope)),
        ("Unverified", sum(r["status"] in {"unconfirmed", "attempt_started"} for r in scope)),
    ]
    for column, (label, value) in zip(st.columns(5), metrics):
        column.metric(label, value)
    search, status_col, relevance_col = st.columns([2, 1, 1])
    query = search.text_input("Search jobs", placeholder="Title, company or job ID", key="search_jobs")
    status = status_col.selectbox("Application status", ["All statuses"] +
                                  sorted({r["status_label"] for r in scope}), key="status_filter")
    relevance = relevance_col.selectbox("Relevance", ["All relevance", "Relevant", "Not relevant",
                                                     "Needs review", "Not analyzed"], key="relevance_filter")
    query = query.casefold().strip()
    selected = [
        row for row in scope
        if (view != "Relevant roles" or row["decision"] == "Relevant")
        and (view != "Applications" or row["status"] in {
            "confirmed", "confirmed_by_user", "already_sent", "unconfirmed", "attempt_started"})
        and (view != "Needs attention" or row["status"] in {
            "unconfirmed", "attempt_started", "error", "not_submitted"})
        and (not query or query in (str(row["title"]) + " " + str(row["company"]) + " " + row["job_id"]).casefold())
        and (status == "All statuses" or row["status_label"] == status)
        and (relevance == "All relevance" or row["decision"] == relevance)
    ]
    st.caption(str(len(selected)) + " matching opportunities · " + view)
    st.download_button("Export results", export_csv(selected), "careerflow_jobs.csv", "text/csv")
    if not selected:
        st.info("No results in this view yet. Select All opportunities for history, clear filters, or refresh after the agent runs.")
        return
    count = (len(selected) + 7) // 8
    page = st.selectbox("Page", range(1, count + 1), key="page_" + view) if count > 1 else 1
    selected = selected[(page - 1) * 8:page * 8]
    for offset in range(0, len(selected), 2):
        for column, row in zip(st.columns(2), selected[offset:offset + 2]):
            with column:
                with st.container(border=True):
                    st.caption(str(row["company"]) + " · JOB " + row["job_id"] +
                               (" · LATEST RUN" if row["latest_run"] else ""))
                    st.subheader(str(row["title"]))
                    st.write("Relevance: " + row["decision"])
                    if row["status"] in {"confirmed", "confirmed_by_user"}:
                        st.success(row["status_label"])
                    elif row["status"] == "already_sent":
                        st.info(row["status_label"])
                    elif row["status"] in {"unconfirmed", "attempt_started", "error"}:
                        st.warning(row["status_label"])
                    else:
                        st.caption(row["status_label"])
                    st.write(row["reason"])
                    keywords = row.get("matched_keywords", [])
                    st.caption("Title keywords: " + (", ".join(keywords) if keywords else "Not recorded"))
                    st.link_button("Open job listing", row["url"], use_container_width=True)
                    with st.expander("Details · " + row["job_id"]):
                        st.write(row["detail"] or "No action details recorded.")
                        st.caption(short_date(row["updated_at"]))
                        st.text(row["page_text"] or "Full description has not been collected.")
    st.caption("Unverified is not a failed submission. A click alone is not proof of success.")


def main():
    st.set_page_config(page_title="CareerFlow", page_icon="📋", layout="wide")
    # Render a native heading before reading data or inspecting the runner.
    st.title("CareerFlow")
    st.caption("Job search dashboard · Static interface · Build NATIVE-01")
    with st.sidebar:
        st.header("CareerFlow")
        view = st.radio("Workspace", ["Latest run", "All opportunities", "Relevant roles",
                                      "Applications", "Needs attention"])
        st.divider()
        auto = st.toggle("Live updates", value=False)
        st.button("Refresh results")
        st.caption("Opening or refreshing this page never sends a resume.")
        st.divider()
        st.caption("Target: technical AI, data and software roles.")
        st.caption("Excluded: AI content creation, graphic design and marketing roles.")

    def render():
        try:
            show_workflow()
        except Exception as error:
            st.error("Workflow controls could not load. Job results can still be viewed.")
            st.exception(error)
        st.divider()
        try:
            show_jobs(view)
        except Exception as error:
            st.error("Saved job data could not be loaded.")
            st.exception(error)

    if auto and hasattr(st, "fragment"):
        st.fragment(run_every="5s")(render)()
    else:
        render()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        st.error("Dashboard loading failed. See the error below.")
        st.exception(error)

