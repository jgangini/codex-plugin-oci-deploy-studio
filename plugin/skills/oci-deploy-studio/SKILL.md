---
name: oci-deploy-studio
description: Crea proyectos OCI con Terraform y guía en conversación la selección, validación, despliegue y seguimiento de una release usando el formulario de Deploy Studio v2.
---

# AI Cloud Tech Next · Deploy Studio v2

Para operar desde Codex con un perfil OCI local, usa [Despliegue directo](../oci-deploy-studio-direct/SKILL.md).

Para crear desde cero, elegir opciones como en el formulario, validar o desplegar una release, sigue el [flujo conversacional](references/formulario-conversacional.md).

1. Identifica el repositorio propietario, el ID del catálogo y el tag de la solución. Lee el manifiesto y los hooks existentes. En un proyecto nuevo puedes generar el manifiesto v2 y la base Terraform juntos con `scripts/deploy_studio.py init` desde la raíz del plugin. Si Terraform ya se generó con los mismos bloques, usa `init --manifest-only` con los mismos identificadores y opciones. Para infraestructura existente con otro contrato, usa `check` primero y adapta el manifiesto en el repositorio propietario.
2. Empieza con **OCI credentials**, usando `oci_config` y `oci_key`. La interfaz comparte la validación de los dos archivos y muestra **OCI credits** cuando recibe el saldo. Sigue con **Services to deploy**. Elige la región del OCI config si es compatible y ofrece los compartimentos que admite el proyecto. Deriva el nombre nuevo del ID del proyecto en minúsculas y con guiones.
3. Declara los controles específicos en `form.groups` y `form.fields`. Agrega **Services mode** para AIDP y los selectores de plataforma y workspace al reutilizar. Conserva los nombres `oci_landing`, `oci_bronze`, `oci_silver` y `oci_gold` en Medallion. Incluye `oci_artifacts` cuando el caso tenga componentes complementarios.
4. Ejecuta `scripts/deploy_studio.py check <proyecto>` desde la raíz instalada del plugin. Para probar el validador exacto del portal si tienes acceso a su código, agrega `--studio <copia-del-portal>` y usa el entorno Python del backend. Comprueba que los campos, incluidas las transformaciones de secretos, correspondan a variables o entradas declaradas de hooks. `preflight` prepara y valida entradas; `post_apply` configura la aplicación y reporta los resultados que el manifiesto declare.
5. Antes de publicar un tag, verifica la compatibilidad con el portal de prueba y coordina la verificación con los mantenedores del catálogo público. Si tienes ambas revisiones del backend, repite `--studio` para [comparar sus validadores](references/portal-verification.md). Cuando el portal selecciona el tag más reciente por defecto, el tag puede activar el manifiesto en producción aunque la release de GitHub sea preliminar. Coordina la actualización del portal si su validador todavía rechaza el contrato. Después de publicar, verifica el tag y el SHA del repositorio dueño y usa `verify-release` para comprobar la primera opción del selector y el manifiesto que sirve el portal. Usa el flujo de Deploy Studio para validar PLAN y revisa APPLY cuando el usuario autorice el despliegue del proyecto concreto.

Para crear o actualizar la imagen de la ficha, sigue la [guía de dimensiones, encuadre y verificación](references/project-preview-image.md).

En proyectos nuevos y al editar la ficha, agrega `--check-presentation` a `check`. Redacta el resumen y ordena los servicios según el [estándar de presentación del proyecto](references/project-presentation.md).

Si el proyecto permite reutilizar una base, aplica el [estándar de Autonomous Database existente](references/existing-autonomous-database.md) para listar las bases disponibles y generar el wallet con OCI cuando lo requiera la conexión.

En Select AI APEX, coloca **APEX application** a la izquierda y **Schemas exposed to Select AI** a la derecha en la primera fila de **Oracle APEX**. Declara cada elemento con `span: 1` u omite `span`. Si hay dos selectores de esquemas, declara uno visible para **Create new** y el otro para **Use existing**. En pantallas estrechas los campos se apilan. Cuando un proyecto ofrece varias aplicaciones APEX, da a cada una su propia opción y conserva sus requisitos de versión.

Para diseñar recursos OCI, ampliar Terraform o validar la infraestructura, usa la [skill Terraform OCI](../oci-terraform/SKILL.md).

Si el proyecto entrega accesos al completar el despliegue, configura su notificación con la [skill Correo de Deploy Studio](../oci-deploy-studio-email/SKILL.md).

Para investigar una ejecución fallida, usa [Diagnóstico de Deploy Studio](../oci-deploy-studio-diagnostics/SKILL.md) con el ID del trabajo y su captura local.

## Verificar el seguimiento y el contrato del portal

Si mantienes el código del portal, ejecuta `verify-studio` sobre tu copia de CloudTechNext para comprobar la recuperación al recargar, el reintento de estado, las tareas de Terraform Destroy por recurso en Deploy Studio y Jobs, Refresh de releases y el correo con datos sintéticos. Las dos vistas siguen el job `DESTROY` de OCI Resource Manager y muestran sus estados observados. Consulta la [guía de verificación del portal](references/portal-verification.md#seguimiento-de-terraform-destroy).

## Verificar la solución después de Apply

Aplica la [verificación funcional después de Apply](references/verification-after-apply.md) para definir las pruebas del proyecto y la evidencia que debe quedar en el job.

## Validar el compartimento antes del despliegue

Aplica esta regla en el flujo compartido de Deploy Studio para todos los proyectos. La validación del manifiesto puede hacerse sin credenciales. La disponibilidad de un nombre se comprueba con el inventario de OCI autenticado.

- **New compartment** significa crear un compartimento hijo directo de la raíz de la tenancy. Si el nombre ya está ocupado en esa raíz, **Validate** debe marcar **New compartment name** con un error y explicar cómo resolverlo. Elige **Existing compartment** para reutilizar el destino o escribe otro nombre para crear uno nuevo.
- **Deploy** repite la comprobación antes de encolar. La ejecución comprueba el destino antes de crear y, si OCI detecta un conflicto al crear, termina con error. Una colisión en modo nuevo nunca autoriza la reutilización automática ni la creación de un stack allí.
- **Existing compartment** usa el destino explícitamente seleccionado en el inventario. Conserva el comportamiento de las solicitudes heredadas en modo automático.
- Verifica el rechazo de un nombre ocupado tanto al validar como al enviar. En pruebas simuladas, cubre también un nombre libre, un compartimento existente seleccionado y un conflicto de OCI entre la comprobación y la creación.

OCI documenta el alcance del nombre en [Creating a Compartment](https://docs.oracle.com/en-us/iaas/Content/Identity/compartments/To_create_a_compartment.htm).
