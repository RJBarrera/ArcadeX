# ArcadeX — contexto técnico y funcional

Documento de referencia para comprender el estado actual del proyecto antes de modificarlo. Describe el código existente; las áreas identificadas como futuras o pendientes no deben tratarse como funcionalidades ya implementadas.

## 1. Resumen ejecutivo

ArcadeX es una aplicación web de administración para la operación de máquinas recreativas y actividades en campo. Es multiempresa, presenta la interfaz en español y mantiene la identidad visual oscura de SaaS.

El estado implementado localmente corresponde a **v0.5 — Fase 5, cortes y comisiones**:

- Login y sesión JWT conservados de v0.1.
- Catálogos por empresa de tipos de máquina, zonas, establecimientos y máquinas.
- Bajas lógicas/reactivación, búsquedas, filtros y paginación.
- Coordenadas opcionales de establecimientos, captura GPS con permiso del navegador y comisión configurable.
- Asignación, traslado y retiro de máquinas con historial.
- Dashboard con conteos operativos y métricas financieras registradas, sin presentar el resultado operativo como utilidad neta.
- Mapa con establecimientos activos, agrupación, filtros, indicadores y edición de coordenadas sin tablas adicionales.
- Rutas guardadas, ejecución con paradas históricas, visitas, omisiones, recuperación y consulta de historial.
- Cortes, comisiones, pagos, reembolsos, gastos y cierres de jornada, vinculables a visitas y recorridos.

El usuario confirmó la migración `0002_operational_catalogs` en Railway y autorizó avanzar desde Fase 3. La migración `e72ba7faa288` solo se probó en SQLite aislado; no se ejecutó en Railway. No se validó concurrencia en PostgreSQL aislado; la aceptación de Fase 4 está pendiente.

La Fase 5 requiere las migraciones `0003_organization_timezone`, `0004_finance_ledger` y `0005_reconcile_finance_schema`. Esta última reconcilia una variante anterior de `0004` solo cuando no contiene operaciones financieras; en caso contrario se detiene para revisión manual. Requiere inspección en línea y procesos escritores detenidos. La zona IANA es configurable mediante `PUT /organization/timezone`, aparece en `GET /auth/me` y se inicia en `America/Mazatlan`; los indicadores de recorridos aún usan UTC. Validación local parcial y aceptación del usuario pendientes; `0005` no se ejecutó en Railway ni se probó concurrencia en PostgreSQL.

## 2. Mapa del repositorio

```text
/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI: rutas, validación de sesión y dashboard
│   │   ├── catalogs.py          # API protegida para catálogos y asignaciones
│   │   ├── maps.py              # Agregación geográfica protegida por empresa
│   │   ├── routes.py            # Rutas, ejecuciones, visitas e historial
│   │   ├── route_engine.py      # Cálculo vial y optimización opcionales
│   │   ├── finance.py           # Operaciones, consultas y cierres financieros
│   │   ├── finance_models.py    # Modelos y restricciones financieras
│   │   ├── dependencies.py      # Dependencias reutilizables de identidad y sesión SQL
│   │   ├── models.py            # Modelos SQLAlchemy de Organization y User
│   │   ├── db.py                # Engine, Base y sesiones SQLAlchemy
│   │   ├── config.py            # Configuración desde variables de entorno
│   │   └── security.py          # Argon2 y emisión/validación de JWT
│   ├── alembic/
│   │   ├── env.py               # Integración de Alembic con metadatos SQLAlchemy
│   │   └── versions/
│   │       ├── 0001_identity.py # Esquema inicial de organizaciones y usuarios
│   │       ├── 0002_operational_catalogs.py # Catálogos e historial de asignaciones
│   │       ├── e72ba7faa288_smart_routes.py # Rutas y visitas
│   │       ├── 0003_organization_timezone.py # Zona horaria operativa
│   │       ├── 0004_finance_ledger_finance_ledger.py # Libro financiero
│   │       └── 0005_reconcile_finance_schema.py # Compatibilidad de esquemas
│   ├── scripts/
│   │   └── create_owner.py      # Alta interactiva de empresa y administrador
│   ├── tests/
│   │   └── test_auth.py         # Pruebas API/identidad/aislamiento
│   ├── Dockerfile
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/
│   ├── src/
│   │   ├── main.jsx             # Aplicación React: login, estado y workspace
│   │   ├── catalogs.jsx         # CRUD, GPS, asignaciones e historial en interfaz
│   │   ├── catalogs.css         # Estilos acotados de catálogos
│   │   ├── maps.jsx             # Mapa, filtros, fichas y edición de coordenadas
│   │   ├── map-common.jsx       # Proveedores cartográficos y selector reutilizable
│   │   ├── maps.css             # Estilos del mapa y selector
│   │   ├── routes.jsx           # Constructor y ejecución de recorridos
│   │   ├── routes.css           # Estilos de Smart Routes
│   │   ├── finance.jsx          # Captura, consultas y cierres financieros
│   │   ├── finance.css          # Estilos financieros
│   │   ├── api.js               # Cliente HTTP común
│   │   └── style.css            # Sistema visual y responsive
│   ├── index.html               # Documento inicial en español
│   ├── vite.config.js
│   ├── Dockerfile
│   ├── nginx.conf.template
│   └── package.json
├── .gitignore
├── README.md                    # Instrucciones de instalación y despliegue
└── CONTEXTO_PROYECTO.md         # Este documento
```

Los directorios `node_modules`, `dist`, `.venv`, caches y archivos `.env` son dependencias, resultados locales o configuración de entorno; no forman parte de la arquitectura funcional que se describe aquí.

## 3. Arquitectura y recorrido de una solicitud

### Tecnologías

- **Frontend:** React 19, JavaScript/JSX, Vite 6, `lucide-react`, Leaflet, React Leaflet y markercluster; aplicación de página única sin biblioteca de enrutamiento.
- **Backend:** Python, FastAPI, Pydantic Settings, SQLAlchemy 2 y Alembic.
- **Persistencia:** PostgreSQL en el uso normal, con driver psycopg. Las pruebas automatizadas sustituyen la conexión por SQLite temporal.
- **Identidad:** JWT firmado con HS256 y contraseñas verificadas con Argon2.
- **Despliegue definido:** contenedores independientes para backend y frontend; el frontend se sirve con Nginx.

### Flujo del navegador

1. `frontend/index.html` declara el elemento `#root` y carga `frontend/src/main.jsx`, que monta React en ese elemento.
2. `App` lee `arcadex.session` desde `sessionStorage`.
3. Sin token, se muestra `Login`. El formulario envía `POST /auth/login` mediante `api.js`.
4. Si el login es correcto, el frontend guarda el `access_token` en `sessionStorage`.
5. Con token, `App` hace en paralelo `GET /auth/me` y `GET /dashboard`. Las solicitudes se cancelan al desmontar/actualizar el efecto con `AbortController`.
6. Mientras se resuelven, se presenta el estado de carga. Con ambas respuestas correctas, se renderiza `Workspace`.
7. El dashboard trae conteos filtrados por empresa. Las pantallas de catálogos cargan su listado paginado y referencias activas; las operaciones de asignación actualizan la vista y los indicadores.
8. Un `401` al cargar identidad/dashboard elimina el token y devuelve a la pantalla de acceso. Otros errores muestran un mensaje genérico, con acción para reintentar o cerrar sesión.
9. Cerrar sesión elimina el token solamente en el navegador y limpia el estado React.

```text
Navegador (React)
  ├─ POST /auth/login ───────────────────> FastAPI
  ├─ GET /auth/me, GET /dashboard ───────> FastAPI + Bearer JWT
  └─ /catalogs/* (GET/POST/PUT/PATCH) ──> identidad autenticada
                                            ├─ organization_id derivado del token
                                            └─ SQLAlchemy + PostgreSQL / SQLite de pruebas
```

### Estructura interna

El shell, el acceso y el estado de sesión permanecen en [main.jsx](frontend/src/main.jsx). Los formularios/listados de catálogos y operaciones de asignación viven en [catalogs.jsx](frontend/src/catalogs.jsx) y sus estilos en [catalogs.css](frontend/src/catalogs.css). No hay router ni capa de estado externa. Las solicitudes HTTP se delegan a [api.js](frontend/src/api.js), y los estilos generales a [style.css](frontend/src/style.css).

En el backend, [main.py](backend/app/main.py) contiene las rutas y dependencias de autenticación; [security.py](backend/app/security.py) resuelve funciones criptográficas; [models.py](backend/app/models.py) define entidades; [db.py](backend/app/db.py) configura SQLAlchemy; y [config.py](backend/app/config.py) carga y valida configuración. No se crean tablas automáticamente al arrancar: el esquema se gestiona mediante Alembic.

## 4. Funcionalidad actual por apartado

### Acceso

La pantalla de login solicita correo y contraseña. El navegador aplica validación HTML de correo y campos requeridos, limita la contraseña enviada a 256 caracteres, muestra progreso mientras espera y expone errores con `role="alert"`. Si el backend no es alcanzable (`TypeError` de `fetch`), el mensaje indica revisar la API.

El backend normaliza el correo de entrada a minúsculas para buscarlo, valida la contraseña, y rechaza con respuesta `401` común las credenciales inválidas, usuarios desactivados y empresas desactivadas. Para cuentas inexistentes se verifica un hash ficticio Argon2, reduciendo diferencias de coste que podrían facilitar la enumeración de cuentas.

### Workspace / Inicio

El panel autenticado muestra:

- Organización activa y administrador conectado.
- Navegación lateral de operación y encabezado `Workspace / Inicio`.
- Saludo personalizado, versión v0.5 y accesos rápidos operativos y financieros.
- Indicadores consultados desde la base: máquinas activas, establecimientos activos, máquinas en mantenimiento y máquinas sin ubicación.
- Una cuadrícula de próximos módulos (Inventario, Mantenimiento y Finanzas avanzadas), todavía bloqueados.
- Pie de página que contrasta el identificador de organización devuelto por el dashboard con la organización de `/auth/me`.

El backend calcula indicadores operativos y financieros a partir de registros de la empresa; el dinero recolectado no equivale a ventas ni a utilidad neta.

### Navegación y módulos anunciados

La navegación habilita Inicio, Máquinas, Tipos de máquina, Establecimientos, Zonas, Mapa, Rutas y Cortes. Las áreas futuras se conservan como entradas visuales bloqueadas con candado.

Inventario de premios/refacciones, reparaciones y análisis avanzado de rentabilidad continúan fuera de alcance.

### ArcadeX Maps

Los indicadores muestran totales generales de empresa; la búsqueda y filtros restringen establecimientos y máquinas coincidentes sin alterar sus totales ni el color del marcador. Rojo prevalece sobre amarillo y turquesa; gris representa ausencia de máquinas. Solo se incluyen asignaciones vigentes de máquinas y establecimientos activos. Las ubicaciones sin coordenadas se consultan en el panel y no generan marcadores. GPS, selección en mapa y entrada manual permiten capturar coordenadas; guardar una edición solicita confirmación y utiliza el CRUD existente. La cartografía y su privacidad se describen en README.

La vista utiliza métricas compactas, controles accesibles con iconos y panel plegable en móvil. Los clusters muestran el número de establecimientos y toman el color más crítico de sus marcadores; el panel destaca la selección e indica el estado resumido de cada establecimiento.

### Smart Routes

Las rutas guardan paradas únicas ordenadas y puntos opcionales de inicio y retorno. Al iniciar se validan nuevamente y se copian nombre, código, dirección y coordenadas a visitas independientes; cambios posteriores no alteran la ejecución. Los eventos registran usuario y fecha de visitas, omisiones y recuperaciones. La ejecución activa se recupera desde el historial o dashboard. Las máquinas mostradas son las asignaciones actuales. Los indicadores y filtros diarios usan UTC.

El backend consulta OpenRouteService solo si existe `ORS_API_KEY`; envía coordenadas, no códigos ni nombres. El cálculo tiene tiempo de espera y límite de 50 paradas; ante fallos se permite operación manual con línea aproximada identificada. La optimización heurística conserva los extremos, compara tiempos y requiere confirmación. No hay tráfico en tiempo real.

### Cortes y cierres

El módulo Cortes captura operaciones individuales o por visita, registra revisiones sin recolección y muestra historiales, comisiones, pagos, reembolsos, gastos y cierres. Los accesos desde máquinas, establecimientos, mapa y recorridos reutilizan el módulo. Los importes se calculan en backend con `Decimal`, dos decimales y `ROUND_HALF_UP`; se conservan instantáneas de la asignación, establecimiento, máquina y porcentaje. Un corte de cero genera comisión `zero`.

Las operaciones usan identificadores idempotentes, validación multiempresa y transacciones; en PostgreSQL las escrituras financieras se serializan por organización. Los pagos parciales o múltiples no pueden superar el saldo; antes de anular un corte pagado se registra el reembolso explícito. Las anulaciones son ajustes auditados, no eliminación física.

El cierre es único por usuario y fecha operativa, conserva zona y operaciones en una instantánea y requiere confirmar una vista previa vigente. No se modifican operaciones cerradas: sus anulaciones se reflejan en una jornada abierta. Efectivo esperado = cortes netos − pagos y gastos del efectivo recolectado + reembolsos a ese efectivo. Resultado operativo = recolectado − comisiones generadas − todos los gastos; no es utilidad neta. Los indicadores financieros usan la zona de la empresa.

### Endpoints disponibles

| Método | Ruta | Comportamiento |
|---|---|---|
| `GET` | `/health` | Público. Devuelve estado `ok` y versión. |
| `POST` | `/auth/login` | Público. Recibe correo/contraseña y devuelve `access_token` y `token_type`. |
| `GET` | `/auth/me` | Requiere Bearer JWT. Devuelve identidad, rol y organización, nunca el hash de contraseña. |
| `GET` | `/dashboard` | Requiere Bearer JWT. Devuelve `organization_id`, módulos disponibles/planeados e indicadores operativos reales. |
| `GET` | `/maps/locations` | Requiere Bearer JWT. Devuelve ubicaciones activas sin paginación, agregaciones generales, máquinas vigentes, zonas y tipos; admite `search`, `zone_id`, `machine_type_id` y `operational_status`. |
| `GET`, `POST`, `PUT`, `PATCH` | `/routes` | Rutas multiempresa, paradas ordenadas, bajas y reactivación. |
| `GET`, `POST` | `/routes/runs`, `/routes/{id}/start`, `/routes/runs/{id}/visits/{id}`, `/routes/runs/{id}/finish` | Historial, instantáneas, transiciones de visita y finalización/cancelación. |
| `POST` | `/route-engine/calculate`, `/route-engine/optimize` | Cálculo vial y sugerencia opcionales; clave exclusiva del backend. |
| `GET`, `POST` | `/finance/collections`, `/finance/payments`, `/finance/refunds`, `/finance/expenses`, `/finance/closures` | Consultas y operaciones financieras por empresa; `/docs` detalla los métodos disponibles. |
| `GET` | `/finance/commissions`, `/finance/closures/preview`, `/finance/visits/{id}/machines` | Comisiones, previsualización de cierre y máquinas durante visitas. |
| `POST` | `/finance/visits/{id}/reviews` | Registrar revisión de máquina durante una visita. |
| `GET`, `POST`, `GET /{id}`, `PUT /{id}`, `PATCH /{id}` | `/catalogs/machine-types`, `/catalogs/zones`, `/catalogs/locations`, `/catalogs/machines` | CRUD multiempresa. PATCH cambia únicamente `active` para baja lógica/reactivación. Las listas admiten búsqueda, filtro de estado, `limit` y `offset`; ubicaciones filtran por zona y máquinas por tipo/estado operativo. |
| `POST` | `/catalogs/machines/{id}/assignment` | Asigna una máquina sin ubicación a un establecimiento activo. |
| `POST` | `/catalogs/machines/{id}/transfer` | Cierra la asignación vigente y crea una nueva, en una operación transaccional. |
| `POST` | `/catalogs/machines/{id}/withdraw` | Cierra la asignación vigente conservando máquina e historial. |
| `GET` | `/catalogs/machines/{id}/assignments` | Devuelve el historial de asignaciones de la máquina. |

FastAPI genera documentación interactiva en `/docs`; los contratos de las rutas están definidos por el código y los modelos Pydantic.

## 5. Identidad, datos y límites multiempresa

### Entidades actuales

La migración `0001_identity` crea las tablas de identidad:

- **organizations:** UUID, nombre, activo y fecha de creación.
- **users:** UUID, organización, correo único global, nombre, hash, rol, activo y fecha de creación.

`0002_operational_catalogs` añade:

- **machine_types:** código, nombre, descripción opcional y estado activo.
- **zones:** código, nombre, descripción opcional y estado activo.
- **locations:** código, nombre, zona opcional, dirección opcional, coordenadas opcionales en pareja, comisión requerida `Numeric(5,2)` de 0 a 100 y estado activo.
- **machines:** código, tipo obligatorio, estado operativo y estado activo/inactivo independiente.
- **machine_assignments:** historial de asignaciones a establecimientos, fecha inicial/final y motivo de cierre (`transfer` o `withdrawal`).

`0003_organization_timezone` añade la zona operativa; `0004_finance_ledger` añade cortes, comisiones, pagos y asignaciones, reembolsos, categorías y gastos, anulaciones, revisiones de visita, cierres y vínculos únicos de operaciones a cierres. Las restricciones compuestas protegen referencias por organización.

Los cuatro códigos son únicos sin distinción de mayúsculas/minúsculas dentro de la empresa y se almacenan como texto para conservar ceros iniciales. Restricciones compuestas vinculan referencias a la misma empresa. Un índice único parcial permite como máximo una asignación vigente por máquina en PostgreSQL y SQLite.

El modelo expresa que cada usuario pertenece a una organización; el correo es único a nivel global, por lo que un mismo correo no puede asociarse hoy a varias empresas. El rol inicial que crea el script es `owner`; no se implementa una matriz de permisos ni autorización basada en roles, tampoco para finanzas o cambio de zona.

El estado operativo de máquina usa los identificadores `operational`, `maintenance` y `out_of_service` (etiquetas visibles: Operativa, En mantenimiento y Fuera de servicio). El estado de registro activo/inactivo es independiente. Retirar una máquina cierra su asignación vigente; no la elimina ni la desactiva.

### Validación y sesión

- Las contraseñas se guardan con Argon2; no se persisten en texto plano.
- El JWT incluye `sub`, `iat`, `exp`, `iss=arcadex` y `aud=arcadex-web`; la duración por defecto es 60 minutos.
- La validación exige claims, algoritmo HS256, issuer y audience esperados.
- Cada solicitud protegida vuelve a consultar usuario y organización y comprueba que ambos sigan activos. Suspender una empresa invalida también tokens ya emitidos.
- El token permanece en `sessionStorage`, no en una cookie HttpOnly; cerrar sesión no revoca el JWT en el servidor.
- No se implementan refresh tokens, revocación individual, límite de intentos de login ni recuperación de contraseña en el código actual.

En toda consulta de catálogos, el `organization_id` se deriva de la identidad autenticada; no se acepta desde el cliente. Los endpoints buscan el recurso dentro de la empresa y las relaciones usan FKs compuestas por `(id, organization_id)`. El historial de asignaciones conserva su ubicación anterior; un índice único parcial impide más de una asignación vigente por máquina.

## 6. Estilos e interfaz visual

La estética es un dashboard oscuro de producto SaaS, con contraste alto, acentos verde/turquesa y tarjetas con bordes sutiles. Los estilos generales están en `frontend/src/style.css` y los componentes de catálogos en `frontend/src/catalogs.css`; no hay framework CSS ni fuente remota.

### Tokens y recursos visuales

- Fuente: `Inter` con fallback a `system-ui`, Segoe UI y sans-serif.
- Fondo base `#0b1120`, superficies `#151e2e`, bordes `#293447`, texto atenuado `#9aa9bf` y acento `#00d4aa`.
- El logo combina icono de gamepad de Lucide con wordmark ArcadeX.
- Iconografía funcional mediante `lucide-react`.
- Formularios, tarjetas y navegación usan radios moderados, bordes y fondos de superficie; los estados activos resaltan en verde.
- El foco visible del teclado utiliza el color de acento y los botones deshabilitados muestran opacidad reducida.

### Composición y adaptación

- **Login escritorio:** pantalla de dos columnas. Panel izquierdo de presentación con fondo radial verde, características del producto y marca; panel derecho centrado con el formulario.
- **Login móvil:** se oculta el panel promocional y la marca se muestra encima del formulario.
- **Workspace escritorio:** barra lateral fija/adhesiva de 250 px, encabezado horizontal y contenido centrado con ancho máximo de 1400 px.
- A menos de 1100 px, la cuadrícula de métricas pasa de cuatro columnas a dos.
- A menos de 760 px, la barra lateral se convierte en un panel deslizable; aparece el botón hamburguesa y una capa de fondo; el perfil oculta el texto secundario; las tarjetas de módulos pasan a una columna.
- Se respeta `prefers-reduced-motion` anulando transiciones.

Al añadir nuevos módulos, conviene reutilizar los tokens y patrones de tarjeta existentes, mantener los puntos de quiebre y diseñar estados de carga/vacío/error explícitos. Hoy no existe un sistema de diseño separado ni variantes de tema claro.

## 7. Configuración, ejecución y despliegue

### Variables

- Backend: `DATABASE_URL`, `JWT_SECRET` (mínimo 32 caracteres y no debe conservar el placeholder), `CORS_ORIGINS` y `ACCESS_TOKEN_MINUTES` (5–1440, por defecto 60). PostgreSQL `postgresql://` y `postgres://` se adaptan al driver psycopg.
- Frontend: `VITE_API_URL`, que apunta a la API, nunca a la base de datos. En desarrollo usa localhost:8000 si no se define.
- Los archivos `.env` locales están ignorados por Git. No guardar secretos en el repositorio ni en este documento.

### Desarrollo local

Las instrucciones completas están en [README.md](README.md). En términos generales, el backend se ejecuta desde `backend` con su entorno Python y Uvicorn en el puerto 8000; el frontend se ejecuta desde `frontend` con npm/Vite en el puerto 5173. Antes de iniciar el backend se aplican migraciones con Alembic y se crea de forma interactiva el primer propietario mediante `python -m scripts.create_owner`.

El script de alta solicita empresa, administrador, correo y contraseña por consola; la contraseña se solicita sin eco, exige 12–256 caracteres y confirmación. La aplicación no crea la cuenta inicial automáticamente.

### Contenedores

- `backend/Dockerfile` usa Python 3.12 slim, instala `requirements.txt` y ejecuta Uvicorn en `PORT` o 8000. Las migraciones no se lanzan desde el comando de inicio; deben ejecutarse como paso explícito.
- `frontend/Dockerfile` construye con Node 22 Alpine, instala dependencias (usa `npm ci` si existe lockfile), requiere `VITE_API_URL` durante el build y sirve `dist` con Nginx.
- `nginx.conf.template` escucha en `PORT` y redirige rutas desconocidas a `index.html`.
- CORS permite los orígenes configurados, métodos GET/POST/PUT/PATCH/DELETE y headers Authorization/Content-Type; `allow_credentials` está desactivado.

## 8. Pruebas y estado de validación

`backend/tests/test_auth.py` configura una base SQLite temporal aislada, aplica las migraciones a esa base y cubre:

1. Salud de API.
2. Rechazo de contraseña incorrecta y usuario inexistente.
3. Protección de rutas ante ausencia o invalidez de token.
4. Identidad y aislamiento de organización, además de no exponer `password_hash`.
5. Invalidación de una sesión existente al desactivar la empresa.
6. Aislamiento de catálogos, búsqueda, códigos con ceros iniciales y referencias entre empresas.
7. Validación de coordenadas/comisión y dependencias de zona/reactivación.
8. Estados de máquina, asignación/traslado/retiro, historial, restricciones de baja e indicadores reales.
9. Mapa: filtros combinados, aislamiento, más de 100 ubicaciones, máquinas sin asignar, traslados y baja.

Verificación realizada durante este análisis:

- Backend: `10 passed` en pytest contra SQLite aislado, incluidos rutas y proveedor simulado.
- Frontend: `npm run build` completó correctamente con Vite.
- La migración 0002 completó upgrade/downgrade/re-upgrade y `alembic check` en SQLite aislado. SQLite no pudo reflejar los índices por expresión durante la comparación automática.
- Pytest emitió una advertencia deprecatoria de Starlette sobre el uso de httpx con su `TestClient`; no impidió las pruebas.

El usuario confirmó la migración anterior en Railway; esta sesión no consultó directamente esa base. La migración de Fase 4 se probó con upgrade/downgrade/re-upgrade en SQLite aislado. No se probó PostgreSQL aislado para concurrencia. Navegador integrado: recorrido de creación, recuperación, visitas y finalización con API y datos locales aislados; vista móvil comprobada. No se probó el proveedor real ni GPS físico.

## 9. Límites y puntos de atención para siguientes cambios

1. **Crecimiento de interfaz:** el shell/sesión están en `main.jsx` y el CRUD compartido en `catalogs.jsx`; si cada catálogo adquiere flujos propios, separar las vistas sin cambiar el contrato de sesión.
2. **Métricas futuras:** catálogos y visitas usan conteos reales; no añadir ingresos como ceros mientras ese módulo no exista.
3. **Aislamiento multiempresa:** implementar filtros por organización en cada nueva consulta y probar acceso cruzado entre empresas.
4. **Cambios de esquema:** añadir modelos y una migración Alembic correspondiente; no depender de creación automática de tablas.
5. **Permisos:** el campo `role` existe, pero no gobierna autorización. Definir políticas antes de introducir roles o acciones administrativas.
6. **Sesión web:** almacenamiento en `sessionStorage` implica exposición al contexto JavaScript y no hay revocación del token. Revisar el modelo de sesión antes de endurecer despliegue público.
7. **Abuso de autenticación:** no se observa rate limiting ni recuperación de contraseña; considerar esos requisitos antes de habilitar acceso público.
8. **Contratos API:** `api.js` lanza errores desde `detail` o un texto genérico. Mantener consistencia en respuestas y errores al añadir endpoints.
9. **Navegación:** los módulos futuros no son rutas; habilitar entradas solo cuando la vista y su flujo estén implementados.
10. **Base PostgreSQL:** el usuario confirmó que la migración se aplicó correctamente en Railway. Aún faltan pruebas funcionales de concurrencia y unicidad de los índices en PostgreSQL; no se consultó directamente el estado de la base en esta sesión.

## 10. Referencias de entrada por tipo de cambio

| Si el cambio es sobre... | Archivos que conviene leer primero |
|---|---|
| Login, sesión o navegación | `frontend/src/main.jsx`, `frontend/src/api.js`, `backend/app/main.py`, `backend/app/security.py`, `backend/tests/test_auth.py` |
| Estilos o responsive | `frontend/src/style.css`, `frontend/src/catalogs.css`, `frontend/src/main.jsx` |
| Catálogos y asignaciones | `frontend/src/catalogs.jsx`, `backend/app/catalogs.py`, `backend/app/models.py`, `backend/tests/test_auth.py` |
| Endpoint de autenticación/dashboard | `backend/app/main.py`, `backend/app/dependencies.py`, `backend/app/security.py` |
| Persistencia | `backend/app/models.py`, `backend/alembic/versions/`, `backend/alembic/env.py` |
| Configuración o seguridad | `backend/app/config.py`, `backend/app/security.py`, `backend/app/main.py`, archivos `.env.example` |
| Build/despliegue | `frontend/Dockerfile`, `frontend/nginx.conf.template`, `frontend/vite.config.js`, `backend/Dockerfile`, `README.md` |

