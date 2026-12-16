# ArcadeX — Roadmap

Propósito: controlar el alcance y avance real del producto. Las reglas de trabajo están en AGENTS.md; el estado técnico detallado, en CONTEXTO_PROYECTO.md.

## Estado actual

* Línea actual: v0.5 — Cortes y comisiones.
* Fase 1: implementada; instalación local del frontend y configuración de PostgreSQL en Railway reportadas por el usuario. Validación integral contra Railway pendiente de confirmación.
* Fase 2: validación funcional confirmada por el usuario; migración Railway confirmada. Persisten las limitaciones técnicas indicadas abajo.
* Fase 3: usuario autorizó avanzar desde v0.3 y sus ajustes visuales; límites técnicos permanecen.
* Fase 4: implementación local v0.4 con validación parcial; aceptación del usuario pendiente.
* Fase 5: implementación local; validación parcial y aceptación del usuario pendientes.
* Fases 6–10: planificadas.

## Fases

| Fase      | Alcance principal                                                                                       | Estado                                                                       |
| --------- | ------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| 1 · v0.1 | Infraestructura, organizaciones, usuarios, autenticación y workspace inicial                           | Implementada; validación local parcial                                      |
| 2 · v0.2 | Tipos, zonas, establecimientos, máquinas, asignaciones e indicadores operativos                        | Validación funcional confirmada por usuario; límites técnicos pendientes |
| 3 · v0.3 | ArcadeX Maps: mapa, marcadores por establecimiento, fichas, filtros y selección de coordenadas         | Usuario autorizó avanzar; límites técnicos documentados |
| 4 · v0.4 | Smart Routes: rutas configurables, orden de paradas, estimación de trayectos y visitas                 | Implementación local; validación parcial y aceptación pendientes |
| 5 · v0.5 | Cortes, recolección de efectivo, comisiones, gastos y cierre de jornada                                | Implementación local; validación parcial y aceptación pendientes |
| 6         | Dashboard financiero, rentabilidad por máquina/ubicación/zona, recuperación de inversión y reportes | Planificada                                                                  |
| 7         | Inventario, reposiciones, mantenimiento, incidencias y QR                                               | Planificada                                                                  |
| 8         | Operación móvil, PWA, modo sin conexión y notificaciones                                             | Planificada                                                                  |
| 9         | Inteligencia de negocio, optimización avanzada, anomalías y estimaciones                              | Planificada                                                                  |
| 10        | Plataforma SaaS, administración global, planes y suscripciones                                         | Planificada                                                                  |

El orden y la numeración de versiones futuras pueden ajustarse con autorización del usuario. Las funcionalidades avanzadas son propuestas, no compromisos cerrados. El sistema se orienta a equipos y actividades legalmente permitidos.

## Fase 2 — Catálogos operativos

* Migración incremental: machine_types, zones, locations, machines, machine_assignments.
* CRUD, bajas lógicas, reactivación, búsquedas, filtros y validación de dependencias de los cuatro catálogos.
* Códigos manuales únicos por empresa, conservando ceros iniciales; estado operativo separado de activo/inactivo.
* Establecimientos con coordenadas opcionales en pares válidos, GPS autorizado, edición manual y comisión configurable de 0–100%.
* Asignación, traslado y retiro de máquinas con historial, transacciones y una única asignación vigente garantizada en PostgreSQL; permitir máquinas sin ubicación.
* Dashboard con métricas operativas reales; mantener módulos de visitas e ingresos como pendientes, sin cifras ficticias.
* UI responsive integrada al workspace y aislamiento multiempresa en todo el flujo.

### Criterios de cierre

* [X] Integración sobre el repositorio actual, sin regresión observada en las pruebas de autenticación.
* [X] Migración revisada y aplicada en el entorno autorizado (el usuario confirmó ejecución exitosa en Railway).
* [ ] CRUD, GPS, traslados, retiros e historial funcionales.
* [ ] Duplicados, dependencias, acceso cruzado y concurrencia verificados; restricciones específicas probadas en PostgreSQL aislado o limitaciones documentadas.
* [X] Dashboard consultando datos reales; compilación frontend y pruebas backend verificadas en local.
* [X] Documentación técnica y validación funcional del usuario registradas.

## Avance actual de Fase 2

* Implementados los CRUD de tipos de máquina, zonas, establecimientos y máquinas, con códigos por empresa, búsqueda/filtros/paginación, bajas lógicas y reactivación.
* Los establecimientos admiten zona opcional, coordenadas en pareja, captura GPS sujeta al permiso del navegador y comisión de 0–100%.
* Máquinas usan estados `operational`, `maintenance` y `out_of_service`; asignar, trasladar y retirar conserva historial. Retirar desasigna sin dar de baja el equipo.
* Aislamiento por empresa aplicado a consultas y referencias; constraints compuestas y unicidad parcial añadidas en la migración `0002_operational_catalogs`.
* Dashboard consulta conteos de catálogos y estados actuales; rutas/visitas e ingresos siguen pendientes.
* Verificación local: 8 pruebas backend pasaron en SQLite aislado, la migración 0002 completó upgrade/downgrade/re-upgrade y `npm run build` pasó. No se validó GPS en navegador ni se ejecutó prueba PostgreSQL aislada; SQLite no refleja los índices por expresión en `alembic check`.
* El usuario confirmó la migración en Railway y la validación funcional de Fase 2. Esta sesión no consultó directamente la base.

## Avance de Fase 3

* Mapa Leaflet/OpenStreetMap, agrupación, filtros, métricas multiempresa, fichas y captura de coordenadas integrados sin migración nueva.
* Ajuste visual: indicadores compactos, clusters semánticos, controles con iconos y panel responsive de establecimientos.
* 9 pruebas backend en SQLite y build frontend correctos; navegador local con API y GPS simulados comprobó captura y vista móvil. El usuario autorizó avanzar; las comprobaciones integrales con datos reales quedan pendientes.
* No se validaron concurrencia ni restricciones específicas en PostgreSQL aislado; SQLite no las sustituye. GPS físico, proveedor real y pruebas móviles integrales requieren verificación adicional.

## Avance de Fase 4

* Rutas, constructor, instantáneas de recorrido, visitas con historial de acciones, dashboard y proveedor vial opcional integrados. Sin proveedor se conserva el recorrido manual.
* Migración incremental probada con upgrade/downgrade/re-upgrade en SQLite aislado; 10 pruebas backend y build frontend correctos. Navegador probado con API y datos locales aislados en escritorio y móvil.
* Pendientes: PostgreSQL aislado y concurrencia real, proveedor OpenRouteService real con clave y aceptación del usuario. No se ejecutó migración en Railway.

## Avance de Fase 5

* Implementada la zona horaria IANA configurable por empresa, con `America/Mazatlan` como valor inicial; requiere la migración `0003_organization_timezone`.
* Implementados cortes individuales y por visita, comisiones, pagos y reembolsos, gastos y categorías, anulaciones auditadas, cierres inmutables e integración con mapas, rutas, catálogos y dashboard.
* Reglas acordadas: cálculos monetarios con redondeo de medio centavo hacia arriba; resultado operativo igual a recolectado menos comisiones generadas y todos los gastos; origen explícito de pagos; cierres históricos inmutables y ajustes auditados posteriores, regularizando pagos antes de anular; cortes por visita solo en paradas pendientes o visitadas de recorridos activos.
* Los cierres conservan la zona aplicada; los indicadores de recorridos existentes utilizan UTC. La comisión de importe cero se identifica como `zero`, no como pagada.
* Pruebas backend en SQLite y compilación frontend correctas; migraciones verificadas en SQLite aislado. Pendientes: PostgreSQL aislado y concurrencia real, aceptación del usuario y validación de campo. El agente no ejecutó migraciones en Railway.
* Se detectó una variante anterior de `0004` ya aplicada; `0005` prepara su reconciliación si las tablas financieras están vacías, y se detiene si contienen operaciones. La corrección se probó en SQLite aislado; ejecución en PostgreSQL y Railway pendientes de autorización y validación.

## Deuda técnica conocida

La línea base v0.1 documenta sesión JWT en sessionStorage sin revocación individual, ausencia de refresh tokens, rate limiting, recuperación de contraseña y autorización granular por roles. Revisar estos puntos antes de exponer comercialmente el sistema. La integración PostgreSQL y las pruebas de navegador requieren confirmación independiente. No resolver toda la deuda en una fase no relacionada sin autorización.

## Estados de seguimiento

* Planificada: alcance futuro, sin implementación confirmada.
* En desarrollo: cambios iniciados en el repositorio.
* Implementada: código integrado; validación pendiente o parcial.
* Validada: comprobaciones pertinentes ejecutadas, resultados y límites documentados.
* Aprobada: usuario confirma aceptación de la entrega.

Actualizar únicamente la fase afectada y sus pendientes; no duplicar la arquitectura ni el detalle técnico de CONTEXTO_PROYECTO.md.
