import {useEffect, useState} from 'react';
import {MapContainer, Marker, TileLayer, useMap, useMapEvents} from 'react-leaflet';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';

export const defaultCenter = [19.4326, -99.1332];
export const providers = [
  {
    name: 'OpenStreetMap',
    url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    maxZoom: 19
  },
  ...(import.meta.env.VITE_MAP_TILE_URL && import.meta.env.VITE_MAP_TILE_ATTRIBUTION ? [{
    name: import.meta.env.VITE_MAP_TILE_NAME || 'Cartografía configurada',
    url: import.meta.env.VITE_MAP_TILE_URL,
    attribution: import.meta.env.VITE_MAP_TILE_ATTRIBUTION,
    maxZoom: 19
  }] : [])
];

export const pointIcon = L.divIcon({
  className: 'coordinate-marker',
  html: '<span aria-hidden="true"></span>',
  iconSize: [24, 24],
  iconAnchor: [12, 12]
});

export function MapTiles({provider, onError}) {
  return <TileLayer
    key={provider.url}
    url={provider.url}
    attribution={provider.attribution}
    maxZoom={provider.maxZoom}
    eventHandlers={{tileerror: onError}}
  />;
}

function PickerEvents({onChange}) {
  useMapEvents({click: event => onChange([event.latlng.lat.toFixed(6), event.latlng.lng.toFixed(6)])});
  return null;
}

function Recenter({position}) {
  const map = useMap();
  useEffect(() => {
    if (position) map.setView(position, Math.max(map.getZoom(), 14));
  }, [map, position?.[0], position?.[1]]);
  return null;
}

export function CoordinatePicker({latitude, longitude, onChange}) {
  const [tileError, setTileError] = useState(false);
  const lat = Number(latitude), lng = Number(longitude);
  const position = latitude !== '' && longitude !== '' && latitude != null && longitude != null &&
    Number.isFinite(lat) && Number.isFinite(lng) && Math.abs(lat) <= 90 && Math.abs(lng) <= 180 ? [lat, lng] : null;
  return <div className="coordinate-picker">
    <p>Selecciona un punto en el mapa o introduce las coordenadas manualmente.</p>
    {tileError && <p role="alert" className="catalog-alert">No se pudo cargar la cartografía. Puedes introducir las coordenadas manualmente.</p>}
    <MapContainer center={position || defaultCenter} zoom={position ? 14 : 5} scrollWheelZoom={false} aria-label="Selector de coordenadas">
      <MapTiles provider={providers[0]} onError={() => setTileError(true)}/>
      <PickerEvents onChange={onChange}/>
      <Recenter position={position}/>
      {position && <Marker position={position} icon={pointIcon} interactive={false}/>}
    </MapContainer>
  </div>;
}
