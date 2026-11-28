# Bootstrap local para Codex

El plugin reutiliza el patrón de AIDP Migration Workbench: Python 3.11, uv, un lockfile y un doctor separado de las operaciones con la nube. Instala uv, Python 3.11 y PowerShell antes de ejecutar el bootstrap.

## Dónde queda cada cosa

| Ubicación | Contenido |
| --- | --- |
| `plugin/runtime/` en el paquete instalado | `pyproject.toml`, `uv.lock` y el doctor, compartidos como código y configuración. |
| `<proyecto>/.oci-deploy-studio/` | Una `.venv`, un caché de uv y un directorio `tmp/` exclusivos del proyecto o worktree. |
| `<proyecto>/.oci/` | `config` y `key.pem` que aporta el operador. El bootstrap crea la carpeta si hace falta y conserva sus archivos. |

Cada proyecto o worktree recibe rutas distintas. El bootstrap crea una exclusión local dentro de `.oci-deploy-studio/` si falta. Mantén esa carpeta y `.oci/` excluidas de Git en el repositorio propietario. Los entornos de versiones anteriores bajo `.local/oci-deploy-studio/` se conservan.

Guarda repositorios de referencia y archivos auxiliares en `.oci-deploy-studio/tmp/`. Para traer una referencia, indica un tag o SHA y conserva la licencia del origen. Ejecuta el generador sobre la raíz de la solución para que `terraform/`, `terraform/deploy-studio.json` y los demás archivos del proyecto queden en su lugar habitual. Las instrucciones y plantillas oficiales se leen desde la instalación del plugin.

## Preparar y validar

Desde la raíz de un clon de este repositorio, sustituye la ruta de la solución:

```powershell
.\plugin\scripts\bootstrap-dev.ps1 -ProjectRoot 'C:\proyectos\mi-solucion'
.\plugin\scripts\bootstrap-dev.ps1 -ProjectRoot 'C:\proyectos\mi-solucion' -CheckCredentials
```

Desde Codex, usa la [skill de bootstrap](../plugin/skills/oci-deploy-studio-bootstrap/SKILL.md) para ubicar el script dentro del plugin instalado. La sincronización puede descargar los paquetes fijados en `uv.lock`. El doctor trabaja localmente y comprueba el perfil `DEFAULT` o el que indiques con `-Profile`.

El doctor revisa la estructura de `config`, una clave RSA PEM sin cifrar de al menos 2048 bits y la coincidencia del fingerprint. Lee `key.pem` junto al config y deja la ruta declarada en `key_file` intacta. La comprobación es de formato y correspondencia criptográfica. El registro de la clave, la vigencia del perfil y los permisos de la tenencia requieren una comprobación posterior.

## Relación con Docker

El [Dockerfile del ejecutor](../engine/Dockerfile) usa el mismo `uv.lock` para preparar su entorno Linux en `/opt/oci-executor/.venv`. Corre en un contenedor separado de Paperclip, con su base SQLite en un volumen propio. El doctor incluido puede validar un par sintético dentro del contenedor. El servicio HTTP del simulador recibe los IDs y las opciones del piloto, sin recibir archivos de credenciales.

Para un futuro ejecutor real, los archivos se entregarían por un canal separado y se prepararían en una carpeta temporal por job, usando una ruta interna para `key_file`. El contenedor de simulación carece del cliente de despliegue real.
