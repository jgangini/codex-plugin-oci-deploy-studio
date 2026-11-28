---
name: oci-deploy-studio-email
description: Configura y verifica el correo de acceso tras un despliegue de OCI en AI Cloud Tech Next Deploy Studio. Úsala para definir email.services, campos de acceso, enlaces, adjuntos, pruebas de la plantilla o diagnóstico de notificaciones de una release.
---

# Correo de Deploy Studio

1. Identifica el manifiesto v2 en `terraform/deploy-studio.json` de la release y revisa qué servicios quedan accesibles tras APPLY y los hooks. Conserva el renderizador compartido de AI Cloud Tech Next. Usa la [referencia del contrato y formato](references/cloudtechnext-email.md) para decidir qué incluir.
2. Declara `email.services` por servicio y en el orden de lectura. En cada fila usa un `output` para una salida declarada, un `input` para un campo del formulario habilitado en `form.email_access_fields`, o un `value` público constante. Usa etiquetas en inglés y `link: true` para URL HTTP(S) absolutas sin credenciales.
3. Selecciona `email.attachments` por nombre de artefacto. Confirma que el artefacto estará disponible tras el despliegue. Limita los datos de acceso a los que necesita el destinatario. Mantén fuera del correo los archivos OCI config y API private key, los tokens de infraestructura y las contraseñas que el producto no haya elegido compartir.
4. Comprueba el manifiesto con `scripts/deploy_studio.py check <proyecto> --studio <checkout-cloudtechnext>`. Renderiza un correo con datos sintéticos usando el backend y verifica el asunto, el orden, los enlaces, los adjuntos, el pie sin línea divisoria y la ausencia de secretos no autorizados. Ejecuta `scripts/deploy_studio.py verify-studio <checkout-cloudtechnext>` para comprobar el HTML con pruebas sintéticas del backend. Verifican que el texto seleccionable coincida con la contraseña original sin espacios añadidos. La aprobación y el envío reales se gestionan desde Deploy Studio.
5. Al investigar una notificación, verifica primero el resultado del despliegue y después su `email_status`. Un fallo al preparar el correo no revierte los recursos ya desplegados. Confirma si el proveedor lo aceptó o si existe una captura local y conserva esa captura como artefacto privado.
