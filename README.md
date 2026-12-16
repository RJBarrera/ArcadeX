# ArcadeX v0.1 — Infraestructura e identidad

Sistema de administración de máquinas recreativas y operaciones en campo. Esta entrega contiene una base funcional de autenticación, empresas y dashboard inicial, sin datos simulados ni módulos operativos todavía.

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

## 3. API inicial

| Método | Ruta        | Acceso                       |
| ------- | ----------- | ---------------------------- |
| GET     | /health     | Público, estado del proceso |
| POST    | /auth/login | Correo y contraseña         |
| GET     | /auth/me    | JWT Bearer                   |
| GET     | /dashboard  | JWT Bearer                   |

Se deriva la empresa del usuario autenticado, no de parámetros enviados por el cliente. Una empresa desactivada no puede iniciar sesión ni utilizar un token existente. Las futuras consultas operativas deberán filtrar por `organization_id` y contar con pruebas de aislamiento.

## 4. Pruebas

Desde `backend`:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Las pruebas usan una base SQLite temporal aislada y no necesitan PostgreSQL. Cubren salud, credenciales inválidas, protección de rutas, identidad de dos empresas y suspensión. No reemplazan las pruebas de integración contra PostgreSQL.

## 5. Railway (después de validar localmente)

- Crea un proyecto independiente con PostgreSQL y dos servicios desde un mismo repositorio: `backend` y `frontend` como directorios raíz respectivos. Cada uno incluye Dockerfile.
- Backend: configura `DATABASE_URL` (conexión interna de PostgreSQL para el servicio desplegado), `JWT_SECRET`, `ACCESS_TOKEN_MINUTES` y `CORS_ORIGINS` como arreglo JSON con el origen HTTPS exacto del frontend. Ejecuta `python -m alembic upgrade head` como paso explícito previo a la puesta en servicio. Crea la cuenta propietaria desde un entorno autorizado que tenga acceso a la misma base.
- Frontend: configura `VITE_API_URL` con la URL HTTPS pública del backend como variable disponible en build (`ARG` del Dockerfile). Vite incorpora este valor al compilar; reconstruye si cambia.
- Antes de abrir el servicio al público: HTTPS, limitación de intentos de login, revocación/renovación de sesiones, copias de seguridad, auditoría, revisión de dependencias y pruebas E2E.

## Decisiones y límites de esta versión

- Una cuenta de correo pertenece a una empresa (correo único global). Se puede extender a membresías múltiples posteriormente.
- JWT de acceso de 60 minutos por defecto, guardado en `sessionStorage` para conservar la sesión al recargar una pestaña; el cierre local elimina el token del navegador, pero no lo revoca en el servidor. No hay refresh token. Para producción, revisar estrategia de sesión y mitigación XSS.
- UI oscura responsive, todavía no PWA ni modo offline. Los módulos futuros están visiblemente bloqueados. Dashboard sin métricas inventadas.
- No hay administración de usuarios desde UI, mapas, rutas, cortes, ni catálogo de máquinas todavía.
- Backend validado con cinco pruebas automatizadas en SQLite. No se verificó contra PostgreSQL real, Railway ni navegador. No fue posible instalar paquetes npm en el entorno de generación (caché sin dependencias); por ello no se incluye lockfile ni se confirma la compilación de frontend. Ejecuta npm install y npm run build localmente para verificar y conserva el lockfile generado.

## Próxima fase

Catálogos de tipos de máquinas, zonas, establecimientos (coordenadas), máquinas enumeradas y asignaciones con historial. Después se integra el mapa y la creación manual de rutas. Los acuerdos de comisión y la disponibilidad de contadores físicos se definirán con el usuario real antes de construir los cortes.
