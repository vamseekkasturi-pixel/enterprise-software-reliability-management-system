"""Enterprise Software Reliability Management System (base project).

Run:  python reliability_system.py
Needs Python 3.8 or newer. No external libraries.
"""

import csv
import math
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_FILE = BASE_DIR / "reliability.db"
DATE_FORMAT = "%Y-%m-%d %H:%M"
SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW")
PERIOD_DAYS = 30

SCHEMA = """
CREATE TABLE IF NOT EXISTS applications (
    app_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name   TEXT NOT NULL UNIQUE COLLATE NOCASE,
    owner  TEXT NOT NULL,
    target REAL NOT NULL CHECK (target > 0 AND target <= 100)
);
CREATE TABLE IF NOT EXISTS incidents (
    incident_id INTEGER PRIMARY KEY AUTOINCREMENT,
    app_id      INTEGER NOT NULL REFERENCES applications(app_id),
    title       TEXT NOT NULL,
    severity    TEXT NOT NULL,
    started     TEXT NOT NULL,
    resolved    TEXT,
    root_cause  TEXT
);
"""


def connect(db_file=DB_FILE):
    db = sqlite3.connect(db_file)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    return db


def required(value, field):
    value = str(value or "").strip()
    if not value:
        raise ValueError(f"{field} is required")
    return value


def parse_time(text):
    """Read a date and time. A blank value means now."""
    text = str(text or "").strip()
    if not text:
        return datetime.now().replace(second=0, microsecond=0)
    moment = datetime.strptime(text, DATE_FORMAT)
    if moment > datetime.now():
        raise ValueError("Time cannot be in the future")
    return moment


# ---------------------------------------------------------------- Management

def add_application(db, name, owner, target):
    name = required(name, "Application name")
    owner = required(owner, "Owner team")
    target = float(target)
    if not 0 < target <= 100:
        raise ValueError("Availability target must be between 0 and 100")
    if db.execute("SELECT 1 FROM applications WHERE name = ?", (name,)).fetchone():
        raise ValueError(f"{name} already exists")
    with db:
        db.execute("INSERT INTO applications (name, owner, target) VALUES (?, ?, ?)",
                   (name, owner, target))


def report_incident(db, app_name, title, severity, started=""):
    app = db.execute("SELECT app_id FROM applications WHERE name = ?",
                     (required(app_name, "Application name"),)).fetchone()
    if app is None:
        raise ValueError(f"Unknown application {app_name}")
    severity = required(severity, "Severity").upper()
    if severity not in SEVERITIES:
        raise ValueError(f"Severity must be one of {', '.join(SEVERITIES)}")
    with db:
        cursor = db.execute(
            "INSERT INTO incidents (app_id, title, severity, started) "
            "VALUES (?, ?, ?, ?)",
            (app["app_id"], required(title, "Title"), severity,
             parse_time(started).strftime(DATE_FORMAT)))
    return cursor.lastrowid


def resolve_incident(db, incident_id, root_cause, resolved=""):
    incident = db.execute(
        "SELECT * FROM incidents WHERE incident_id = ? AND resolved IS NULL",
        (int(incident_id),)).fetchone()
    if incident is None:
        raise ValueError("No open incident with that ID")
    end = parse_time(resolved)
    if end < datetime.strptime(incident["started"], DATE_FORMAT):
        raise ValueError("Resolved time is before the start time")
    with db:
        db.execute(
            "UPDATE incidents SET resolved = ?, root_cause = ? WHERE incident_id = ?",
            (end.strftime(DATE_FORMAT), required(root_cause, "Root cause"),
             incident["incident_id"]))


# ------------------------------------------------------------------- Metrics

def downtime_in_window(incidents, start, end):
    """Return (failures, downtime hours). Overlapping outages count once."""
    spans = []
    for row in incidents:
        began = datetime.strptime(row["started"], DATE_FORMAT)
        ended = (datetime.strptime(row["resolved"], DATE_FORMAT)
                 if row["resolved"] else end)
        if ended > start and began < end:
            spans.append((max(began, start), min(ended, end)))
    failures, total, covered_until = 0, timedelta(), start
    for began, ended in sorted(spans):
        if began > covered_until or failures == 0:
            failures += 1
        if ended > covered_until:
            total += ended - max(began, covered_until)
            covered_until = ended
    return failures, total.total_seconds() / 3600


def metrics(db, days=PERIOD_DAYS, now=None):
    """Reliability figures for each application over the last `days` days.

    Only CRITICAL and HIGH incidents are treated as failures (outages).
    MTBF = uptime / failures          MTTR = downtime / failures
    Availability = uptime / period    R(24h) = exp(-24 / MTBF)
    """
    now = now or datetime.now()
    start = now - timedelta(days=days)
    period = days * 24
    results = []
    for app in db.execute("SELECT * FROM applications ORDER BY name").fetchall():
        rows = db.execute(
            "SELECT started, resolved FROM incidents "
            "WHERE app_id = ? AND severity IN ('CRITICAL', 'HIGH')",
            (app["app_id"],)).fetchall()
        failures, down = downtime_in_window(rows, start, now)
        uptime = period - down
        mtbf = uptime / failures if failures else None
        availability = 100 * uptime / period
        results.append({
            "application": app["name"],
            "failures": failures,
            "downtime_h": round(down, 2),
            "mtbf_h": round(mtbf, 1) if failures else "-",
            "mttr_h": round(down / failures, 2) if failures else "-",
            "availability_%": round(availability, 3),
            "target_%": app["target"],
            "reliability_24h_%":
                round(100 * math.exp(-24 / mtbf), 1) if mtbf else
                (100.0 if not failures else 0.0),
            "status": "OK" if availability >= app["target"] else "BREACHED",
        })
    return results


# ------------------------------------------------------------------- Display

def print_table(rows):
    rows = [dict(r) for r in rows]
    if not rows:
        print("No records found.")
        return
    headers = list(rows[0])

    def text(value):
        return "-" if value is None else str(value)

    widths = [max(len(h), *(len(text(r[h])) for r in rows)) for h in headers]
    print("  ".join(h.ljust(w) for h, w in zip(headers, widths)))
    print("  ".join("-" * w for w in widths))
    for row in rows:
        print("  ".join(text(row[h]).ljust(w) for h, w in zip(headers, widths)))


def export_report(db, path=BASE_DIR / "reliability_report.csv"):
    rows = metrics(db)
    if not rows:
        raise ValueError("There are no applications to report")
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(f"Report saved to {path}")


def load_sample_data(db):
    if db.execute("SELECT 1 FROM applications").fetchone():
        raise ValueError("Sample data can only be loaded into an empty database")

    def ago(days, hours=0):
        moment = datetime.now() - timedelta(days=days) + timedelta(hours=hours)
        return moment.strftime(DATE_FORMAT)

    add_application(db, "Payroll", "Finance IT", 99.5)
    add_application(db, "CRM", "Sales IT", 99.0)
    add_application(db, "HR Portal", "HR IT", 98.0)
    samples = [
        ("Payroll", "Database server down", "CRITICAL", 20, 6, "Disk full"),
        ("Payroll", "Salary job failed", "HIGH", 8, 2, "Bad input file"),
        ("CRM", "Login errors", "HIGH", 12, 1.5, "Expired certificate"),
        ("HR Portal", "Slow page loading", "LOW", 5, 3, "Missing index"),
    ]
    for app, title, severity, days, hours, cause in samples:
        number = report_incident(db, app, title, severity, ago(days))
        resolve_incident(db, number, cause, ago(days, hours))
    report_incident(db, "CRM", "Report export failing", "MEDIUM", ago(1))
    print("Sample data loaded.")


# ---------------------------------------------------------------------- Menu

MENU = """
===== Enterprise Software Reliability Management System =====
1. Load sample data
2. Add application
3. View applications
4. Report incident
5. Resolve incident
6. View incidents
7. Reliability dashboard (last 30 days)
8. Export reliability report (CSV)
0. Exit
"""


def main():
    db = connect()
    while True:
        print(MENU)
        try:
            choice = input("Enter choice: ").strip()
            if choice == "0":
                break
            elif choice == "1":
                load_sample_data(db)
            elif choice == "2":
                add_application(db, input("Name: "), input("Owner team: "),
                                input("Availability target %: "))
                print("Application added.")
            elif choice == "3":
                print_table(db.execute("SELECT * FROM applications ORDER BY name"))
            elif choice == "4":
                number = report_incident(
                    db, input("Application name: "), input("Title: "),
                    input(f"Severity ({'/'.join(SEVERITIES)}): "),
                    input("Started (YYYY-MM-DD HH:MM, blank = now): "))
                print(f"Incident {number} recorded.")
            elif choice == "5":
                resolve_incident(
                    db, input("Incident ID: "), input("Root cause: "),
                    input("Resolved (YYYY-MM-DD HH:MM, blank = now): "))
                print("Incident resolved.")
            elif choice == "6":
                print_table(db.execute(
                    """SELECT i.incident_id AS id, a.name AS application,
                              i.title, i.severity, i.started, i.resolved,
                              i.root_cause
                       FROM incidents i JOIN applications a USING (app_id)
                       ORDER BY i.started DESC"""))
            elif choice == "7":
                print_table(metrics(db))
            elif choice == "8":
                export_report(db)
            else:
                print("Invalid choice.")
        except (EOFError, KeyboardInterrupt):
            break
        except (ValueError, OSError, sqlite3.Error) as error:
            print(f"Error: {error}")
    db.close()
    print("Goodbye.")


if __name__ == "__main__":
    main()
