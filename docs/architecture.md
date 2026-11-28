# Arquitectura

OCI Deploy Studio es un [plugin independiente para Codex](../README.md#uso-en-codex). Sus skills, plantillas y scripts preparan y validan definiciones de despliegue v2 en el repositorio propietario de cada solución.

## Integración opcional con Paperclip

El piloto usa Select AI Analyzer `v1.0.17` con Sales History (`SH_DEMO`). El motor verifica el manifiesto fijado y conserva el plan, la aprobación y el resultado de la simulación.

![Arquitectura del piloto. El operador autoriza en Paperclip y el motor privado consulta el manifiesto y persiste el trabajo en SQLite.](assets/arquitectura.png)

La figura muestra el flujo del piloto. La preparación de proyectos está disponible por separado en las skills del plugin.

| Componente | Responsabilidad |
| --- | --- |
| [Plugin](../plugin/plugin.json) | Distribuye las skills, las plantillas de Terraform y los scripts de validación del manifiesto v2. |
| [Paperclip](../compose.yaml) | Ejecuta la skill con el agente asignado y guarda la evidencia en el ticket. El servicio local escucha en `127.0.0.1:3100`. |
| [Motor](../engine/server.py) | Expone las operaciones HTTP de salud, creación, consulta y aprobación del trabajo. Docker lo conecta con Paperclip en una [red interna](../compose.deploy-studio.yaml). |
| [Almacén del simulador](../engine/simulator.py) | Verifica el manifiesto por SHA-256, comprueba la release y el demo seleccionados, y persiste cada trabajo en SQLite. |
| [Constructor de jobs](../engine/resource_jobs.py) | Conserva la forma de los jobs PLAN y APPLY de CloudTechNext. Para ejecutar el piloto usa un cliente simulado. [Procedencia](../engine/SOURCES.md) |

## Ejecución y aprobación

1. El agente solicita un plan con la identidad de la release y `SH_DEMO`. El motor devuelve un ID estable y el estado `waiting_for_approval`.
2. El agente consulta el plan y lo guarda en Paperclip. Tras la autorización del operador, envía al motor el identificador exacto del plan y la decisión `approve_simulation`.
3. El motor vincula APPLY con ese PLAN, persiste el resultado y lo devuelve. La transacción serializa aprobaciones concurrentes para el mismo trabajo y devuelve el resultado existente cuando se repite la operación.
4. Paperclip registra el resultado final, el contador `oci_api_calls` y la validación funcional pendiente.

La API interna comprueba la decisión y el ID del plan. La autorización del operador se registra en Paperclip y la API de simulación carece de autenticación propia. El servicio Docker queda en la red interna y carece de puertos publicados.

El piloto opera con un manifiesto incluido en el contenedor y con cero llamadas a OCI. El login, las preguntas en español y la consulta de ventas de Select AI Analyzer requieren una prueba funcional autorizada en un entorno real. [Pruebas del motor](../engine/test_simulator.py)
