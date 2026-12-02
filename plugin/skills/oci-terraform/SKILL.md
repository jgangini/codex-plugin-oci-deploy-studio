---
name: oci-terraform
description: Diseña, genera y valida infraestructura OCI con Terraform. Usa el patrón Workbench Starter Kits con manifiesto v2 cuando el caso incluye AIDP, Medallion, IAM, red o una VM de aplicación.
---

# Terraform OCI

Usa el [Registro de Terraform del proveedor oficial `oracle/oci`](https://registry.terraform.io/providers/oracle/oci/latest/docs) como referencia para diseñar y revisar HCL. Abre la [guía de verificación del proveedor](references/oci-provider-registry.md) para trabajar con la versión exacta del proyecto y contrastar su esquema con Terraform y OCI Resource Manager.

1. Identifica el repositorio propietario y qué servicios debe crear o reutilizar. Para un proyecto AIDP de varias capas, lee la [referencia Starter Kits v2](references/starter-kits-v2.md) y consulta los archivos del ejemplo público que correspondan al nuevo caso.
2. En un proyecto nuevo usa `scripts/deploy_studio.py init <proyecto> --title <título> --terraform-only` desde la raíz instalada del plugin para generar el root HCL. Selecciona `--bucket`, `--aidp`, `--medallion` y `--artifacts` según el proyecto. Declara las entradas y salidas requeridas por la solución. En un proyecto existente revisa el estado y las direcciones actuales de Terraform antes de cambiar recursos.
3. Separa proveedores, variables, nombres, red, almacenamiento, cómputo, IAM, AIDP y salidas cuando el tamaño del proyecto lo justifique. Mantén versiones y lockfile reproducibles, limita IAM a los recursos y acciones del caso, y usa datos de inventario para recursos que ya existen. Si cambias direcciones bajo gestión, revisa si hacen falta bloques `moved`.
4. Para un despliegue con AIDP valida región, identidad, plataforma y workspace. Usa un provider con alias para IAM en la región de origen cuando aplique. Comprueba la propiedad de los buckets y el acceso que AIDP requiere sobre ellos. Añade IAM, red, VM o hooks específicos según los requisitos del proyecto.
5. Ejecuta `terraform fmt -check -recursive`, `terraform init -backend=false` y `terraform validate`. Prueba ramas nueva y existente con planes simulados y prueba los fallos que deban detener el despliegue. Para un despliegue real, revisa el plan y documenta las sustituciones y eliminaciones antes de aplicar.
6. Si el proyecto se integra con Deploy Studio, usa la [skill AI Cloud Tech Next](../oci-deploy-studio/SKILL.md) para alinear el formulario v2, los hooks y la release con Terraform.
