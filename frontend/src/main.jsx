import React, {useEffect, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {
  ArrowRight, Banknote, BarChart3, CircleCheck, Gamepad2, LayoutDashboard,
  LockKeyhole, LogOut, Map, Menu, Package, Route, Store, Tags, Wrench, X
} from 'lucide-react';
import {api} from './api';
import {Catalogs} from './catalogs';
import {ArcadeMap} from './maps';
import {SmartRoutes} from './routes';
import './style.css';
import './catalogs.css';

const navigation = [
  ['home', 'Inicio', LayoutDashboard, 'Resumen del negocio'],
  ['machines', 'Máquinas', Gamepad2, 'Inventario y asignaciones'],
  ['machine-types', 'Tipos de máquina', Tags, 'Catálogo de tipos'],
  ['locations', 'Establecimientos', Store, 'Puntos de operación'],
  ['zones', 'Zonas', Map, 'Zonas de operación'],
  ['map', 'Mapa', Map, 'Ubicaciones geográficas'],
  ['routes', 'Rutas', Route, 'Planeación de visitas']
];
const futureSections = [
  ['Cortes', Banknote, 'Registro de efectivo y comisiones'],
  ['Inventario', Package, 'Premios y refacciones'],
  ['Mantenimiento', Wrench, 'Incidencias y reparaciones'],
  ['Finanzas', BarChart3, 'Ingresos, gastos y rentabilidad']
];
const tokenKey = 'arcadex.session';

function Brand() {
  return <div className="brand"><div className="logo"><Gamepad2 size={24}/></div><div><strong>Arcade<span>X</span></strong><small>OPERATIONS PLATFORM</small></div></div>;
}

function Login({onLogin}) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const data = await api('/auth/login', {method: 'POST', body: {email, password}});
      onLogin(data.access_token);
    } catch (e) {
      setError(e instanceof TypeError ? 'No se pudo conectar con el servidor. Revisa la API.' : e.message);
    } finally {
      setBusy(false);
    }
  }

  return <main className="login-shell">
    <section className="login-intro">
      <Brand/>
      <div><p className="eyebrow">CONTROL OPERATIVO</p><h1>Tu negocio.<br/>En un solo lugar.</h1><p>Gestiona tus equipos, establecimientos y recorridos desde una plataforma centralizada.</p><div className="intro-features"><span><Map size={18}/> Mapa de operaciones</span><span><Gamepad2 size={18}/> Control de máquinas</span><span><BarChart3 size={18}/> Inteligencia financiera</span></div></div>
      <small>ArcadeX · Versión 0.4</small>
    </section>
    <section className="login-area"><form className="login-form" onSubmit={submit}>
      <div className="login-mobile"><Brand/></div><div className="logo"><LockKeyhole size={23}/></div><h2>Iniciar sesión</h2><p>Accede a tu espacio de trabajo.</p>
      <label htmlFor="email">Correo electrónico</label><input id="email" type="email" autoComplete="username" value={email} onChange={e => setEmail(e.target.value)} required/>
      <label htmlFor="password">Contraseña</label><input id="password" type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} required maxLength={256}/>
      {error && <p role="alert" className="error">{error}</p>}
      <button className="primary" disabled={busy}>{busy ? 'Ingresando…' : 'Ingresar'}<ArrowRight size={18}/></button><small>Acceso para cuentas autorizadas.</small>
    </form></section>
  </main>;
}

function Workspace({user, dashboard, token, onLogout, onDataChanged}) {
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState('home');
  const [locationIntent, setLocationIntent] = useState(null);
  const selectedLabel = navigation.find(([id]) => id === selected)?.[1] || 'Inicio';
  const metrics = dashboard.metrics;
  const cards = [
    ['Máquinas activas', metrics.active_machines, Gamepad2],
    ['Establecimientos activos', metrics.active_locations, Store],
    ['En mantenimiento', metrics.maintenance_machines, Wrench],
    ['Máquinas sin asignar', metrics.unassigned_machines, Map],
    ['Rutas activas', metrics.active_routes, Route],
    ['Recorridos en curso', metrics.runs_in_progress, Route],
    ['Recorridos finalizados hoy', metrics.runs_completed_today, CircleCheck],
    ['Visitas realizadas hoy', metrics.visits_today, Store],
    ['Paradas pendientes', metrics.pending_visits, Map]
  ];

  function navigate(id, intent = null) {
    setLocationIntent(intent);
    setSelected(id);
    setOpen(false);
  }

  return <div className="workspace">
    <aside className={open ? 'sidebar open' : 'sidebar'}>
      <Brand/>
      <div className="org"><span className="org-avatar">{user.organization.name.slice(0, 2).toUpperCase()}</span><div><strong>{user.organization.name}</strong><small>Espacio de trabajo</small></div></div>
      <p className="nav-label">OPERACIÓN</p>
      <nav aria-label="Módulos del sistema">
        {navigation.map(([id, name, Icon]) => <button key={id} type="button" className={`nav-item ${selected === id ? 'active' : ''}`} onClick={() => navigate(id)} aria-current={selected === id ? 'page' : undefined}><Icon size={19}/><span>{name}</span></button>)}
        {futureSections.map(([name, Icon]) => <div key={name} className="nav-item disabled" title="Módulo previsto para próximas fases" aria-disabled="true"><Icon size={19}/><span>{name}</span><LockKeyhole size={12} className="nav-lock"/></div>)}
      </nav>
      <button className="logout" onClick={onLogout}><LogOut size={18}/> Cerrar sesión</button>
    </aside>
    {open && <button className="overlay" aria-label="Cerrar menú" onClick={() => setOpen(false)}/>}
    <main className="content">
      <header className="topbar"><button className="menu" aria-label={open ? 'Cerrar menú' : 'Abrir menú'} onClick={() => setOpen(!open)}>{open ? <X/> : <Menu/>}</button><span className="crumb">Workspace / {selectedLabel}</span><div className="profile"><span className="org-avatar">{user.name.slice(0, 1).toUpperCase()}</span><div><strong>{user.name}</strong><small>Administrador</small></div></div></header>
      {selected === 'home' ? <div className="main-inner">
        <div className="welcome"><div><p className="eyebrow">RESUMEN GENERAL</p><h1>Hola, {user.name.split(' ')[0]}</h1><p>Tu operación está lista para administrar.</p></div><span className="version">v0.4 · Smart Routes</span></div>
        <section className="ready"><CircleCheck size={24}/><div><strong>Operación disponible</strong><p>Los indicadores reflejan los registros activos de tu empresa. Los ingresos siguen pendientes.</p><button className="secondary" onClick={() => navigate('routes')}>Smart Routes</button> {metrics.runs_in_progress > 0 && <button className="secondary" onClick={() => navigate('routes', {activeRun:true})}>Continuar recorrido</button>}</div></section>
        <div className="metrics">{cards.map(([name, value, Icon]) => <article className="metric" key={name}><div><span>{name}</span><Icon size={21}/></div><strong>{value}</strong><small>Datos de tu empresa</small></article>)}</div>
        <section className="modules"><h2>Próximos módulos</h2><p>Estas áreas aún no están disponibles en esta fase.</p><div className="module-grid">{futureSections.map(([name, Icon, description]) => <article key={name}><span className="module-icon"><Icon size={21}/></span><div><strong>{name}</strong><p>{description}</p></div><LockKeyhole size={15} className="nav-lock"/></article>)}</div></section>
        <footer>ArcadeX · {dashboard.organization_id === user.organization.id ? 'Espacio de trabajo autenticado' : 'Sesión no disponible'}</footer>
      </div> : selected === 'map' ? <div className="main-inner"><ArcadeMap token={token} onNavigate={navigate} onDataChanged={onDataChanged}/></div> : selected === 'routes' ? <div className="main-inner"><SmartRoutes token={token} initialIntent={locationIntent} onDataChanged={onDataChanged}/></div> : <div className="main-inner"><Catalogs key={selected} token={token} initialTab={selected} initialLocation={locationIntent} onLocationSaved={() => navigate('map')} onDataChanged={onDataChanged}/></div>}
    </main>
  </div>;
}

function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem(tokenKey));
  const [user, setUser] = useState(null);
  const [dashboard, setDashboard] = useState(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);

  function logout() {
    sessionStorage.removeItem(tokenKey);
    setToken(null);
    setUser(null);
    setDashboard(null);
    setError('');
  }

  function login(value) {
    sessionStorage.setItem(tokenKey, value);
    setError('');
    setToken(value);
  }

  async function refreshDashboard() {
    try {
      setDashboard(await api('/dashboard', {token}));
    } catch {
      setError('No fue posible actualizar el resumen. Verifica la conexión con la API.');
    }
  }

  useEffect(() => {
    if (!token) return undefined;
    const controller = new AbortController();
    setError('');
    Promise.all([
      api('/auth/me', {token, signal: controller.signal}),
      api('/dashboard', {token, signal: controller.signal})
    ]).then(([nextUser, nextDashboard]) => {
      if (!controller.signal.aborted) {
        setUser(nextUser);
        setDashboard(nextDashboard);
      }
    }).catch(e => {
      if (controller.signal.aborted) return;
      if (e.status === 401) {
        sessionStorage.removeItem(tokenKey);
        setToken(null);
        setUser(null);
        setDashboard(null);
      } else {
        setError('No fue posible cargar el espacio de trabajo. Verifica la conexión con la API.');
      }
    });
    return () => controller.abort();
  }, [token, retry]);

  if (!token) return <Login onLogin={login}/>;
  if (error) return <div className="state"><Brand/><p role="alert">{error}</p><button className="primary" onClick={() => setRetry(value => value + 1)}>Reintentar</button><button className="logout" onClick={logout}>Cerrar sesión</button></div>;
  if (!user || !dashboard) return <div className="state"><Brand/><p role="status">Cargando tu espacio de trabajo…</p></div>;
  return <Workspace user={user} dashboard={dashboard} token={token} onLogout={logout} onDataChanged={refreshDashboard}/>;
}

createRoot(document.getElementById('root')).render(<App/>);
