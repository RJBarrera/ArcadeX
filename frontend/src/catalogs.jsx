import {useEffect, useState} from 'react';
import {ArrowDownToLine, ArrowLeftRight, Banknote, CircleCheck, CircleOff, Crosshair, History, MapPin, Pencil, Plus, Search, X} from 'lucide-react';
import {api} from './api';
import {CoordinatePicker} from './map-common';

const pageSize = 25;
const catalogTabs = [
  ['machines', 'Máquinas', '/catalogs/machines', 'Administra tus equipos, su estado y sus asignaciones.', 'Nueva máquina'],
  ['machine-types', 'Tipos de máquina', '/catalogs/machine-types', 'Organiza los tipos de máquinas de tu empresa.', 'Nuevo tipo de máquina'],
  ['locations', 'Establecimientos', '/catalogs/locations', 'Administra los establecimientos, sus ubicaciones y comisiones.', 'Nuevo establecimiento'],
  ['zones', 'Zonas', '/catalogs/zones', 'Organiza las zonas de operación de tu empresa.', 'Nueva zona']
];
const statusNames = {
  operational: 'Operativa',
  maintenance: 'En mantenimiento',
  out_of_service: 'Fuera de servicio'
};
const emptyForms = {
  machines: {code: '', machine_type_id: '', operational_status: 'operational'},
  'machine-types': {code: '', name: '', description: ''},
  locations: {code: '', name: '', zone_id: '', address: '', latitude: '', longitude: '', commission_percent: ''},
  zones: {code: '', name: '', description: ''}
};

function queryString(params) {
  return new URLSearchParams(params).toString();
}

function statusClass(status) {
  return status === 'operational' || status === true ? 'status-good' : 'status-muted';
}

function formatDate(value) {
  return value ? new Date(value).toLocaleString('es-MX') : 'Vigente';
}

function ActionButton({icon: Icon, label, code, onClick, disabled, danger}) {
  return <button type="button" className={`catalog-action${danger ? ' danger-text' : ''}`} title={label} aria-label={`${label}: ${code}`} onClick={onClick} disabled={disabled}>
    <Icon size={18} aria-hidden="true"/><span>{label}</span>
  </button>;
}

export function Catalogs({token, initialTab, onDataChanged, initialLocation, onLocationSaved, onNavigate}) {
  const tab = initialTab;
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [activeFilter, setActiveFilter] = useState('true');
  const [machineStatusFilter, setMachineStatusFilter] = useState('all');
  const [machineTypeFilter, setMachineTypeFilter] = useState('all');
  const [zoneFilter, setZoneFilter] = useState('all');
  const [searchText, setSearchText] = useState('');
  const [search, setSearch] = useState('');
  const [form, setForm] = useState(null);
  const [editingId, setEditingId] = useState(null);
  const [machineTypes, setMachineTypes] = useState([]);
  const [zones, setZones] = useState([]);
  const [locations, setLocations] = useState([]);
  const [assignment, setAssignment] = useState(null);
  const [assignmentLocation, setAssignmentLocation] = useState('');
  const [history, setHistory] = useState(null);
  const [gpsBusy, setGpsBusy] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const currentTab = catalogTabs.find(([id]) => id === tab) || catalogTabs[0];
  const noun = currentTab[0] === 'machines' ? 'máquina' :
    currentTab[0] === 'machine-types' ? 'tipo de máquina' :
      currentTab[0] === 'locations' ? 'establecimiento' : 'zona';

  useEffect(() => {
    if (tab !== 'locations' || !initialLocation) return;
    if (initialLocation.id) {
      let active = true;
      api(`/catalogs/locations/${initialLocation.id}`, {token}).then(item => {
        if (active) startEdit(item);
      }).catch(e => { if (active) setError(e.message); });
      return () => { active = false; };
    }
    if (initialLocation.create) {
      setForm({...emptyForms.locations, latitude: initialLocation.latitude ?? '', longitude: initialLocation.longitude ?? ''});
    } else if (initialLocation.search) {
      setSearch(initialLocation.search);
      setSearchText(initialLocation.search);
    }
  }, [tab, token, initialLocation]);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError('');
      try {
        const params = queryString({
          active: activeFilter,
          limit: String(pageSize),
          offset: String(page * pageSize),
          ...(search ? {search} : {}),
          ...(tab === 'machines' && machineStatusFilter !== 'all' ? {operational_status: machineStatusFilter} : {}),
          ...(tab === 'machines' && machineTypeFilter !== 'all' ? {machine_type_id: machineTypeFilter} : {}),
          ...(tab === 'locations' && zoneFilter !== 'all' ? {zone_id: zoneFilter} : {})
        });
        const data = await api(`${currentTab[2]}?${params}`, {token});
        if (active) {
          setItems(data.items);
          setTotal(data.total);
        }
      } catch (e) {
        if (active) setError(e.message);
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => { active = false; };
  }, [token, currentTab, activeFilter, search, page, machineStatusFilter, machineTypeFilter, zoneFilter, tab]);

  useEffect(() => {
    let active = true;
    async function loadLookups() {
      try {
        const [typeData, zoneData, locationData] = await Promise.all([
          api('/catalogs/machine-types?active=all&limit=100', {token}),
          api('/catalogs/zones?active=all&limit=100', {token}),
          api('/catalogs/locations?active=true&limit=100', {token})
        ]);
        if (active) {
          setMachineTypes(typeData.items);
          setZones(zoneData.items);
          setLocations(locationData.items);
        }
      } catch (e) {
        if (active) setError(e.message);
      }
    }
    loadLookups();
    return () => { active = false; };
  }, [token, items.length]);

  function startCreate() {
    setEditingId(null);
    setForm({...emptyForms[tab]});
    setError('');
    setNotice('');
  }

  function startEdit(item) {
    let values;
    if (tab === 'machines') {
      values = {code: item.code, machine_type_id: item.machine_type_id, operational_status: item.operational_status};
    } else if (tab === 'locations') {
      values = {
        code: item.code, name: item.name, zone_id: item.zone_id || '', address: item.address || '',
        latitude: item.latitude ?? '', longitude: item.longitude ?? '',
        commission_percent: item.commission_percent ?? '0'
      };
    } else {
      values = {code: item.code, name: item.name, description: item.description || ''};
    }
    setEditingId(item.id);
    setForm({...emptyForms[tab], ...values});
    setError('');
    setNotice('');
  }

  function updateField(key, value) {
    setForm(current => ({...current, [key]: value}));
  }

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    setNotice('');
    const payload = {...form};
    if (tab === 'locations') {
      payload.zone_id = payload.zone_id || null;
      payload.latitude = payload.latitude === '' ? null : Number(payload.latitude);
      payload.longitude = payload.longitude === '' ? null : Number(payload.longitude);
      payload.commission_percent = Number(payload.commission_percent);
    }
    if (tab === 'machines') payload.machine_type_id = payload.machine_type_id || null;
    try {
      await api(editingId ? `${currentTab[2]}/${editingId}` : currentTab[2], {
        token,
        method: editingId ? 'PUT' : 'POST',
        body: payload
      });
      setForm(null);
      setEditingId(null);
      setNotice(editingId ? 'Cambios guardados.' : 'Registro creado.');
      onDataChanged();
      if (tab === 'locations' && onLocationSaved && initialLocation?.create) {
        onLocationSaved();
        return;
      }
      await reloadLookups();
      await reloadItems();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function reloadItems() {
    const params = queryString({
      active: activeFilter,
      limit: String(pageSize),
      offset: String(page * pageSize),
      ...(search ? {search} : {}),
      ...(tab === 'machines' && machineStatusFilter !== 'all' ? {operational_status: machineStatusFilter} : {}),
      ...(tab === 'machines' && machineTypeFilter !== 'all' ? {machine_type_id: machineTypeFilter} : {}),
      ...(tab === 'locations' && zoneFilter !== 'all' ? {zone_id: zoneFilter} : {})
    });
    const data = await api(`${currentTab[2]}?${params}`, {token});
    setItems(data.items);
    setTotal(data.total);
  }

  async function reloadLookups() {
    const [typeData, zoneData, locationData] = await Promise.all([
      api('/catalogs/machine-types?active=all&limit=100', {token}),
      api('/catalogs/zones?active=all&limit=100', {token}),
      api('/catalogs/locations?active=true&limit=100', {token})
    ]);
    setMachineTypes(typeData.items);
    setZones(zoneData.items);
    setLocations(locationData.items);
  }

  async function toggleActive(item) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await api(`${currentTab[2]}/${item.id}`, {token, method: 'PATCH', body: {active: !item.active}});
      setNotice(item.active ? 'Registro dado de baja lógica.' : 'Registro reactivado.');
      onDataChanged();
      await reloadLookups();
      await reloadItems();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function submitAssignment(event) {
    event.preventDefault();
    if (!assignmentLocation) return;
    setBusy(true);
    setError('');
    setNotice('');
    const action = assignment.kind === 'assign' ? 'assignment' : 'transfer';
    try {
      await api(`/catalogs/machines/${assignment.machine.id}/${action}`, {
        token,
        method: 'POST',
        body: {location_id: assignmentLocation}
      });
      setAssignment(null);
      setAssignmentLocation('');
      setNotice(assignment.kind === 'assign' ? 'Máquina asignada.' : 'Traslado registrado.');
      onDataChanged();
      await reloadLookups();
      await reloadItems();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function withdraw(machine) {
    if (!window.confirm(`¿Retirar ${machine.code} de su establecimiento actual? El equipo y su historial se conservarán.`)) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await api(`/catalogs/machines/${machine.id}/withdraw`, {token, method: 'POST'});
      setNotice('Retiro registrado; la máquina permanece activa y sin ubicación.');
      onDataChanged();
      await reloadItems();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function showHistory(machine) {
    setError('');
    try {
      const data = await api(`/catalogs/machines/${machine.id}/assignments`, {token});
      setHistory({machine, items: data.items});
    } catch (e) {
      setError(e.message);
    }
  }

  function captureLocation() {
    if (!navigator.geolocation) {
      setError('Este navegador no ofrece geolocalización.');
      return;
    }
    setGpsBusy(true);
    setError('');
    navigator.geolocation.getCurrentPosition(
      position => {
        setForm(current => ({
          ...current,
          latitude: position.coords.latitude.toFixed(6),
          longitude: position.coords.longitude.toFixed(6)
        }));
        setGpsBusy(false);
      },
      positionError => {
        setError(positionError.code === positionError.PERMISSION_DENIED
          ? 'Se requiere permiso de ubicación para usar GPS. También puedes capturar las coordenadas manualmente.'
          : 'No fue posible obtener la ubicación. Captura las coordenadas manualmente.');
        setGpsBusy(false);
      },
      {enableHighAccuracy: true, timeout: 10000, maximumAge: 0}
    );
  }

  function submitSearch(event) {
    event.preventDefault();
    setPage(0);
    setSearch(searchText.trim());
  }

  function renderFormFields() {
    if (tab === 'machines') {
      return <>
        <label className="catalog-field">Código
          <input required maxLength="40" value={form.code} onChange={e => updateField('code', e.target.value)} />
        </label>
        <label className="catalog-field">Tipo de máquina
          <select required value={form.machine_type_id} onChange={e => updateField('machine_type_id', e.target.value)}>
            <option value="">Selecciona un tipo</option>
            {machineTypes.filter(item => item.active || item.id === form.machine_type_id).map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}{item.active ? '' : ' (Inactivo)'}</option>)}
          </select>
        </label>
        <label className="catalog-field">Estado operativo
          <select value={form.operational_status} onChange={e => updateField('operational_status', e.target.value)}>
            {Object.entries(statusNames).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
      </>;
    }
    if (tab === 'locations') {
      return <>
        <label className="catalog-field">Código
          <input required maxLength="40" value={form.code} onChange={e => updateField('code', e.target.value)} />
        </label>
        <label className="catalog-field">Nombre del establecimiento
          <input required maxLength="160" value={form.name} onChange={e => updateField('name', e.target.value)} />
        </label>
        <label className="catalog-field">Zona (opcional)
          <select value={form.zone_id} onChange={e => updateField('zone_id', e.target.value)}>
            <option value="">Sin zona</option>
            {zones.filter(item => item.active || item.id === form.zone_id).map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}{item.active ? '' : ' (Inactiva)'}</option>)}
          </select>
        </label>
        <label className="catalog-field catalog-field-wide">Dirección
          <input maxLength="500" value={form.address || ''} onChange={e => updateField('address', e.target.value)} />
        </label>
        <div className="catalog-coordinate-row">
          <label className="catalog-field">Latitud
            <input type="number" step="0.000001" min="-90" max="90" value={form.latitude} onChange={e => updateField('latitude', e.target.value)} />
          </label>
          <label className="catalog-field">Longitud
            <input type="number" step="0.000001" min="-180" max="180" value={form.longitude} onChange={e => updateField('longitude', e.target.value)} />
          </label>
          <button type="button" className="secondary gps-button" onClick={captureLocation} disabled={gpsBusy}>
            <Crosshair size={16}/>{gpsBusy ? 'Obteniendo…' : 'Usar GPS'}
          </button>
        </div>
        <div className="catalog-field-wide"><CoordinatePicker latitude={form.latitude} longitude={form.longitude} onChange={([latitude, longitude]) => setForm(current => ({...current, latitude, longitude}))}/></div>
        <label className="catalog-field">Comisión (%)
          <input required type="number" min="0" max="100" step="0.01" value={form.commission_percent} onChange={e => updateField('commission_percent', e.target.value)} />
        </label>
      </>;
    }
    return <>
      <label className="catalog-field">Código
        <input required maxLength="40" value={form.code} onChange={e => updateField('code', e.target.value)} />
      </label>
      <label className="catalog-field">Nombre
        <input required maxLength="120" value={form.name} onChange={e => updateField('name', e.target.value)} />
      </label>
      <label className="catalog-field catalog-field-wide">Descripción
        <textarea maxLength="500" rows="2" value={form.description || ''} onChange={e => updateField('description', e.target.value)} />
      </label>
    </>;
  }

  function renderRow(item) {
    const edit = <ActionButton icon={Pencil} label="Editar" code={item.code} onClick={() => startEdit(item)}/>;
    const toggle = <ActionButton icon={item.active ? CircleOff : CircleCheck} label={item.active ? 'Dar de baja' : 'Reactivar'} code={item.code} disabled={busy} onClick={() => toggleActive(item)}/>;
    if (tab === 'machines') {
      return <tr key={item.id}>
        <td data-label="Código"><strong>{item.code}</strong></td>
        <td data-label="Tipo">{item.machine_type.name}</td>
        <td data-label="Estado operativo"><span className={`catalog-status ${statusClass(item.operational_status)}`}>{statusNames[item.operational_status]}</span></td>
        <td data-label="Ubicación actual">{item.current_assignment?.location.name || 'Sin ubicación'}</td>
        <td data-label="Registro"><span className={`catalog-status ${statusClass(item.active)}`}>{item.active ? 'Activa' : 'Inactiva'}</span></td>
        <td data-label="Acciones"><div className="catalog-actions">
          {edit}
          {item.active && (item.current_assignment
            ? <><ActionButton icon={ArrowLeftRight} label="Trasladar" code={item.code} onClick={() => setAssignment({kind: 'transfer', machine: item})}/><ActionButton icon={ArrowDownToLine} label="Retirar" code={item.code} onClick={() => withdraw(item)} danger/></>
            : <ActionButton icon={MapPin} label="Asignar" code={item.code} onClick={() => setAssignment({kind: 'assign', machine: item})}/>)}
          <ActionButton icon={History} label="Ver historial" code={item.code} onClick={() => showHistory(item)}/>
          {item.active && item.current_assignment && <ActionButton icon={Banknote} label="Registrar corte" code={item.code} onClick={() => onNavigate('collections', {locationId:item.current_assignment.location_id,machineId:item.id})}/>}
          <ActionButton icon={Banknote} label="Historial financiero" code={item.code} onClick={() => onNavigate('collections', {tab:'history',machineId:item.id})}/>
          {toggle}
        </div></td>
      </tr>;
    }
    if (tab === 'locations') {
      return <tr key={item.id}>
        <td data-label="Código"><strong>{item.code}</strong></td><td data-label="Establecimiento">{item.name}</td>
        <td data-label="Zona">{item.zone?.name || 'Sin zona'}</td>
        <td data-label="Coordenadas">{item.latitude == null ? 'Sin coordenadas' : `${item.latitude}, ${item.longitude}`}</td>
        <td data-label="Comisión">{Number(item.commission_percent).toLocaleString('es-MX')}%</td>
        <td data-label="Registro"><span className={`catalog-status ${statusClass(item.active)}`}>{item.active ? 'Activo' : 'Inactivo'}</span></td>
        <td data-label="Acciones"><div className="catalog-actions">{edit}{item.active && <ActionButton icon={Banknote} label="Registrar cortes" code={item.code} onClick={() => onNavigate('collections', {locationId:item.id})}/>}<ActionButton icon={History} label="Historial financiero" code={item.code} onClick={() => onNavigate('collections', {tab:'history',locationId:item.id})}/>{toggle}</div></td>
      </tr>;
    }
    return <tr key={item.id}>
      <td data-label="Código"><strong>{item.code}</strong></td><td data-label="Nombre">{item.name}</td><td data-label="Descripción">{item.description || '—'}</td>
      <td data-label="Estado"><span className={`catalog-status ${statusClass(item.active)}`}>{item.active ? 'Activo' : 'Inactivo'}</span></td>
      <td data-label="Acciones"><div className="catalog-actions">{edit}{toggle}</div></td>
    </tr>;
  }

  return <section className="catalog-view">
    <div className="catalog-heading">
      <div><p className="eyebrow">OPERACIÓN</p><h1>{currentTab[1]}</h1><p>{currentTab[3]}</p></div>
      {!form && <button type="button" className="primary catalog-create" onClick={startCreate}><Plus size={18}/>{currentTab[4]}</button>}
    </div>
    {error && <p className="catalog-alert" role="alert">{error}</p>}
    {notice && <p className="catalog-notice" role="status">{notice}</p>}
    {form && <form className="catalog-form" onSubmit={save}>
      <div className="catalog-form-heading"><h2>{editingId ? `Editar ${noun}` : currentTab[4]}</h2><button type="button" className="icon-button" aria-label="Cerrar formulario" onClick={() => setForm(null)}><X size={18}/></button></div>
      <div className="catalog-form-grid">{renderFormFields()}</div>
      {tab === 'machines' && !machineTypes.some(item => item.active) && <p className="catalog-hint">Crea primero un tipo de máquina activo para poder registrar equipos.</p>}
      {tab === 'locations' && <p className="catalog-hint">Las coordenadas se pueden omitir o capturar juntas. El navegador solicitará permiso al usar GPS.</p>}
      <div className="catalog-form-actions"><button type="button" className="secondary" onClick={() => setForm(null)}>Cancelar</button><button type="submit" className="primary" disabled={busy || (tab === 'machines' && !machineTypes.some(item => item.active))}>{busy ? 'Guardando…' : 'Guardar'}</button></div>
    </form>}
    {assignment && <form className="catalog-form assignment-form" onSubmit={submitAssignment}>
      <div className="catalog-form-heading"><h2>{assignment.kind === 'assign' ? 'Asignar' : 'Trasladar'} máquina {assignment.machine.code}</h2><button type="button" className="icon-button" aria-label="Cerrar" onClick={() => setAssignment(null)}><X size={18}/></button></div>
      <label className="catalog-field">Establecimiento destino
        <select required value={assignmentLocation} onChange={e => setAssignmentLocation(e.target.value)}>
          <option value="">Selecciona un establecimiento</option>
          {locations.filter(item => item.id !== assignment.machine.current_assignment?.location_id).map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}
        </select>
      </label>
      {locations.length === 0 && <p className="catalog-hint">Crea un establecimiento activo antes de asignar máquinas.</p>}
      <div className="catalog-form-actions"><button type="button" className="secondary" onClick={() => setAssignment(null)}>Cancelar</button><button type="submit" className="primary" disabled={busy || locations.length === 0}>{busy ? 'Guardando…' : 'Confirmar'}</button></div>
    </form>}
    <div className="catalog-toolbar">
      <form className="catalog-search" onSubmit={submitSearch}><Search size={17}/><input aria-label="Buscar en el catálogo" placeholder="Buscar por código o nombre" value={searchText} onChange={e => setSearchText(e.target.value)}/><button type="submit" className="secondary">Buscar</button></form>
      <label className="catalog-filter">Estado
        <select value={activeFilter} onChange={e => {setActiveFilter(e.target.value); setPage(0);}}><option value="true">Activos</option><option value="false">Inactivos</option><option value="all">Todos</option></select>
      </label>
      {tab === 'machines' && <>
        <label className="catalog-filter">Operación
          <select value={machineStatusFilter} onChange={e => {setMachineStatusFilter(e.target.value); setPage(0);}}><option value="all">Todos</option>{Object.entries(statusNames).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
        </label>
        <label className="catalog-filter">Tipo
          <select value={machineTypeFilter} onChange={e => {setMachineTypeFilter(e.target.value); setPage(0);}}><option value="all">Todos</option>{machineTypes.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}</select>
        </label>
      </>}
      {tab === 'locations' && <label className="catalog-filter">Zona
        <select value={zoneFilter} onChange={e => {setZoneFilter(e.target.value); setPage(0);}}><option value="all">Todas</option>{zones.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}</select>
      </label>}
    </div>
    <div className="catalog-table-wrap">
      {loading ? <p className="catalog-empty" role="status">Cargando catálogo…</p> : items.length === 0 ? <p className="catalog-empty">No hay {noun}s que coincidan. Puedes crear un registro nuevo.</p> :
        <table className="catalog-table">
          <thead><tr>{tab === 'machines'
            ? <><th>Código</th><th>Tipo</th><th>Estado operativo</th><th>Ubicación actual</th><th>Registro</th><th>Acciones</th></>
            : tab === 'locations'
              ? <><th>Código</th><th>Establecimiento</th><th>Zona</th><th>Coordenadas</th><th>Comisión</th><th>Registro</th><th>Acciones</th></>
              : <><th>Código</th><th>Nombre</th><th>Descripción</th><th>Estado</th><th>Acciones</th></>}</tr></thead>
          <tbody>{items.map(renderRow)}</tbody>
        </table>}
    </div>
    {total > pageSize && <div className="catalog-pagination"><span>{page * pageSize + 1}–{Math.min((page + 1) * pageSize, total)} de {total}</span><div><button type="button" className="secondary" disabled={page === 0} onClick={() => setPage(current => current - 1)}>Anterior</button><button type="button" className="secondary" disabled={(page + 1) * pageSize >= total} onClick={() => setPage(current => current + 1)}>Siguiente</button></div></div>}
    {!form && <p className="catalog-count">{total} {total === 1 ? noun : `${noun}s`}</p>}
    {history && <div className="dialog-backdrop" role="presentation" onClick={() => setHistory(null)}><section className="history-dialog" role="dialog" aria-modal="true" aria-labelledby="history-title" onClick={e => e.stopPropagation()}>
      <div className="catalog-form-heading"><div><p className="eyebrow">ASIGNACIONES</p><h2 id="history-title">Historial · {history.machine.code}</h2></div><button type="button" className="icon-button" aria-label="Cerrar historial" onClick={() => setHistory(null)}><X size={18}/></button></div>
      {history.items.length === 0 ? <p className="catalog-empty">Esta máquina aún no tiene asignaciones.</p> : <ol className="history-list">{history.items.map(item => <li key={item.id}><strong>{item.location.code} · {item.location.name}</strong><span>Desde {formatDate(item.assigned_at)}</span><span>{item.ended_at ? `Hasta ${formatDate(item.ended_at)}` : 'Asignación vigente'}</span>{item.end_reason && <small>{item.end_reason === 'transfer' ? 'Traslado' : 'Retiro'}</small>}</li>)}</ol>}
    </section></div>}
  </section>;
}
