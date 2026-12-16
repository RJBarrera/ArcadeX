
ArcadeX — Instrucciones para agentes de desarrollo

1. Contexto y alcance
   Implementa directamente la tarea solicitada; evita propuestas o tutoriales si no se piden.
   El código actual y las migraciones del repositorio son la fuente de verdad técnica. CONTEXTO_PROYECTO.md describe el estado existente; ROADMAP.md organiza las fases; README.md documenta instalación y ejecución.
   Consulta solo las secciones de documentación y archivos pertinentes. Usa el contexto ya disponible; vuelve a verificarlo cuando existan cambios o contradicciones.
   No implementes fases futuras ni refactorizaciones ajenas a la tarea. Conserva funcionalidades, contratos y cambios locales del usuario.
   Resuelve decisiones técnicas menores siguiendo los patrones existentes. Si falta una regla de negocio que cambie el resultado o existe riesgo de pérdida de datos, solicita aclaración antes de actuar sobre ese punto.
2. Eficiencia de contexto y tokens
   Inspecciona primero el estado de Git (sin modificarlo), el árbol pertinente y las diferencias relevantes, si están disponibles. Usa búsquedas dirigidas y rangos de líneas; amplía la lectura solo cuando sea necesario.
   No releas todo el repositorio en cada tarea ni dupliques información conocida. Excluye node_modules, dist, .venv, caches, binarios y archivos generados de las búsquedas ordinarias.
   No leas ni imprimas secretos de .env; consulta .env.example o los nombres de variables en el código.
   Aplica cambios focalizados. Reutiliza componentes y funciones; evita reemplazar archivos completos sin necesidad.
   Agrupa operaciones relacionadas y ejecuta pruebas focalizadas durante el desarrollo; realiza las comprobaciones de regresión pertinentes al cerrar la tarea.
   Mantén explicaciones, salidas de comandos y documentación breves. No pegues código completo ya escrito en archivos, ni repitas el prompt. Conserva el detalle imprescindible para seguridad, diagnóstico y validación.
3. Arquitectura y compatibilidad
   Conserva React/JSX + Vite, CSS plano, Lucide React, FastAPI, SQLAlchemy, Pydantic, Alembic y PostgreSQL, según las versiones reales del repositorio.
   Reutiliza frontend/src/api.js como cliente HTTP y los patrones de frontend/src/style.css. Separa módulos por responsabilidad cuando su crecimiento lo justifique.
   Mantén el flujo de sesión y los contratos API existentes; cambia autenticación, navegación o dependencias solo cuando la tarea lo requiera. Justifica nuevas dependencias y actualiza el lockfile cuando corresponda.
   Valida entradas en backend; devuelve errores coherentes, sin detalles sensibles. Conserva compatibilidad con clientes existentes o documenta cambios de contrato autorizados.
   Habilita módulos del menú solo cuando su flujo esté implementado. No simules funcionalidades ni métricas: distingue datos reales en cero de módulos sin datos o no implementados.
4. Seguridad y datos multiempresa
   Deriva organization_id de la identidad autenticada; nunca confíes en la organización enviada por el cliente.
   Aplica aislamiento por organización en consultas, mutaciones, relaciones, agregaciones, búsquedas y exportaciones. Comprueba pertenencia de IDs relacionados en el servidor y refuerza la integridad en PostgreSQL.
   Preserva la validación de JWT y el bloqueo de usuarios/organizaciones inactivos. No asumas que un campo role equivale a permisos implementados.
   No expongas credenciales, tokens, hashes de contraseñas ni información de otras empresas. No guardes secretos en código, logs, documentación o Git.
   Utiliza migraciones incrementales de Alembic y conserva su historial. No crees tablas al arrancar la API ni reinicialices la base de datos.
   Preserva registros e historial operativo; usa bajas lógicas cuando proceda. Aplica transacciones, restricciones y control de concurrencia en operaciones críticas.
   Usa Decimal/Numeric para importes monetarios y porcentajes que requieran precisión. Conserva identificadores significativos como texto (p. ej., códigos con ceros iniciales).
   No ejecutes migraciones ni escrituras de prueba contra Railway sin autorización explícita. No alteres .env, no borres datos y no ejecutes operaciones destructivas. Ante una acción irreversible, solicita autorización específica.
5. UI/UX
   Conserva la identidad SaaS oscura de ArcadeX, los tokens CSS, la tipografía e iconografía existentes.
   Prioriza el uso móvil en campo, sin descuidar escritorio: controles táctiles, formularios accesibles y navegación clara.
   Interfaz en español; moneda MXN y formatos locales donde corresponda.
   Incluye estados de carga, vacío, error, éxito y deshabilitado cuando proceda; evita envíos duplicados y confirma acciones sensibles.
   Respeta foco visible, etiquetas accesibles, contraste y prefers-reduced-motion.
6. Validación y entrega
   Añade o actualiza pruebas de las reglas afectadas, incluidos casos negativos y aislamiento multiempresa cuando corresponda.
   Usa bases de prueba aisladas. SQLite no sustituye la validación de restricciones, migraciones o concurrencia específicas de PostgreSQL; prueba estos aspectos en PostgreSQL aislado si está disponible. Si no, reporta la limitación.
   Ejecuta las pruebas backend pertinentes (python -m pytest) y, si cambia el frontend, npm run build desde frontend; usa el entorno Python existente. Comprueba los flujos de navegador cuando sea posible.
   No marques como exitosa ninguna prueba no ejecutada. Distingue fallos previos de los introducidos por el cambio.
   Revisa el diff final. No reviertas cambios ajenos ni hagas commits, pushes o despliegues sin autorización.
7. Documentación y respuesta final
   Actualiza solo las secciones afectadas de CONTEXTO_PROYECTO.md con el estado real del código, contratos, esquema y resultados relevantes.
   Actualiza ROADMAP.md con el avance y pendientes reales; no marques una fase como aprobada sin validación del usuario.
   Actualiza README.md únicamente si cambian instalación, configuración o ejecución. No dupliques los documentos ni crees bitácoras extensas por defecto.
   Responde en español y con este formato breve: Cambios, Archivos, Validación (ejecutada/no ejecutada y resultados), Comandos necesarios, Pendientes/riesgos. Omite apartados vacíos.
