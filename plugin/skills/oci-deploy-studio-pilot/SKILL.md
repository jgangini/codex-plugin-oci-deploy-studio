---
name: oci-deploy-studio-pilot
description: Prepara, sigue y, tras aprobación explícita, completa en Paperclip una simulación headless de Select AI Analyzer con el motor de OCI Deploy Studio.
---

# Piloto headless de Select AI Analyzer

Usa esta skill desde un entorno que alcance el servicio privado **deploy-studio-engine** de Compose y disponga de **curl** o de un cliente HTTP equivalente. El piloto se ejecuta sin portal, credenciales, llamadas a OCI ni hooks reales de la release.

## Preparar y observar el plan

1. Usa el identificador de la tarea de Paperclip en minúsculas como **request_id**. Conserva ese ID en las consultas y reintentos del mismo ensayo. Usa uno nuevo para una prueba independiente.
2. Consulta la salud del motor. Crea un trabajo con la release fijada y Sales History como única demo seleccionada.
3. Guarda en la tarea el **deployment_id**, el **plan_job_id**, el SHA y la selección **SH_DEMO** devueltos por el motor. Si la respuesta está a la espera de aprobación, deja el plan en Paperclip para que el operador pueda revisarlo.

~~~bash
ENGINE_URL=http://deploy-studio-engine:8080

curl --fail-with-body --silent --show-error "$ENGINE_URL/health"

curl --fail-with-body --silent --show-error \
  --header 'Content-Type: application/json' \
  --data '{
    "request_id": "dep-900",
    "project_id": "select-ai-analyzer",
    "source_ref": "v1.0.17",
    "source_commit_sha": "4f0238c48f1d8db2b3c3cf20f5b4dbc01c8d4828",
    "demos": ["SH_DEMO"]
  }' \
  "$ENGINE_URL/deployments"
~~~

Sustituye **dep-900** por el ID real en minúsculas. Para recuperar el estado tras otro turno o comprobar un reintento, consulta **GET /deployments/{deployment_id}**.

## Aprobar y documentar la simulación

Solo continúa si el operador aprobó de forma explícita la simulación para ese trabajo y ese plan. La aprobación y los IDs deben constar en Paperclip. Usa los valores exactos guardados del plan.

~~~bash
curl --fail-with-body --silent --show-error \
  --header 'Content-Type: application/json' \
  --data '{"plan_job_id":"PLAN_JOB_ID","decision":"approve_simulation"}' \
  "$ENGINE_URL/deployments/DEPLOYMENT_ID/approve"

curl --fail-with-body --silent --show-error \
  "$ENGINE_URL/deployments/DEPLOYMENT_ID"
~~~

Para cerrar el ensayo, guarda en Paperclip el estado final devuelto por el motor y la evidencia de cada paso disponible. Describe el resultado como simulado. La validación funcional prevista para un laboratorio es iniciar sesión, comprobar las preguntas en español y ejecutar una consulta representativa de Sales History. Si el motor reporta un error, registra el estado observado y el último paso confirmado con el mismo ID.
