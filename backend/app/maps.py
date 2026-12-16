from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import and_, func, select

from .catalogs import MachineStatus
from .dependencies import Db, Identity
from .models import Location, Machine, MachineAssignment, MachineType, Zone

router = APIRouter(prefix='/maps', tags=['mapas'])


@router.get('/locations')
def map_locations(
    identity: Identity,
    db: Db,
    zone_id: UUID | None = None,
    machine_type_id: UUID | None = None,
    operational_status: MachineStatus | None = None,
    search: str | None = None,
):
    _, organization = identity
    org_id = organization.id
    locations = db.execute(
        select(Location, Zone)
        .outerjoin(Zone, and_(Zone.id == Location.zone_id, Zone.organization_id == org_id))
        .where(Location.organization_id == org_id, Location.active.is_(True))
        .order_by(Location.code)
    ).all()
    assignments = db.execute(
        select(MachineAssignment.location_id, Machine, MachineType)
        .join(Machine, and_(
            Machine.id == MachineAssignment.machine_id,
            Machine.organization_id == org_id,
            Machine.active.is_(True),
        ))
        .join(MachineType, and_(
            MachineType.id == Machine.machine_type_id,
            MachineType.organization_id == org_id,
        ))
        .join(Location, and_(
            Location.id == MachineAssignment.location_id,
            Location.organization_id == org_id,
            Location.active.is_(True),
        ))
        .where(MachineAssignment.organization_id == org_id, MachineAssignment.ended_at.is_(None))
        .order_by(Machine.code)
    ).all()
    active_machine_count = db.scalar(
        select(func.count()).select_from(Machine).where(
            Machine.organization_id == org_id, Machine.active.is_(True),
        )
    ) or 0
    zones = db.scalars(select(Zone).where(
        Zone.organization_id == org_id, Zone.active.is_(True),
    ).order_by(Zone.name)).all()
    types = db.scalars(select(MachineType).where(
        MachineType.organization_id == org_id, MachineType.active.is_(True),
    ).order_by(MachineType.name)).all()

    machines_by_location = {}
    for location_id, machine, machine_type in assignments:
        machines_by_location.setdefault(location_id, []).append({
            'id': machine.id, 'code': machine.code, 'type_id': machine_type.id,
            'type': machine_type.name, 'operational_status': machine.operational_status,
        })

    statuses = ('operational', 'maintenance', 'out_of_service')
    metrics = {
        'active_locations': len(locations),
        'geolocated_locations': sum(location.latitude is not None for location, _ in locations),
        'installed_machines': len(assignments),
        'unassigned_machines': active_machine_count - len(assignments),
    }
    metrics['pending_locations'] = metrics['active_locations'] - metrics['geolocated_locations']
    for status in statuses:
        metrics[status] = sum(machine.operational_status == status for _, machine, _ in assignments)

    term = (search or '').strip().casefold()
    result = []
    for location, zone in locations:
        if zone_id and location.zone_id != zone_id:
            continue
        machines = machines_by_location.get(location.id, [])
        location_match = not term or term in location.name.casefold() or term in location.code.casefold()
        matched = [
            machine for machine in machines
            if (not machine_type_id or machine['type_id'] == machine_type_id)
            and (not operational_status or machine['operational_status'] == operational_status)
            and (location_match or term in machine['code'].casefold())
        ]
        if (term and not location_match and not matched) or ((machine_type_id or operational_status) and not matched):
            continue
        counts = {status: sum(m['operational_status'] == status for m in machines) for status in statuses}
        type_counts = {}
        for machine in machines:
            type_counts[machine['type']] = type_counts.get(machine['type'], 0) + 1
        result.append({
            'id': location.id, 'code': location.code, 'name': location.name,
            'address': location.address, 'zone_id': location.zone_id,
            'zone': {'id': zone.id, 'name': zone.name} if zone else None,
            'latitude': location.latitude, 'longitude': location.longitude,
            'commission_percent': location.commission_percent,
            'total_machines': len(machines), 'filtered_machines': len(matched),
            'status_counts': counts, 'type_counts': type_counts, 'machines': machines,
            'matched_machine_ids': [machine['id'] for machine in matched],
        })
    return {
        'items': result, 'metrics': metrics,
        'zones': [{'id': zone.id, 'name': zone.name} for zone in zones],
        'machine_types': [{'id': item.id, 'name': item.name} for item in types],
    }
