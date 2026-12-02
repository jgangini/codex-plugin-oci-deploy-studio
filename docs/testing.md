# Validar el motor y el paquete

Desde la raíz del repositorio, con Python 3.11 en Windows:

```powershell
py -3 -B -m unittest discover -s engine -v
py -3 -B plugin/scripts/deploy_studio.py --help
```

La suite prueba validación del SHA y de la demo, rechazo de credenciales, persistencia al reabrir SQLite, reintentos, aprobación del PLAN y un fallo simulado de IAM que conserva la evidencia de recursos parciales.

## Ejecutor directo con wallet protegido

Para el piloto de integración, abre [Whiteboard](http://127.0.0.1:5186/#whiteboard). El stack que ejecuta Codex App Server en Docker Desktop local se llama `vps-codex-app-server`.

En Linux, con las dependencias de `plugin/requirements-direct.txt`, ejecuta desde la raíz:

```sh
python -B -m unittest discover -s tests -v
```

La suite usa respuestas OCI simuladas y comprueba la separación entre PLAN y APPLY, la entrada de PLAN por archivo privado en Linux, los secretos fuera del recibo y de la salida, y el wallet del estado del APPLY. También comprueba el formulario público, el inventario de opciones, la validación y limpieza del par de archivos del operador y los metadatos del resumen. Para probar el modo local de verificación del hook real, apunta `DEP78_PINNED_SOURCE` a una copia revisada del SHA `33bae5cda296b9256ebb86ddb4e37056be671906` de [Select AI Analyzer](https://github.com/jgangini/select-ai-analyzer/commit/33bae5cda296b9256ebb86ddb4e37056be671906). Esa prueba genera claves RSA sintéticas, comprueba los IDs exactos de los secretos, rechaza reutilizar la identidad del operador y puede ejecutarse con la red deshabilitada. Los parámetros de ejecución están en el [contrato del ejecutor](../plugin/skills/oci-deploy-studio-direct/SKILL.md#contrato-para-formularios-y-ejecutores-locales).

Para verificar el piloto fija `DEP78_REFERENCE_SOURCE` a una extracción de solo lectura del SHA `4f0238c48f1d8db2b3c3cf20f5b4dbc01c8d4828` de [Select AI Analyzer v1.0.17](https://github.com/jgangini/select-ai-analyzer/releases/tag/v1.0.17). La prueba usa su manifiesto y Terraform intactos, simula Resource Manager y exige que se envíe únicamente PLAN con valores desechables de base de datos. También comprueba que el formulario carece de secretos de aplicación y que el recibo y el stack bloquean APPLY. Este ensayo se puede ejecutar con la red deshabilitada.

## Doctor de credenciales

Prepara un proyecto de prueba con el [bootstrap local](bootstrap.md) y usa el Python de su entorno para lanzar la suite. Las pruebas generan claves y perfiles sintéticos y ejecutan el doctor sin consultar OCI. En Windows:

```powershell
$python = 'C:\proyectos\prueba\.oci-deploy-studio\.venv\Scripts\python.exe'
& $python -B -m unittest discover -s plugin/runtime -v
```

Si Codex restringe el directorio temporal del sistema, apunta `OCI_DEPLOY_STUDIO_TEST_TMP` a una carpeta local con permisos de escritura. La suite borra los archivos sintéticos al terminar.

Para repetir la suite dentro de la imagen del ejecutor, desde la raíz en PowerShell:

```powershell
docker build -f engine/Dockerfile -t oci-deploy-studio-executor:prueba .
Get-Content -Raw plugin/runtime/test_oci_credentials_doctor.py |
    docker run --rm -i --network none oci-deploy-studio-executor:prueba python -X utf8 -c "import sys; sys.path.insert(0, '/opt/oci-executor/runtime'); __file__ = '/opt/oci-executor/runtime/test_oci_credentials_doctor.py'; exec(compile(sys.stdin.read(), __file__, 'exec'))"
```

## Piloto opcional

Para la integración opcional, inicia la instancia como indica el [tutorial de Paperclip](tutorial.md) y ejecuta la comprobación de Compose y salud:

```powershell
.\scripts\arch-postflight.ps1 -DeployStudio
```

Para comprobar el recorrido completo, usa el [tutorial de Paperclip](tutorial.md). Un PLAN exitoso queda en espera en el motor. Tras aprobarlo, verifica que el ID de PLAN del APPLY coincide y que el contador de llamadas a OCI es cero.
