# Imagen de la ficha en Deploy Studio

Genera una imagen de ficha cuando incorpores una solución al catálogo o cuando el usuario pida cambiar su presentación. Si ya existe una mascota, úsala como referencia visual. La ficha puede conservar su identidad con un encuadre propio.

## Dimensiones y encuadre

Consulta `ProjectBrief.tsx` y `project-brief.css` en el checkout del portal que recibirá la imagen. Las dimensiones cambian con el ancho de la ficha y su contenido. El CSS actual usa `object-fit: cover` y centra el recorte.

| Vista | Marco actual |
| --- | --- |
| Escritorio, desde 640 px | Columna vertical de al menos 150 px CSS. Una ficha típica deja un área de unos 150 × 310 px. |
| Móvil, por debajo de 640 px | Marco horizontal de relación 16:10, con un mínimo de altura de 11 rem. |

Pide una composición vertical de **800 × 1600 px (1:2)** como referencia para escritorio. Si el generador ofrece tamaños predefinidos, usa su formato vertical **2:3** y conserva el archivo con sus dimensiones reales. Mantén los rasgos que identifican la mascota en el **70 % central del ancho y el 30 % central de la altura** para que sigan visibles al revisar los dos recortes. Extiende el fondo hasta los bordes. La ficha ya muestra el nombre del proyecto junto a la imagen.

Ejemplo de instrucción para ImageGen

> Conserva la silueta, colores y gesto de la mascota de referencia. Genera una ficha vertical para una columna de aproximadamente 150 × 310 px en escritorio. Centra los rasgos distintivos, con espacio alrededor suficiente para un recorte horizontal 16:10 en móvil. Extiende el fondo hasta los bordes y deja la composición libre de texto, logos adicionales y datos de usuarios.

Exporta en **WebP** o **PNG**, conserva el archivo fuente en el repositorio propietario y usa un nombre con el ID del proyecto. Revisa la imagen al tamaño de la ficha y describe la escena en un texto alternativo breve.

## Ruta del manifiesto y comprobación

Deploy Studio carga `presentation.image` desde una ruta pública del mismo portal. Para el checkout web, copia el archivo con el mismo nombre a `app/frontend/public/assets/`. Declara el campo junto con `image_alt` bajo `presentation` en `terraform/deploy-studio.json`.

```json
{
  "image": "/assets/mi-proyecto-card.webp",
  "image_alt": "Mascota de Mi Proyecto muestra el resultado de la extracción"
}
```

Comprueba la ruta en cada portal de destino antes de publicar el tag que la referencia. La solicitud al archivo debe responder HTTP 200 con el tipo de contenido de imagen esperado. Una respuesta HTML puede ser la página de reserva del frontend. Tras publicar, verifica el tag, el SHA y el manifiesto con [la guía de verificación del portal](portal-verification.md), y revisa que la ficha cargue la imagen y conserve su encuadre en escritorio y móvil.
