"""Reconciliation checks between lead receipts and trainer copies."""

from ..contracts import fingerprint


def inspect_delivery(reservation, record, sealed):
    discrepancies = []
    if reservation['seal'] != sealed['digest']:
        discrepancies.append('reservation_seal')
    if reservation['lead'] not in reservation['keys'][:1]:
        discrepancies.append('reservation_lead')
    if len(reservation['keys']) != sealed['size']:
        discrepancies.append('reservation_size')
    if record is None:
        return discrepancies
    if record['seal'] != reservation['seal'] or record['ordinal'] != reservation['ordinal']:
        discrepancies.append('delivery_identity')
    if record['trainer'] != reservation['trainer'] or record['lead'] != reservation['lead']:
        discrepancies.append('delivery_owner')
    if record['state'] == 'ready':
        expected = fingerprint({key: value for key, value in record.items() if key != 'checksum'})
        if expected != record['checksum']:
            discrepancies.append('manifest_checksum')
        if [clip['key'] for clip in record['clips']] != reservation['keys']:
            discrepancies.append('manifest_order')
        if list(record.get('replicas', [])) != list(reservation.get('replicas', [])):
            discrepancies.append('manifest_replicas')
        offset = 0
        for clip in record['clips']:
            if (clip['batch_start'], clip['batch_stop']) != (offset, offset + clip['frames']):
                discrepancies.append('manifest_extent')
                break
            offset += clip['frames']
        if offset != record['frames']:
            discrepancies.append('manifest_size')
    if record['state'] == 'blocked' and not record['unavailable']:
        discrepancies.append('missing_stop_reason')
    return discrepancies


def assignment_totals(evidence_rows):
    result = {'holding': 0, 'ready': 0, 'blocked': 0, 'assigned_frames': 0}
    for _, record in evidence_rows:
        if record is None:
            result['holding'] += 1
            continue
        state = record['state']
        result[state] += 1
        if state == 'ready':
            result['assigned_frames'] += record['frames']
    return result


def summarize_ticket(records):
    trainers = sorted({item['trainer'] for item in records})
    leads = sorted({item['lead'] for item in records})
    states = {state: 0 for state in ('holding', 'ready', 'blocked')}
    for item in records:
        states[item['state']] += 1
    return {'trainers': trainers, 'leads': leads, 'states': states, 'consistent_lead': len(leads) <= 1}


def reconcile_sources(usage, workers):
    right = {entry['worker']: entry for entry in usage}
    result = []
    for worker in workers:
        label = worker['worker']
        measured = right.get(label)
        result.append({
            'worker': label,
            'sealed_frames': worker['sealed_frames'],
            'available_frames': worker['available_frames'],
            'consumed_frames': 0 if measured is None else measured['consumed_frames'],
            'uses': 0 if measured is None else measured['uses'],
        })
    return result


def seal_account(sealed, frame_totals):
    clips = sealed['entries']
    known = sum(clip['frames'] for clip in clips)
    return {
        'inventory_matches_seal': known == frame_totals['sealed_frames'],
        'availability_balanced': frame_totals['available_frames'] + frame_totals['withdrawn_frames'] == known,
        'population_matches_seal': len(clips) == sealed['population'],
    }
