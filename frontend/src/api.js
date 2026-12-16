const base = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');
export async function api(path, { token, method='GET', body, signal }={}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers['Content-Type']='application/json';
  const res = await fetch(`${base}${path}`, {method, headers, body:body === undefined ? undefined : JSON.stringify(body), signal});
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const error = new Error(typeof data?.detail === 'string' ? data.detail : 'No se pudo completar la solicitud.');
    error.status=res.status;
    throw error;
  }
  return data;
}
