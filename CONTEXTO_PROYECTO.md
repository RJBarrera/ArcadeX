# ArcadeX — contexto técnico y funcional

Documento de referencia para comprender el estado actual del proyecto antes de modificarlo. Describe el código existente; las áreas identificadas como futuras o pendientes no deben tratarse como funcionalidades ya implementadas.

## 1. Resumen ejecutivo

ArcadeX es una aplicación web de administración para la operación de máquinas recreativas y actividades en campo. Está planteada como una plataforma multiempresa, con una interfaz en español y un panel operativo que irá incorporando inventario de máquinas, establecimientos, ubicaciones, rutas, cortes, inventario de premios/refacciones, mantenimiento y finanzas.

El estado implementado es una **base de identidad y acceso (v0.1)**:

- Inicio de sesión conectado al backend.
- Validación de identidad y organización mediante JWT.
- Pantalla de inicio autenticada con nombre de usuario/empresa y estado del espacio.
- API de salud, identidad y dashboard inicial.
- Persistencia de organizaciones y usuarios en SQL.
- Los módulos de negocio se muestran en la interfaz, pero están bloqueados y no tienen endpoints ni datos operativos.

El dashboard intencionalmente no presenta números de ejemplo ni ceros que puedan confundirse con información real.

## 2. Mapa del repositorio

```text
/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI: rutas, validación de sesión y dashboard
│   │   ├── models.py            # Modelos SQLAlchemy de Organization y User
│   │   ├── db.py                # Engine, Base y sesiones SQLAlchemy
│   │   ├── config.py            # Configuración desde variables de entorno
│   │   └── security.py          # Argon2 y emisión/validación de JWT
│   ├── alembic/
│   │   ├── env.py               # Integración de Alembic con metadatos SQLAlchemy
│   │   └── versions/
│   │       └── 0001_identity.py # Esquema inicial de organizaciones y usuarios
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

- **Frontend:** React 19, JavaScript/JSX, Vite 6, `lucide-react`; aplicación de página única sin biblioteca de enrutamiento.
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
7. Un `401` al cargar identidad/dashboard elimina el token y devuelve a la pantalla de acceso. Otros errores muestran un mensaje genérico, con acción para reintentar o cerrar sesión.
8. Cerrar sesión elimina el token solamente en el navegador y limpia el estado React.

```text
Navegador (React)
  ├─ POST /auth/login ───────────────> FastAPI
  └─ GET /auth/me, GET /dashboard ──> FastAPI + Bearer JWT
                                         ├─ valida JWT y estado de usuario/empresa
                                         └─ consulta PostgreSQL mediante SQLAlchemy
```

### Estructura interna

El frontend concentra todo el flujo en [main.jsx](frontend/src/main.jsx): componentes `Brand`, `Login`, `Workspace` y `App`, además de la lista de secciones. No hay carpetas de componentes, contextos globales, router ni capa de estado externa. Las solicitudes HTTP se delegan a [api.js](frontend/src/api.js), y los estilos a [style.css](frontend/src/style.css).

En el backend, [main.py](backend/app/main.py) contiene las rutas y dependencias de autenticación; [security.py](backend/app/security.py) resuelve funciones criptográficas; [models.py](backend/app/models.py) define entidades; [db.py](backend/app/db.py) configura SQLAlchemy; y [config.py](backend/app/config.py) carga y valida configuración. No se crean tablas automáticamente al arrancar: el esquema se gestiona mediante Alembic.

## 4. Funcionalidad actual por apartado

### Acceso

La pantalla de login solicita correo y contraseña. El navegador aplica validación HTML de correo y campos requeridos, limita la contraseña enviada a 256 caracteres, muestra progreso mientras espera y expone errores con `role="alert"`. Si el backend no es alcanzable (`TypeError` de `fetch`), el mensaje indica revisar la API.

El backend normaliza el correo de entrada a minúsculas para buscarlo, valida la contraseña, y rechaza con respuesta `401` común las credenciales inválidas, usuarios desactivados y empresas desactivadas. Para cuentas inexistentes se verifica un hash ficticio Argon2, reduciendo diferencias de coste que podrían facilitar la enumeración de cuentas.

### Workspace / Inicio

El panel autenticado muestra:

- Organización activa y administrador conectado.
- Navegación lateral de operación y encabezado `Workspace / Inicio`.
- Saludo personalizado, versión `v0.1 · Fase inicial` y mensaje de cuenta/empresa activa.
- Cuatro tarjetas de métricas (Máquinas, Establecimientos, Visitas e Ingresos) con guion y etiqueta de módulo no disponible.
- Una cuadrícula de próximos módulos, todos bloqueados.
- Pie de página que contrasta el identificador de organización devuelto por el dashboard con la organización de `/auth/me`.

El backend responde actualmente con `metrics: null` y marca algunos módulos como `planned`; no existe consulta de métricas ni de información operativa.

### Navegación y módulos anunciados

La lista declarada en `sections` contiene Inicio, Máquinas, Establecimientos, Mapa, Rutas, Cortes, Inventario, Mantenimiento y Finanzas. Solo Inicio es navegable visualmente y está resaltado. Los demás elementos del menú son `<div>` deshabilitados con candado; no son enlaces y no cambian de ruta. Sus descripciones son orientativas, no especificaciones completas de comportamiento.

No se encontraron implementaciones operativas de mapa, visitas/rutas, acuerdos, cortes/comisiones, inventario, reparaciones, ingresos o gastos. Las cuatro métricas del dashboard tampoco están conectadas a datos.

### Endpoints disponibles

| Método | Ruta | Comportamiento |
|---|---|---|
| `GET` | `/health` | Público. Devuelve estado `ok` y versión. |
| `POST` | `/auth/login` | Público. Recibe correo/contraseña y devuelve `access_token` y `token_type`. |
| `GET` | `/auth/me` | Requiere Bearer JWT. Devuelve identidad, rol y organización, nunca el hash de contraseña. |
| `GET` | `/dashboard` | Requiere Bearer JWT. Devuelve `organization_id`, módulos planeados y `metrics: null`. |

No hay endpoints CRUD ni documentación de contrato independiente de estas implementaciones. FastAPI genera documentación interactiva en `/docs`.

## 5. Identidad, datos y límites multiempresa

### Entidades actuales

La migración `0001_identity` crea solo dos tablas:

- **organizations:** UUID, nombre (máximo 160), activo y fecha de creación.
- **users:** UUID, `organization_id` obligatorio con FK e índice, correo único global (máximo 254), nombre (máximo 160), hash de contraseña, rol (máximo 32), activo y fecha de creación.

El modelo expresa que cada usuario pertenece a una organización; el correo es único a nivel global, por lo que un mismo correo no puede asociarse hoy a varias empresas. El rol inicial que crea el script es `owner`; en el estado actual no se implementa una matriz de permisos ni autorización basada en roles.

### Validación y sesión

- Las contraseñas se guardan con Argon2; no se persisten en texto plano.
- El JWT incluye `sub`, `iat`, `exp`, `iss=arcadex` y `aud=arcadex-web`; la duración por defecto es 60 minutos.
- La validación exige claims, algoritmo HS256, issuer y audience esperados.
- Cada solicitud protegida vuelve a consultar usuario y organización y comprueba que ambos sigan activos. Suspender una empresa invalida también tokens ya emitidos.
- El token permanece en `sessionStorage`, no en una cookie HttpOnly; cerrar sesión no revoca el JWT en el servidor.
- No se implementan refresh tokens, revocación individual, límite de intentos de login ni recuperación de contraseña en el código actual.

Para cualquier futura consulta de datos de negocio, el `organization_id` debe derivarse de la identidad autenticada y utilizarse como filtro en el servidor; no debe confiarse en un identificador de empresa enviado por el cliente. Este principio está probado actualmente para `/dashboard`, que obtiene la organización desde `current_user`.

## 6. Estilos e interfaz visual

La estética es un dashboard oscuro de producto SaaS, con contraste alto, acentos verde/turquesa y tarjetas con bordes sutiles. Los estilos están escritos en CSS plano y centralizados en `frontend/src/style.css`; no hay framework CSS ni fuente remota.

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
- CORS permite los orígenes configurados, métodos GET/POST y headers Authorization/Content-Type; `allow_credentials` está desactivado.

## 8. Pruebas y estado de validación

`backend/tests/test_auth.py` configura una base SQLite temporal aislada y cubre:

1. Salud de API.
2. Rechazo de contraseña incorrecta y usuario inexistente.
3. Protección de rutas ante ausencia o invalidez de token.
4. Identidad y aislamiento de organización, además de no exponer `password_hash`.
5. Invalidación de una sesión existente al desactivar la empresa.

Verificación realizada durante este análisis:

- Backend: `5 passed` en pytest.
- Frontend: `npm run build` completó correctamente con Vite.
- Pytest emitió una advertencia deprecatoria de Starlette sobre el uso de httpx con su `TestClient`; no impidió las pruebas.

Estas pruebas no demuestran integración con PostgreSQL real, despliegue en Railway ni funcionamiento en navegador; tampoco hay pruebas E2E visibles en el código fuente.

## 9. Límites y puntos de atención para siguientes cambios

1. **Concentración del frontend:** `main.jsx` mezcla autenticación, estado, navegación y varias vistas. Si crece la app, dividir componentes y módulos por funcionalidad sin cambiar de golpe el flujo de sesión.
2. **Dashboard de scaffold:** mantener explícita la diferencia entre datos inexistentes y métricas iguales a cero. La respuesta actual usa `null` y etiquetas planeadas intencionalmente.
3. **Aislamiento multiempresa:** implementar filtros por organización en cada nueva consulta y probar acceso cruzado entre empresas.
4. **Cambios de esquema:** añadir modelos y una migración Alembic correspondiente; no depender de creación automática de tablas.
5. **Permisos:** el campo `role` existe, pero no gobierna autorización. Definir políticas antes de introducir roles o acciones administrativas.
6. **Sesión web:** almacenamiento en `sessionStorage` implica exposición al contexto JavaScript y no hay revocación del token. Revisar el modelo de sesión antes de endurecer despliegue público.
7. **Abuso de autenticación:** no se observa rate limiting ni recuperación de contraseña; considerar esos requisitos antes de habilitar acceso público.
8. **Contratos API:** `api.js` lanza errores desde `detail` o un texto genérico. Mantener consistencia en respuestas y errores al añadir endpoints.
9. **Navegación:** los módulos futuros no son rutas; habilitar entradas solo cuando la vista y su flujo estén implementados.
10. **Documentación:** el README menciona que no se incluye lockfile y que no se confirmó el build del frontend, pero en el estado analizado sí existe `frontend/package-lock.json` y `npm run build` pasó. Actualizar esas afirmaciones cuando se revise la documentación de instalación.

## 10. Referencias de entrada por tipo de cambio

| Si el cambio es sobre... | Archivos que conviene leer primero |
|---|---|
| Login, sesión o navegación | `frontend/src/main.jsx`, `frontend/src/api.js`, `backend/app/main.py`, `backend/app/security.py`, `backend/tests/test_auth.py` |
| Estilos o responsive | `frontend/src/style.css`, `frontend/src/main.jsx`, `frontend/index.html` |
| Endpoint o regla de negocio | `backend/app/main.py`, `backend/app/models.py`, `backend/app/db.py`, pruebas backend relacionadas |
| Persistencia | `backend/app/models.py`, `backend/alembic/versions/`, `backend/alembic/env.py` |
| Configuración o seguridad | `backend/app/config.py`, `backend/app/security.py`, `backend/app/main.py`, archivos `.env.example` |
| Build/despliegue | `frontend/Dockerfile`, `frontend/nginx.conf.template`, `frontend/vite.config.js`, `backend/Dockerfile`, `README.md` |

