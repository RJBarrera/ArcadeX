import {useEffect, useRef, useState} from 'react';
import {Banknote, CircleCheck, History, Receipt, Wallet} from 'lucide-react';
import {api} from './api';
import './finance.css';

const moneyFormat = new Intl.NumberFormat('es-MX', {style:'currency', currency:'MXN'});
const stateNames = {pending:'Pendiente', reviewed:'Revisada sin corte', collected:'Con corte', partial:'Pago parcial', paid:'Pagada', zero:'Sin importe por pagar', cancelled:'Anulada', recorded:'Registrado'};
const operationalNames = {operational:'Operativa', maintenance:'En mantenimiento', out_of_service:'Fuera de servicio'};
const newKey = () => crypto.randomUUID();

function cents(value) {
  const text = String(value);
  if (!/^\d{1,12}(\.\d{0,2})?$/.test(text)) return null;
  const [whole, fraction=''] = text.split('.');
  return BigInt(whole) * 100n + BigInt((fraction + '00').slice(0, 2));
}

function signedCents(value) {
  const text = String(value);
  const amount = cents(text.startsWith('-') ? text.slice(1) : text);
  return amount === null ? null : text.startsWith('-') ? -amount : amount;
}

function display(value) {
  return moneyFormat.format(Number(value));
}

function preview(amount, percent) {
  const total = cents(amount);
  const basis = cents(percent);
  if (total === null || basis === null) return null;
  const commission = (total * basis + 5000n) / 10000n;
  return {total, commission, company:total - commission};
}

function decimal(value) {
  const negative = value < 0n;
  const abs = negative ? -value : value;
  return `${negative ? '-' : ''}${abs / 100n}.${String(abs % 100n).padStart(2, '0')}`;
}

function MoneyInput({value, onChange, required=false, label}) {
  return <label className="catalog-field">{label}<input type="text" inputMode="decimal" pattern="[0-9]+([.][0-9]{0,2})?" maxLength="15" required={required} value={value} onChange={event => onChange(event.target.value)} placeholder="0.00"/></label>;
}

function Pager({page, total, setPage}) {
  return <div className="catalog-pagination"><span>{total} registros</span><div><button className="secondary" disabled={!page} onClick={() => setPage(page - 1)}>Anterior</button><button className="secondary" disabled={(page + 1) * 25 >= total} onClick={() => setPage(page + 1)}>Siguiente</button></div></div>;
}

function useReverse(token, perform) {
  const pending = useRef(new Map());
  return async (kind, item) => {
    const reason = window.prompt('Motivo de anulación. Si hay comisión pagada, registra primero su reembolso:');
    if (!reason?.trim() || !window.confirm('¿Confirmar anulación con ajuste en la jornada actual?')) return;
    const old = pending.current.get(item.id);
    const draft = old?.reason === reason ? old : {reason, key:newKey()};
    pending.current.set(item.id, draft);
    const ok = await perform(() => api(`/finance/${kind}/${item.id}/reverse`, {
      token, method:'POST', body:{idempotency_key:draft.key,reason:draft.reason}
    }), 'Anulación registrada.');
    if (ok) pending.current.delete(item.id);
  };
}

function CutCapture({token, locations, intent, perform}) {
  const [locationId, setLocationId] = useState(intent?.locationId || '');
  const [entries, setEntries] = useState({});
  const [visitMachines, setVisitMachines] = useState(null);
  const [loading, setLoading] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [error, setError] = useState('');
  const location = locations.find(item => item.id === locationId);
  const isVisit = Boolean(intent?.visitId);

  useEffect(() => {
    if (!isVisit) return undefined;
    let active = true;
    setLoading(true);
    api(`/finance/visits/${intent.visitId}/machines`, {token}).then(data => {
      if (active) { setVisitMachines(data); setError(''); }
    }).catch(e => { if (active) setError(e.message); }).finally(() => { if (active) setLoading(false); });
    return () => {active = false;};
  }, [token, intent?.visitId, isVisit, refresh]);

  const rows = isVisit ? visitMachines?.items || [] : (location?.machines || []).map(item => ({...item, machine_id:item.id, state:'pending'}));
  const visibleRows = intent?.machineId ? rows.filter(item => item.machine_id === intent.machineId) : rows;
  const selected = visibleRows.filter(item => entries[item.machine_id]?.amount !== undefined && entries[item.machine_id]?.amount !== '');
  const amounts = selected.map(item => preview(entries[item.machine_id].amount, location?.commission_percent ?? 0));
  const valid = amounts.every(Boolean);
  const totals = amounts.filter(Boolean).reduce((sum, item) => ({total:sum.total+item.total, commission:sum.commission+item.commission, company:sum.company+item.company}), {total:0n, commission:0n, company:0n});

  function update(machineId, field, value) {
    setEntries(current => ({...current, [machineId]:{...current[machineId], [field]:value, key:newKey()}}));
  }

  async function submit(event) {
    event.preventDefault();
    if (!location || !selected.length || !valid) return;
    if (!window.confirm(`¿Registrar ${selected.length} corte(s)? Recolectado ${display(decimal(totals.total))}; comisión ${display(decimal(totals.commission))}; empresa ${display(decimal(totals.company))}.`)) return;
    const body = {items:selected.map(item => ({
      idempotency_key:entries[item.machine_id].key, machine_id:item.machine_id,
      location_id:location.id, visit_id:intent?.visitId || null, amount:entries[item.machine_id].amount,
      observations:entries[item.machine_id].observations || null
    }))};
    const ok = await perform(() => api('/finance/collections/batch', {token, method:'POST', body}), 'Cortes registrados.');
    if (ok) {setEntries({}); setRefresh(value => value + 1);}
  }

  async function review(item) {
    const ok = await perform(() => api(`/finance/visits/${intent.visitId}/reviews`, {
      token, method:'POST', body:{machine_id:item.machine_id}
    }), 'Revisión registrada sin corte.');
    if (ok) setRefresh(value => value + 1);
  }

  return <section>
    <h2>Captura por establecimiento</h2>
    <p>Registrar una visita y registrar un corte son operaciones independientes. El monto representa efectivo retirado, no ventas.</p>
    <label className="catalog-field finance-select">Establecimiento
      <select value={locationId} disabled={isVisit} onChange={event => {setLocationId(event.target.value); setEntries({});}}>
        <option value="">Selecciona un establecimiento</option>
        {locations.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}
      </select>
    </label>
    {isVisit && <p className="catalog-hint">Captura vinculada a la visita. La visita no se marcará como completada automáticamente.</p>}
    {error && <p className="catalog-alert" role="alert">{error}</p>}
    {loading && <p role="status">Cargando máquinas…</p>}
    {isVisit && !loading && !location && <p className="catalog-alert">El establecimiento ya no está disponible para capturar cortes.</p>}
    {isVisit && visitMachines && !visitMachines.editable && <p className="catalog-alert">La visita ya no está disponible para capturar cortes.</p>}
    {location && !loading && <form onSubmit={submit}>
      <div className="finance-cut-list">
        {visibleRows.length === 0 && <p>No hay máquinas activas asignadas a este establecimiento.</p>}
        {visibleRows.map(item => {
          const entry = {amount:'', ...entries[item.machine_id]};
          const calc = entry.amount ? preview(entry.amount, location.commission_percent) : null;
          return <article className="finance-cut" key={item.machine_id}>
            <div><strong>{item.code} · {item.type}</strong><small>{operationalNames[item.operational_status]}{isVisit ? ` · ${stateNames[item.state]}` : ''}</small>
              {item.last_collection && <small>Último corte: {display(item.last_collection.amount)} · {new Date(item.last_collection.occurred_at).toLocaleString('es-MX')}</small>}</div>
            <MoneyInput label={`Dinero recolectado · ${item.code}`} value={entry.amount} onChange={value => update(item.machine_id, 'amount', value)}/>
            <div className="finance-cut-summary">{calc ? <>Comisión {display(decimal(calc.commission))}<br/>Empresa {display(decimal(calc.company))}</> : 'Sin importe capturado'}</div>
            {isVisit && item.state !== 'collected' && <button type="button" className="secondary" aria-label={`Marcar ${item.code} revisada sin corte`} disabled={!visitMachines?.editable} onClick={() => review(item)}>Revisada sin corte</button>}
            <label className="catalog-field finance-observations">Observaciones · {item.code}<input maxLength="2000" value={entry.observations || ''} onChange={event => update(item.machine_id,'observations',event.target.value)}/></label>
          </article>;
        })}
      </div>
      <div className="catalog-notice">Vista previa · Recolectado: {display(decimal(totals.total))} · Comisión: {display(decimal(totals.commission))} · Empresa: {display(decimal(totals.company))}</div>
      <button className="primary" disabled={!selected.length || !valid || (isVisit && !visitMachines?.editable)}>Confirmar cortes</button>
    </form>}
  </section>;
}

function Commissions({token, locations, perform, refresh}) {
  const [page, setPage] = useState(0);
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [locationId, setLocationId] = useState('');
  const [status, setStatus] = useState('');
  const [selection, setSelection] = useState({});
  const [method, setMethod] = useState('efectivo');
  const [source, setSource] = useState('collected');
  const [observations, setObservations] = useState('');
  const [key, setKey] = useState(newKey);
  const [payments, setPayments] = useState([]);
  const [refunds, setRefunds] = useState([]);
  const [paymentsPage, setPaymentsPage] = useState(0);
  const [refundsPage, setRefundsPage] = useState(0);
  const [paymentsTotal, setPaymentsTotal] = useState(0);
  const [refundsTotal, setRefundsTotal] = useState(0);
  const [refund, setRefund] = useState({allocation_id:'', amount:'', method:'efectivo', cash_destination:'collected', reason:'', key:newKey()});
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    const query = new URLSearchParams({limit:'25', offset:String(page * 25)});
    if (locationId) query.set('location_id', locationId);
    if (status) query.set('status', status);
    Promise.all([api(`/finance/commissions?${query}`, {token}), api(`/finance/payments?limit=25&offset=${paymentsPage * 25}`, {token}), api(`/finance/refunds?limit=25&offset=${refundsPage * 25}`, {token})])
      .then(([commissions, paymentData, refundData]) => {
        if (active) {setRows(commissions.items); setTotal(commissions.total); setPayments(paymentData.items); setPaymentsTotal(paymentData.total); setRefunds(refundData.items); setRefundsTotal(refundData.total); setError('');}
      }).catch(e => {if (active) setError(e.message);});
    return () => {active = false;};
  }, [token, page, locationId, status, refresh, paymentsPage, refundsPage]);

  function updateSelection(id, amount) {
    setSelection(current => ({...current, [id]:amount}));
    setKey(newKey());
  }
  function updatePayment(setter, value) {setter(value); setKey(newKey());}
  const chosen = Object.entries(selection).filter(([, amount]) => amount !== '');
  const selectedTotal = chosen.reduce((sum, [,amount]) => sum + (cents(amount) ?? 0n), 0n);
  const valid = chosen.length > 0 && chosen.every(([,amount]) => cents(amount) !== null && cents(amount) > 0n);

  async function pay(event) {
    event.preventDefault();
    if (!valid || !window.confirm(`¿Registrar el pago de ${display(decimal(selectedTotal))}?`)) return;
    const ok = await perform(() => api('/finance/payments', {token, method:'POST', body:{
      idempotency_key:key, method, cash_source:source, observations:observations || null,
      allocations:chosen.map(([commission_id, amount]) => ({commission_id, amount}))
    }}), 'Pago registrado.');
    if (ok) {setSelection({}); setKey(newKey()); setObservations('');}
  }

  async function returnPayment(event) {
    event.preventDefault();
    if (!window.confirm(`¿Registrar el reembolso de ${display(refund.amount)}? El pago original se conservará.`)) return;
    const {key: refundKey, ...values} = refund;
    const ok = await perform(() => api('/finance/refunds', {token, method:'POST', body:{...values, idempotency_key:refundKey}}), 'Reembolso registrado.');
    if (ok) setRefund({allocation_id:'', amount:'', method:'efectivo', cash_destination:'collected', reason:'', key:newKey()});
  }

  const updateRefund = (field, value) => setRefund(current => ({...current, [field]:value, key:newKey()}));
  return <section>
    <h2>Comisiones y pagos</h2><p>Los pagos no modifican el porcentaje histórico. Una comisión se genera al registrar el corte.</p>
    {error && <p className="catalog-alert" role="alert">{error}</p>}
    <div className="finance-filters">
      <label className="catalog-field">Establecimiento<select value={locationId} onChange={e => {setLocationId(e.target.value); setPage(0);}}><option value="">Todos</option>{locations.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>
      <label className="catalog-field">Estado<select value={status} onChange={e => {setStatus(e.target.value); setPage(0);}}><option value="">Todos</option>{['pending','partial','paid','zero','cancelled'].map(value => <option value={value} key={value}>{stateNames[value]}</option>)}</select></label>
    </div>
    <div className="finance-cards">{rows.length === 0 && <p>No hay comisiones para estos filtros.</p>}{rows.map(item => <article key={item.id} className="finance-card">
      <strong>{item.location_name} · {item.machine_code}</strong><small>{item.business_date} · {stateNames[item.commission_status]}</small>
      <span>Generada {display(item.commission_amount)} · Pagada {display(item.commission_paid)} · Pendiente <strong>{display(item.commission_balance)}</strong></span>
      {['pending','partial'].includes(item.commission_status) && <MoneyInput label={`Importe a pagar · ${item.machine_code} · ${new Date(item.occurred_at).toLocaleString('es-MX')}`} value={selection[item.commission_id] || ''} onChange={value => updateSelection(item.commission_id, value)}/>}
    </article>)}</div>
    <Pager page={page} total={total} setPage={setPage}/>
    <form className="catalog-form" onSubmit={pay}>
      <h3>Liquidar comisiones seleccionadas</h3><p>{chosen.length} comisión(es) · {display(decimal(selectedTotal))}</p>
      <div className="catalog-form-grid">
        <label className="catalog-field">Método<input required maxLength="80" value={method} onChange={e => updatePayment(setMethod,e.target.value)}/></label>
        <label className="catalog-field">Origen del dinero<select value={source} onChange={e => updatePayment(setSource,e.target.value)}><option value="collected">Efectivo recolectado</option><option value="other">Otros fondos</option></select></label>
        <label className="catalog-field">Observaciones<input maxLength="2000" value={observations} onChange={e => updatePayment(setObservations,e.target.value)}/></label>
      </div>
      <button className="primary" disabled={!valid}>Confirmar pago</button>
    </form>
    <details><summary>Pagos y reembolsos</summary>
      {payments.length === 0 && <p>No hay pagos registrados.</p>}
      {payments.map(payment => <div className="finance-card" key={payment.id}><strong>{display(payment.amount)} · {payment.method}</strong><small>{payment.business_date} · {payment.cash_source === 'collected' ? 'Efectivo recolectado' : 'Otros fondos'}</small>
        {payment.allocations.map(item => <small key={item.id}>{item.location_name} · {item.machine_code} · Pagado {display(item.amount)} · Devuelto {display(item.refunded)}</small>)}</div>)}
      <Pager page={paymentsPage} total={paymentsTotal} setPage={setPaymentsPage}/>
      {refunds.map(item => <p key={item.id}>Reembolso {display(item.amount)} · {item.business_date} · {item.reason}</p>)}
      <Pager page={refundsPage} total={refundsTotal} setPage={setRefundsPage}/>
      <form className="catalog-form" onSubmit={returnPayment}>
        <h3>Registrar devolución de una comisión pagada</h3>
        <div className="catalog-form-grid">
          <label className="catalog-field">Asignación de pago<select required value={refund.allocation_id} onChange={e => updateRefund('allocation_id',e.target.value)}><option value="">Selecciona un pago de la página actual</option>{payments.flatMap(payment => payment.allocations.filter(item => Number(item.refundable) > 0).map(item => <option key={item.id} value={item.id}>{payment.business_date} · {item.location_name} · {item.machine_code} · {display(item.refundable)} disponibles</option>))}</select></label>
          <MoneyInput required label="Importe devuelto" value={refund.amount} onChange={value => updateRefund('amount',value)}/>
          <label className="catalog-field">Método<input required maxLength="80" value={refund.method} onChange={e => updateRefund('method',e.target.value)}/></label>
          <label className="catalog-field">Destino<select value={refund.cash_destination} onChange={e => updateRefund('cash_destination',e.target.value)}><option value="collected">Efectivo recolectado</option><option value="other">Otros fondos</option></select></label>
          <label className="catalog-field">Motivo<input required maxLength="500" value={refund.reason} onChange={e => updateRefund('reason',e.target.value)}/></label>
        </div><button className="primary">Registrar reembolso</button>
      </form>
    </details>
  </section>;
}

function Expenses({token, locations, lookups, categories, runs, perform, refresh, today}) {
  const [name, setName] = useState('');
  const [form, setForm] = useState({category_id:'', concept:'', amount:'', method:'efectivo', cash_source:'collected', business_date:today, machine_id:'', location_id:'', run_id:'', observations:'', key:newKey()});
  const [rows, setRows] = useState([]);
  const [page, setPage] = useState(0);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState('');
  const reverse = useReverse(token, perform);
  const machines = lookups.machines;
  useEffect(() => {
    let active = true;
    api(`/finance/expenses?limit=25&offset=${page * 25}`, {token}).then(data => {
      if (active) {setRows(data.items); setTotal(data.total); setError('');}
    }).catch(e => {if (active) setError(e.message);});
    return () => {active = false;};
  }, [token, page, refresh]);
  function update(field, value) {setForm(current => ({...current, [field]:value, key:newKey()}));}
  async function addCategory(event) {
    event.preventDefault();
    const ok = await perform(() => api('/finance/expense-categories', {token, method:'POST', body:{name, active:true}}), 'Categoría creada.');
    if (ok) setName('');
  }
  async function editCategory(category, toggle) {
    const next = toggle ? category.name : window.prompt('Nombre de categoría:', category.name);
    if (next === null || !next.trim()) return;
    await perform(() => api(`/finance/expense-categories/${category.id}`, {token, method:'PUT', body:{name:next, active:toggle ? !category.active : category.active}}), 'Categoría actualizada.');
  }
  async function submit(event) {
    event.preventDefault();
    if (!window.confirm(`¿Registrar el gasto de ${display(form.amount)}?`)) return;
    const {key, ...values} = form;
    const body = {...values, idempotency_key:key, machine_id:values.machine_id || null, location_id:values.location_id || null, run_id:values.run_id || null, observations:values.observations || null};
    const ok = await perform(() => api('/finance/expenses', {token, method:'POST', body}), 'Gasto registrado.');
    if (ok) setForm(current => ({...current, concept:'', amount:'', observations:'', key:newKey()}));
  }
  return <section>
    <h2>Gastos operativos</h2><p>No registres pagos de comisiones como gastos: contabilízalos en Comisiones.</p>
    {error && <p className="catalog-alert" role="alert">{error}</p>}
    <details><summary>Administrar categorías</summary>
      <form className="finance-inline" onSubmit={addCategory}><label className="catalog-field">Nueva categoría<input required maxLength="120" value={name} onChange={e => setName(e.target.value)}/></label><button className="secondary">Agregar</button></form>
      {categories.map(category => <div className="finance-inline" key={category.id}><strong>{category.name}</strong><span>{category.active ? 'Activa' : 'Inactiva'}</span><button className="secondary" onClick={() => editCategory(category,false)}>Editar</button><button className="secondary" onClick={() => editCategory(category,true)}>{category.active ? 'Desactivar' : 'Reactivar'}</button></div>)}
    </details>
    <form className="catalog-form" onSubmit={submit}><h3>Registrar gasto</h3><div className="catalog-form-grid">
      <label className="catalog-field">Categoría<select required value={form.category_id} onChange={e => update('category_id',e.target.value)}><option value="">Selecciona</option>{categories.filter(item => item.active).map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label className="catalog-field">Concepto<input required maxLength="200" value={form.concept} onChange={e => update('concept',e.target.value)}/></label>
      <MoneyInput required label="Importe" value={form.amount} onChange={value => update('amount',value)}/>
      <label className="catalog-field">Fecha operativa<input required type="date" max={today} value={form.business_date} onChange={e => update('business_date',e.target.value)}/></label>
      <label className="catalog-field">Método<input required maxLength="80" value={form.method} onChange={e => update('method',e.target.value)}/></label>
      <label className="catalog-field">Origen del dinero<select value={form.cash_source} onChange={e => update('cash_source',e.target.value)}><option value="collected">Efectivo recolectado</option><option value="other">Otros fondos</option></select></label>
      <label className="catalog-field">Establecimiento opcional<select value={form.location_id} onChange={e => update('location_id',e.target.value)}><option value="">Ninguno</option>{locations.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label className="catalog-field">Máquina opcional<select value={form.machine_id} onChange={e => update('machine_id',e.target.value)}><option value="">Ninguna</option>{machines.map(item => <option key={item.id} value={item.id}>{item.code}{item.active ? '' : ' (inactiva)'}</option>)}</select></label>
      <label className="catalog-field">Recorrido opcional<select value={form.run_id} onChange={e => update('run_id',e.target.value)}><option value="">Ninguno</option>{runs.map(item => <option key={item.id} value={item.id}>{item.route_name} · {new Date(item.started_at).toLocaleDateString('es-MX')}</option>)}</select></label>
      <label className="catalog-field">Observaciones<input maxLength="2000" value={form.observations} onChange={e => update('observations',e.target.value)}/></label>
    </div><button className="primary">Confirmar gasto</button></form>
    <h3>Gastos registrados</h3>{rows.map(item => <article className="finance-card" key={item.id}><strong>{item.concept} · {display(item.amount)}</strong><small>{item.business_date} · {item.category_name} · {stateNames[item.status]}</small><span>{item.cash_source === 'collected' ? 'Efectivo recolectado' : 'Otros fondos'} · {item.method}</span>{item.status !== 'cancelled' && <button className="secondary" onClick={() => reverse('expenses',item)}>Anular con ajuste</button>}</article>)}
    {rows.length === 0 && <p>No hay gastos registrados.</p>}<Pager page={page} total={total} setPage={setPage}/>
  </section>;
}

const closureLabels = {
  machines_with_collections:'Máquinas con cortes', collected:'Efectivo recolectado',
  commissions_generated:'Comisiones generadas', commissions_paid:'Comisiones pagadas netas',
  commissions_pending:'Saldo pendiente de los cortes de la jornada', expenses_total:'Gastos registrados',
  expenses_collected_cash:'Gastos del efectivo recolectado', expected_cash:'Efectivo esperado',
  company_amount:'Importe de la empresa', operational_result:'Resultado operativo',
  counted_cash:'Efectivo contado', cash_difference:'Diferencia de efectivo'
};

function ClosureSnapshot({snapshot}) {
  return <div>
    <div className="finance-summary">{Object.entries(closureLabels).map(([field,label]) => snapshot[field] !== undefined && <div key={field}><small>{label}</small><strong>{field === 'machines_with_collections' ? snapshot[field] : display(snapshot[field])}</strong></div>)}</div>
    <p>{snapshot.runs.length} recorridos · {snapshot.visits.length} visitas · {snapshot.collections.length} cortes · {snapshot.payments.length} pagos · {snapshot.refunds.length} reembolsos · {snapshot.reversals.length} ajustes</p>
    <details><summary>Operaciones incluidas</summary>
      {snapshot.runs.map(item => <p key={item.id}>Recorrido: {item.route_code} · {item.route_name}</p>)}
      {snapshot.visits.map(item => <p key={item.id}>Visita: {item.location_code} · {item.location_name}</p>)}
      {snapshot.operation_details.collections.map(item => <p key={item.id}>Corte: {item.machine_code} · {item.location_name} · {display(item.amount)} · Comisión {display(item.commission_amount)}</p>)}
      {snapshot.operation_details.payments.map(item => <p key={item.id}>Pago: {display(item.amount)} · {item.method} · {item.cash_source === 'collected' ? 'Efectivo recolectado' : 'Otros fondos'}</p>)}
      {snapshot.operation_details.refunds.map(item => <p key={item.id}>Reembolso: {display(item.amount)} · {item.reason}</p>)}
      {snapshot.operation_details.expenses.map(item => <p key={item.id}>Gasto: {item.concept} · {display(item.amount)} · {item.category_name}</p>)}
      {snapshot.operation_details.reversals.map(item => <p key={item.id}>Ajuste: {item.reason}</p>)}
    </details>
  </div>;
}

function Closures({token, today, perform, refresh}) {
  const [day, setDay] = useState(today);
  const [counted, setCounted] = useState('');
  const [observations, setObservations] = useState('');
  const [key, setKey] = useState(newKey);
  const [previewData, setPreviewData] = useState(null);
  const [closed, setClosed] = useState(false);
  const [history, setHistory] = useState([]);
  const [error, setError] = useState('');
  const [page, setPage] = useState(0);
  const [total, setTotal] = useState(0);

  useEffect(() => {
    let active = true;
    setPreviewData(null);
    api(`/finance/closures/preview?business_date=${encodeURIComponent(day)}`, {token}).then(data => {
      if (active) {setPreviewData(data); setError(''); setClosed(false);}
    }).catch(e => {if (active) {setClosed(e.status === 409); setError(e.status === 409 ? '' : e.message);}});
    return () => {active = false;};
  }, [token, day, refresh]);
  useEffect(() => {
    let active = true;
    api(`/finance/closures?limit=25&offset=${page * 25}`, {token}).then(data => {
      if (active) {setHistory(data.items); setTotal(data.total);}
    }).catch(e => {if (active) setError(e.message);});
    return () => {active = false;};
  }, [token, page, refresh]);
  async function submit(event) {
    event.preventDefault();
    if (!previewData || cents(counted) === null) return;
    if (!window.confirm(`¿Cerrar la jornada ${day} con ${display(counted)} contados? El cierre será histórico e inmutable.`)) return;
    const ok = await perform(() => api('/finance/closures', {token, method:'POST', body:{
      idempotency_key:key, business_date:day, counted_cash:counted,
      observations:observations || null, preview_hash:previewData.preview_hash
    }}), 'Jornada cerrada.');
    if (ok) {setKey(newKey()); setCounted(''); setObservations('');}
  }
  return <section>
    <h2>Cierre de jornada</h2><p>El efectivo esperado solo considera movimientos que afectan el efectivo recolectado. El resultado operativo no es utilidad neta.</p>
    <label className="catalog-field finance-select">Fecha operativa<input type="date" max={today} value={day} onChange={e => {setDay(e.target.value); setKey(newKey());}}/></label>
    {error && <p className="catalog-alert" role="alert">{error}</p>}
    {closed && <p className="catalog-notice">Esta jornada ya está cerrada.</p>}
    {previewData && <form className="catalog-form" onSubmit={submit}>
      <p>Zona aplicada: {previewData.snapshot.timezone}</p><ClosureSnapshot snapshot={previewData.snapshot}/>
      <div className="catalog-form-grid"><MoneyInput required label="Efectivo contado" value={counted} onChange={value => {setCounted(value); setKey(newKey());}}/>
        <label className="catalog-field">Observaciones<input maxLength="2000" value={observations} onChange={e => {setObservations(e.target.value); setKey(newKey());}}/></label></div>
      {cents(counted) !== null && signedCents(previewData.snapshot.expected_cash) !== null && <p>Diferencia: {display(decimal(cents(counted) - signedCents(previewData.snapshot.expected_cash)))}</p>}
      <button className="primary">Confirmar cierre</button>
    </form>}
    <h3>Historial de cierres</h3>{history.length === 0 && <p>No hay cierres registrados.</p>}
    {history.map(item => <details className="finance-card" key={item.id}><summary>{item.business_date} · {item.snapshot.user_name} · {item.timezone} · {display(item.snapshot.expected_cash)}</summary><ClosureSnapshot snapshot={item.snapshot}/>{item.observations && <p>{item.observations}</p>}</details>)}
    <Pager page={page} total={total} setPage={setPage}/>
  </section>;
}

function FinancialHistory({token, lookups, users, perform, refresh, intent}) {
  const [kind, setKind] = useState('collections');
  const [filters, setFilters] = useState({date_from:'', date_to:'', location_id:intent?.locationId || '', machine_id:intent?.machineId || '', machine_type_id:'', zone_id:'', route_id:'', user_id:'', status:'', search:''});
  const [page, setPage] = useState(0);
  const [data, setData] = useState({items:[],total:0});
  const [error, setError] = useState('');
  const reverse = useReverse(token, perform);
  const machines = lookups.machines;
  const locations = lookups.locations;
  const types = lookups.machine_types;
  const zones = lookups.zones;
  const routes = lookups.routes;
  useEffect(() => {
    let active = true;
    const params = new URLSearchParams({limit:'25', offset:String(page * 25)});
    Object.entries(filters).forEach(([name,value]) => {if (value) params.set(name,value);});
    api(`/finance/${kind}?${params}`, {token}).then(result => {if (active) {setData(result); setError('');}}).catch(e => {if (active) setError(e.message);});
    return () => {active = false;};
  }, [token, filters, page, refresh, kind]);
  function update(name, value) {setFilters(current => ({...current, [name]:value})); setPage(0);}
  return <section>
    <h2>Historial financiero</h2><p>Los códigos, porcentajes y establecimientos de los cortes corresponden a su registro histórico.</p>
    <label className="catalog-field finance-select">Tipo de historial<select value={kind} onChange={e => {setKind(e.target.value); setFilters(current => ({...current,status:''})); setPage(0);}}>
      <option value="collections">Cortes</option><option value="commissions">Comisiones</option><option value="payments">Pagos</option><option value="refunds">Reembolsos</option><option value="expenses">Gastos</option><option value="reversals">Ajustes</option><option value="closures">Cierres</option>
    </select></label>
    {error && <p className="catalog-alert" role="alert">{error}</p>}
    <details open><summary>Filtros</summary><div className="catalog-form-grid">
      <label className="catalog-field">Buscar<input value={filters.search} onChange={e => update('search',e.target.value)} placeholder="Código, nombre o concepto"/></label>
      <label className="catalog-field">Desde<input type="date" value={filters.date_from} onChange={e => update('date_from',e.target.value)}/></label>
      <label className="catalog-field">Hasta<input type="date" value={filters.date_to} onChange={e => update('date_to',e.target.value)}/></label>
      <label className="catalog-field">Establecimiento<select value={filters.location_id} onChange={e => update('location_id',e.target.value)}><option value="">Todos</option>{locations.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>
      <label className="catalog-field">Máquina<select value={filters.machine_id} onChange={e => update('machine_id',e.target.value)}><option value="">Todas</option>{machines.map(item => <option value={item.id} key={item.id}>{item.code}</option>)}</select></label>
      <label className="catalog-field">Tipo de máquina<select value={filters.machine_type_id} onChange={e => update('machine_type_id',e.target.value)}><option value="">Todos</option>{types.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>
      <label className="catalog-field">Zona<select value={filters.zone_id} onChange={e => update('zone_id',e.target.value)}><option value="">Todas</option>{zones.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>
      <label className="catalog-field">Ruta<select value={filters.route_id} onChange={e => update('route_id',e.target.value)}><option value="">Todas</option>{routes.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>
      <label className="catalog-field">Usuario<select value={filters.user_id} onChange={e => update('user_id',e.target.value)}><option value="">Todos</option>{users.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>
      {['collections','commissions','expenses'].includes(kind) && <label className="catalog-field">Estado<select value={filters.status} onChange={e => update('status',e.target.value)}><option value="">Todos</option>{kind === 'commissions' ? ['pending','partial','paid','zero','cancelled'].map(value => <option value={value} key={value}>{stateNames[value]}</option>) : <><option value="recorded">Registrado</option><option value="cancelled">Anulado</option></>}</select></label>}
    </div></details>
    {data.items.length === 0 && <p>No hay registros para estos filtros.</p>}
    {data.items.map(item => <article className="finance-card" key={item.id}>
      <small>{item.business_date} · {users.find(user => user.id === item.user_id)?.name || 'Usuario no disponible'}</small>
      {['collections','commissions'].includes(kind) && <><strong>{item.machine_code} · {item.location_name} · {stateNames[item.commission_status]}</strong>
        <span>Recolectado {display(item.amount)} · Comisión {display(item.commission_amount)} ({item.commission_percent}%) · Pendiente {display(item.commission_balance)} · Empresa {display(item.company_amount)}</span>
        {item.commission_status !== 'cancelled' && <button className="secondary" onClick={() => reverse('collections',item)}>Anular corte con ajuste</button>}</>}
      {kind === 'payments' && <><strong>Pago · {display(item.amount)} · {item.method}</strong>{item.allocations.map(allocation => <small key={allocation.id}>{allocation.location_name} · {allocation.machine_code} · {display(allocation.amount)} · Reembolsado {display(allocation.refunded)}</small>)}</>}
      {kind === 'refunds' && <><strong>Reembolso · {display(item.amount)}</strong><span>{item.reason} · {item.method}</span></>}
      {kind === 'expenses' && <><strong>{item.concept} · {display(item.amount)} · {stateNames[item.status]}</strong><span>{item.category_name} · {item.method}</span>{item.status !== 'cancelled' && <button className="secondary" onClick={() => reverse('expenses',item)}>Anular gasto con ajuste</button>}</>}
      {kind === 'reversals' && <><strong>Ajuste auditado</strong><span>{item.reason} · {item.collection_id ? `Corte ${item.collection_id}` : `Gasto ${item.expense_id}`}</span></>}
      {kind === 'closures' && <details><summary>Cierre · {item.timezone} · {display(item.snapshot.expected_cash)}</summary><ClosureSnapshot snapshot={item.snapshot}/></details>}
      {item.observations && <p>{item.observations}</p>}
    </article>)}
    <Pager page={page} total={data.total} setPage={setPage}/>
  </section>;
}

export function Finance({token, intent, onDataChanged}) {
  const [tab, setTab] = useState(intent?.tab || 'cuts');
  const [locations, setLocations] = useState([]);
  const [categories, setCategories] = useState([]);
  const [users, setUsers] = useState([]);
  const [lookups, setLookups] = useState(null);
  const [runs, setRuns] = useState([]);
  const [dashboard, setDashboard] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    Promise.all([
      api('/maps/locations', {token}), api('/finance/expense-categories?active=all', {token}),
      api('/finance/users', {token}), api('/finance/lookups', {token}), api('/routes/runs', {token}), api('/finance/dashboard', {token})
    ]).then(([map, categoryData, userData, lookupData, runData, summary]) => {
      if (active) {setLocations(map.items); setCategories(categoryData.items); setUsers(userData.items); setLookups(lookupData); setRuns(runData.items); setDashboard(summary); setError('');}
    }).catch(e => {if (active) setError(e.message);}).finally(() => {if (active) setLoading(false);});
    return () => {active = false;};
  }, [token, refresh]);

  async function perform(action, message) {
    if (busy) return false;
    setBusy(true); setError(''); setNotice('');
    try {
      await action();
      setNotice(message);
      setRefresh(value => value + 1);
      onDataChanged();
      return true;
    } catch (e) {
      setError(e instanceof TypeError ? 'No se pudo confirmar la operación. Reintenta sin modificar los datos para evitar duplicados.' : e.message);
      return false;
    } finally {setBusy(false);}
  }

  const tabs = [['cuts','Cortes',Banknote], ['commissions','Comisiones',Wallet], ['expenses','Gastos',Receipt], ['closures','Cierre',CircleCheck], ['history','Historial',History]];
  return <div className="finance-view">
    <div className="catalog-heading"><div><p className="eyebrow">OPERACIÓN FINANCIERA</p><h1>Cortes y comisiones</h1><p>Movimientos registrados; el resultado operativo no es utilidad neta.</p></div></div>
    <fieldset className="finance-content" disabled={busy} aria-busy={busy}>
    <nav className="finance-tabs" aria-label="Secciones financieras">{tabs.map(([id,label,Icon]) => <button key={id} type="button" className={tab === id ? 'active' : ''} onClick={() => setTab(id)} aria-current={tab === id ? 'page' : undefined}><Icon size={16}/>{label}</button>)}</nav>
    {error && <p className="catalog-alert" role="alert">{error}</p>}
    {notice && <p className="catalog-notice" role="status">{notice}</p>}
    {loading && !dashboard ? <p role="status">Cargando operaciones…</p> : dashboard && <>
      {tab === 'cuts' && <CutCapture token={token} locations={locations} intent={intent} perform={perform}/>}
      {tab === 'commissions' && <Commissions token={token} locations={locations} users={users} perform={perform} refresh={refresh}/>}
      {tab === 'expenses' && <Expenses token={token} locations={locations} lookups={lookups} categories={categories} runs={runs} perform={perform} refresh={refresh} today={dashboard.business_date}/>}
      {tab === 'closures' && <Closures token={token} today={dashboard.business_date} perform={perform} refresh={refresh}/>}
      {tab === 'history' && <FinancialHistory token={token} lookups={lookups} users={users} perform={perform} refresh={refresh} intent={intent}/>}
    </>}
    </fieldset>
    {busy && <p role="status">Guardando operación…</p>}
  </div>;
}
