import {useEffect, useMemo, useState} from 'react';
import {MapContainer, Marker, Polyline, useMap} from 'react-leaflet';
import L from 'leaflet';
import {ArrowDown, ArrowUp, Copy, MapPin, Pencil, Play, Plus, Trash2} from 'lucide-react';
import {api} from './api';
import {defaultCenter, MapTiles, providers} from './map-common';
import './routes.css';

const emptyRoute = {code:'', name:'', description:'', location_ids:[], start_latitude:'', start_longitude:'', end_latitude:'', end_longitude:''};
const visitNames = {pending:'Pendiente', visited:'Visitado', skipped:'Omitido'};
const eventNames = {visited:'Visita registrada', skipped:'Parada omitida', recovered:'Parada recuperada'};
const machineStatusNames = {operational:'Operativa', maintenance:'Mantenimiento', out_of_service:'Fuera de servicio'};
const noCandidates = [];

function Fit({points}) {
  const map = useMap();
  useEffect(() => {
    if (points.length) map.fitBounds(points, {padding:[35,35], maxZoom:15, animate:false});
  }, [map, points]);
  return null;
}

function RouteMap({stops, geometry, onSelect, candidates = noCandidates, start = null, end = null}) {
  const [tileError, setTileError] = useState(false);
  const points = useMemo(() => stops.filter(item => item.latitude != null && item.longitude != null)
    .map(item => [Number(item.latitude), Number(item.longitude)]), [stops]);
  const routePoints = useMemo(() => [...(start || []), ...points, ...(end || [])], [points, start, end]);
  const fitPoints = useMemo(() => routePoints.length ? routePoints : candidates.map(item => [Number(item.latitude), Number(item.longitude)]), [routePoints, candidates]);
  const candidatesToShow = candidates.filter(item => !stops.some(stop => stop.id === item.id));
  const line = geometry?.coordinates?.map(([lng, lat]) => [lat, lng]) || routePoints;
  return <div className="routes-map">
    <MapContainer center={defaultCenter} zoom={5} scrollWheelZoom zoomAnimation={false} fadeAnimation={false} aria-label="Mapa del recorrido">
      <MapTiles provider={providers[0]} onError={() => setTileError(true)}/>
      <Fit points={fitPoints}/>
      {line.length > 1 && <Polyline positions={line} pathOptions={{color:'#00d4aa', weight:4, dashArray:geometry ? undefined : '8 8'}}/>}
      {start && <Marker position={start[0]} icon={L.divIcon({className:'route-marker endpoint', html:'<span>I</span>', iconSize:[32,32]})} title="Inicio" eventHandlers={{add:event => event.target.getElement()?.setAttribute('aria-label', 'Inicio del recorrido')}}/>}
      {end && <Marker position={end[0]} icon={L.divIcon({className:'route-marker endpoint', html:'<span>R</span>', iconSize:[32,32]})} title="Retorno" eventHandlers={{add:event => event.target.getElement()?.setAttribute('aria-label', 'Retorno del recorrido')}}/>}
      {stops.map((stop, index) => stop.latitude != null && stop.longitude != null && <Marker key={stop.id || stop.location_id}
        position={[Number(stop.latitude), Number(stop.longitude)]}
        icon={L.divIcon({className:`route-marker ${stop.status || 'pending'}`, html:`<span aria-label="Parada ${index + 1}">${index + 1}</span>`, iconSize:[32,32]})}
        title={`${index + 1}. ${stop.name}`} eventHandlers={{add:event => event.target.getElement()?.setAttribute('aria-label', `Parada ${index + 1}: ${stop.name}`), ...(onSelect ? {click:() => onSelect(stop)} : {})}}/>)}
      {candidatesToShow.map(stop => <Marker key={stop.id} position={[Number(stop.latitude), Number(stop.longitude)]}
        icon={L.divIcon({className:'route-marker candidate', html:'<span>+</span>', iconSize:[32,32]})}
        title={`Agregar ${stop.name}`} eventHandlers={{click:() => onSelect(stop), add:event => event.target.getElement()?.setAttribute('aria-label', `Agregar ${stop.name}`)}}/>)}
    </MapContainer>
    {tileError && <p className="catalog-alert" role="alert">No se pudo cargar la cartografía. La lista y la captura manual siguen disponibles.</p>}
    {!geometry && routePoints.length > 1 && <span className="routes-map-note">Línea aproximada, no representa un trayecto vial.</span>}
  </div>;
}

function payloadFor(form) {
  const result = {...form};
  for (const key of ['start_latitude','start_longitude','end_latitude','end_longitude']) result[key] = result[key] === '' || result[key] == null ? null : Number(result[key]);
  return result;
}

function validPoint(latitude, longitude) {
  if (latitude == null || latitude === '' || longitude == null || longitude === '') return null;
  const lat = Number(latitude), lng = Number(longitude);
  return Number.isFinite(lat) && Number.isFinite(lng) && Math.abs(lat) <= 90 && Math.abs(lng) <= 180 ? [[lat,lng]] : null;
}

export function SmartRoutes({token, onDataChanged, initialIntent, onNavigate}) {
  const [tab, setTab] = useState(initialIntent?.locationIds ? 'builder' : 'routes');
  const [routes, setRoutes] = useState([]);
  const [locations, setLocations] = useState([]);
  const [zones, setZones] = useState([]);
  const [runs, setRuns] = useState([]);
  const [form, setForm] = useState({...emptyRoute, location_ids:initialIntent?.locationIds || []});
  const [editing, setEditing] = useState(null);
  const [storedStops, setStoredStops] = useState([]);
  const [run, setRun] = useState(null);
  const [search, setSearch] = useState('');
  const [zone, setZone] = useState('');
  const [historyFilter, setHistoryFilter] = useState({route_id:'',status:'',date_from:'',date_to:''});
  const [estimate, setEstimate] = useState(null);
  const [suggestion, setSuggestion] = useState(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(null);
  const [elapsed, setElapsed] = useState(Date.now());

  async function load(resume = false) {
    const [routeData, mapData, runData] = await Promise.all([
      api('/routes?active=all', {token}), api('/maps/locations', {token}), api('/routes/runs?status=in_progress', {token})
    ]);
    setRoutes(routeData.items); setLocations(mapData.items); setZones(mapData.zones);
    if (resume && initialIntent?.activeRun && runData.items.length) {setRun(runData.items[0]); setTab('run');}
  }
  useEffect(() => {load(true).catch(e => setError(e.message));}, [token]);
  useEffect(() => {
    if (!run || run.status !== 'in_progress') return;
    const timer = setInterval(() => setElapsed(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [run?.id, run?.status]);
  const selected = useMemo(() => form.location_ids.map(id => locations.find(item => item.id === id) || storedStops.find(item => item.id === id)).filter(Boolean), [form.location_ids, locations, storedStops]);
  const eligible = useMemo(() => locations.filter(item => item.latitude != null && item.longitude != null &&
    (!zone || item.zone_id === zone) && `${item.name} ${item.code}`.toLowerCase().includes(search.toLowerCase())), [locations, zone, search]);
  const routing = useMemo(() => {
    const data = payloadFor(form);
    delete data.code; delete data.name; delete data.description;
    return data;
  }, [form.location_ids, form.start_latitude, form.start_longitude, form.end_latitude, form.end_longitude]);
  useEffect(() => {
    setEstimate(null); setSuggestion(null);
    if (tab !== 'builder' || form.location_ids.length + (form.start_latitude !== '' && form.start_longitude !== '' ? 1 : 0) + (form.end_latitude !== '' && form.end_longitude !== '' ? 1 : 0) < 2) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      api('/route-engine/calculate', {token, method:'POST', body:routing, signal:controller.signal})
        .then(data => {setEstimate(data); setNotice('');})
        .catch(e => {if (!controller.signal.aborted) setNotice(`${e.message} Se muestra una línea aproximada.`);});
    }, 500);
    return () => {clearTimeout(timer); controller.abort();};
  }, [routing, tab, token]);

  function update(key, value) {setForm(current => ({...current, [key]:value}));}
  function toggle(id) {setForm(current => ({...current, location_ids:current.location_ids.includes(id) ? current.location_ids.filter(item => item !== id) : [...current.location_ids,id]}));}
  function move(from, to) {
    if (to < 0 || to >= form.location_ids.length || from === to) return;
    const list = [...form.location_ids]; list.splice(to, 0, list.splice(from, 1)[0]); update('location_ids',list);
  }
  function openBuilder(route, duplicate = false) {
    setError(''); setNotice(''); setEstimate(null); setSuggestion(null);
    setEditing(route && !duplicate ? route.id : null);
    setStoredStops(route ? route.stops.map(stop => ({...stop, id:stop.location_id, total_machines:0, unavailable:true})) : []);
    setForm(route ? {code:duplicate ? '' : route.code, name:duplicate ? `${route.name} (copia)` : route.name, description:route.description || '',
      location_ids:route.stops.map(item => item.location_id), start_latitude:route.start_latitude ?? '', start_longitude:route.start_longitude ?? '',
      end_latitude:route.end_latitude ?? '', end_longitude:route.end_longitude ?? ''} : {...emptyRoute, location_ids:[]});
    setTab('builder');
  }
  async function save(event) {
    event.preventDefault(); setBusy(true); setError('');
    try {
      await api(editing ? `/routes/${editing}` : '/routes', {token, method:editing ? 'PUT' : 'POST', body:payloadFor(form)});
      await load(); onDataChanged(); setTab('routes'); setNotice('Ruta guardada.');
    } catch (e) {setError(e.message);} finally {setBusy(false);}
  }
  async function optimize() {
    setBusy(true); setError('');
    try {setSuggestion(await api('/route-engine/optimize', {token, method:'POST', body:routing}));}
    catch (e) {setError(e.message);} finally {setBusy(false);}
  }
  async function toggleActive(route) {
    if (!window.confirm(`${route.active ? 'Desactivar' : 'Reactivar'} ${route.name}?`)) return;
    setBusy(true); setError('');
    try {await api(`/routes/${route.id}`, {token, method:'PATCH', body:{active:!route.active}}); await load(); onDataChanged();}
    catch (e) {setError(e.message);} finally {setBusy(false);}
  }
  async function start(route) {
    setBusy(true); setError('');
    try {
      const current = await api(`/routes/${route.id}/start`, {token, method:'POST'});
      setRun(current); setNotice(current.warning || 'Recorrido iniciado.'); setTab('run'); onDataChanged();
    } catch (e) {setError(e.message);} finally {setBusy(false);}
  }
  async function loadHistory(filters = historyFilter) {
    setBusy(true); setError('');
    try {
      const params = new URLSearchParams(Object.entries(filters).filter(([, value]) => value));
      setRuns((await api(`/routes/runs?${params}`, {token})).items); setTab('history');
    } catch (e) {setError(e.message);} finally {setBusy(false);}
  }
  async function visit(item, action) {
    let observations = null, reason = null;
    if (action === 'visited') {
      observations = window.prompt('Observaciones (opcional):', '');
      if (observations === null) return;
    }
    if (action === 'skipped') {
      reason = window.prompt('Motivo de omisión:');
      if (reason === null) return;
      if (!reason.trim()) {setError('Indica el motivo de la omisión.'); return;}
    }
    setBusy(true); setError('');
    try {
      setRun(await api(`/routes/runs/${run.id}/visits/${item.id}`, {token, method:'POST', body:{action, observations, skip_reason:reason}}));
      onDataChanged();
    } catch (e) {setError(e.message);} finally {setBusy(false);}
  }
  async function finish(action) {
    if (!window.confirm(action === 'cancel' ? '¿Cancelar el recorrido y conservar su historial?' : '¿Finalizar el recorrido?')) return;
    setBusy(true); setError('');
    try {setRun(await api(`/routes/runs/${run.id}/finish?action=${action}`, {token, method:'POST'})); onDataChanged(); await load();}
    catch (e) {setError(e.message);} finally {setBusy(false);}
  }

  const currentStops = tab === 'run' && run ? run.visits : selected;
  const source = tab === 'run' && run ? run : form;
  const startPoint = useMemo(() => validPoint(source.start_latitude, source.start_longitude), [source.start_latitude, source.start_longitude]);
  const endPoint = useMemo(() => validPoint(source.end_latitude, source.end_longitude), [source.end_latitude, source.end_longitude]);
  const pending = run?.visits.find(item => item.status === 'pending');
  const resolved = run?.visits.filter(item => item.status !== 'pending').length || 0;
  const minutes = run ? Math.max(0, Math.floor(((run.finished_at ? new Date(run.finished_at).getTime() : elapsed) - new Date(run.started_at).getTime()) / 60000)) : 0;
  return <section className="routes-view">
    <div className="catalog-heading"><div><p className="eyebrow">OPERACIÓN</p><h1>Smart Routes</h1><p>Planifica y da seguimiento a tus recorridos.</p></div><button className="primary catalog-create" onClick={() => openBuilder()}><Plus size={18}/> Nueva ruta</button></div>
    <nav className="routes-tabs" aria-label="Secciones de rutas">
      <button className={tab === 'routes' ? 'active' : ''} onClick={() => setTab('routes')}>Rutas</button>
      <button className={tab === 'history' ? 'active' : ''} onClick={() => loadHistory()}>Historial y recorridos</button>
      {run && <button className={tab === 'run' ? 'active' : ''} onClick={() => setTab('run')}>Recorrido actual</button>}
    </nav>
    {error && <p className="catalog-alert" role="alert">{error}</p>}
    {notice && <p className="catalog-notice" role="status">{notice}</p>}
    {tab === 'routes' && <div className="route-cards">{routes.map(route => <article key={route.id} className="route-card">
      <small>{route.code} · {route.active ? 'Activa' : 'Inactiva'}</small><h2>{route.name}</h2><p>{route.description || 'Sin descripción'}</p><p>{route.stops.length} establecimientos · {route.stops.reduce((sum, stop) => sum + (locations.find(item => item.id === stop.location_id)?.total_machines || 0), 0)} máquinas activas</p>
      <div className="route-actions"><button className="secondary" disabled={!route.active || busy} onClick={() => start(route)}><Play size={16}/> Iniciar</button>
        <button className="secondary" title="Editar ruta" aria-label={`Editar ${route.name}`} onClick={() => openBuilder(route)}><Pencil size={16}/></button>
        <button className="secondary" title="Duplicar ruta" aria-label={`Duplicar ${route.name}`} onClick={() => openBuilder(route,true)}><Copy size={16}/></button>
        <button className="secondary" disabled={busy} onClick={() => toggleActive(route)}>{route.active ? 'Desactivar' : 'Reactivar'}</button></div>
    </article>)}{routes.length === 0 && <p>No hay rutas registradas.</p>}</div>}
    {tab === 'builder' && <form onSubmit={save} className="routes-builder">
      <div className="routes-fields"><label>Código<input required maxLength={40} value={form.code} onChange={e => update('code',e.target.value)}/></label>
        <label>Nombre<input required maxLength={160} value={form.name} onChange={e => update('name',e.target.value)}/></label>
        <label>Descripción<input maxLength={500} value={form.description} onChange={e => update('description',e.target.value)}/></label></div>
      <details className="route-options"><summary>Inicio y retorno opcionales</summary><div className="routes-fields">{[['start_latitude','Latitud de inicio'],['start_longitude','Longitud de inicio'],['end_latitude','Latitud de retorno'],['end_longitude','Longitud de retorno']].map(([key,label]) => <label key={key}>{label}<input type="number" step="0.000001" min={key.includes('latitude') ? -90 : -180} max={key.includes('latitude') ? 90 : 180} value={form[key]} onChange={e => update(key,e.target.value)}/></label>)}</div></details>
      <div className="route-builder-grid"><div><h2>Establecimientos disponibles</h2><details open><summary>Filtros de establecimientos</summary><div className="route-filter"><label>Buscar<input value={search} onChange={e => setSearch(e.target.value)}/></label><label>Zona<select value={zone} onChange={e => setZone(e.target.value)}><option value="">Todas</option>{zones.map(z => <option key={z.id} value={z.id}>{z.name}</option>)}</select></label></div></details>
        <div className="route-list">{eligible.map(item => <label className="route-choice" key={item.id}><input type="checkbox" checked={form.location_ids.includes(item.id)} onChange={() => toggle(item.id)}/><span><strong>{item.name}</strong><small>{item.code} · {item.total_machines} máquinas</small></span></label>)}</div>
        <h2>Paradas ({selected.length}) · {selected.reduce((sum, item) => sum + item.total_machines, 0)} máquinas</h2>
        {selected.map((item, index) => <div className="route-stop" key={item.id} draggable onDragStart={() => setDrag(index)} onDragOver={e => e.preventDefault()} onDrop={e => {e.preventDefault(); if (drag != null) move(drag,index); setDrag(null);}}>
          <strong>{index + 1}. {item.name}{(item.unavailable || item.latitude == null || item.longitude == null) && ' · No disponible'}</strong><div><button type="button" className="icon-button" aria-label={`Subir ${item.name}`} onClick={() => move(index,index-1)}><ArrowUp size={17}/></button><button type="button" className="icon-button" aria-label={`Bajar ${item.name}`} onClick={() => move(index,index+1)}><ArrowDown size={17}/></button><button type="button" className="icon-button" aria-label={`Quitar ${item.name}`} onClick={() => toggle(item.id)}><Trash2 size={17}/></button></div></div>)}
      </div><div><RouteMap stops={selected} candidates={eligible} start={startPoint} end={endPoint} geometry={estimate?.geometry} onSelect={item => toggle(item.id)}/>
        {estimate && <p>{estimate.distance_km.toFixed(1)} km · {Math.round(estimate.duration_seconds / 60)} min de conducción estimada, sin tráfico en tiempo real.</p>}
        {estimate?.segments?.length > 0 && <details><summary>Distancia y duración por tramo</summary>{estimate.segments.map((segment,index) => <p key={index}>Tramo {index + 1}: {segment.distance_km.toFixed(1)} km · {Math.round(segment.duration_seconds / 60)} min</p>)}</details>}
        <button type="button" className="secondary" disabled={busy || selected.length < 2} onClick={optimize}>Optimizar recorrido</button>
        {suggestion && <div className="catalog-notice">Actual: {suggestion.original.distance_km.toFixed(1)} km / {Math.round(suggestion.original.duration_seconds/60)} min · Sugerido: {suggestion.suggested.distance_km.toFixed(1)} km / {Math.round(suggestion.suggested.duration_seconds/60)} min <button type="button" className="secondary" onClick={() => {if (window.confirm('¿Aplicar el orden sugerido?')) update('location_ids',suggestion.location_ids);}}>Aplicar orden</button></div>}
      </div></div>
      <div className="route-actions"><button type="button" className="secondary" onClick={() => setTab('routes')}>Cancelar</button><button className="primary" disabled={busy || !selected.length}>Guardar ruta</button></div>
    </form>}
    {tab === 'run' && run && <div className="route-run">
      <h2>{run.route_name} · {run.status === 'in_progress' ? 'En recorrido' : run.status === 'completed' ? 'Finalizado' : 'Cancelado'}</h2>
      <p>{run.route_code} · {run.user_name} · Inicio: {new Date(run.started_at).toLocaleString('es-MX')}{run.finished_at && ` · Fin: ${new Date(run.finished_at).toLocaleString('es-MX')} · ${run.finished_by_name}`}</p>
      <p>{resolved} de {run.visits.length} paradas resueltas · {minutes} min transcurridos {run.distance_km != null && `· ${Number(run.distance_km).toFixed(1)} km estimados`}</p>
      <progress value={resolved} max={run.visits.length}/>
      {pending && run.status === 'in_progress' && <div className="catalog-notice"><strong>Siguiente: {pending.name}</strong> · {pending.code} <a className="secondary" href={`https://www.openstreetmap.org/directions?to=${encodeURIComponent(`${pending.latitude},${pending.longitude}`)}`} target="_blank" rel="noopener noreferrer"><MapPin size={16}/> Cómo llegar</a></div>}
      <RouteMap stops={currentStops} start={startPoint} end={endPoint} geometry={run.geometry}/>
      {run.segments?.length > 0 && <details><summary>Tramos estimados</summary>{run.segments.map((segment,index) => <p key={index}>Tramo {index + 1}: {segment.distance_km.toFixed(1)} km · {Math.round(segment.duration_seconds / 60)} min</p>)}</details>}
      {run.visits.map(item => <article className="run-stop" key={item.id}><div><strong>{item.position}. {item.name}</strong><small>{item.code} · {visitNames[item.status]} {item.visited_at && `· ${new Date(item.visited_at).toLocaleString('es-MX')}`}</small><small>{item.address || 'Sin dirección'}</small><small>{locations.find(loc => loc.id === item.location_id)?.machines.map(machine => `${machine.code} · ${machine.type} · ${machineStatusNames[machine.operational_status]}`).join(', ') || 'Sin máquinas activas o establecimiento no disponible'}</small>{item.observations && <p>{item.observations}</p>}{item.skip_reason && <p>Motivo: {item.skip_reason}</p>}</div>
        {run.status === 'in_progress' && <div className="route-actions">{item.status !== 'skipped' && <button className="secondary" onClick={() => onNavigate('collections', {locationId:item.location_id,visitId:item.id})}>Registrar cortes</button>}{item.status === 'pending' && <><button className="secondary" disabled={busy} onClick={() => visit(item,'visited')}>Visitar</button><button className="secondary" disabled={busy} onClick={() => visit(item,'skipped')}>Omitir</button></>}{item.status === 'skipped' && <button className="secondary" disabled={busy} onClick={() => visit(item,'recovered')}>Recuperar</button>}</div>}</article>)}
      {run.status === 'in_progress' && <div className="route-actions"><button className="secondary" disabled={busy} onClick={() => finish('cancel')}>Cancelar recorrido</button><button className="primary" disabled={busy || !!pending} onClick={() => finish('complete')}>Finalizar recorrido</button></div>}
      {run.events.length > 0 && <details><summary>Historial de operaciones</summary>{run.events.map(event => <p key={event.id}>{new Date(event.occurred_at).toLocaleString('es-MX')} · {event.user_name} · {run.visits.find(item => item.id === event.visit_id)?.name} · {eventNames[event.action]} {event.skip_reason || event.observations || ''}</p>)}</details>}
    </div>}
    {tab === 'history' && <section><details open><summary>Filtros del historial</summary><div className="route-filter">
      <label>Ruta<select value={historyFilter.route_id} onChange={e => setHistoryFilter({...historyFilter,route_id:e.target.value})}><option value="">Todas</option>{routes.map(route => <option key={route.id} value={route.id}>{route.name}</option>)}</select></label>
      <label>Estado<select value={historyFilter.status} onChange={e => setHistoryFilter({...historyFilter,status:e.target.value})}><option value="">Todos</option><option value="in_progress">En curso</option><option value="completed">Finalizado</option><option value="cancelled">Cancelado</option></select></label>
      <label>Desde<input type="date" value={historyFilter.date_from} onChange={e => setHistoryFilter({...historyFilter,date_from:e.target.value})}/></label><label>Hasta<input type="date" value={historyFilter.date_to} onChange={e => setHistoryFilter({...historyFilter,date_to:e.target.value})}/></label>
      <button className="secondary" disabled={busy} onClick={() => loadHistory()}>Filtrar</button></div></details>
      {runs.map(item => <button className="run-history" key={item.id} onClick={() => {setRun(item); setTab('run');}}><strong>{item.route_name} · {item.route_code}</strong><span>{item.user_name} · {new Date(item.started_at).toLocaleString('es-MX')} · {item.status}</span><small>{item.visits.filter(v => v.status === 'visited').length} visitadas · {item.visits.filter(v => v.status === 'pending').length} pendientes · {item.visits.filter(v => v.status === 'skipped').length} omitidas</small></button>)}
      {runs.length === 0 && <p>No hay recorridos para los filtros seleccionados.</p>}</section>}
  </section>;
}
