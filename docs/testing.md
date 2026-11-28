# Validar el motor y el paquete

Desde la raíz del repositorio, con Python 3.11 en Windows:

```powershell
py -3 -B -m unittest discover -s engine -v
py -3 -B plugin/scripts/deploy_studio.py --help
```

La suite prueba validación del SHA y de la demo, rechazo de credenciales, persistencia al reabrir SQLite, reintentos, aprobación del PLAN y un fallo simulado de IAM que conserva la evidencia de recursos parciales.

Para la integración opcional, inicia la instancia como indica el [tutorial de Paperclip](tutorial.md) y ejecuta la comprobación de Compose y salud:

```powershell
.\scripts\arch-postflight.ps1 -DeployStudio
```

Para comprobar el recorrido completo, usa el [tutorial de Paperclip](tutorial.md). Un PLAN exitoso queda en espera en el motor. Tras aprobarlo, verifica que el ID de PLAN del APPLY coincide y que el contador de llamadas a OCI es cero.
