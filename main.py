"""Build a duty report (hours, terminal stops and breaks) from a bus schedule export."""

import argparse
import json
from datetime import timedelta
from itertools import pairwise
from pathlib import Path

import pandas as pd

BREAK_THRESHOLD = timedelta(minutes=15)

REPORT_COLUMNS = [
    'Duty ID',
    'Start time',
    'End time',
    'First service trip start stop',
    'Last service trip end stop',
    'Break start time',
    'Break duration (minutes)',
    'Break stop name',
]


def load_json(file_path):
    with open(file_path, encoding='utf-8') as file:
        return json.load(file)


def parse_time(value):
    """Convert "<day offset>.<HH>:<MM>" to a timedelta from the start of the service day."""
    day_offset, clock = value.split('.')
    hours, minutes = clock.split(':')
    return timedelta(days=int(day_offset), hours=int(hours), minutes=int(minutes))


def format_time(value):
    """Format as HH:MM. Hours pass 24 after midnight, as is usual in transit schedules."""
    hours, minutes = divmod(int(value.total_seconds()) // 60, 60)
    return f'{hours:02}:{minutes:02}'


def index_schedule(data):
    """Index the export by ID so that each lookup is a dictionary access."""
    return {
        'stops': {stop['stop_id']: stop['stop_name'] for stop in data['stops']},
        'trips': {trip['trip_id']: trip for trip in data['trips']},
        'vehicle_events': {
            (vehicle['vehicle_id'], int(event['vehicle_event_sequence'])): event
            for vehicle in data['vehicles']
            for event in vehicle['vehicle_events']
        },
    }


def resolve_event(duty_event, index):
    """Return a duty event with its own times and stops.

    A duty event is either self-contained (sign-on, taxi) or points to a vehicle event.
    A vehicle event that is a service trip points in turn to a trip, or to one part of a
    trip when the trip is split.
    """
    event = duty_event
    if duty_event['duty_event_type'] == 'vehicle_event':
        key = (duty_event['vehicle_id'], int(duty_event['vehicle_event_sequence']))
        event = index['vehicle_events'][key]

    is_service_trip = event.get('vehicle_event_type') == 'service_trip'
    if is_service_trip:
        trip = index['trips'][event['trip_id']]
        timed = trip
        if 'sub_trip_index' in event:
            timed = trip['sub_trips'][int(event['sub_trip_index']) - 1]
        start, end = timed['departure_time'], timed['arrival_time']
        origin, destination = trip['origin_stop_id'], trip['destination_stop_id']
    else:
        start, end = event['start_time'], event['end_time']
        origin, destination = event['origin_stop_id'], event['destination_stop_id']

    return {
        'start': parse_time(start),
        'end': parse_time(end),
        'origin': index['stops'].get(origin, origin),
        'destination': index['stops'].get(destination, destination),
        'is_service_trip': is_service_trip,
    }


def find_breaks(events, threshold=BREAK_THRESHOLD):
    """Return the idle gaps between consecutive events that are longer than the threshold."""
    return [
        {
            'Break start time': format_time(current['end']),
            'Break duration (minutes)': int((following['start'] - current['end']).total_seconds() // 60),
            'Break stop name': current['destination'],
        }
        for current, following in pairwise(events)
        if following['start'] - current['end'] > threshold
    ]


def build_duty_report(data, threshold=BREAK_THRESHOLD):
    """Return one row per break, and a single row for a duty without breaks."""
    index = index_schedule(data)
    rows = []

    for duty in data['duties']:
        ordered = sorted(duty['duty_events'], key=lambda event: int(event['duty_event_sequence']))
        events = [resolve_event(event, index) for event in ordered]
        if not events:
            continue

        service_trips = [event for event in events if event['is_service_trip']]
        duty_row = {
            'Duty ID': duty['duty_id'],
            'Start time': format_time(events[0]['start']),
            'End time': format_time(events[-1]['end']),
            'First service trip start stop': service_trips[0]['origin'] if service_trips else None,
            'Last service trip end stop': service_trips[-1]['destination'] if service_trips else None,
        }
        rows.extend({**duty_row, **duty_break} for duty_break in find_breaks(events, threshold) or [{}])

    report = pd.DataFrame(rows, columns=REPORT_COLUMNS)
    report['Break duration (minutes)'] = report['Break duration (minutes)'].astype('Int64')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', nargs='?', type=Path, default='mini_json_dataset.json', help='schedule export (JSON)')
    parser.add_argument('-o', '--output', type=Path, default='duty_report.csv', help='report to write (CSV)')
    parser.add_argument('--min-break', type=int, default=15, metavar='MINUTES',
                        help='report breaks longer than this (default: %(default)s)')
    args = parser.parse_args()

    report = build_duty_report(load_json(args.input), timedelta(minutes=args.min_break))
    report.to_csv(args.output, index=False)

    breaks = report['Break start time'].notna().sum()
    print(f"{report['Duty ID'].nunique()} duties and {breaks} breaks written to {args.output}")


if __name__ == '__main__':
    main()
