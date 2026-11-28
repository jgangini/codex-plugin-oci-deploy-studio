# Procedencia del motor simulado

- `resource_jobs.py` conserva las funciones `_job_tags`, `_create_job`, `create_plan_job` y `create_apply_job` de `app/backend/app/services/oci_resource_jobs.py`, en CloudTechNext, commit `8d784ddbb7dcca45d67d4f26e75669a00346edd8`. La adaptación reemplaza los constructores del SDK por dataclasses y el cliente por un simulador. El simulador comprueba que APPLY referencia el PLAN aprobado mediante `FROM_PLAN_JOB_ID`.
- `fixtures/select-ai-analyzer-v1.0.17.json` es el blob Git `c2c2c97af7017ed0621a452f7ad5ea2455093f72` de `terraform/deploy-studio.json`, Select AI Analyzer `v1.0.17`, commit `4f0238c48f1d8db2b3c3cf20f5b4dbc01c8d4828`. El servicio coteja el SHA-256 del blob y usa sus valores para verificar el manifiesto v2 y Sales History.
- Los estados, identificadores OCI, recursos y el fallo IAM son simulados. Los nombres de recursos del PLAN se tomaron de los módulos Terraform de esa release. La instalación y las comprobaciones funcionales quedan pendientes de un futuro ensayo autorizado. El servicio no incluye el SDK de OCI ni ejecuta scripts del repositorio.

Ejecutar desde la raíz del worktree:

```powershell
py -3 -B -m unittest discover -s engine -v
```
