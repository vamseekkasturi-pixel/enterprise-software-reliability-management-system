# Enterprise Software Reliability Management System

A base project that records software failures in an organisation and measures how reliable each application is.

## How to run

1. Install Python 3.8 or newer.
2. Open a terminal in the project folder.
3. Run `python reliability_system.py`.
4. Choose option 1 to load sample data, then option 7 to see the dashboard.

The database `reliability.db` is created automatically. Delete it to start again.

## Modules

- **Application management:** add and view applications with an owner team and availability target.
- **Incident management:** report and resolve incidents with severity and root cause.
- **Reliability analysis:** failures, downtime, MTBF, MTTR, availability and reliability.
- **Reporting:** dashboard showing whether each target is met, with CSV export.

## Formulas (last 30 days, CRITICAL and HIGH incidents only)

- MTBF (mean time between failures) = uptime / number of failures
- MTTR (mean time to repair) = downtime / number of failures
- Availability = uptime / total time x 100
- Reliability for 24 hours = e^(-24 / MTBF), which assumes a constant failure rate

Overlapping outages of one application are counted as one failure.

## Database tables

- `applications` (app_id, name, owner, target)
- `incidents` (incident_id, app_id, title, severity, started, resolved, root_cause)

## Possible extensions

Web interface (Flask), user login and roles, email alerts, charts.
