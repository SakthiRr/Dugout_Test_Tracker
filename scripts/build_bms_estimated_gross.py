#!/usr/bin/env python3
"""Calculate separately labelled BMS venue-estimated gross from repeated venue mappings.

Only mappings already promoted to stable_venue_candidate by the audit are used.
Those mappings require a unique, repeated area-code/category relationship across
at least two distinct shows at the same venue. They are never added to verified gross.
"""
import argparse
import json
import sqlite3
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--audit', default='output/bms_area_price_audit.json')
    ap.add_argument('--database', default='data/tracker.sqlite3')
    ap.add_argument('--output', default='output/bms_estimated_gross_by_venue.json')
    args = ap.parse_args()

    audit = json.loads(Path(args.audit).read_text(encoding='utf-8'))
    con = sqlite3.connect(args.database)
    run = con.execute('SELECT run_id,captured_at FROM collection_runs ORDER BY captured_at DESC LIMIT 1').fetchone()
    if not run:
        raise RuntimeError('No collection run found in SQLite database')
    run_id, captured_at = run

    # Reject duplicate area rows rather than accidentally counting a seat twice.
    candidates = {}
    for row in audit.get('rows', []):
        if row.get('mapping_status') != 'stable_venue_candidate':
            continue
        price = row.get('ticket_face_value')
        if not isinstance(price, (int, float)) or price <= 0:
            continue
        if int(row.get('consensus_show_count') or 0) < 2:
            continue
        key = (row.get('show_id'), row.get('venue_id'), row.get('seat_area_code'),
               row.get('provider_area_id'), row.get('seat_area_description'))
        if key in candidates:
            raise RuntimeError(f'Duplicate estimated area mapping: {key}')
        candidates[key] = row

    show_rows = []
    venue_totals = {}
    estimated_seat_keys = set()
    for key, row in candidates.items():
        show_id, venue_id, area_code, provider_area_id, area_name = key
        seats = con.execute('''SELECT seat_key,status FROM seat_snapshots
            WHERE run_id=? AND platform='bms' AND show_id=?
              AND COALESCE(area_code,'')=? AND COALESCE(provider_area_id,'')=?
              AND COALESCE(area_name,'')=?''',
            (run_id, show_id, str(area_code or ''), str(provider_area_id or ''), str(area_name or ''))).fetchall()
        booked = [seat_key for seat_key, status in seats if status == 'booked']
        price = float(row['ticket_face_value'])
        gross = len(booked) * price
        for seat_key in booked:
            seat_identity = (show_id, seat_key)
            if seat_identity in estimated_seat_keys:
                raise RuntimeError(f'Estimated seat counted twice: {seat_identity}')
            estimated_seat_keys.add(seat_identity)
        item = {
            'platform': 'bms', 'show_id': show_id,
            'venue_id': venue_id, 'venue_name': row.get('venue_name'),
            'show_date': row.get('show_date'), 'starts_at': row.get('starts_at'),
            'seat_area_code': area_code, 'provider_area_id': provider_area_id,
            'seat_area_name': area_name,
            'estimated_category': row.get('price_description'),
            'show_specific_ticket_face_value': price,
            'confirmed_booked_seats_in_area': len(booked),
            'estimated_gross': round(gross, 2),
            'mapping_basis': 'unique_repeated_same_venue_area_to_category_consensus',
            'consensus_show_count': int(row['consensus_show_count']),
            'mapping_status': 'estimated_not_verified'
        }
        show_rows.append(item)
        vkey = (venue_id, row.get('venue_name'))
        total = venue_totals.setdefault(vkey, {
            'platform': 'bms', 'venue_id': venue_id, 'venue_name': row.get('venue_name'),
            'estimated_booked_seats': 0, 'estimated_gross': 0.0,
            'estimated_area_mappings': 0, 'shows_with_estimates': set()
        })
        total['estimated_booked_seats'] += len(booked)
        total['estimated_gross'] += gross
        total['estimated_area_mappings'] += 1
        total['shows_with_estimates'].add(show_id)

    con.close()
    venues = []
    for item in venue_totals.values():
        item['estimated_gross'] = round(item['estimated_gross'], 2)
        item['shows_with_estimates'] = len(item['shows_with_estimates'])
        item['basis'] = 'confirmed_booked_seats_x_show_specific_price_using_repeated_venue_mapping'
        item['status'] = 'ESTIMATED - NOT VERIFIED'
        item['not_additive_to_verified_gross'] = True
        item['excludes'] = ['taxes', 'GST', 'convenience_fees', 'booking_charges']
        venues.append(item)

    payload = {
        'schema_version': 1,
        'run_id': run_id,
        'captured_at': captured_at,
        'platform': 'bms',
        'status': 'ESTIMATED - NOT VERIFIED',
        'method': 'Use only unique area-code/category relationships repeated across at least two shows at the same venue; multiply booked seats in that area by the current show category face value.',
        'safety_rules': [
            'Never promote these mappings to verified gross.',
            'Never add estimated gross to verified gross; the seat populations can overlap.',
            'Unmatched and one-off candidate mappings are excluded.',
            'Only confirmed booked seats are counted; held, available and unknown seats are excluded.'
        ],
        'estimated_area_records': len(show_rows),
        'estimated_booked_seats': sum(x['confirmed_booked_seats_in_area'] for x in show_rows),
        'estimated_gross': round(sum(x['estimated_gross'] for x in show_rows), 2),
        'by_venue': sorted(venues, key=lambda x: x['venue_name'] or ''),
        'by_show_and_area': sorted(show_rows, key=lambda x: (x['venue_name'] or '', x['show_id'], x['seat_area_name'] or ''))
    }
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\\n', encoding='utf-8')
    print(json.dumps({k: payload[k] for k in ('run_id','estimated_area_records','estimated_booked_seats','estimated_gross')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
