# Formato y contrato del correo de Deploy Studio

## Correo de despliegue completado

El backend de AI Cloud Tech Next compone el asunto `AI Cloud Tech Next Deploy Studio: {presentation.title} — deployment completed` y utiliza el título y el resumen de presentación fijados para la release. El HTML está en inglés y se presenta en una tarjeta oscura de hasta 760 px con acentos naranjas, tablas de presentación y estilos en línea.

| Orden | Bloque | Contenido |
| --- | --- | --- |
| 1 | AI Cloud Tech Next | Nombre y resumen del proyecto. |
| 2 | Servicios | Título y filas de acceso de cada servicio, en el orden declarado en el manifiesto. |
| 3 | Attachments | Cada adjunto muestra un título, una descripción breve y el nombre real del archivo. |
| 4 | Deployment | ID, Region, Compartment y Release. |
| 5 | Made with ♥ at AI Cloud Tech Next | Pie con fondo degradado y texto alineado a la derecha. El nombre enlaza al [inicio de AI Cloud Tech Next](https://cloudtechnext.net/). El pie se une al cuerpo sin borde superior ni línea divisoria. |

En un despliegue fallido, el backend usa `Deployment failed` con los eventos recientes saneados y sin los accesos ni adjuntos del correo de éxito.

## Declaración en el manifiesto v2

Ejemplo de las propiedades a incorporar en un manifiesto existente. Conserva la definición correspondiente en `form.fields` y las demás salidas del proyecto. En la prueba local, proporciona un usuario sintético y una URL como `https://example.test/app`.

```json
{
  "form": {
    "email_access_fields": ["application_username"]
  },
  "outputs": ["application_url"],
  "email": {
    "services": [
      {
        "title": "Application access",
        "fields": [
          {"label": "Access URL", "output": "application_url", "link": true},
          {"label": "Username", "input": "application_username"}
        ]
      }
    ],
    "attachments": ["deployment.log"]
  }
}
```

- `email` es opcional. Con un contrato explícito se admiten de 1 a 8 servicios, de 1 a 16 filas por servicio y de 1 a 16 adjuntos. El modo de compatibilidad de releases anteriores agrupa bajo **Application access** la URL disponible y los valores permitidos por `form.email_access_fields`.
- `input` usa el valor original del formulario autorizado para el correo, incluso si Terraform recibe una transformación. El campo debe existir en `form.fields`, y los campos autorizados deben tener etiquetas únicas. Habilita contraseñas de aplicación solo si el proyecto prevé entregarlas al destinatario por correo.
- `output` debe aparecer en `outputs`. Si Terraform y el hook devuelven la misma salida, se usa el valor del hook. `value` es texto fijo y público. Cada fila debe declarar exactamente uno de los tres orígenes.
- `required` vale `true` por defecto. Un valor obligatorio ausente impide preparar el correo. Usa `required: false` cuando el servicio puede omitir esa fila. Las URL marcadas como enlace se validan y se escapan en el HTML.
- Los nombres en `email.attachments` deben existir en `artifacts`, salvo `deployment.log` y `resource-manager-terraform-source.zip`, que admite el contrato como nombres de plataforma. Todos los adjuntos seleccionados deben estar disponibles al preparar el correo.

| Nombre en el manifiesto | Nombre en el correo |
| --- | --- |
| `deployment.log` | `deployment.log` con secretos redactados |
| `resource-manager-terraform-source.zip` | `terraform-source.zip` sin credenciales OCI |
| `adb_wallet.zip` | `wallet.zip` |
| `ssh-private-key.pem` | `vm-ssh-access.zip` con la llave y un README |

## Comprobación

En el backend de AI Cloud Tech Next, consulta `app/services/email_artifacts.py` y `app/services/deployment_source.py` para validar el esquema, `app/services/email.py` y `app/services/email_templates.py` para comprobar el asunto y la plantilla, `app/services/email_zip.py` para revisar los adjuntos y `app/services/oci_notifications.py` para verificar cuándo se envía el correo y cómo registra su resultado.

Prueba el HTML con `build_deployment_outputs_email` y los adjuntos con `build_deployment_output_attachments`. Comprueba un acceso correcto con datos sintéticos, un enlace no válido y un campo o adjunto obligatorio ausente. Mantén los secretos fuera del log y las capturas compartidas. Los archivos de acceso adicionales que se conservan en una captura local se gestionan por separado de los adjuntos enviados al proveedor.

Comprueba que al copiar una contraseña sintética del HTML se obtenga exactamente su valor original. En el correo, deja el valor seleccionable como unidad y evita espacios de la plantilla dentro del texto que se copia.

Con un contrato explícito, el backend prepara también `service-access.txt` como descarga protegida de un solo uso con vencimiento. En el correo de éxito, `accepted` indica aceptación por el proveedor, `saved_local` indica captura local, `skipped` indica que el despliegue carece de destinatario, `not_sent` indica ausencia de envío o captura y `failed` indica error al preparar o enviar. El estado de aceptación por el proveedor no confirma que el mensaje esté en la bandeja de entrada.
