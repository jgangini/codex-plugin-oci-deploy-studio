---
name: oci-deploy-studio-project
description: Prepara o adapta un proyecto para OCI Deploy Studio con el manifiesto v2, Terraform, hooks y el flujo de GitHub JGangini.
---

# Preparar un proyecto para OCI Deploy Studio

1. Identifica el repositorio propietario, el ID de proyecto y los servicios requeridos. Lee sus instrucciones, el manifiesto y los hooks existentes. Pide una decisión de arquitectura antes de adaptar una demo si cambia el diseño acordado.
2. Consulta las skills de [OCI Deploy Studio](../oci-deploy-studio/SKILL.md) y [Terraform OCI](../oci-terraform/SKILL.md) incluidas en el plugin, y la instalación de confianza de **GitHub JGangini**. Usa el entorno Python del backend de un checkout de CloudTechNext para la validación. Resuelve las rutas en el entorno que ejecuta el agente.
3. En un proyecto con una raíz Terraform nueva o vacía, usa el generador de OCI Deploy Studio. Para conservar HCL compatible, usa **init --manifest-only** con los mismos bloques de servicio. Si ya existe el manifiesto, empieza por **check** y corrige los hallazgos en el repositorio propietario.
4. Declara en **terraform/deploy-studio.json** los controles, variables, hooks, artefactos y outputs que corresponden al proyecto. Conserva la ubicación admitida si ya existe un manifiesto. Deja las credenciales fuera del repositorio y de los informes. Define en **post_apply** qué prueba funcional debe pasar cuando exista un despliegue autorizado.
5. Sigue GitHub JGangini para inventariar la documentación existente, conservar la licencia y comprobar el diff. Ejecuta las pruebas del repositorio y el chequeo de manifiesto. Deja la revisión preparada localmente. Cualquier operación remota requiere autorización para el destino y alcance concretos.
6. Si se autoriza publicar, sigue el **release-publish** del plugin GitHub JGangini para el repositorio, tag estable y SHA aprobados. Verifica el tag publicado con **release-verify**. Entrega el resultado con el nombre del repositorio, la versión y el SHA completo.

Cuando el proyecto use un repositorio o archivos de referencia, prepara primero la carpeta de apoyo con la [skill de bootstrap](../oci-deploy-studio-bootstrap/SKILL.md). Guarda esas copias en `.oci-deploy-studio/tmp/` y anota URL, tag o SHA y licencia antes de incorporar código. Usa la raíz de la solución como `SOLUTION_ROOT` para que el generador escriba los archivos que pertenecen al proyecto.

Estos comandos son ejemplos para ejecutar con Python 3.11 o posterior en un entorno con los archivos indicados. Las rutas de entorno pueden definirse en el workspace de autoría.

~~~bash
python "$OCI_DEPLOY_STUDIO_PLUGIN_ROOT/scripts/deploy_studio.py" init "$SOLUTION_ROOT" \
  --title "Mi proyecto" \
  --summary "Despliega un bucket privado en OCI para almacenar los archivos de la solución." \
  --repository "https://github.com/organizacion/mi-proyecto" \
  --bucket

python "$OCI_DEPLOY_STUDIO_PLUGIN_ROOT/scripts/deploy_studio.py" check "$SOLUTION_ROOT" \
  --studio "$CLOUDTECHNEXT_ROOT" \
  --check-presentation
~~~

El ejemplo con **--bucket** corresponde a una solución que declara Object Storage. Usa los bloques del proyecto real. Con **--studio**, el script importa el validador de ese checkout. Usa una copia de confianza con las dependencias de CloudTechNext.

El resultado para Paperclip es una ficha con la revisión propuesta, las opciones del manifiesto, las comprobaciones ejecutadas y la prueba funcional esperada. La skill **oci-deploy-studio-pilot** explica cómo ensayar el motor sin portal y sin OCI con la release ya identificada de Select AI Analyzer.
