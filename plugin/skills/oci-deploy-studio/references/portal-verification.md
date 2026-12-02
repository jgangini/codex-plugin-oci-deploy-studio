# Verificación del portal de Deploy Studio

## Compatibilidad antes de publicar

Desde la raíz instalada del plugin, ejecuta `python scripts/deploy_studio.py check ./mi-proyecto` para las comprobaciones del plugin. Si mantienes el portal y tienes sus revisiones, usa el Python del backend para probar el mismo manifiesto contra cada copia. Selecciona revisiones de confianza. Verifica que el segundo checkout corresponda al backend que realmente sirve el catálogo público. Cada proceso importa su propio validador. El comando indica qué checkout rechazó el contrato y la ruta del campo cuando el validador la proporciona. Si un checkout requiere dependencias distintas, ejecútalo por separado con su entorno Python.

```powershell
$studioTool = './scripts/deploy_studio.py'
python $studioTool check ./mi-proyecto --studio ./cloudtechnext-pruebas --studio ./cloudtechnext-publicado
```

## Comprobar una release publicada

Toma el tag exacto y el SHA completo del repositorio propietario. `verify-release` pide Refresh al catálogo, coteja la primera opción y comprueba que el manifiesto resuelto tenga el mismo proyecto, tag y SHA.

```powershell
$commitSha = git -C ./mi-proyecto rev-parse 'refs/tags/v1.0.0^{commit}'
python $studioTool verify-release mi-proyecto --portal https://cloudtechnext.net --ref v1.0.0 --sha $commitSha
```

## Repetir pruebas si mantienes el código del portal

```powershell
python $studioTool verify-studio ./cloudtechnext-pruebas
```

Usa un checkout confiable con dependencias de frontend instaladas y Docker disponible para el contenedor `backend-test`. El comando reutiliza estas pruebas de CloudTechNext.

- `check-project-switch` comprueba restauración del job al recargar, recuperación del seguimiento tras un timeout y selección del tag más reciente al hacer Refresh.
- `check-deployment-stages` comprueba los estados por recurso en el panel de Deploy Studio y la vista por fases para trabajos que carecen de ese detalle.
- `check-jobs-refresh` comprueba que Jobs muestre las tareas y los estados del Destroy seleccionado, también al reabrirlo o actualizarlo.
- Las pruebas de ejecución de Terraform comprueban el origen de los eventos, las transiciones por recurso y el aislamiento entre intentos de Destroy.
- Las pruebas de correo comprueban el orden de servicios y campos, el destino de los enlaces, los adjuntos, el pie y el texto seleccionable de las contraseñas sintéticas.

Si un seguimiento se interrumpe, consulta el job exacto y confirma la operación existente en OCI antes de reanudar. El comando de pruebas usa respuestas y credenciales ficticias y el de releases solo consulta el catálogo y el manifiesto.

## Seguimiento de Terraform Destroy

Aplica el mismo seguimiento a todos los proyectos. **Deploy Studio** y **Jobs** muestran cada dirección de recurso que Terraform reporta para el job `DESTROY` de OCI Resource Manager, con el estado observado y sus actualizaciones. El inicio y la confirmación de la destrucción proceden de los eventos de Terraform. Los fallos por recurso requieren un error atribuible a su dirección. La destrucción de cada recurso se confirma cuando llega su evento de finalización. Si el job termina antes de que aparezca un resultado para un recurso observado, su estado figura como **Unconfirmed**.

Usa el ID del Destroy en Deploy Studio para identificar el seguimiento y el ID del job `DESTROY` de OCI como origen de las tareas. Persiste esa relación y los estados observados para recuperar el detalle al recargar o abrir el registro histórico. Si el mismo intento se reanuda, conserva su seguimiento. Si OCI crea otro job de Destroy, muestra los eventos de ese nuevo intento. Excluye el plan y las tareas del Apply original, incluso si las direcciones coinciden.

Mientras OCI todavía no entrega eventos por recurso, y en trabajos históricos sin ese detalle, muestra las fases registradas de Destroy. Un conteo por recurso solo describe tareas observadas. Puede crecer cuando Terraform empieza a trabajar en más recursos.
