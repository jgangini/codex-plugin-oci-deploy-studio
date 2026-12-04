<p align="center"><img src="docs/assets/mascota.png" width="224" alt="Vizcacha con casco que revisa un plan y sostiene un cubo rojo con la O de Oracle"></p>
<h3 align="center">OCI Deploy Studio</h3>
<p align="center">Plugin para Codex que prepara proyectos OCI con Terraform y permite planificar y desplegar desde el chat.</p>
<p align="center"><a href="LICENSE"><img src="https://img.shields.io/badge/Licencia-MIT-146c60?style=flat-square" alt="Licencia MIT"></a> <a href="docs/tutorial.md"><img src="https://img.shields.io/badge/Ejecución-Simulada-c74634?style=flat-square" alt="Ejecución simulada"></a></p>
<p align="center"><strong>Tecnologías</strong></p>
<p align="center"><a href="https://learn.chatgpt.com/docs/use-cases/codex"><img src="https://img.shields.io/badge/Codex-Plugin-444?style=flat-square" alt="Plugin para Codex"></a> <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11-306998?style=flat-square" alt="Python 3.11"></a> <a href="https://developer.hashicorp.com/terraform"><img src="https://img.shields.io/badge/Terraform-OCI-623ce4?style=flat-square" alt="Terraform para OCI"></a></p>
<p align="center"><a href="#uso-en-codex">Uso en Codex</a> · <a href="docs/architecture.md">Arquitectura</a> · <a href="docs/tutorial.md">Piloto opcional en Paperclip</a></p>

## Uso en Codex

El icono del paquete usa la misma [imagen de Oracle que AIDP Migration Workbench](https://github.com/jgangini/codex-plugin-oci-aidp-migration-workbench/blob/c2a5eefe24eee60d37b573740d3172fa37bb753c/plugins/oci-cli-workbench/assets/logo.png). Oracle y OCI son marcas de Oracle y sus afiliadas.

Instala OCI Deploy Studio desde su marketplace de GitHub `oci-deploy-studio`:

```powershell
codex plugin marketplace add jgangini/codex-plugin-oci-deploy-studio --ref main
$plugin = codex plugin add codex-plugin-oci-deploy-studio@oci-deploy-studio --json | ConvertFrom-Json
```

Si tienes la instalación anterior `codex-plugin-oci-deploy-studio@oci-deploy-studio-local`, retírala de Codex y conserva la instalación de GitHub. Para actualizar la copia de GitHub, ejecuta `codex plugin marketplace upgrade oci-deploy-studio`. Si el marketplace está fijado a un tag, cambia su registro a `main` para seguir esa rama o elige un tag de [GitHub Releases](https://github.com/jgangini/codex-plugin-oci-deploy-studio/releases) para fijar una versión publicada.

Abre el repositorio de la solución en Codex y pide «Usa OCI Deploy Studio para preparar el manifiesto v2 y Terraform para un bucket privado de OCI». La [skill de autoría](plugin/skills/oci-deploy-studio-project/SKILL.md) usa `plugin/scripts/deploy_studio.py` con Python 3.11. Para comprobar el validador del portal, los mantenedores pueden usar un checkout de confianza de CloudTechNext. El flujo de revisión y publicación del proyecto propietario se basa en GitHub JGangini.

Para preparar un entorno Python aislado y comprobar un perfil OCI de forma local, usa el [bootstrap con uv](docs/bootstrap.md).

## Descargar un proyecto desde Codex

Abre la carpeta donde quieres trabajar e invoca [Despliegue directo](plugin/skills/oci-deploy-studio-direct/SKILL.md). En PowerShell, después de instalar el plugin, puedes probar la descarga con Python 3.11 y uv:

```powershell
$direct = Join-Path $plugin.installedPath 'scripts/studio_direct.py'
$requirements = Join-Path $plugin.installedPath 'requirements-direct.txt'
uv run --no-project --python 3.11 --with-requirements $requirements python -B $direct download https://github.com/jgangini/oci-invoice-extractor v0.3.18 ./invoice-extractor
```

El código conserva la revisión exacta de GitHub y queda en `invoice-extractor/`. La CLI ignora los archivos de trabajo mediante `.oci-deploy-studio/.gitignore`, limpia `tmp/` al terminar y guarda los recibos de futuros PLAN y APPLY en `runs/`. La descarga de código funciona sin credenciales OCI.

Para desplegar, usa el perfil OCI de la cuenta de destino y los comandos documentados en la skill directa. Para preparar los archivos Terraform, consulta el [Registro oficial del proveedor OCI](https://registry.terraform.io/providers/oracle/oci/latest/docs) y la [guía de la versión del proveedor](plugin/skills/oci-terraform/references/oci-provider-registry.md).

## Integración opcional con Paperclip

El repositorio incluye un [piloto en Paperclip con Select AI Analyzer](docs/tutorial.md). Compose levanta Paperclip y un motor que simula jobs de OCI Resource Manager mediante los constructores PLAN y APPLY de CloudTechNext. Docker, Paperclip y este motor corresponden al piloto. Las skills de autoría y diagnóstico se usan desde Codex de forma independiente.

## Documentación

- [Arquitectura y límites del motor](docs/architecture.md)
- [Bootstrap local y validación de credenciales](docs/bootstrap.md)
- [Integración opcional y piloto en Paperclip](docs/tutorial.md)
- [Pruebas locales y resultados esperados](docs/testing.md)
- [Procedencia del código y del manifiesto del piloto](engine/SOURCES.md)
- [Manifiesto del plugin](plugin/.codex-plugin/plugin.json)
