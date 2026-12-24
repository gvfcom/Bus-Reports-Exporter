# Bus Reports Exporter

[![CI](https://github.com/gvfcom/Bus-Reports-Exporter/actions/workflows/ci.yml/badge.svg)](https://github.com/gvfcom/Bus-Reports-Exporter/actions/workflows/ci.yml)

A command-line tool that turns a bus schedule export into a duty report: when each driver's shift starts and ends, where its first and last passenger trips are, and every break along the way.

The sample dataset covers 144 duties, 97 vehicles and 1,749 trips. The report finds 296 breaks in it.

| Duty ID | Start time | End time | First service trip start stop | Last service trip end stop | Break start time | Break duration (minutes) | Break stop name |
|---|---|---|---|---|---|---|---|
| 1 | 03:25 | 11:39 | Montclair Transit Center | Pomona Transit Center | 07:39 | 19 | MTC Layover |
| 1 | 03:25 | 11:39 | Montclair Transit Center | Pomona Transit Center | 08:52 | 36 | PTC Layover |
| 1 | 03:25 | 11:39 | Montclair Transit Center | Pomona Transit Center | 10:19 | 26 | Claremont Transit Center |
| 2 | 13:00 | 23:21 | Pomona Transit Center | Temple Ave and S. Campus Dr | 18:22 | 36 | MTC Layover |

## Run it

Requires Python 3.10 or later.

```bash
git clone https://github.com/gvfcom/Bus-Reports-Exporter.git
cd Bus-Reports-Exporter
pip install -r requirements.txt
python main.py
```

This reads `mini_json_dataset.json` and writes `duty_report.csv`. To use other files or another break length:

```bash
python main.py schedule.json --output report.csv --min-break 30
```

## How it works

The export is normalized, so a duty does not hold its own times. Each event has to be followed to where the times and stops are:

```mermaid
flowchart LR
    D[Duty event] -->|sign-on, taxi| T[Times and stops]
    D -->|vehicle event| V[Vehicle event]
    V -->|deadhead, depot run, attendance| T
    V -->|service trip| S[Trip]
    S -->|whole trip| T
    S -->|split trip| P[Sub-trip] --> T
```

Once every event has times and stops, the report follows from the ordered list:

- **Duty hours** run from the first event to the last, including sign-on and taxi rides that belong to no vehicle.
- **Terminal stops** come from service trips only, so depot runs do not count.
- **A break** is a gap of more than 15 minutes between two consecutive events. A duty with several breaks has one row for each.

Details that shaped the code:

- **Times after midnight** use the transit convention of hours past 24. `1.00:55` in the data becomes `24:55`, which keeps a late shift in order.
- **Lookups are indexed** by ID up front, rather than scanning every vehicle for each duty.
- **Bad data stops the run.** A malformed time raises an error, because a silent `00:00` in a shift report would look like a real value.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests use a small hand-made schedule with a split trip, a shift past midnight, and gaps on both sides of the break limit, plus a check of the full sample dataset. GitHub Actions runs them on every pull request.

## Limitation

The export gives no stop for the point where a split trip is divided. If a duty started or ended there, the report would show the whole trip's terminal instead.
