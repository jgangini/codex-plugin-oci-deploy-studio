---
name: oci-deploy-studio-bootstrap
description: Prepara el entorno uv aislado de OCI Deploy Studio y valida localmente un perfil OCI y su clave PEM sin conectarse a OCI.
---

# Preparar el entorno local de OCI Deploy Studio

1. Identifica la raíz del proyecto de la solución. Ten disponibles PowerShell, Python 3.11 y uv. Reutiliza el script y el lockfile incluidos en el plugin.
2. Resuelve la raíz del plugin instalado, que contiene `.codex-plugin/plugin.json`. Ejecuta `scripts/bootstrap-dev.ps1 -ProjectRoot <raíz-del-proyecto>` desde PowerShell. El script prepara `.oci-deploy-studio/.venv`, su caché de uv y `.oci-deploy-studio/tmp/` para referencias. También crea `.oci/` si falta.
3. Para comprobar credenciales existentes, confirma primero que `.oci/config` y `.oci/key.pem` son los archivos del proyecto que el operador quiere validar. Ejecuta el mismo script con `-CheckCredentials` y, si corresponde, `-Profile <nombre>`. Trata ambos archivos como secretos. En informes y tickets registra solo el resultado y el tipo de error.
4. Para ensayos, crea un proyecto temporal y genera una clave RSA y un perfil sintéticos. La comprobación carga el PEM local y coteja el fingerprint. El doctor no comprueba permisos ni existencia de recursos en una tenencia.

Conserva `.oci-deploy-studio/` y `.oci/` fuera de Git. La comprobación usa el `key.pem` del directorio elegido aunque el `key_file` del INI apunte a otra ruta.
