---
name: oci-deploy-studio-direct
description: Inspecciona, planifica y despliega releases públicas de GitHub con manifiesto Deploy Studio v2 en OCI Resource Manager desde Codex y una CLI local. Úsala cuando el usuario quiera operar sin la página web.
---

# Despliegue directo desde Codex

Ejecuta `../../scripts/studio_direct.py` desde esta skill con Python 3.11 o posterior y las dependencias de `../../requirements-direct.txt`. Usa el perfil OCI local seleccionado por el usuario. La CLI usa API key, GitHub público y OCI Resource Manager.

Ejecuta la CLI con el directorio de trabajo en la carpeta elegida por el usuario. Usa la ruta del script dentro del plugin instalado. Cuando necesites una copia reutilizable, ejecuta `download <url> <tag> <carpeta-nueva>` desde esa carpeta de trabajo. La descarga conserva los archivos de la release fijada a su SHA y deja el proyecto en la carpeta visible elegida. Para un proyecto nuevo, crea una carpeta visible y genera allí su base con [la skill de Terraform](../oci-terraform/SKILL.md).

El plugin crea `.oci-deploy-studio/` cuando necesita archivos de trabajo. Usa `tmp/` para la descarga temporal de código y artefactos, `runs/` para recibos y `tests/` si necesitas preparar pruebas desechables del plugin. Mantén las pruebas que forman parte del proyecto junto a su código. La carpeta de trabajo del plugin incluye su propio `.gitignore`. Los secretos de los hooks usan archivos temporales privados del sistema.

1. Pide URL del repositorio y tag exacto si faltan. Ejecuta `inspect <url> <tag>`. Presenta el SHA, los campos declarados y los hooks que se ejecutarán. Revisa el código de esos hooks y el Terraform del SHA antes de pasar `--trust-source`. Contrasta los recursos y fuentes de datos con la [documentación de la versión del proveedor OCI](../oci-terraform/references/oci-provider-registry.md). Confirma que el repositorio y esa revisión sean de confianza antes de permitir que sus scripts usen el perfil OCI.
2. Usa `inventory` con `--config`, `--profile` y `--region` para listar compartimentos. Para integrar un selector, usa [el inventario de compartimentos en JSON](#inventario-de-compartimentos-para-selectores). Con `--compartment` lista sus VCN. Con `--compartment` y `--vcn <OCID>` lista sus subredes privadas. Permite definir otros selectores dinámicos con sus valores exactos verificados en OCI. Respeta los valores predeterminados y `visible_when`. Guarda las elecciones públicas en un JSON para `--inputs`. Los campos secretos se introducen en la terminal local, en el prompt sin eco. `--generate-test-secrets` permite un PLAN de prueba cuando el manifiesto admite generar esos valores.
3. Resume la release, región, compartimento y qué se crearía o reutilizaría. Ejecuta `plan <url> <tag> --trust-source <SHA> --compartment <nombre-u-OCID> --inputs <json>`. El comando imprime la ruta del recibo en `.oci-deploy-studio/runs/`. Usa `--receipt` para elegir otra ubicación. PLAN crea un stack y un job de Resource Manager. Si el manifiesto declara preparación con efectos propios, identifícalos antes de usar `--prepare-release`. Por ejemplo, Invoice Extractor sube la imagen verificada de la Function a un repositorio OCIR privado creado para esa ejecución. Indica el nombre guardado en el recibo.
4. Devuelve el ID del job y las acciones del PLAN. `status --receipt <recibo.json>` consulta los jobs del stack. Para una solicitud de PLAN, termina aquí.
5. Para un APPLY explícitamente autorizado después de revisar ese PLAN, ejecuta `apply --receipt <recibo.json> --approve-plan <OCID-del-PLAN>` con el mismo perfil y región. La CLI usa el plan exacto, sigue el job y ejecuta el hook de posdespliegue cuando la release lo declara. Ante una interrupción, consulta el estado. Evita lanzar otro APPLY como recuperación de un job enviado o de un hook fallido.

El flujo actual admite compartimentos existentes, hooks Python y releases públicas con manifiesto v2. Las releases que necesitan archivos o wallet, credenciales empaquetadas o transformaciones de secretos en Terraform requieren la modalidad web. Para usar AI Cloud Tech Next como interfaz, invoca [la skill web](../oci-deploy-studio/SKILL.md).

## Inventario de compartimentos para selectores

Ejecuta la consulta en el equipo que guarda el perfil OCI. El comando solo lee OCI Identity.

```powershell
$direct = Join-Path '<ruta-del-plugin>' 'scripts/studio_direct.py'
python $direct inventory --compartments-json --config '~/.oci/config' --profile PERFIL --region us-ashburn-1
```

La salida estándar contiene un objeto JSON en una línea. `region` es la región efectiva del perfil, con prioridad para `--region`. `items` es un arreglo ordenado por ruta, con los siguientes campos:

| Campo | Tipo | Significado |
| --- | --- | --- |
| `value` | string | OCID seleccionado por el ejecutor local. |
| `label` | string | Nombre del compartimento tal como lo devuelve OCI. La raíz se muestra como `Root tenancy (nombre)` o `Root tenancy` si OCI no devuelve el nombre. |
| `parentValue` | string o null | OCID del padre inmediato si figura en `items`. La raíz y cada elemento sin padre visible llevan `null`. |
| `path` | string[] | Etiquetas visibles desde el primer ancestro disponible hasta el elemento, ambas incluidas. |

La consulta pagina todos los compartimentos que OCI devuelve con `ACCESSIBLE` y `ACTIVE`. Omite los registros sin ID o nombre, los estados inactivos y los registros que OCI marca como inaccesibles. Incluye la raíz cuando `GetTenancy` tiene éxito. Si esa consulta responde HTTP 403 o 404, muestra los compartimentos devueltos y omite la raíz. La visibilidad de una opción refleja permisos de lectura directos o indirectos. Los permisos para crear recursos se comprueban por separado. Los nombres repetidos mantienen opciones independientes. Usa `path` para distinguirlas y conserva el identificador de opción incluso si dos rutas visibles coinciden.

Un código de salida 0 con `items: []` indica que la consulta terminó sin opciones. Un código de salida distinto de 0 y la ausencia del documento JSON indican un error de argumentos, perfil o consulta. Conserva los detalles de error en el ejecutor local y muestra a la interfaz un mensaje controlado. La salida previa de `inventory` sigue disponible al omitir `--compartments-json`. Este modo es incompatible con `--compartment` y `--vcn`.

Para Whiteboard o Paperclip, traduce localmente `value` y `parentValue` a identificadores opacos de la misma consulta. Guarda la relación con el OCID solo en el ejecutor y vincúlala a la sesión, el perfil y la región. Rechaza identificadores desconocidos o de una consulta anterior. La interfaz presenta las etiquetas y rutas, y devuelve el identificador de la opción elegida. Ejemplo sintético de lo que recibiría la interfaz:

```json
{
  "region": "us-ashburn-1",
  "items": [
    {"value": "opt-demo-root", "label": "Root tenancy (Demo)", "parentValue": null, "path": ["Root tenancy (Demo)"]},
    {"value": "opt-demo-lab", "label": "Lab", "parentValue": "opt-demo-root", "path": ["Root tenancy (Demo)", "Lab"]}
  ]
}
```

Desde la raíz del repositorio, con las dependencias directas instaladas, ejecuta la prueba sintética. Sustituye OCI Identity por respuestas locales y no usa un perfil real.

```powershell
python -B -m unittest discover -s tests -p test_compartment_inventory.py -v
```

Este selector solo cubre la elección del compartimento. Las restricciones del flujo directo para wallets y el envío de credenciales o secretos a Terraform siguen vigentes.
