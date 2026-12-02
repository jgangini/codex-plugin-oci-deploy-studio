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

El flujo admite compartimentos existentes y releases públicas con manifiesto v2. Select AI Analyzer admite [el wallet generado por OCI y el runtime dedicado](#select-ai-analyzer-con-wallet-generado-por-oci) en su contrato protegido. Los paquetes con credenciales OCI, wallets adjuntos o archivos genéricos requieren la modalidad web. Para usar AI Cloud Tech Next como interfaz, invoca [la skill web](../oci-deploy-studio/SKILL.md).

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

Este selector solo cubre la elección del compartimento.

## Select AI Analyzer con wallet generado por OCI

Ejecuta el flujo protegido desde Linux con las dependencias directas instaladas. Usa el tag publicado que apunte al SHA endurecido y revisa ese código antes de pasar `--trust-source`. El PR #2 se verificó localmente en `33bae5cda296b9256ebb86ddb4e37056be671906`. El tag `v1.0.17` resuelve a otra revisión.

Para PLAN, define los campos públicos del manifiesto y añade `--runtime-oci-identity <json-local>`, `--runtime-oci-key <pem-local>` y `--allow-resource-manager-secrets`. La identidad JSON contiene solo `user`, `tenancy` y `fingerprint`. Los archivos deben ser privados y pertenecer al ejecutor. El hook comprueba que el usuario y la clave de runtime sean distintos de los del operador y estén en la misma tenancy. Los tres secretos de aplicación se solicitan en una terminal local sin eco.

Para una base nueva, envía los esquemas de demostración como una cadena de opciones declaradas separadas por comas, por ejemplo `"select_ai_grant_schemas": "SH_DEMO,FLEXCUBE_DEMO"`.

Las contraseñas ADMIN y del wallet son las únicas entradas protegidas de este contrato que recibe Resource Manager. Deben estar declaradas `sensitive` en Terraform. Resource Manager puede conservarlas en sus variables, el plan y el estado. Autoriza el flag únicamente si el acceso a stacks y jobs está restringido a quienes pueden leer esos datos. El ZIP, el recibo, la salida de CLI y las respuestas de Paperclip deben quedar libres de estos secretos. La contraseña de aplicación se entrega únicamente al hook tras APPLY.

Para APPLY, proporciona otra vez los archivos locales de runtime y usa `--approve-plan <OCID-del-PLAN>`. Vuelve a introducir los secretos en la terminal. El ejecutor contrasta las dos contraseñas de Terraform con el JSON del PLAN y se detiene si no puede verificarlas. Solo después envía el APPLY del PLAN exacto. Tras el APPLY, recupera del estado de ese job el wallet generado para la base de datos y lo entrega al hook en un archivo temporal privado. El contrato declara correo sin adjuntos. La CLI directa no incluye transporte de correo.

El PLAN real requiere un tag publicado, un destino y perfil con los permisos del proyecto y Resource Manager, una región con el modelo de GenAI elegido, dos CIDR canónicos para SSH y la clave pública Ed25519 del usuario. Si se reutiliza una base, se necesita su OCID y su contraseña ADMIN real. Queda por comprobar en OCI que el API del PLAN permita verificar los valores protegidos y que el estado del APPLY incluya el wallet esperado. La prueba local usa un cliente simulado y comprueba el preflight de identidad del SHA endurecido con claves sintéticas.
