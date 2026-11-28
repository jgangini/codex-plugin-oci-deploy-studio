<p align="center"><img src="docs/assets/mascota.png" width="224" alt="Vizcacha con casco que revisa un plan y sostiene un cubo rojo con la O de Oracle"></p>
<h3 align="center">OCI Deploy Studio</h3>
<p align="center">Prepara proyectos OCI con Terraform y ensaya sus despliegues desde Paperclip.</p>
<p align="center"><a href="LICENSE"><img src="https://img.shields.io/badge/Licencia-MIT-146c60?style=flat-square" alt="Licencia MIT"></a> <a href="docs/tutorial.md"><img src="https://img.shields.io/badge/Ejecución-Simulada-c74634?style=flat-square" alt="Ejecución simulada"></a></p>
<p align="center"><strong>Tecnologías</strong></p>
<p align="center"><a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11-306998?style=flat-square" alt="Python 3.11"></a> <a href="https://docs.docker.com/compose/"><img src="https://img.shields.io/badge/Docker-Compose-2496ed?style=flat-square" alt="Docker Compose"></a> <a href="https://docs.paperclip.ing/"><img src="https://img.shields.io/badge/Paperclip-OpenCode-444?style=flat-square" alt="Paperclip con OpenCode"></a></p>
<p align="center"><a href="docs/tutorial.md">Primer piloto</a> · <a href="docs/architecture.md">Arquitectura</a> · <a href="docs/testing.md">Pruebas</a></p>

## Inicio rápido

Requiere Docker Compose con contenedores Linux, PowerShell y el puerto local `3100` disponible. Si ya tienes otra instancia en ese puerto, detén esa instancia antes de iniciar el ejemplo.

```powershell
.\scripts\arch-preflight.ps1
.\scripts\init-local.ps1
docker compose -f compose.yaml -f compose.deploy-studio.yaml up -d --build --wait
.\scripts\arch-postflight.ps1 -DeployStudio
```

Abre [Paperclip local](http://localhost:3100), configura un agente **OpenCode** y sigue el [piloto con Select AI Analyzer](docs/tutorial.md). El motor fija la release y Sales History, exige una aprobación para el PLAN exacto y conserva el resultado en SQLite. El piloto no requiere una cuenta de OCI.

Para preparar un proyecto, usa la [skill de autoría](plugin/skills/oci-deploy-studio-project/SKILL.md) y el CLI `plugin/scripts/deploy_studio.py` con Python 3.11. La validación completa del manifiesto requiere las dependencias de un checkout de confianza de CloudTechNext. El flujo de revisión y publicación del proyecto propietario se basa en GitHub JGangini.

## Alcance

El adaptador disponible simula los jobs de OCI Resource Manager y reutiliza la construcción de solicitudes PLAN y APPLY de CloudTechNext. El ejecutor real y la validación de la aplicación en OCI son una fase posterior. La mascota es una ilustración original. Oracle y OCI identifican la plataforma de destino.

## Documentación

- [Arquitectura y límites del motor](docs/architecture.md)
- [Inicio rápido desde Paperclip](docs/tutorial.md)
- [Pruebas locales y resultados esperados](docs/testing.md)
- [Procedencia del código y del manifiesto del piloto](engine/SOURCES.md)
- [Manifiesto del plugin](plugin/.codex-plugin/plugin.json)
