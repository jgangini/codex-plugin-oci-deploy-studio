<p align="center"><img src="docs/assets/mascota.png" width="224" alt="Vizcacha con casco que revisa un plan y sostiene un cubo rojo con la O de Oracle"></p>
<h3 align="center">OCI Deploy Studio</h3>
<p align="center">Plugin independiente para Codex que prepara proyectos OCI con Terraform y manifiestos Deploy Studio v2.</p>
<p align="center"><a href="LICENSE"><img src="https://img.shields.io/badge/Licencia-MIT-146c60?style=flat-square" alt="Licencia MIT"></a> <a href="docs/tutorial.md"><img src="https://img.shields.io/badge/Ejecución-Simulada-c74634?style=flat-square" alt="Ejecución simulada"></a></p>
<p align="center"><strong>Tecnologías</strong></p>
<p align="center"><a href="https://learn.chatgpt.com/docs/use-cases/codex"><img src="https://img.shields.io/badge/Codex-Plugin-444?style=flat-square" alt="Plugin para Codex"></a> <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11-306998?style=flat-square" alt="Python 3.11"></a> <a href="https://developer.hashicorp.com/terraform"><img src="https://img.shields.io/badge/Terraform-OCI-623ce4?style=flat-square" alt="Terraform para OCI"></a></p>
<p align="center"><a href="#uso-en-codex">Uso en Codex</a> · <a href="docs/architecture.md">Arquitectura</a> · <a href="docs/tutorial.md">Piloto opcional en Paperclip</a></p>

## Uso en Codex

Desde la raíz de un clon local, registra el marketplace e instala el plugin:

```powershell
codex plugin marketplace add .
codex plugin add codex-plugin-oci-deploy-studio@oci-deploy-studio
```

Abre el repositorio de la solución en Codex y pide «Usa OCI Deploy Studio para preparar el manifiesto v2 y Terraform para un bucket privado de OCI». La [skill de autoría](plugin/skills/oci-deploy-studio-project/SKILL.md) usa `plugin/scripts/deploy_studio.py` con Python 3.11. La validación completa del manifiesto requiere las dependencias de un checkout de confianza de CloudTechNext. El flujo de revisión y publicación del proyecto propietario se basa en GitHub JGangini.

Para preparar un entorno Python aislado y comprobar un perfil OCI de forma local, usa el [bootstrap con uv](docs/bootstrap.md).

## Integración opcional con Paperclip

El repositorio incluye un [piloto en Paperclip con Select AI Analyzer](docs/tutorial.md). Compose levanta Paperclip y un motor que simula jobs de OCI Resource Manager mediante los constructores PLAN y APPLY de CloudTechNext. Docker, Paperclip y este motor corresponden al piloto. Las skills de autoría y diagnóstico se usan desde Codex de forma independiente.

## Documentación

- [Arquitectura y límites del motor](docs/architecture.md)
- [Bootstrap local y validación de credenciales](docs/bootstrap.md)
- [Integración opcional y piloto en Paperclip](docs/tutorial.md)
- [Pruebas locales y resultados esperados](docs/testing.md)
- [Procedencia del código y del manifiesto del piloto](engine/SOURCES.md)
- [Manifiesto del plugin](plugin/.codex-plugin/plugin.json)
