# SISBE-AVE | versión 0.2 (piloto)

Aplicación independiente de Alerta Temprana. Reutiliza el cliente Canvas del ZIP original, con protección adicional de paginación y redirecciones. No modifica el repositorio anterior ni realiza escrituras en Canvas.

## 1. Supabase (proyecto nuevo)
1. Cree un proyecto nuevo, no utilice el de Alerta Temprana.
2. En SQL Editor ejecute `sql/schema.sql` en un proyecto nuevo. Si ya instaló v0.1, ejecute únicamente `sql/migrate_v01.sql` para conservar los datos existentes.
3. No cree usuarios de Supabase. Obtenga Project URL y la clave privada legacy `service_role` del proyecto nuevo. Guárdela exclusivamente en Secrets del servidor. Nunca use una clave anon para esta versión.
4. RLS permanece habilitada; anon y authenticated no tienen acceso a las tablas. El backend usa service_role, que omite RLS. No hay login ni roles internos: cualquier visitante autorizado a acceder a la app puede consultar, editar y exportar datos. Por ello es obligatorio limitar el acceso mediante el alojamiento privado o la red institucional. Un repositorio privado por sí solo no protege la app.

## 2. GitHub y Streamlit
1. Cree un repositorio **privado** nuevo. Suba el contenido de este ZIP, incluyendo `.streamlit/config.toml`, no la carpeta externa. No suba Excel institucionales, tokens, ni secretos. 
2. En Streamlit Community Cloud cree una app desde ese repo, `app.py`, Python 3.11 o 3.12.
3. En Advanced settings > Secrets pegue los tres campos de `.streamlit/secrets.example.toml` con sus valores reales:
   ```toml
   SUPABASE_URL = "https://TU-PROYECTO.supabase.co"
   SUPABASE_SERVICE_ROLE_KEY = "TU-CLAVE-PRIVADA-SERVICE-ROLE"
   CANVAS_URL = "https://uvg.instructure.com"
   ```
4. Mantenga la app privada/restringida y valide que la institución autoriza el almacenamiento y procesamiento de estos datos en los proveedores elegidos. No publique reportes en enlaces abiertos.
5. Deploy en un entorno de acceso restringido. Abra la app directamente; no hay login interno.

Local: `python -m venv .venv`, active el entorno, `pip install -r requirements.txt`, copie secrets.example.toml a `.streamlit/secrets.toml`, complete valores y ejecute `streamlit run app.py`.

## 3. Carga inicial
En Gestión de becarios, seleccione los dos archivos originales. Escriba una cohorte para cada archivo: p. ej. `Primera cohorte 2026` y `Segunda cohorte 2026`. La hoja CASOS PARTTICULARES se importa con la segunda cohorte; la hoja Código de colores se omite. Revise la vista previa, las filas descartadas y los cambios antes de confirmar. No se importan DPI, nacimiento, edad, estado civil, saldos, deudas ni motivos. Se conserva correo personal solo para coincidencia exacta y no se muestra en informes. Los estados vacíos quedan Por verificar: confirme vigencia con Becas. Los porcentajes de financiamiento no se incluyen en esta versión.

Validación real de archivos (sin publicar datos): 124 filas válidas del Reporte becarios; 75 del archivo segunda cohorte (1 fila incompleta excluida); 199 filas válidas antes de deduplicar, 196 carnés distintos entre archivos, 198 claves carné/cohorte con las cohortes sugeridas. Hay carnés presentes en más de una cohorte: filtre el padrón por cohorte al consultar o resuelva la situación institucionalmente. No se presupone que la coincidencia más reciente sea la correcta. Duplicados exactos dentro de una cohorte se consolidan; conflictos dentro de una cohorte se excluyen de la importación hasta corregirlos. La importación actualiza todos los campos del registro existente, incluida la vigencia: confirme expresamente.

## 4. Generación
Inicio y Canvas > token de lectura con permisos de cursos, secciones, inscripciones, usuarios, tareas y entregas > conectar > seleccionar cursos > cargar secciones > seleccionar todas o algunas > elegir cohortes del padrón > Generar resultados. El token se mantiene solo en sesión. La lista corresponde a los permisos del token y no necesariamente a todos los cursos de la universidad. Se consultan inscripciones activas; las concluidas no forman parte del piloto. Los cursos con errores se identifican; no se guardan cortes parciales. Resultados permite filtros, ficha individual, resumen de becas, estudiantes sin vincular y exportación. El Excel incluye alcance y errores, por lo que un informe parcial debe tratarse como tal. Historial permite guardar y recuperar cortes completos; no reconstruye resultados históricos desde Canvas.

## 5. Criterios
- Identidad: carné SIS/login numérico o sufijo numérico en correo UVG, y correo exacto. Conflictos se excluyen del match; nombre solo genera alerta. No se asigna una beca por similitud de nombre. No figura en el padrón no significa no becado.
- Una fila por ID Canvas y curso; varias secciones se consolidan. Si las notas de dos inscripciones discrepan, se muestran sin dato. La nota actual/final son current_score/final_score de Canvas, no una suma recalculada.
- Avance: entregadas entre actividades evaluables publicadas, vencidas a la fecha de consulta y con entrega/fecha aplicable conocida. Se excluyen exoneradas. Se utiliza cached_due_date cuando existe; si hay fechas diferenciadas y no hay vencimiento individual, se marca sin dato. No hay plan semanal en este piloto. Un registro de entrega ausente no se presupone pendiente. Revisar la columna de actividades sin dato antes de interpretar porcentajes; un 100% puede ser parcial. Las actividades calificadas sin entrega digital pueden contar como completadas si Canvas las marca graded y no missing.
- Riesgo de desconexión: hasta 24 h bajo, >24 hasta 72 medio, >72 alto. Si Canvas no informa último acceso, Sin dato. No es riesgo académico integral ni criterio de pérdida de beca. Promedios simples con notas disponibles, no ponderados por créditos.
- Los datos y porcentajes son del momento de consulta, no certificación académica ni historial oficial.

## 6. Verificación y pendientes
`python -m unittest discover -s tests -v` ejecuta pruebas sintéticas de importación, identidad, métricas, secciones duplicadas y Excel. Se comprobó la lectura de los dos archivos reales. No se ha conectado a Canvas ni a Supabase reales; valide los permisos, denegación de acceso directo con anon/authenticated y acceso del backend con service_role, fechas diferenciadas y notas de una muestra contra Canvas antes de producción. SQL no ejecutado contra servidor. No se incluye la base de bienestar del ZIP original para evitar replicar datos personales; el asesor puede cargarse mediante el padrón/edición manual. Pendientes de una siguiente iteración: vínculo manual persistente Canvas-ID, informes PDF y ZIP de fichas, gráficos longitudinales, historial de cambios por campo, sincronización de bienestar, gestión detallada de múltiples becas simultáneas, catálogo separado y ponderaciones. No hay automatizaciones ni envío de correos. Las tablas utilizan carné/cohorte y una beca por clave; los cortes guardan resultados por curso, no el detalle de actividades. La aplicación debe considerarse un piloto hasta validar con datos y credenciales reales.
