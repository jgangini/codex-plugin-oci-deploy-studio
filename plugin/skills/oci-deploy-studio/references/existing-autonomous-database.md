# Autonomous Database existente

En el modo **Use existing**, muestra un selector de bases disponibles para las credenciales y la región elegidas. La opción muestra el nombre de la base y envía su OCID a Terraform. Cuando el formulario selecciona un compartimento existente, el inventario se limita a ese compartimento. Si el proyecto crea un compartimento, busca la base en los compartimentos accesibles de la región seleccionada.

Declara `capabilities.database_profile` como `new_or_existing`. Si el proyecto necesita un wallet para conectarse, establece `capabilities.existing_database_wallet` en `oci_generated` y omite el control `database_wallet`. Usa este campo en el grupo **Autonomous Database**.

```json
{
  "name": "existing_autonomous_database_ocid",
  "label": "Existing Autonomous Database",
  "type": "select",
  "required": true,
  "group": "database",
  "visible_when": {"field": "autonomous_database_mode", "equals": "existing"},
  "options_source": "oci_available_autonomous_databases"
}
```

Incluye `autonomous_database_admin_password` y `autonomous_database_wallet_password` como campos de contraseña obligatorios y secretos. La primera contraseña autentica al usuario ADMIN en la base seleccionada. La segunda protege el wallet nuevo. Para un campo de esquemas con `oci_autonomous_database_schemas`, Deploy Studio usa esas contraseñas y las credenciales OCI para generar un wallet temporal de la base seleccionada y consultar sus esquemas. El ZIP temporal se usa dentro del backend.

Terraform consulta la base por OCID cuando se elige **Use existing**. Si el hook de instalación necesita un wallet, configura el proyecto para entregarlo a través de los mecanismos de artefactos de Deploy Studio. Declara `autonomous_database_id` como salida para identificar la base que recibe el despliegue. Mantén los secretos y el ZIP fuera de las salidas, los logs y el repositorio.

## Perfiles para bases nuevas

Si el proyecto ofrece perfiles con `transform: "database_profile"`, usa **Lakehouse** (`LH`) o **Transaction Processing** (`OLTP`) con `26ai` o `19c`, según la compatibilidad de la solución. Por ejemplo, muestra **Lakehouse · 26ai** para `26ai:LH` y **Transaction Processing · 19c** para `19c:OLTP`. Alinea el valor inicial del formulario, las variables de Terraform y los hooks de la solución. En el inventario de bases existentes, usa los nombres oficiales y conserva el OCID como valor. [Referencia del proveedor OCI para Terraform](https://registry.terraform.io/providers/oracle/oci/latest/docs/resources/database_autonomous_database)

## Comprobación

El perfil OCI necesita permisos de inventario para listar bases y `AUTONOMOUS_DATABASE_CONTENT_READ` para generar el wallet. El backend también necesita conectividad hacia la base para consultar los esquemas. Para los proyectos que requieren un ZIP proporcionado por el usuario, conserva `required`. Cuando el proyecto se conecta sin wallet, conserva `none`. [Permisos de Autonomous AI Database](https://docs.oracle.com/en-us/iaas/autonomous-database-serverless/doc/autonomous-database-iam-policies.html)

Valida desde la raíz instalada del plugin con `python scripts/deploy_studio.py check <proyecto>`. Con acceso al código del portal, añade `--studio <copia-del-portal>` para probar su validador. Prueba que la lista se actualiza al cambiar la región o el compartimento y que los esquemas se solicitan para la base seleccionada. Verifica que una falta de permisos para generar el wallet aparezca como error de inventario y que los manifiestos `required` sigan aceptando su ZIP.
