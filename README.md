# ArcadeX v0.5 — Cortes y comisiones

Sistema multiempresa de administración de máquinas recreativas, catálogos, mapa y recorridos operativos.

## Requisitos

- Python 3.11 o 3.12 recomendado.
- Node.js 22 LTS y npm.
- PostgreSQL (por ejemplo, una instancia independiente en Railway).
- Dos terminales para ejecutar backend y frontend.

## 1. Backend (Windows PowerShell)

Desde la raíz del proyecto:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Edita `backend/.env`: coloca la cadena de conexión **pública** de PostgreSQL para conectar desde tu PC (en Railway, busca `DATABASE_PUBLIC_URL` o la información equivalente del servicio), y pega el secreto generado en `JWT_SECRET`. El backend convierte automáticamente `postgresql://` a `postgresql+psycopg://`. Mantén `.env` fuera de Git. No compartas credenciales.

Ejecuta las migraciones de manera explícita y crea el primer propietario:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m scripts.create_owner
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

El script pedirá nombre de empresa, nombre del administrador, correo y contraseña (12 caracteres mínimo). No imprime la contraseña ni crea datos ficticios. Usa una base de datos nueva para ArcadeX; no reutilices la de otros proyectos. La aplicación no crea tablas automáticamente al iniciar.

Las migraciones `0003_organization_timezone`, `0004_finance_ledger` y `0005_reconcile_finance_schema` incorporan la zona operativa, el registro financiero y la compatibilidad con una variante anterior de `0004`. La zona inicial es `America/Mazatlan` y se cambia desde Configuración; los indicadores de recorridos siguen usando UTC. Antes de actualizar una instalación existente, detén los procesos que escriben en la base, realiza un respaldo y ejecuta las migraciones solo en una base autorizada. Si la variante anterior contiene operaciones financieras, `0005` se detiene para evitar alterar su historial y requiere reconciliación manual; necesita conexión a la base y no admite generación SQL offline.

API: http://localhost:8000/docs ; salud: http://localhost:8000/health.

En Linux/macOS, usa `python3 -m venv .venv`, `source .venv/bin/activate`, `cp .env.example .env` y los mismos comandos `python -m ...`.

## 2. Frontend (otra terminal, desde la raíz del proyecto)

```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

Abre http://localhost:5173 e inicia sesión con el correo y contraseña creados anteriormente. `VITE_API_URL` debe apuntar a la API, no a PostgreSQL.

ArcadeX Maps usa Leaflet y teselas de OpenStreetMap con atribución. Opcionalmente se puede configurar otro proveedor al compilar con `VITE_MAP_TILE_URL` (plantilla `{z}/{x}/{y}`), `VITE_MAP_TILE_ATTRIBUTION` y `VITE_MAP_TILE_NAME`. Las dos primeras deben estar definidas para habilitarlo. El proveedor debe permitir el uso previsto y su atribución debe ser correcta. Las teselas revelan la IP y el área visualizada al proveedor; no se envían nombres, códigos ni datos comerciales. GPS requiere permiso y un contexto seguro del navegador.

Smart Routes usa opcionalmente `ORS_API_KEY` **solo en el backend**, suministrada como variable de entorno o configurada por el administrador en su entorno privado. OpenRouteService recibe las coordenadas solicitadas y la IP del servidor, no nombres ni códigos. Revisa sus límites y condiciones de uso. Sin clave o si el servicio falla, las rutas manuales siguen disponibles y la línea recta se identifica como aproximada. El cálculo admite hasta 50 paradas; rutas mayores pueden ejecutarse manualmente. La optimización es una sugerencia heurística que conserva el primer y último punto y no promete el óptimo global. Las estimaciones no incluyen tráfico en tiempo real.

## 3. API principal

| Método               | Ruta                                                                          | Acceso                                            |
| --------------------- | ----------------------------------------------------------------------------- | ------------------------------------------------- |
| GET                   | /health                                                                       | Público, estado del proceso                      |
| POST                  | /auth/login                                                                   | Correo y contraseña                              |
| GET                   | /auth/me                                                                      | JWT Bearer                                        |
| PUT                   | /organization/timezone                                                        | JWT Bearer; zona IANA de la empresa               |
| GET                   | /dashboard                                                                    | JWT Bearer                                        |
| GET                   | /maps/locations                                                               | JWT Bearer; mapa, filtros y métricas por empresa |
| GET, POST, PUT, PATCH | /routes                                                                       | JWT Bearer; rutas, paradas y estados              |
| GET                   | /routes/runs                                                                  | JWT Bearer; historial de recorridos               |
| POST                  | /routes/{id}/start, /routes/runs/{id}/visits/{id}, /routes/runs/{id}/finish   | JWT Bearer; ejecución y visitas                  |
| POST                  | /route-engine/calculate, /route-engine/optimize                               | JWT Bearer; proveedor vial opcional               |
| GET, POST             | /finance/collections, /finance/payments, /finance/expenses, /finance/closures | JWT Bearer; operaciones y consultas financieras   |
| GET                   | /finance/commissions                                                          | JWT Bearer; consulta de comisiones                |
| GET                   | /finance/closures/preview, /finance/dashboard                                 | JWT Bearer; conciliación e indicadores           |

Se deriva la empresa del usuario autenticado, no de parámetros enviados por el cliente. Una empresa desactivada no puede iniciar sesión ni utilizar un token existente. Las futuras consultas operativas deberán filtrar por `organization_id` y contar con pruebas de aislamiento.

## 4. Pruebas

Desde `backend`:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Las pruebas usan SQLite temporal aislado y cubren identidad, catálogos, mapa, rutas y operaciones financieras multiempresa. No reemplazan las pruebas de integración y concurrencia contra PostgreSQL.

## 5. Railway (después de validar localmente)

- Crea un proyecto independiente con PostgreSQL y dos servicios desde un mismo repositorio: `backend` y `frontend` como directorios raíz respectivos. Cada uno incluye Dockerfile.
- Backend: configura `DATABASE_URL` (conexión interna de PostgreSQL para el servicio desplegado), `JWT_SECRET`, `ACCESS_TOKEN_MINUTES` y `CORS_ORIGINS` como arreglo JSON con el origen HTTPS exacto del frontend. Ejecuta `python -m alembic upgrade head` como paso explícito previo a la puesta en servicio. Crea la cuenta propietaria desde un entorno autorizado que tenga acceso a la misma base.
- Frontend: configura `VITE_API_URL` con la URL HTTPS pública del backend como variable disponible en build (`ARG` del Dockerfile). Vite incorpora este valor al compilar; reconstruye si cambia.
- Antes de abrir el servicio al público: HTTPS, limitación de intentos de login, revocación/renovación de sesiones, copias de seguridad, auditoría, revisión de dependencias y pruebas E2E.

## Decisiones y límites de esta versión

- Una cuenta de correo pertenece a una empresa (correo único global). Se puede extender a membresías múltiples posteriormente.
- JWT de acceso de 60 minutos por defecto, guardado en `sessionStorage` para conservar la sesión al recargar una pestaña; el cierre local elimina el token del navegador, pero no lo revoca en el servidor. No hay refresh token. Para producción, revisar estrategia de sesión y mitigación XSS.
- UI oscura responsive, todavía no PWA ni modo offline. Cortes y finanzas operativas están disponibles desde Cortes; la rentabilidad avanzada permanece pendiente.
- Los indicadores «hoy» y filtros de fecha de recorridos usan días UTC. Las máquinas mostradas durante el recorrido reflejan asignaciones actuales, no una instantánea histórica.
- Cualquier usuario autenticado de la empresa puede cambiar su zona horaria y operar finanzas: aún no existe autorización granular por rol.
- No hay administración de usuarios desde UI. Las limitaciones de validación constan en el contexto y el roadmap.

## Próxima fase

La Fase 5 tiene implementación local; faltan validación en PostgreSQL aislado y aceptación del usuario. La Fase 6 permanece planificada.
