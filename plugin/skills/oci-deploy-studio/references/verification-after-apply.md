# Verificación funcional después de Apply

1. Para una solución que entrega una aplicación, ejecuta sus pruebas obligatorias desde `post_apply` antes de que Deploy Studio marque el job como `Succeeded`. Verifica la superficie que se entrega al usuario y una operación de negocio representativa. Reutiliza los endpoints y pruebas del repositorio propietario.
2. Calcula las expectativas con las opciones que el usuario envió. Con demos seleccionados, comprueba la operación mínima de cada demo y el catálogo inicial que ve la aplicación. Con una base existente, evita exigir datos de ejemplo que ese modo no instala.
3. Si falla una prueba obligatoria, devuelve un resultado fallido del hook y un mensaje breve que identifique la prueba. Usa comparaciones deterministas para datos de ejemplo. Registra en los eventos qué pruebas pasaron con el ID del job. Mantén fuera de la evidencia contraseñas, tokens, consultas con datos del usuario y respuestas completas. Limpia los registros temporales que cree la prueba cuando corresponda.
4. Simula una respuesta correcta y un fallo antes de publicar. En una comprobación en vivo autorizada, conserva el mismo ID, tag y SHA desde Deploy Studio hasta la verificación de la aplicación. Usa [Diagnóstico de Deploy Studio](../../oci-deploy-studio-diagnostics/SKILL.md) para consultar la evidencia.

## Piloto de Select AI Analyzer

- El instalador verifica el inicio de sesión y confirma que la API de ajustes devuelve las preguntas iniciales en español de los demos elegidos.
- La comprobación de Analytics valida resultados esperados de `SH_DEMO` (Sales History) y `FLEXCUBE_DEMO` (Core Banking), según la selección. Si falta una pregunta inicial, el instalador detiene la verificación antes de ejecutar consultas.
- Para modos sin demos, el inicio de sesión sigue siendo obligatorio. Si se eligió una base existente, la verificación omite las pruebas de catálogo y consultas de ejemplo.
