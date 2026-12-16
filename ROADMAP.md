# ArcadeX — Roadmap

Propósito: controlar el alcance y avance real del producto. Las reglas de trabajo están en AGENTS.md; el estado técnico detallado, en CONTEXTO_PROYECTO.md.

## Estado actual

* Línea base: v0.1 — Identidad y acceso.
* Fase 1: implementada; instalación local del frontend y configuración de PostgreSQL en Railway reportadas por el usuario. Validación integral contra Railway pendiente de confirmación.
* Fase 2: implementación v0.2 integrada localmente; pruebas SQLite y build frontend ejecutados. El usuario confirmó que la migración terminó correctamente en Railway; la validación funcional PostgreSQL y aceptación de la fase siguen pendientes.
* Fases 3–10: planificadas; no implementadas según la línea base.

## Fases

| Fase      | Alcance principal                                                                                       | Estado                                                                       |
| --------- | ------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| 1 · v0.1 | Infraestructura, organizaciones, usuarios, autenticación y workspace inicial                           | Implementada; validación local parcial                                      |
| 2 · v0.2 | Tipos, zonas, establecimientos, máquinas, asignaciones e indicadores operativos                        | Implementada; migración Railway confirmada por usuario; validación parcial |
| 3         | ArcadeX Maps: mapa, marcadores por establecimiento, fichas, filtros y selección de coordenadas         | Planificada                                                                  |
| 4         | Smart Routes: rutas configurables, orden de paradas, estimación de trayectos y visitas                 | Planificada                                                                  |
| 5         | Cortes, recolección de efectivo, comisiones, gastos y cierre de jornada                                | Planificada                                                                  |
| 6         | Dashboard financiero, rentabilidad por máquina/ubicación/zona, recuperación de inversión y reportes | Planificada                                                                  |
| 7         | Inventario, reposiciones, mantenimiento, incidencias y QR                                               | Planificada                                                                  |
| 8         | Operación móvil, PWA, modo sin conexión y notificaciones                                             | Planificada                                                                  |
| 9         | Inteligencia de negocio, optimización avanzada, anomalías y estimaciones                              | Planificada                                                                  |
| 10        | Plataforma SaaS, administración global, planes y suscripciones                                         | Planificada                                                                  |

El orden y la numeración de versiones futuras pueden ajustarse con autorización del usuario. Las funcionalidades avanzadas son propuestas, no compromisos cerrados. El sistema se orienta a equipos y actividades legalmente permitidos.

## Próxima entrega: Fase 2 — Catálogos operativos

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
* [ ] Documentación técnica actualizada y validación del usuario registrada.

No iniciar la Fase 3 hasta que el usuario apruebe avanzar.

## Avance actual de Fase 2

* Implementados los CRUD de tipos de máquina, zonas, establecimientos y máquinas, con códigos por empresa, búsqueda/filtros/paginación, bajas lógicas y reactivación.
* Los establecimientos admiten zona opcional, coordenadas en pareja, captura GPS sujeta al permiso del navegador y comisión de 0–100%.
* Máquinas usan estados `operational`, `maintenance` y `out_of_service`; asignar, trasladar y retirar conserva historial. Retirar desasigna sin dar de baja el equipo.
* Aislamiento por empresa aplicado a consultas y referencias; constraints compuestas y unicidad parcial añadidas en la migración `0002_operational_catalogs`.
* Dashboard consulta conteos de catálogos y estados actuales; rutas/visitas e ingresos siguen pendientes.
* Verificación local: 8 pruebas backend pasaron en SQLite aislado, la migración 0002 completó upgrade/downgrade/re-upgrade y `npm run build` pasó. No se validó GPS en navegador ni se ejecutó prueba PostgreSQL aislada; SQLite no refleja los índices por expresión en `alembic check`.
* El usuario confirmó que `python -m alembic upgrade head` terminó correctamente en Railway. Esta sesión no consultó directamente la base. La fase no está aprobada por el usuario; no comenzar Fase 3.

## Deuda técnica conocida

La línea base v0.1 documenta sesión JWT en sessionStorage sin revocación individual, ausencia de refresh tokens, rate limiting, recuperación de contraseña y autorización granular por roles. Revisar estos puntos antes de exponer comercialmente el sistema. La integración PostgreSQL y las pruebas de navegador requieren confirmación independiente. No resolver toda la deuda en una fase no relacionada sin autorización.

## Estados de seguimiento

* Planificada: alcance futuro, sin implementación confirmada.
* En desarrollo: cambios iniciados en el repositorio.
* Implementada: código integrado; validación pendiente o parcial.
* Validada: comprobaciones pertinentes ejecutadas, resultados y límites documentados.
* Aprobada: usuario confirma aceptación de la entrega.

Actualizar únicamente la fase afectada y sus pendientes; no duplicar la arquitectura ni el detalle técnico de CONTEXTO_PROYECTO.md.
