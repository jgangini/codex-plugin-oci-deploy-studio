# Referencia Workbench Starter Kits

Repositorio de referencia `jgangini/oci-ai-data-platform-workbench-starter-kits`. La referencia de esta versión del plugin es el commit `dd032cea1ddecdc46fe4d9c54f05c33d4ecc520b`, cuyo `terraform/deploy-studio.json` declara `schema_version: 2`. [Terraform en el commit de referencia](https://github.com/jgangini/oci-ai-data-platform-workbench-starter-kits/tree/dd032cea1ddecdc46fe4d9c54f05c33d4ecc520b/terraform)

| Decisión | Archivos que muestran el patrón |
| --- | --- |
| Proveedores, nombres y alcance | `a_versions.tf`, `.terraform.lock.hcl`, `b_variables.tf` y `c_naming.tf`. El caso fija OCI 8.28.0 y usa un alias `oci.home` para servicios de identidad. |
| Red y VM cuando aplican | `e_oci_core_vcn.tf`, `g_oci_core_instance.tf` y `templatefile/user_data.sh`. El caso expone una aplicación web y limita el acceso opcional por SSH al CIDR autorizado. |
| Almacenamiento | `f_oci_objectstorage_bucket.tf`. Medallion resuelve creación o reutilización por capa, comprueba que los nombres no se repitan incluso con distinta capitalización y exige el compartimento seleccionado. Los nombres iniciales vienen del manifiesto. |
| Identidad y AIDP | `i_oci_identity.tf` y `j_oci_ai_data_platform.tf`. Revisa grupos, permisos, orden de propagación y validación de la plataforma existente. El nombre del workspace existente se verifica en preflight. |
| Contrato del despliegue | `deploy-studio.json`, `m_preflight.py`, `hooks/post_apply.py` y `l_outputs.tf`. El manifiesto v2 conecta los campos, valores resueltos por preflight, variables Terraform y resultados de instalación. |
| Validación | `tests/contract.tftest.hcl`, `tests/test_manifest.py`, `tests/test_preflight.py` y `tests/test_post_apply.py`. Prueba tanto la forma del contrato como las ramas y efectos del plan. |

El generador del plugin cubre los bloques comunes de proveedores, almacenamiento y AIDP. Diseña la red, IAM, VM y la preparación de la aplicación con la configuración y las necesidades del repositorio destino. Artifacts es un bloque optativo documentado por el caso God’s Eye View.
