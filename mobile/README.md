# StoneBot Mobile — 0.2.4

Cliente Flutter experimental, con los colores y sprites originales de StoneBot Windows (12 estados, fotogramas de 192 × 208). La interfaz no duplica los motores SA ni SW.

## Android

Requiere Android API 30 o superior. Desde `StoneBot/mobile`:

```powershell
flutter pub get
flutter analyze
flutter test
flutter build apk --debug --target-platform android-arm64
```

Con el teléfono conectado y autorizado, usar `flutter devices` y `flutter run -d <id>` o instalar el APK con ADB.

## IA local experimental

`lib/local_engine.dart` implementa `ChatEngine` y el adaptador LiteRT-LM con flutter_edge_ai 2.8.0 y flutter_edge_ai_litertlm 1.22.2. En Chat, pulsar **Preparar IA local**: la primera vez descarga el modelo genérico Gemma 4 E2B (~2.6 GB) desde el catálogo y lo carga con CPU, contexto de 4096 tokens y salida máxima de 1024 tokens. La descarga requiere internet. La conversación se mantiene en la sesión del motor; se guarda localmente en el historial. Nueva conversación cierra la sesión; preparar vuelve a abrirla. No hay conexión a ningún servicio de IA remoto. La compatibilidad y rendimiento en el S24 FE deben verificarse en el dispositivo.

Pruebas de UI con motor inyectado simulado: preparación, streaming de texto, reinicio y paneles desconectados. Estas pruebas no validan inferencia real.

El chat usa MarkdownBody para dar formato a las respuestas locales, sin cargar imágenes remotas. Los nuevos límites requieren comprobar la RAM y la generación real en Android.

## Pendiente

Integración con el núcleo Python de SB, memoria StoneWave persistente y acciones StoneAgent; no se ha importado información personal ni se han modificado los motores de escritorio. Las pantallas respectivas indican que están desconectadas. Windows y web no están validados para esta versión.

## v0.2.2
Contraste explicito para Markdown en tema oscuro. Icono Android generado desde el recurso original stonebot-icon.png, sin modificarlo.

## v0.2.3
Historial local de chats, menú lateral, reapertura y borrado confirmado. Se restaura el contexto mediante replay de turnos completos al preparar el modelo; sujeto al límite de 4096 tokens. No hay sincronización ni StoneWave todavía. El teclado solicita capitalización por oración.

## v0.2.4
Preparación automática al iniciar, crear o reabrir un chat. Descarga del modelo solamente con confirmación mediante botón; los errores ofrecen reintento. Se conserva el modelo cargado entre sesiones.
