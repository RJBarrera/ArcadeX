import json
from decimal import Decimal
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import APIRouter, HTTPException
from pydantic import Field, model_validator
from uuid import UUID

from .catalogs import InputModel
from .config import get_settings
from .dependencies import Db, Identity
from .routes import _locations

router = APIRouter(prefix='/route-engine', tags=['rutas'])


class RoutingInput(InputModel):
    location_ids: list[UUID] = Field(min_length=1, max_length=50)
    start_latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    start_longitude: Decimal | None = Field(default=None, ge=-180, le=180)
    end_latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    end_longitude: Decimal | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode='after')
    def coordinate_pairs(self):
        if (self.start_latitude is None) != (self.start_longitude is None) or (self.end_latitude is None) != (self.end_longitude is None):
            raise ValueError('Las coordenadas deben capturarse en pares.')
        return self


def _coordinates(data, locations):
    points = [[float(loc.longitude), float(loc.latitude)] for loc in locations]
    if data.start_latitude is not None:
        points.insert(0, [float(data.start_longitude), float(data.start_latitude)])
    if data.end_latitude is not None:
        points.append([float(data.end_longitude), float(data.end_latitude)])
    if len(points) < 2:
        raise HTTPException(status_code=422, detail='Se requieren al menos dos puntos para calcular un recorrido.')
    return points


def _request(path, body):
    key = get_settings().ors_api_key
    if not key:
        raise HTTPException(status_code=503, detail='El proveedor de recorridos no está configurado. Puedes continuar con una ruta manual.')
    request = Request('https://api.openrouteservice.org' + path, data=json.dumps(body).encode(),
                      headers={'Authorization': key, 'Content-Type': 'application/json'}, method='POST')
    try:
        with urlopen(request, timeout=12) as response:
            return json.load(response)
    except HTTPError as exc:
        if exc.code == 429:
            raise HTTPException(status_code=503, detail='El proveedor alcanzó su límite de solicitudes. Inténtalo más tarde.') from exc
        raise HTTPException(status_code=503, detail='El proveedor no pudo calcular este recorrido.') from exc
    except (URLError, TimeoutError, ValueError) as exc:
        raise HTTPException(status_code=503, detail='El proveedor de recorridos no está disponible.') from exc


def _directions(coordinates):
    data = _request('/v2/directions/driving-car/geojson', {'coordinates': coordinates, 'instructions': False})
    try:
        feature = data['features'][0]
        summary = feature['properties']['summary']
        segments = feature['properties']['segments']
        return {'distance_km': summary['distance'] / 1000, 'duration_seconds': summary['duration'],
                'geometry': feature['geometry'],
                'segments': [{'distance_km': segment['distance'] / 1000, 'duration_seconds': segment['duration']} for segment in segments]}
    except (KeyError, IndexError, TypeError) as exc:
        raise HTTPException(status_code=502, detail='El proveedor devolvió un recorrido inválido.') from exc


@router.post('/calculate')
def calculate(data: RoutingInput, identity: Identity, db: Db):
    if len(set(data.location_ids)) != len(data.location_ids):
        raise HTTPException(status_code=422, detail='Las paradas no pueden repetirse.')
    locations = _locations(db, identity[1].id, data.location_ids)
    coordinates = _coordinates(data, locations)
    return _directions(coordinates)


@router.post('/optimize')
def optimize(data: RoutingInput, identity: Identity, db: Db):
    if len(set(data.location_ids)) != len(data.location_ids):
        raise HTTPException(status_code=422, detail='Las paradas no pueden repetirse.')
    locations = _locations(db, identity[1].id, data.location_ids)
    coordinates = _coordinates(data, locations)
    original = _directions(coordinates)
    matrix = _request('/v2/matrix/driving-car', {'locations': coordinates, 'metrics': ['duration']})
    try:
        durations = matrix['durations']
        remaining = list(range(1, len(coordinates) - 1))
        order = [0]
        while remaining:
            reachable = [i for i in remaining if durations[order[-1]][i] is not None]
            if not reachable:
                raise ValueError('No reachable stop')
            nearest = min(reachable, key=lambda i: durations[order[-1]][i])
            order.append(nearest)
            remaining.remove(nearest)
        order.append(len(coordinates) - 1)
        proposed = _directions([coordinates[i] for i in order])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail='El proveedor no pudo optimizar estas paradas.') from exc
    if proposed['duration_seconds'] >= original['duration_seconds']:
        order = list(range(len(coordinates)))
        proposed = original
    offset = 1 if data.start_latitude is not None else 0
    ordered_stops = [data.location_ids[i - offset] for i in order if offset <= i < offset + len(data.location_ids)]
    return {'original': original, 'suggested': proposed, 'location_ids': ordered_stops}
