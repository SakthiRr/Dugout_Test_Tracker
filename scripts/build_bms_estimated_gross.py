#!/usr/bin/env python3
"""Build BMS estimates only for booked seats not already in Method-1 verified gross.

The seat map's booked status is observed data. Only the price/category mapping for
remaining seats is estimated. Method-2 class-sales is deliberately not mixed here.
"""
import argparse
import json
import sqlite3
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--audit', default='output/bms_area_price_audit.json')
    ap.add_argument('--verified-mappings', default='output/seat_category_mapping.json')
    ap.add_argument('--database', default='data/tracker.sqlite3')
    ap.add_argument('--output', default='output/bms_estimated_gross_by_venue.json')
    args = ap.parse_args()

    audit = json.loads(Path(args.audit).read_text(encoding='utf-8'))
    verified_rows = json.loads(Path(args.verified_mappings).read_text(encoding='utf-8'))
    con = sqlite3.connect(args.database)
    run = con.execute('SELECT run_id,captured_at FROM collection_runs ORDER BY captured_at DESC LIMIT 1').fetchone()
    if not run:
        raise RuntimeError('No collection run found in SQLite database')
    run_id, captured_at = run

    # Identity is show-scoped: a seat in another show is never treated as overlap.
    verified_seats = set()
    verified_by_venue = {}
    for row in verified_rows:
        if row.get('platform') != 'bms' or row.get('mapping_status') != 'verified':
            continue
        if row.get('seat_status') != 'booked':
            continue
        identity = (str(row.get('show_id')), str(row.get('seat_key')))
        if identity in verified_seats:
            raise RuntimeError(f'Duplicate verified seat identity: {identity}')
        verified_seats.add(identity)
        key = (row.get('venue_id'), row.get('venue_name'))
        item = verified_by_venue.setdefault(key, {
            'platform': 'bms', 'venue_id': key[0], 'venue_name': key[1],
            'verified_booked_seats': 0, 'verified_gross': 0.0
        })
        price = row.get('ticket_face_value')
        if not isinstance(price, (int, float)) or price <= 0:
            raise RuntimeError(f'Verified mapping has invalid face value: {identity}')
        item['verified_booked_seats'] += 1
        item['verified_gross'] += float(price)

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
        booked = [str(seat_key) for seat_key, status in seats if status == 'booked']
        overlap = [seat_key for seat_key in booked if (str(show_id), seat_key) in verified_seats]
        unverified_booked = [seat_key for seat_key in booked if (str(show_id), seat_key) not in verified_seats]
        price = float(row['ticket_face_value'])
        gross = len(unverified_booked) * price
        for seat_key in unverified_booked:
            seat_identity = (str(show_id), seat_key)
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
            'verified_booked_seats_excluded': len(overlap),
            'unverified_booked_seats_estimated': len(unverified_booked),
            'estimated_gross': round(gross, 2),
            'mapping_basis': 'unique_repeated_same_venue_area_to_category_consensus',
            'consensus_show_count': int(row['consensus_show_count']),
            'mapping_status': 'estimated_not_verified'
        }
        show_rows.append(item)
        vkey = (venue_id, row.get('venue_name'))
        total = venue_totals.setdefault(vkey, {
            'platform': 'bms', 'venue_id': venue_id, 'venue_name': row.get('venue_name'),
            'confirmed_booked_seats_in_candidate_areas': 0,
            'verified_booked_seats_excluded': 0,
            'unverified_booked_seats_estimated': 0,
            'estimated_gross': 0.0, 'estimated_area_mappings': 0,
            'shows_with_estimates': set()
        })
        total['confirmed_booked_seats_in_candidate_areas'] += len(booked)
        total['verified_booked_seats_excluded'] += len(overlap)
        total['unverified_booked_seats_estimated'] += len(unverified_booked)
        total['estimated_gross'] += gross
        total['estimated_area_mappings'] += 1
        total['shows_with_estimates'].add(show_id)

    con.close()
    all_venues = {}
    for key, item in verified_by_venue.items():
        all_venues[key] = {
            'platform': 'bms', 'venue_id': key[0], 'venue_name': key[1],
            'verified_booked_seats': item['verified_booked_seats'],
            'verified_gross': round(item['verified_gross'], 2),
            'unverified_booked_seats_estimated': 0, 'estimated_gross': 0.0
        }
    for key, item in venue_totals.items():
        dest = all_venues.setdefault(key, {
            'platform': 'bms', 'venue_id': key[0], 'venue_name': key[1],
            'verified_booked_seats': 0, 'verified_gross': 0.0,
            'unverified_booked_seats_estimated': 0, 'estimated_gross': 0.0
        })
        dest['unverified_booked_seats_estimated'] += item['unverified_booked_seats_estimated']
        dest['estimated_gross'] += item['estimated_gross']

    venues = []
    for key, item in all_venues.items():
        item['estimated_gross'] = round(item['estimated_gross'], 2)
        item['tracked_booked_seats'] = item['verified_booked_seats'] + item['unverified_booked_seats_estimated']
        item['tracked_gross'] = round(item['verified_gross'] + item['estimated_gross'], 2)
        item['shows_with_estimates'] = len(venue_totals.get(key, {}).get('shows_with_estimates', set()))
        item['status'] = 'VERIFIED + ESTIMATED UNVERIFIED'
        item['basis'] = 'verified booked seats plus estimated gross for booked seats excluded from verified identities'
        item['excludes'] = ['taxes', 'GST', 'convenience_fees', 'booking_charges']
        venues.append(item)

    payload = {
        'schema_version': 2,
        'run_id': run_id,
        'captured_at': captured_at,
        'platform': 'bms',
        'status': 'VERIFIED + ESTIMATED UNVERIFIED',
        'method': 'Verified gross uses exact per-seat category mappings. Repeated venue mapping estimates are applied only to confirmed booked seat identities not already included in verified gross.',
        'safety_rules': [
            'Booked seat status is observed from the seat map; only the price mapping may be estimated.',
            'Verified seat identities are excluded from estimated gross by (show_id, seat_key).',
            'Never promote estimated mappings to verified.',
            'Only confirmed booked seats are counted; held, available and unknown seats are excluded.',
            'Method-2 class-sales is independent and is not added to Method-1 totals without separate overlap reconciliation.'
        ],
        'verified_booked_seats': sum(x['verified_booked_seats'] for x in all_venues.values()),
        'verified_gross': round(sum(x['verified_gross'] for x in all_venues.values()), 2),
        'verified_seat_identities_excluded_from_estimates': len(verified_seats),
        'unverified_booked_seats_estimated': sum(x['unverified_booked_seats_estimated'] for x in all_venues.values()),
        'estimated_gross': round(sum(x['estimated_gross'] for x in all_venues.values()), 2),
        'tracked_booked_seats': sum(x['tracked_booked_seats'] for x in all_venues.values()),
        'tracked_gross': round(sum(x['tracked_gross'] for x in all_venues.values()), 2),
        'estimated_area_records': len(show_rows),
        'by_venue': sorted(venues, key=lambda x: x['venue_name'] or ''),
        'by_show_and_area': sorted(show_rows, key=lambda x: (x['venue_name'] or '', x['show_id'], x['seat_area_name'] or ''))
    }
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: payload[k] for k in (
        'run_id', 'verified_booked_seats', 'verified_gross',
        'unverified_booked_seats_estimated', 'estimated_gross',
        'tracked_booked_seats', 'tracked_gross'
    )}, ensure_ascii=False))


if __name__ == '__main__':
    main()
