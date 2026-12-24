from datetime import timedelta
from pathlib import Path

import pytest

from main import build_duty_report, format_time, load_json, parse_time

DATASET = Path(__file__).parent / 'mini_json_dataset.json'


def vehicle_event(sequence):
    return {
        'duty_event_sequence': str(sequence + 1),
        'duty_event_type': 'vehicle_event',
        'vehicle_event_sequence': sequence,
        'vehicle_id': 'V1',
    }


@pytest.fixture
def schedule():
    """Sign-on, pull-out, a trip, a 20 minute gap, a split trip, a 15 minute gap, pull-in."""
    def leg(sequence, kind, start, end, origin, destination):
        return {
            'vehicle_event_sequence': str(sequence), 'vehicle_event_type': kind, 'duty_id': '1',
            'start_time': start, 'end_time': end,
            'origin_stop_id': origin, 'destination_stop_id': destination,
        }

    def service(sequence, trip_id, **extra):
        return {
            'vehicle_event_sequence': str(sequence), 'vehicle_event_type': 'service_trip',
            'trip_id': trip_id, 'duty_id': '1', **extra,
        }

    return {
        'stops': [
            {'stop_id': 'D', 'stop_name': 'Depot'},
            {'stop_id': 'A', 'stop_name': 'Alpha'},
            {'stop_id': 'B', 'stop_name': 'Beta'},
        ],
        'trips': [
            {'trip_id': 'T1', 'origin_stop_id': 'A', 'destination_stop_id': 'B',
             'departure_time': '0.22:20', 'arrival_time': '0.23:00'},
            {'trip_id': 'T2', 'origin_stop_id': 'B', 'destination_stop_id': 'A',
             'departure_time': '0.23:20', 'arrival_time': '1.00:20',
             'sub_trips': [
                 {'departure_time': '0.23:20', 'arrival_time': '0.23:50', 'sub_trip_index': 'T2_1'},
                 {'departure_time': '0.23:50', 'arrival_time': '1.00:20', 'sub_trip_index': 'T2_2'},
             ]},
        ],
        'vehicles': [{'vehicle_id': 'V1', 'vehicle_events': [
            leg(0, 'depot_pull_out', '0.22:10', '0.22:20', 'D', 'A'),
            service(1, 'T1'),
            service(2, 'T2', sub_trip_index='1'),
            service(3, 'T2', sub_trip_index='2'),
            leg(4, 'depot_pull_in', '1.00:35', '1.00:45', 'A', 'D'),
        ]}],
        'duties': [{'duty_id': '1', 'duty_events': [
            {'duty_event_sequence': '0', 'duty_event_type': 'sign_on',
             'start_time': '0.22:00', 'end_time': '0.22:10',
             'origin_stop_id': 'D', 'destination_stop_id': 'D'},
            *[vehicle_event(sequence) for sequence in range(5)],
        ]}],
    }


def test_time_conversion_crosses_midnight():
    assert parse_time('1.00:45') == timedelta(days=1, minutes=45)
    assert format_time(parse_time('1.00:45')) == '24:45'


def test_malformed_time_is_not_hidden():
    with pytest.raises(ValueError):
        parse_time('late')


def test_duty_hours_include_events_outside_the_vehicle(schedule):
    row = build_duty_report(schedule).iloc[0]
    assert (row['Start time'], row['End time']) == ('22:00', '24:45')


def test_terminal_stops_come_from_service_trips(schedule):
    row = build_duty_report(schedule).iloc[0]
    assert row['First service trip start stop'] == 'Alpha'
    assert row['Last service trip end stop'] == 'Alpha'


def test_only_gaps_longer_than_the_threshold_are_breaks(schedule):
    report = build_duty_report(schedule)
    assert len(report) == 1
    assert report.iloc[0]['Break start time'] == '23:00'
    assert report.iloc[0]['Break duration (minutes)'] == 20
    assert report.iloc[0]['Break stop name'] == 'Beta'


def test_lower_threshold_adds_a_row_per_break(schedule):
    report = build_duty_report(schedule, timedelta(minutes=10))
    assert report['Break duration (minutes)'].tolist() == [20, 15]


def test_event_order_follows_the_sequence_number(schedule):
    schedule['duties'][0]['duty_events'].reverse()
    assert build_duty_report(schedule).iloc[0]['Start time'] == '22:00'


def test_duty_without_breaks_or_service_trips_is_kept(schedule):
    schedule['duties'] = [{'duty_id': '2', 'duty_events': schedule['duties'][0]['duty_events'][:1]}]
    report = build_duty_report(schedule)
    assert len(report) == 1
    assert report.iloc[0].isna().sum() == 5


def test_sample_dataset():
    data = load_json(DATASET)
    report = build_duty_report(data)
    assert report['Duty ID'].nunique() == len(data['duties']) == 144
    assert (report['Break duration (minutes)'].dropna() > 15).all()
    assert not report[['Start time', 'End time']].isin(['00:00']).any().any()
