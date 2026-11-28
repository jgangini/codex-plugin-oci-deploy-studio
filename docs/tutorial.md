# Ensayar Select AI Analyzer desde Paperclip

Esta integración es opcional para quienes usan [el plugin desde Codex](../README.md#uso-en-codex). El piloto fija Select AI Analyzer en `v1.0.17`, commit `4f0238c48f1d8db2b3c3cf20f5b4dbc01c8d4828` y Sales History (`SH_DEMO`).

Desde la raíz del repositorio, con Docker Compose en modo Linux, PowerShell y el puerto local `3100` libre:

```powershell
.\scripts\arch-preflight.ps1
.\scripts\init-local.ps1
docker compose -f compose.yaml -f compose.deploy-studio.yaml up -d --build --wait
.\scripts\arch-postflight.ps1 -DeployStudio
```

1. Abre [Paperclip local](http://localhost:3100). Si usas un `compose.override.yaml` local de TLS, inclúyelo entre los dos archivos `-f` al levantar los servicios.
2. Configura una conexión de modelos para OpenCode en Paperclip y asigna el harness a un agente. Administra las credenciales del proveedor en la instancia local.
3. En Paperclip, abre **Skills → New → Create new skill**, nómbrala `oci-deploy-studio-pilot` y pega el cuerpo de la [skill del piloto](../plugin/skills/oci-deploy-studio-pilot/SKILL.md) en Studio. Guarda y asígnala al agente con **Add to agent**.
4. Crea una tarea para el agente con la petición «Ejecuta la skill oci-deploy-studio-pilot para preparar Select AI Analyzer. Guarda el PLAN, el ID de trabajo y el SHA en un documento de la tarea. Espera mi aprobación de ese PLAN».
5. Consulta el documento. El motor debe devolver `waiting_for_approval`. Aprueba explícitamente el PLAN simulado identificado. Pide al agente que guarde el resultado y el ID de APPLY en la misma tarea.

El resultado esperado es `succeeded`, un APPLY asociado al PLAN aprobado y `oci_api_calls: 0`. La validación funcional queda pendiente para un laboratorio real. El servicio `deploy-studio-engine:8080` solo es accesible desde la red interna de Compose y usa su propio [entorno Python fijado con uv](bootstrap.md#relación-con-docker).
