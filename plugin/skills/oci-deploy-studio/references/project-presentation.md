# Presentación del proyecto en Deploy Studio

Usa `presentation.summary` del manifiesto para explicar qué despliega el proyecto, qué entrada usa y qué resultado obtiene el usuario. Incluye esas partes cuando correspondan al proyecto. Usa una o dos oraciones concretas. El chequeo exige al menos 40 caracteres de texto, con el máximo de 640 del manifiesto.

`presentation.tags` muestra los nombres de los servicios que el proyecto aprovisiona o instala. Incluye cada servicio una vez y conserva el orden de esta tabla.

| Etiqueta | Evidencia en el contrato |
| --- | --- |
| Container Registry | Recursos `oci_artifacts_container_*` o `prepare.owned_container_repository: true`. [Container Registry](https://docs.oracle.com/en-us/iaas/Content/Registry/Concepts/registryoverview.htm) |
| Resource Manager | `execution_source: "oci_resource_manager"` o recursos `oci_resourcemanager_*`. [Resource Manager](https://docs.oracle.com/en-us/iaas/Content/ResourceManager/Concepts/resourcemanager.htm) |
| Virtual Cloud Network | VCN, subred, tabla de rutas, lista o grupo de seguridad, sus reglas o gateway de servicios, NAT o internet en recursos `oci_core_*`. [OCI Networking](https://docs.oracle.com/en-us/iaas/Content/Network/Concepts/overview.htm) |
| Compute | Instancias declaradas con `oci_core_instance`. [Compute](https://docs.oracle.com/en-us/iaas/Content/Compute/Concepts/computeoverview.htm) |
| Object Storage | Recursos `oci_objectstorage_*`. [Object Storage](https://docs.oracle.com/en-us/iaas/Content/Object/Concepts/objectstorageoverview.htm) |
| Vault | Recursos `oci_kms_*` y `oci_vault_*`. [Vault y gestión de claves](https://docs.oracle.com/en-us/iaas/Content/KeyManagement/Concepts/keyoverview.htm) |
| Autonomous AI Database | Recursos `oci_database_autonomous_*`. [Autonomous AI Database](https://docs.oracle.com/en-us/iaas/Content/General/oci-db-ai-functionality-reference.htm) |
| OCI Functions | Recursos `oci_functions_*`. [OCI Functions](https://docs.oracle.com/en-us/iaas/Content/Functions/Concepts/functionsoverview.htm) |
| Identity and Access Management (IAM) | Recursos `oci_identity_*` como las políticas del proyecto. [IAM](https://docs.oracle.com/en-us/iaas/Content/Identity/Concepts/overview.htm) |
| Logging | Recursos `oci_logging_*`. [Logging](https://docs.oracle.com/en-us/iaas/Content/Logging/Concepts/loggingoverview.htm) |
| Events | Recursos `oci_events_*`. [Events](https://docs.oracle.com/en-us/iaas/Content/Events/Concepts/eventsoverview.htm) |
| Oracle APEX | Recursos `oci_apex_*` o instalación de APEX en `post_apply` con `apex` o un archivo en `apex/` entre los `include_paths`. [Oracle APEX](https://docs.oracle.com/en/database/oracle/apex/) |
| AI Data Platform Workbench | Recursos `oci_ai_data_platform_*`. |

El chequeo incluye las ramas de creación condicionales de Terraform y omite las lecturas `data`, el compartimento que sirve como destino y la coordinación interna con `terraform_data`. Inspecciona `.tf` y `.tf.json` en la raíz de Terraform y los módulos locales referenciados dentro del paquete. Una familia OCI administrada sin mapeo requiere añadir la etiqueta y su evidencia. La procedencia de módulos remotos requiere revisar su código por separado.

```powershell
python scripts/deploy_studio.py check ./mi-proyecto --check-presentation
```

`check` sigue disponible para validar manifiestos anteriores sin este chequeo adicional. Verifica que el portal muestre el resumen completo y las etiquetas en el orden del manifiesto antes de dar por aprobada la ficha.
