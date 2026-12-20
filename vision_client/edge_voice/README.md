# Magic Chess — recogida de dataset y TinyML
Práctica II (Edge Computing). Se puede entregar el dataset etiquetado aunque aún no se implemente el modelo. Objetivo adicional: una palabra cada vez, reconstruir coordenadas de una jugada y consultar si es legal; todavía no ejecutar motores, modificar historial, ni actuar sobre partidas online a partir de voz.

## 1. Comprobar hardware
La Seeed Studio XIAO nRF52840 **Sense** incluye micrófono digital PDM. La versión normal no. Selecciona la placa Sense en el core Seeed nRF52 mbed-enabled Boards compatible con PDM; comprueba el empaquetado y el ejemplo PDM de la práctica de clase si hay diferencias de core. Si tienes solo una placa y la usas en la pantalla, no puedes darle al mismo tiempo dos firmwares separados. Para la recogida de voz, detén puente pantalla, desmonta si es necesario con alimentación apagada, sube el firmware de grabación y restaura el de display al acabar. Si tienes segunda Sense, úsala en USB para voz y mantén la pantalla BLE. El micro integrado no requiere conexiones.

Abre `../firmware/voice_pdm_test/voice_pdm_test.ino` en Arduino IDE, selecciona XIAO nRF52840 Sense, puerto real y carga. Monitor en 115200: al arrancar debe decir PDM OK (si no lo viste, reinicia). No envíes r manualmente si quieres usar el grabador: la respuesta incluye 48000 bytes binarios. Cierra el monitor. Si aparece PDM ERROR, comprueba Sense y el core; no sigas hasta resolverlo.

## 2. Grabador
Desde esta carpeta (`Magic-Chess/vision_client/edge_voice`) con entorno virtual de setup ya preparado:
```powershell
..\server\.venv\Scripts\python.exe -m pip install -r requirements_voice.txt
..\server\.venv\Scripts\python.exe -m serial.tools.list_ports -v
..\server\.venv\Scripts\python.exe -m uvicorn dataset_server:app --host 127.0.0.1 --port 8002
```
Abre http://127.0.0.1:8002. Elige fuente XIAO nRF52840 Sense · USB, busca puertos, elige el puerto del Sense y pulsa Conectar. Selecciona participante P01...P06, marca consentimiento individual y elige una clase. Tras cuenta atrás, di una sola palabra cuando ponga "Habla ahora". Escucha, descarta si se corta/satura, y guarda cuando esté bien. Cada WAV PCM16 mono tiene 16 kHz, 1,5 s y 24 000 muestras. Si no funciona, desconecta el capturador, verifica cable USB de datos, puerto y firmware, cierra otros programas serie. Alternativa CLI (cierra primero servidor de dataset o desconecta en interfaz):
```powershell
..\server\.venv\Scripts\python.exe record_nrf.py --port COM6 --speaker P01 --label alfa --count 10
```
(COM6 es solo ejemplo; sustituye por el puerto actual.)
Los ficheros están en dataset/ y manifest.csv. Fuente PC y fuente nRF contabilizadas por separado. Puedes trasladar el dataset que ya tienes (con su manifest.csv y subcarpetas) a esta carpeta si no hay uno aquí. No se necesita el proyecto antiguo para usarlo; no sobrescribas muestras existentes y no subas audios a GitHub.

## 3. Plan de adquisición
| Grupo | Clases | Muestras por clase/persona | Total por persona |
| --- | --- | ---: | ---: |
| Columna | alfa, bravo, charlie, delta, eco, foxtrot, golf, hotel | 10 | 80 |
| Fila | uno, dos, tres, cuatro, cinco, seis, siete, ocho | 10 | 80 |
| Acciones | confirmar, cancelar | 10 | 20 |
| Negativas | ruido, desconocido | 20 | 40 |
| Total | 20 | | 220 |

Seis hablantes: P01–P04 entrenamiento, P05 validación, P06 prueba. 880/220/220 y total 1320 WAV, unos 64 MB PCM. Si tienes poco tiempo, primer piloto con alfa, uno, confirmar, cancelar, ruido, desconocido: 80 por persona, 480 WAV. El piloto no puede reconstruir cualquier jugada; valida micrófono y clasificación. Si los participantes no se consiguen, documenta el tamaño real y evita contar grabaciones de una misma persona como personas distintas. No confundir partición aleatoria de audios con generalización a nuevos hablantes.

Graba en condiciones parecidas al uso final (15–35 cm del micrófono, volumen natural), algunas muestras a distinta distancia/ángulo y con ruido ambiente moderado. No hables durante los primeros instantes; deja breve silencio antes y después, evitando cortar la palabra. Ruido: silencio, ventilador, piezas, teclado sin hablar. Desconocido: palabras que no pertenecen a las otras 18 clases. Evita información personal y grabar a terceros sin permiso. Usa etiquetas correctas; no copies un audio para multiplicar el dataset.

## 4. Entrenamiento local
Con datos registrados en las tres particiones para cada clase:
```powershell
..\server\.venv\Scripts\python.exe train_voice.py --pilot --source nrf52840
# Cuando tengas las 20 clases:
..\server\.venv\Scripts\python.exe train_voice.py --source nrf52840
```
Si grabas solo con el PC, usa --source pc, o mezcla fuentes omitiendo --source (explica diferencias). No afirmes que el modelo generaliza al Sense si solo se evalúa con el PC.
La entrada: 48 ventanas × 24 bandas log-mel. Red MLP 1152→64→32→20 (6 salidas en piloto), ReLU, pesos cuantizados int8 y activaciones float32. Es inferencia TinyML en C++, no ejecución de TensorFlow en la placa. Reporta la matriz de confusión, precisión, balanced accuracy, cobertura con umbral 0,80 y tiempos reales de inferencia. Ajusta el umbral solo con validación y usa test una vez al final. No hay accuracy real todavía. 
En results/ aparecen model_report.json, confusion_train.csv, confusion_validation.csv, confusion_test.csv y voice_model.npz. El entrenamiento genera ../firmware/voice_tinyml/voice_model.h; no existe hasta entrenar.

## 5. Inferencia en la placa
Cierra el grabador o desconecta su puerto. Sube ../firmware/voice_tinyml/voice_tinyml.ino (con voice_model.h, voice_features.h y voice_inference.h), cierra Arduino Serial Monitor.
```powershell
..\server\.venv\Scripts\python.exe voice_console.py --port COM6 --no-server
```
Pulsa Enter, di la palabra, mira VOICE|clase|confianza|ms. Con modelo completo repite con una palabra por grabación: eco, dos, eco, cuatro, confirmar. Cancelar borra entrada. Si confianza baja o palabra desconocida, repite. Por defecto, `VISION_PRINTER_MOVE_SCOPE=expected_only` solo valida y propone la jugada. Para mover sin tocar las piezas, configura en `vision_client/server/.env` `VISION_PRINTER_MOVE_SCOPE=all`, `VISION_PRINTER_BRIDGE_URL` y `VISION_PRINTER_BRIDGE_TOKEN`; al decir «confirmar», la jugada legal del turno local se programa en la impresora. Las jugadas externas/negras también se ejecutan al asignarse `expected`. La cámara debe seguir activa para verificar la posición final, y una URL vacía deja el puente desactivado. Para usar voz y display simultáneamente, recomendamos dos placas; no se ha probado aún la coexistencia PDM y BLE/pantalla en una sola.

## 6. Entrega
```powershell
..\server\.venv\Scripts\python.exe export_dataset.py
```
El ZIP dataset_magic_chess.zip contiene el manifest y los WAV reales. Entrégalo por el canal académico privado junto a memoria, código, reportes y vídeo. No publiques voces de participantes ni credenciales en el repositorio público.
