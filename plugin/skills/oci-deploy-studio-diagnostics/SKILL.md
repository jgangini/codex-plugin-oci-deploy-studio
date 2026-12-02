---
name: oci-deploy-studio-diagnostics
description: Diagnostica despliegues locales de AI Cloud Tech Next por ID con los logs y accesos de .local. Úsala para investigar fallos de Terraform, cloud-init o la aplicación y corregir la solución que los originó.
---

# Diagnóstico local de Deploy Studio

1. Identifica el ID `dep_…` de la ejecución en **Jobs** y confirma proyecto, release, SHA, región, fase y estado. Si tienes una captura local autorizada, identifica el directorio que contiene su carpeta `.local`. Si solo tienes acceso al portal, consulta los informes del job en **Jobs**. Si hay un **Destroy** en curso, consulta su estado en **Jobs** y espera a que termine antes de probar otra vez.
2. Ejecuta el [inspector local](scripts/inspect_local_run.py) con el ID exacto. Lee [capturas y acceso a la VM](references/local-run.md) para ubicar los logs, interpretar los hallazgos y usar SSH si el despliegue entregó una clave.
3. Distingue la última etapa exitosa del primer fallo. Cruza los marcadores del inspector con los eventos del trabajo. Si el resumen es insuficiente y hay una VM existente, usa el acceso comprobado de ese mismo despliegue para leer su estado y un fragmento redactado del primer error. Si faltan accesos, usa una sesión OCI autorizada del mismo entorno o solicita solo el fragmento redactado que falta.
4. Ubica la causa en el SHA desplegado. Corrige Terraform, cloud-init, scripts, hooks o aplicación en el repositorio de la solución. Si el problema está en la ejecución compartida, corrígelo en AI Cloud Tech Next. Usa [Terraform OCI](../oci-terraform/SKILL.md) o [AI Cloud Tech Next](../oci-deploy-studio/SKILL.md) según la capa afectada. Reproduce el fallo con datos ficticios o con los checks del repositorio y verifica la corrección antes de otro despliegue.
   Si aparece `oci_iam_policy_chain_limit`, identifica la jerarquía afectada y las cifras observadas en el error de OCI. Un HTTP 409 aislado es insuficiente para atribuir el fallo a esta cuota. Ante un 404 al leer un secreto, contrasta el principal, la operación y la existencia del recurso con evidencia autorizada.
5. Reporta la causa confirmada, la evidencia, el cambio, las pruebas y lo que queda pendiente. Una corrección local no modifica el SHA de una release publicada. Un nuevo Apply, Destroy o cambio en la VM debe corresponder al alcance autorizado por el usuario.
