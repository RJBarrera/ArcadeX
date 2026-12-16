import {useEffect, useMemo, useRef, useState} from 'react';
import {MapContainer, useMap, useMapEvents} from 'react-leaflet';
import {Crosshair, Layers, List, Maximize, Plus, Search, X} from 'lucide-react';
import L from 'leaflet';
import 'leaflet.markercluster';
import 'leaflet.markercluster/dist/MarkerCluster.css';
import 'leaflet.markercluster/dist/MarkerCluster.Default.css';
import {api} from './api';
import {defaultCenter, MapTiles, pointIcon, providers} from './map-common';
import './maps.css';

const statusNames = {operational: 'Operativa', maintenance: 'En mantenimiento', out_of_service: 'Fuera de servicio'};
const colors = {empty: '#94a3b8', operational: '#00d4aa', maintenance: '#facc15', out_of_service: '#fb7185'};

function locationStatus(location) {
  if (!location.total_machines) return 'empty';
  if (location.status_counts.out_of_service) return 'out_of_service';
  if (location.status_counts.maintenance) return 'maintenance';
  return 'operational';
}

const locationStatusNames = {empty: 'Sin máquinas', operational: 'Operativas', maintenance: 'Mantenimiento', out_of_service: 'Fuera de servicio'};

function markerIcon(location) {
  const count = Number(location.total_machines);
  return L.divIcon({
    className: 'arcade-marker',
    html: `<svg width="48" height="58" viewBox="0 0 48 58" aria-hidden="true"><path fill="${colors[locationStatus(location)]}" stroke="#0b1120" stroke-width="2" d="M8 3h32v39H29l-5 12-5-12H8z"/><rect x="13" y="8" width="22" height="15" rx="2" fill="#101827"/><path d="M14 30h7m-3.5-3.5v7" stroke="#101827" stroke-width="2"/><circle cx="31" cy="29" r="2" fill="#101827"/><circle cx="35" cy="33" r="2" fill="#101827"/></svg><span>${count}</span>`,
    iconSize: [48, 58], iconAnchor: [24, 55]
  });
}

function clusterIcon(cluster) {
  const statuses = cluster.getAllChildMarkers().map(marker => marker.options.locationStatus);
  const status = ['out_of_service', 'maintenance', 'operational', 'empty'].find(value => statuses.includes(value));
  const count = cluster.getChildCount();
  return L.divIcon({
    className: `map-cluster map-cluster--${status}`,
    html: `<span aria-label="${count} establecimientos agrupados, ${locationStatusNames[status]}">${count}</span>`,
    iconSize: [52, 52]
  });
}

function MapController({items, selected, editing, pending, onSelect, onPoint}) {
  const map = useMap();
  const lastFit = useRef(false);
  const validPoint = pending && pending.every(value => value !== '' && Number.isFinite(Number(value))) &&
    Math.abs(Number(pending[0])) <= 90 && Math.abs(Number(pending[1])) <= 180
    ? pending.map(Number) : null;
  useMapEvents({click: event => {
    if (editing) onPoint([event.latlng.lat.toFixed(6), event.latlng.lng.toFixed(6)]);
  }});
  useEffect(() => {
    const group = L.markerClusterGroup({maxClusterRadius: 45, showCoverageOnHover: false, iconCreateFunction: clusterIcon});
    const markers = [];
    for (const item of items) {
      if (item.latitude == null || item.longitude == null) continue;
      const position = editing && selected === item.id && validPoint ? validPoint : [Number(item.latitude), Number(item.longitude)];
      const marker = L.marker(position, {
        icon: markerIcon(item),
        title: `${item.name} (${item.code})`,
        alt: `Establecimiento ${item.name}`,
        locationStatus: locationStatus(item),
        draggable: editing && selected === item.id,
        keyboard: true
      });
      marker.on('add', () => marker.getElement()?.setAttribute('aria-label', `Establecimiento ${item.name}, ${item.total_machines} máquinas`));
      marker.on('click', () => onSelect(item.id));
      marker.on('dragend', () => {
        const point = marker.getLatLng();
        onPoint([point.lat.toFixed(6), point.lng.toFixed(6)]);
      });
      group.addLayer(marker);
      markers.push(marker);
    }
    map.addLayer(group);
    const pendingMarker = editing && validPoint && !items.some(item => item.id === selected)
      ? L.marker(validPoint, {icon: pointIcon, interactive: false}).addTo(map) : null;
    if (!lastFit.current && markers.length) {
      map.fitBounds(L.featureGroup(markers).getBounds().pad(0.18), {maxZoom: 15});
      lastFit.current = true;
    }
    return () => { map.removeLayer(group); if (pendingMarker) map.removeLayer(pendingMarker); };
  }, [map, items, selected, editing, pending, onSelect, onPoint]);
  useEffect(() => {
    const observer = new ResizeObserver(() => map.invalidateSize());
    observer.observe(map.getContainer());
    return () => observer.disconnect();
  }, [map]);
  return null;
}

function MapMove({target}) {
  const map = useMap();
  useEffect(() => {
    if (target) map.setView(target.position, 16);
  }, [map, target]);
  return null;
}

export function ArcadeMap({token, onNavigate, onDataChanged}) {
  const [data, setData] = useState(null);
  const [search, setSearch] = useState('');
  const [zone, setZone] = useState('');
  const [type, setType] = useState('');
  const [status, setStatus] = useState('');
  const [selected, setSelected] = useState(null);
  const [editing, setEditing] = useState(false);
  const [creating, setCreating] = useState(false);
  const [pending, setPending] = useState(null);
  const [target, setTarget] = useState(null);
  const [provider, setProvider] = useState(0);
  const [panelOpen, setPanelOpen] = useState(() => !window.matchMedia('(max-width: 760px)').matches);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [tileError, setTileError] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [routeLocations, setRouteLocations] = useState([]);
  const mapSection = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams();
    if (search.trim()) params.set('search', search.trim());
    if (zone) params.set('zone_id', zone);
    if (type) params.set('machine_type_id', type);
    if (status) params.set('operational_status', status);
    setLoading(true);
    setError('');
    api(`/maps/locations?${params}`, {token, signal: controller.signal}).then(setData).catch(e => {
      if (!controller.signal.aborted) setError(e.message);
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [token, search, zone, type, status, refresh]);

  const items = data?.items || [];
  const selectedLocation = items.find(item => item.id === selected);
  const geolocated = useMemo(() => items.filter(item => item.latitude != null && item.longitude != null), [data]);
  const selectLocation = useMemo(() => id => {
    setSelected(id);
    setEditing(false);
    setCreating(false);
    setPending(null);
    setPanelOpen(true);
  }, []);
  const choosePoint = useMemo(() => point => setPending(point), []);
  function focus(item) {
    selectLocation(item.id);
    if (item.latitude != null) setTarget({position: [Number(item.latitude), Number(item.longitude)]});
  }
  function gps() {
    if (!navigator.geolocation) { setError('El navegador no admite ubicación GPS.'); return; }
    setError('');
    navigator.geolocation.getCurrentPosition(position => {
      const point = [position.coords.latitude.toFixed(6), position.coords.longitude.toFixed(6)];
      setTarget({position: point.map(Number)});
      if (editing || creating) setPending(point);
    }, reason => setError(reason.code === reason.PERMISSION_DENIED
      ? 'Permiso de ubicación denegado. Puedes seleccionar el punto o introducir coordenadas manualmente.'
      : 'No se pudo obtener tu ubicación. Inténtalo de nuevo o selecciona un punto.'), {enableHighAccuracy: true, timeout: 10000});
  }
  async function savePosition() {
    if (!selectedLocation || !pending || !window.confirm(`¿Guardar la nueva ubicación de ${selectedLocation.name}?`)) return;
    setBusy(true);
    setError('');
    try {
      const current = await api(`/catalogs/locations/${selectedLocation.id}`, {token});
      await api(`/catalogs/locations/${selectedLocation.id}`, {token, method: 'PUT', body: {
        code: current.code, name: current.name, zone_id: current.zone_id,
        address: current.address, commission_percent: current.commission_percent,
        latitude: Number(pending[0]), longitude: Number(pending[1])
      }});
      setEditing(false);
      setPending(null);
      setRefresh(value => value + 1);
      onDataChanged();
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  async function fullscreen() {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else if (mapSection.current?.requestFullscreen) await mapSection.current.requestFullscreen();
      else setError('La pantalla completa no está disponible en este navegador.');
    } catch {
      setError('No fue posible activar la pantalla completa.');
    }
  }

  return <section className="maps-view">
    <div className="catalog-heading"><div><p className="eyebrow">OPERACIÓN</p><h1>ArcadeX Maps</h1><p>Ubicaciones y máquinas de tu empresa.</p></div><div className="map-heading-actions"><button className="secondary" disabled={!routeLocations.length} onClick={() => onNavigate('routes', {locationIds:routeLocations})}>Crear ruta ({routeLocations.length})</button><button className="primary catalog-create" onClick={() => {setCreating(true); setEditing(false); setSelected(null); setPending(null);}}><Plus size={18} aria-hidden="true"/> Nuevo establecimiento</button></div></div>
    {error && <p className="catalog-alert" role="alert">{error}</p>}
    {tileError && <p className="catalog-alert" role="alert">No se pudo cargar la cartografía. Los catálogos y la captura manual siguen disponibles.</p>}
    {loading && <p role="status">Cargando ubicaciones…</p>}
    {data && <>
      <div className="map-metrics">
        {[['Establecimientos activos', data.metrics.active_locations], ['Geolocalizados', data.metrics.geolocated_locations], ['Pendientes', data.metrics.pending_locations], ['Máquinas instaladas', data.metrics.installed_machines], ['Operativas', data.metrics.operational], ['Mantenimiento', data.metrics.maintenance], ['Fuera de servicio', data.metrics.out_of_service], ['Sin asignar', data.metrics.unassigned_machines]].map(([label, value]) => <div key={label}><small>{label}</small><strong>{value}</strong></div>)}
      </div>
      <div className="map-filters">
        <label className="map-search">Buscar<span><Search size={16} aria-hidden="true"/><input value={search} onChange={e => setSearch(e.target.value)} placeholder="Establecimiento o máquina"/></span></label>
        <label>Zona<select value={zone} onChange={e => setZone(e.target.value)}><option value="">Todas</option>{data.zones.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        <label>Tipo<select value={type} onChange={e => setType(e.target.value)}><option value="">Todos</option>{data.machine_types.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        <label>Estado<select value={status} onChange={e => setStatus(e.target.value)}><option value="">Todos</option>{Object.entries(statusNames).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></label>
        {(search || zone || type || status) && <button type="button" className="map-clear" onClick={() => {setSearch(''); setZone(''); setType(''); setStatus('');}}><X size={15} aria-hidden="true"/> Limpiar filtros</button>}
      </div>
      <p className="map-note">Indicadores generales · Marcadores filtrados; color y contador según el total de máquinas.</p>
      {!data.metrics.geolocated_locations && <div className="map-empty">No hay establecimientos geolocalizados. Crea uno o selecciona un establecimiento sin coordenadas para ubicarlo.</div>}
      <div className="map-layout" ref={mapSection}>
        <div className="map-canvas">
          <div className="map-tools">
            <button type="button" className="map-tool" onClick={gps} title="Mi ubicación GPS" aria-label="Mi ubicación GPS"><Crosshair size={19} aria-hidden="true"/></button>
            <button type="button" className="map-tool" onClick={fullscreen} title="Pantalla completa" aria-label="Pantalla completa"><Maximize size={19} aria-hidden="true"/></button>
            <button type="button" className="map-tool" onClick={() => setPanelOpen(!panelOpen)} title="Establecimientos" aria-label="Establecimientos" aria-expanded={panelOpen && !editing && !creating}><List size={19} aria-hidden="true"/></button>
            <label className="map-provider" title="Cartografía"><Layers size={18} aria-hidden="true"/><select aria-label="Cartografía" value={provider} onChange={e => {setProvider(Number(e.target.value)); setTileError(false);}}>{providers.map((item, index) => <option key={item.name} value={index}>{item.name}</option>)}</select></label>
          </div>
          <MapContainer center={defaultCenter} zoom={5} scrollWheelZoom aria-label="Mapa de establecimientos">
            <MapTiles provider={providers[provider]} onError={() => setTileError(true)}/>
            <MapController items={geolocated} selected={selected} editing={editing || creating} pending={pending} onSelect={selectLocation} onPoint={choosePoint}/>
            <MapMove target={target}/>
          </MapContainer>
          {(editing || creating) && <div className="map-edit">
            <strong>{creating ? 'Selecciona la ubicación del nuevo establecimiento' : `Editar ubicación: ${selectedLocation?.name}`}</strong>
            <p>Haz clic en el mapa, arrastra el marcador o usa GPS. También puedes capturar coordenadas manualmente.</p>
            <label>Latitud<input type="number" step="0.000001" min="-90" max="90" value={pending?.[0] ?? ''} onChange={e => setPending([e.target.value, pending?.[1] ?? ''])}/></label>
            <label>Longitud<input type="number" step="0.000001" min="-180" max="180" value={pending?.[1] ?? ''} onChange={e => setPending([pending?.[0] ?? '', e.target.value])}/></label>
            <button className="secondary" onClick={() => {setEditing(false); setCreating(false); setPending(null);}}>Cancelar</button>
            <button className="secondary" disabled={busy || !pending || pending.some(value => value === '' || !Number.isFinite(Number(value))) || Math.abs(Number(pending[0])) > 90 || Math.abs(Number(pending[1])) > 180} onClick={() => creating ? onNavigate('locations', {create: true, latitude: pending[0], longitude: pending[1]}) : savePosition()}>{creating ? 'Continuar al formulario' : busy ? 'Guardando…' : 'Guardar ubicación'}</button>
            {creating && <button className="secondary" onClick={() => onNavigate('locations', {create: true})}>Continuar sin coordenadas</button>}
          </div>}
          <div className="map-legend" aria-label="Leyenda">{Object.entries(locationStatusNames).reverse().map(([key, label]) => <span key={key}><i className={`map-status-dot map-status--${key}`} aria-hidden="true"/>{label}</span>)}</div>
        </div>
        {panelOpen && !editing && !creating && <aside className={`map-panel${selectedLocation ? ' has-selection' : ''}`} aria-label="Panel de establecimientos">
          {selectedLocation && !creating ? <div className="map-detail">
            <button className="secondary" onClick={() => setSelected(null)}>Volver a la lista</button>
            <h2>{selectedLocation.name}</h2><p>{selectedLocation.code} · {selectedLocation.zone?.name || 'Sin zona'}</p><p>{selectedLocation.address || 'Sin dirección'}</p>
            <p><strong>{selectedLocation.total_machines}</strong> máquinas totales · <strong>{selectedLocation.filtered_machines}</strong> coinciden</p>
            <p>Comisión: {Number(selectedLocation.commission_percent).toLocaleString('es-MX')}%</p>
            <p>Tipos: {Object.entries(selectedLocation.type_counts).map(([name, count]) => `${name} (${count})`).join(', ') || 'Ninguno'}</p>
            <p>Estados: {Object.entries(selectedLocation.status_counts).map(([key, count]) => `${statusNames[key]}: ${count}`).join(' · ')}</p>
            <ul>{selectedLocation.machines.map(machine => <li key={machine.id}>{machine.code} · {machine.type} · {statusNames[machine.operational_status]}{!selectedLocation.matched_machine_ids.includes(machine.id) && ' (fuera del filtro)'}</li>)}</ul>
            <button className="secondary" onClick={() => onNavigate('locations', {search: selectedLocation.code})}>Ver establecimiento</button>
            <button className="secondary" onClick={() => onNavigate('collections', {locationId:selectedLocation.id})}>Registrar cortes</button>
            <button className="secondary" onClick={() => onNavigate('collections', {tab:'history',locationId:selectedLocation.id})}>Historial de cortes</button>
            <button className="secondary" onClick={() => {setEditing(true); setCreating(false); setPending(selectedLocation.latitude == null ? null : [String(selectedLocation.latitude), String(selectedLocation.longitude)]);}}>Editar ubicación</button>
            {selectedLocation.latitude != null && <label className="map-route-choice"><input type="checkbox" checked={routeLocations.includes(selectedLocation.id)} onChange={e => setRouteLocations(current => e.target.checked ? [...current,selectedLocation.id] : current.filter(id => id !== selectedLocation.id))}/> Añadir a nueva ruta</label>}
            {selectedLocation.latitude != null && <a className="secondary" href={`https://www.openstreetmap.org/directions?to=${encodeURIComponent(`${selectedLocation.latitude},${selectedLocation.longitude}`)}`} target="_blank" rel="noopener noreferrer">Cómo llegar</a>}
          </div> : <div className="map-panel-heading"><h2>Establecimientos</h2><span>{items.length}</span></div>}
          <div className="map-panel-list">{items.length === 0 && <p>No hay resultados para los filtros seleccionados.</p>}{[true, false].map(hasCoordinates => {
            const group = items.filter(item => (item.latitude != null && item.longitude != null) === hasCoordinates);
            return group.length > 0 && <div key={String(hasCoordinates)}><h3>{hasCoordinates ? 'En el mapa' : 'Sin coordenadas'}</h3>{group.map(item => {
              const state = locationStatus(item);
              return <button key={item.id} className={`map-list-item${selected === item.id ? ' is-selected' : ''}`} aria-pressed={selected === item.id} onClick={() => focus(item)}>
                <span className="map-item-title"><strong>{item.name}</strong><span className="map-item-count">{item.total_machines} máq.</span></span>
                <span className="map-item-meta"><span>{item.code}</span><span><i className={`map-status-dot map-status--${state}`} aria-hidden="true"/>{locationStatusNames[state]}</span></span>
              </button>;
            })}</div>;
          })}</div>
        </aside>}
      </div>
    </>}
  </section>;
}
