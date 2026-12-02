# Crear, preparar o desplegar desde Codex

## Crear un proyecto

Identifica qué hará el usuario final y qué operación verificará que funciona. Aclara qué recursos se crean, cuáles pertenecen a otro equipo y qué seguirá existiendo después de Destroy. Usa `init` para la base de Terraform y el manifiesto v2 en un directorio nuevo. En proyectos existentes empieza con `check`. Completa en el repositorio dueño la aplicación, las variables, los hooks, los artefactos y las pruebas que requiere ese caso. Para AIDP usa los bloques de plataforma, workspace y capas Medallion cuando correspondan. Para Functions y APEX consulta los recursos y las pruebas de la versión elegida de Invoice Extractor.

Valida el manifiesto con `check --check-presentation` desde la raíz instalada del plugin y comprueba Terraform con la [skill de infraestructura](../../oci-terraform/SKILL.md). Si tienes acceso al código del portal, usa `--studio` para cotejar su validador. Conserva el lockfile del proveedor y prueba con proveedores simulados los caminos de creación, reutilización y fallo. Antes de presentar un proyecto como operativo, verifica su operación de negocio con el despliegue autorizado.

## Preparar el formulario en conversación

1. Resuelve en el catálogo del portal elegido el proyecto, el tag y su SHA. Lee el manifiesto de ese tag. Si trabajas desde una copia local, identifica su revisión y presenta las selecciones como simulación hasta comprobarlas en el portal.
2. Usa el formulario del portal con la sesión del usuario. Ofrece en el chat las opciones públicas visibles del grupo actual, en el orden del manifiesto. Respeta los valores ya indicados y los predeterminados. Al cambiar un modo, región o compartimento, vuelve a consultar los controles activos y descarta las selecciones dependientes obsoletas. Las opciones dinámicas proceden del inventario autenticado. Si está vacío o la consulta falla, comunica el estado que muestra el portal.
3. El usuario introduce credenciales OCI, archivos y campos secretos directamente en los controles protegidos. Trata todo campo marcado `secret` como secreto aunque su tipo sea texto. Omite sus valores de preguntas, resúmenes, capturas y trazas. Si falta una sesión o archivo imprescindible, conserva lo avanzado e indica el paso exacto en el portal.
4. Resume el destino, los recursos nuevos y los reutilizados por nombre y compartimento. Para una solicitud de validar, ejecuta **Validate** y devuelve sus errores por campo. Distingue la validación de entradas del PLAN de OCI Resource Manager que corre en el job. Cambiar el destino, la versión o una elección exige validar otra vez.
5. Para una solicitud explícita de desplegar esa selección validada, usa **Deploy** una vez. Si hay un envío incierto, consulta **Jobs** e identifica la ejecución antes de volver a enviar. Sigue ID, tareas reales de PLAN/APPLY y resultado de los hooks. Conserva los recursos externos seleccionados para reutilización. Para Destroy abre su revisión y comunica los recursos propios, compartidos y bloqueos antes de ejecutar una eliminación autorizada.
6. Si hay fallos, usa la [skill de diagnóstico](../../oci-deploy-studio-diagnostics/SKILL.md) con el job y el SHA. Distingue los recursos creados, la fase fallida y las comprobaciones pendientes. Con trabajo independiente, un explorador de solo lectura puede revisar el contrato o correlacionar evidencia. El agente principal conserva la sesión y la responsabilidad de enviar y seguir el job.

## Ejemplos

- «Prepara Invoice Extractor en el compartimento indicado y reutiliza la red». Pregunta por la VCN y la subred disponibles en el compartimento de red. Después ofrece las aplicaciones de Functions compatibles que liste el formulario. Al validar, indica qué creará, qué reutilizará y cualquier campo pendiente.
- «Configura Workbench Starter Kits con una plataforma existente». Selecciona plataforma y workspace. Recorre Landing, Bronze, Silver y Gold según la release. Recoge el código de registro en el portal. Tras un despliegue autorizado, verifica el acceso al portal y la operación de laboratorio acordada.
