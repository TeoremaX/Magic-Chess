# Magic Chess — recogida de dataset y TinyML
Práctica II (Edge Computing). Se puede entregar el dataset etiquetado aunque aún no se implemente el modelo. Objetivo adicional: una palabra cada vez, reconstruir coordenadas de una jugada y consultar si es legal; todavía no ejecutar motores, modificar historial, ni actuar sobre partidas online a partir de voz.

## 1. Comprobar hardware
La Seeed Studio XIAO nRF52840 **Sense** incluye micrófono digital PDM. La versión normal no. Selecciona la placa Sense en el mismo core que utilizaste para grabar el dataset. El core Seeed nRF52 Boards (no mbed, por ejemplo 1.1.13) usa Bluefruit; el core mbed usa ArduinoBLE. Si tienes solo una placa y la usas en la pantalla, no puedes darle al mismo tiempo dos firmwares separados. Para la recogida de voz, detén puente pantalla, desmonta si es necesario con alimentación apagada, sube el firmware de grabación y restaura el de display al acabar. Si tienes segunda Sense, úsala en USB para voz y mantén la pantalla BLE. El micro integrado no requiere conexiones.

Abre `../firmware/voice_pdm_test/voice_pdm_test.ino` en Arduino IDE, selecciona XIAO nRF52840 Sense, puerto real y carga. Monitor en 115200: diez segundos de arranque con LED parpadeando, luego debe repetir PDM OK con muestras acumuladas, pico y formato=MCWAV cada 1,5 s. Se conserva la lectura de un buffer PDM completo por callback y la ganancia configurada en el grabador. Envía s para solicitar estado en cualquier momento. Comprueba que las muestras aumentan aproximadamente 16000/s y que el pico cambia al hablar. Si no aparece nada, comprueba que has cargado (no solo compilado) y que el monitor usa el puerto nuevo tras reiniciar. No envíes r manualmente si quieres usar el grabador: la respuesta incluye 48000 bytes binarios. Cierra el monitor. Si aparece PDM ERROR, comprueba Sense y el core; no sigas hasta resolverlo.

## 2. Grabador
Desde esta carpeta (`Magic-Chess/vision_client/edge_voice`) con entorno virtual de setup ya preparado:
```powershell
..\server\.venv\Scripts\python.exe -m pip install -r requirements_voice.txt
..\server\.venv\Scripts\python.exe -m serial.tools.list_ports -v
..\server\.venv\Scripts\python.exe -m uvicorn dataset_server:app --host 127.0.0.1 --port 8002
```
Abre http://127.0.0.1:8002. Elige fuente XIAO nRF52840 Sense · USB, busca puertos, elige el puerto del Sense y pulsa Conectar. El botón espera hasta 18 segundos a que haya muestras reales y al identificador MCWAV del grabador; no basta con que Windows detecte el puerto. Selecciona participante P01...P06, marca consentimiento individual y elige una clase. Tras cuenta atrás, di una sola palabra cuando ponga "Habla ahora". Escucha, descarta si se corta/satura, y guarda cuando esté bien. Cada WAV PCM16 mono tiene 16 kHz, 1,5 s y 24 000 muestras. Si no funciona, desconecta el capturador, verifica cable USB de datos, puerto y firmware, cierra otros programas serie. Alternativa CLI (cierra primero servidor de dataset o desconecta en interfaz):
```powershell
..\server\.venv\Scripts\python.exe record_nrf.py --port COM6 --speaker P01 --label alfa --count 10
```
(COM6 es solo ejemplo; sustituye por el puerto actual.)
## Recuperar los audios anteriores sin perderlos
Para que Git no publique voces privadas, dataset/ no está versionado. Un nuevo checkout empieza vacío; ni Git ni setup borran el dataset antiguo. Cierra el grabador y ejecuta desde esta carpeta:
```powershell
..\server\.venv\Scripts\python.exe import_dataset.py --scan
```
Si no aparece tu directorio, localiza manifest.csv buscando en Documentos. Usa la ruta real de la carpeta que contiene manifest.csv y sus WAV:
```powershell
$old = "$HOME\Documents\magic_chess_vision_v0_3\edge_voice\dataset"
..\server\.venv\Scripts\python.exe import_dataset.py --from "$old" --dry-run
..\server\.venv\Scripts\python.exe import_dataset.py --from "$old"
```
El importador copia, no mueve ni borra, conserva fuente, ID, etiqueta, partición y fecha, y no vuelve a importar los mismos PCM. Los audios idénticos con metadatos incompatibles se omiten avisando; no se modifican los originales. Si un manifest antiguo no especifica source se interpreta como PC. Es necesario usar los consentimientos de los participantes. Los audios originales y transformados no se suben a GitHub.
El grabador muestra recuentos totales PC/Sense y el mínimo de Sense. Las muestras que superen la cuota se conservan y se entrenan.

## 3. Plan de adquisición configurable
En el seleccionable **Plan de recogida** puedes elegir menos personas de entrenamiento con más audios por persona. Se guarda localmente en dataset/collection_plan.json, sin cambiar el manifest, los WAV ni las particiones.

| Plan | Hablantes train | Palabras por hablante train | Negativas por hablante train | Total train por hablante | Total general |
| --- | ---: | ---: | ---: | ---: | ---: |
| Dos voces, más audios (predeterminado) | 2 | 10 por clase | 15 por clase | 210 | 548 |
| Una voz, concentrado | 1 | 12 por clase | 20 por clase | 256 | 384 |
| Dos voces, compacto (anterior) | 2 | 6 por clase | 10 por clase | 128 | 384 |

Cada plan tiene 18 palabras (8 columnas, 8 filas, confirmar y cancelar) y dos negativas (ruido, desconocido). Validación P05 y test P06 conservan 64 grabaciones cada uno: 3 por palabra y 5 por negativa, todas del Sense. Los hablantes de entrenamiento, validación y test deben ser personas distintas.

Mínimos Sense de entrenamiento por clase: 5/8 (dos voces, más audios), 6/10 (una voz), 2/3 (compacto), para palabras/negativas respectivamente. Los otros audios pueden provenir del PC, aunque se recomienda el Sense para las nuevas muestras.

La interfaz muestra solo los participantes requeridos: elige uno o dos de P01–P04 según el progreso ya existente, y siempre P05/P06. Activa Mostrar participantes de entrenamiento anteriores para acceder a los demás. No se eliminan ni reasignan los WAV, y todos los originales de entrenamiento se siguen utilizando. Cambiar el plan no modifica una partida ni un modelo ya entrenado.

El piloto de 6 clases (alfa, uno, confirmar, cancelar, ruido, desconocido) necesita 184 audios en el plan predeterminado o 132 en cualquiera de los otros dos. El piloto no interpreta movimientos completos; permite comprobar el pipeline y micrófono. Una sola voz puede servir para personalizar el dispositivo, pero implica menor diversidad y peor generalización potencial a usuarios nuevos. Los resultados sobre P05/P06 permiten medir esa limitación sin mezclar hablantes entre particiones.

Graba en condiciones parecidas al uso final (15–35 cm del micrófono, volumen natural), algunas muestras a distinta distancia/ángulo y con ruido ambiente moderado. No hables durante los primeros instantes; deja breve silencio antes y después, evitando cortar la palabra. Ruido: silencio, ventilador, piezas, teclado sin hablar. Desconocido: palabras que no pertenecen a las otras 18 clases. Evita información personal y grabar a terceros sin permiso. Usa etiquetas correctas; no copies un audio para multiplicar el dataset.

## 4. Auditoría y entrenamiento local
Cierra el grabador de datos para no actualizar el manifest durante este proceso. Nunca recortes audios por cuota. Primero crea una copia depurada en una carpeta nueva:
```powershell
$clean = "results\dataset_depurado_$(Get-Date -Format yyyyMMdd_HHmmss)"
..\server\.venv\Scripts\python.exe audit_dataset.py --output "$clean"
```
El original dataset/ se mantiene intacto. Se excluyen de la copia WAV inválidos, voz sin variación, duplicados exactos y copias idénticas con metadatos incompatibles. Los niveles bajos, saturación y niveles anómalos respecto al mismo hablante/clase/fuente son avisos para escuchar, no motivos de eliminación automáticos. Consulta audit_samples.csv y counts_by_speaker_class.csv en la copia. Si se confirma que una muestra es mala o está mal etiquetada, puedes indicar un TXT con su ruta original del manifest (una por línea) mediante --exclude RUTA.txt y repetir la preparación en otra carpeta nueva. Los WAV no incluidos en el manifest se notifican y no se etiquetan por suposición. El informe indica las clases que faltan para entrenar/evaluar por defecto. Los audios de distintas personas conservan sus IDs y las cantidades reales, incluso si hay 10 de un hablante y 6 de otro.

Con las 20 clases presentes y al menos dos originales por clase en entrenamiento:
```powershell
..\server\.venv\Scripts\python.exe train_voice.py --dataset "$clean" --source mixed --eval-source nrf52840 --epochs 100 --augment 4
```
Usa --pilot solo para un piloto de seis clases. El entrenamiento lee el valor PDM.setGain numérico del sketch local voice_pdm_test.ino y genera VC_PDM_GAIN en el encabezado del modelo; si usaste otra ganancia, indícala con --pdm-gain (0..80). No altera el audio anterior ni supone que todos los WAV se grabaron con esa misma ganancia.

Por defecto usa PC + Sense en entrenamiento y exclusivamente Sense en validación y test. Para una prueba preliminar, si tienes datos de las tres particiones pero solo PC, usa --source pc. Para entrenamiento solo Sense, usa --source nrf52840. --eval-source mixed permite evaluación combinada, no equivale a medir exclusivamente el dispositivo.
Extrae 48 ventanas × 24 bandas log-mel y promedia grupos de tres ventanas para obtener una entrada de 384 características. Compara MLP 384→32→16→20 y 384→48→24→20 (6 salidas en piloto); ReLU, pesos cuantizados int8 y activaciones float32. Ajuste por validación de la red cuantizada, parada temprana y selección del umbral de rechazo entre 0,80 y 0,95. Data augmentation solo de entrenamiento (velocidad, desplazamiento, volumen, ruido de la partición de entrenamiento); --augment 4 por defecto busca equilibrar clases conservando todos los originales. Los aumentos no se guardan ni cuentan como WAV nuevos y no se aplican a validación/test. 
Reporta la matriz de confusión, precisión, balanced accuracy, cobertura de comandos y activaciones falsas en ruido/desconocido. El conjunto de test se evalúa al final; no lo uses para seleccionar parámetros. Con pocas muestras las métricas son inciertas: si el reporte avisa que no alcanza el objetivo de rechazo o falla una clase, graba ejemplos reales nuevos de esa clase. Es inferencia TinyML en C++, no ejecución de TensorFlow en la placa. No hay accuracy real todavía.
En results/ aparecen model_report.json (incluye auditoría, ganancia de despliegue y recuentos reales por participante/clase/fuente), confusion_train.csv, confusion_validation.csv, confusion_test.csv y voice_model.npz. El entrenamiento genera ../firmware/voice_tinyml/voice_model.h; no existe hasta entrenar.

## 5. Inferencia en la placa
Cierra el grabador o desconecta su puerto. Con Seeed nRF52 Boards (no mbed) usa la biblioteca Bluefruit incluida en el core: no requiere ArduinoBLE. Con Seeed nRF52 mbed-enabled Boards usa ArduinoBLE. El programa selecciona la biblioteca según el core. Si aparece HCITransport con el core no mbed, comprueba que has cargado el sketch actualizado. Sube ../firmware/voice_tinyml/voice_tinyml.ino y cierra Arduino Serial Monitor. Si aún no tienes voice_model.h, el sketch permite comprobar PDM y BLE sin clasificar. No exige una conexión USB serie para arrancar.

### Prueba inalámbrica antes de entrenar
Desconecta el Sense del PC y aliméntalo desde el USB-C de una batería portátil estándar de 5 V (modo de bajo consumo, si se apaga). Espera al menos diez segundos tras alimentarlo (arranque PDM antes de BLE). Activa Bluetooth en Windows. Desde edge_voice:

```powershell
..\server\.venv\Scripts\python.exe voice_ble_console.py --no-server
```

Aparecerá MCVoice, estado PDM y modelo sin entrenar si aún no has generado el modelo. Pulsa Enter y di una palabra cuando indique Habla AHORA; devuelve 24000 muestras, RMS y pico. Compara silencio y voz. Escribe q para salir. No usa WiFi, MQTT ni el servidor Azure. Si hay varios MCVoice, puedes fijar la dirección en Ajustes o usar --address. Cierra otros clientes que estuvieran conectados al Sense.

### Después de entrenar
Vuelve a cargar voice_tinyml.ino con el encabezado generado. El mismo comando BLE devuelve la clase, confianza y tiempo de inferencia (mismos UUID y protocolo con ambas bibliotecas); el procesamiento de audio ocurre en el Sense, solo se envía el resultado. Todavía se activa desde la consola, no automáticamente desde el encoder. Omite --no-server para verificar una propuesta contra la posición local.

Alternativa USB para depuración del modelo entrenado:
```powershell
..\server\.venv\Scripts\python.exe voice_console.py --port COM6 --no-server
```
Pulsa Enter, di la palabra, mira VOICE|clase|confianza|ms. Con modelo completo repite con una palabra por grabación: eco, dos, eco, cuatro, confirmar. Sale propuesta e2e4. Cancelar borra entrada. Si confianza baja o palabra desconocida, repite. Para consultar legalidad con servidor local de visión arrancado, omite --no-server. No realiza todavía movimientos ni actualiza la partida. Para usar voz y display simultáneamente, recomendamos dos placas; no se ha probado aún la coexistencia PDM y BLE/pantalla en una sola.

## 6. Entrega
```powershell
..\server\.venv\Scripts\python.exe export_dataset.py --dataset "$clean"
```
El ZIP dataset_magic_chess.zip contiene el manifest y los WAV reales. Entrégalo por el canal académico privado junto a memoria, código, reportes y vídeo. No publiques voces de participantes ni credenciales en el repositorio público.

## 7. CNN v2: prueba independiente y entrenamiento mejorado

El modelo MLP inicial puede rechazar mucho audio (por ejemplo, con umbral 0,95), y "palabra inesperada" no significa fallo acústico: es el analizador de coordenadas que espera letra/número alternativamente. Prueba las 20 clases sin estado de ajedrez:

```powershell
..\server\.venv\Scripts\python.exe voice_console.py --port COM14 --no-server --words
```

Puedes pulsar Enter o escribir la clase que vas a pronunciar antes de pulsar Enter. En el segundo caso se guarda un CSV de resultados (sin audio) en results/live_words_*.csv al salir con q. El firmware actualizado emite VOICE_DIAG con argmax bruto, confianza, RMS y pico antes de VOICE; el primero muestra la hipótesis aunque el umbral la rechace. El modo BLE análogo es voice_ble_console.py --no-server --words.

### Entrenamiento v2 (no sustituye el modelo activo automáticamente)

Desde edge_voice crea una nueva copia auditada de todos los WAV originales, nunca elimina por cuota:
```powershell
$clean = "results\dataset_depurado_$(Get-Date -Format yyyyMMdd_HHmmss)"
..\server\.venv\Scripts\python.exe audit_dataset.py --output "$clean"
```

Opcional: genera voces españolas instaladas en Windows mediante System.Speech/SAPI, guardadas **fuera del dataset real**. Sin voz española instalada, se omite. No sube audio a Internet.
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\generate_synthetic.ps1
```

Ejecuta:
```powershell
$run = "results\cnn_v2_$(Get-Date -Format yyyyMMdd_HHmmss)"
..\server\.venv\Scripts\python.exe train_voice_cnn.py --dataset "$clean" --epochs 60 --augment 3 --pdm-gain 60 --synthetic "results\synthetic_tts" --output "$run"
```

El argumento --pdm-gain debe coincidir con la ganancia de grabación; 60 es el valor utilizado en los experimentos anteriores. Si no se genera TTS, se entrena solo con audios reales. No se requiere PyTorch ni TensorFlow: utiliza numpy, scikit-learn y threadpoolctl (dependencia de scikit-learn). 
El entrenamiento incluye cada WAV real de train válido y tres variantes (velocidad, desplazamiento, respuesta de frecuencia aproximada, nivel y ruido). Las clases tienen peso equilibrado, la fuente nRF recibe peso doble respecto a PC dentro de cada clase; el TTS opcional tiene como máximo un peso total del 15% respecto al real de cada clase y se compara con el entrenamiento sin TTS. No cuenta como nueva voz humana. La normalización log-mel es relativa a la amplitud, y se alinea el intervalo de mayor energía en 32 pasos. Dos convoluciones 1D (anchos 5 y 3) y pooling, capa densa y 20 salidas; compara dos tamaños, pesos INT8/activaciones float32. Toda inferencia continúa en C++ dentro del nRF52840.

La selección de arquitectura, presencia de TTS y umbral se basa solo en validación Sense. Test se puntúa después de seleccionar; como ya se han examinado resultados anteriores del mismo test, para una evaluación definitiva conviene grabar un conjunto de prueba independiente nuevo. El objetivo mínimo de validación es precisión entre comandos aceptados ≥90%, cobertura ≥20% y cero activaciones falsas en las negativas de validación; con pocos datos no es garantía de generalización. Si no se alcanza, se conserva como candidato experimental, con aviso. El reporte distingue clasificación bruta y comandos correctamente aceptados, incluidos resultados de números y letras y recuentos por clase/participante/fuente. Si se mantiene baja precisión, revisa confusion_validation.csv y recoge más voz real de nuevos hablantes, especialmente números confundidos.

```powershell
$r = Get-Content "$run\model_report.json" -Raw | ConvertFrom-Json
$r.trials | Format-Table
$r.partitions.validation | Select-Object n,accuracy,balanced_accuracy,command_coverage,correct_command_rate,accuracy_accepted,false_trigger_on_negatives
$r.partitions.validation.numbers
$r.validation_target_met
```

Tras revisar el resultado, instala manualmente como candidato. Conserva el v1 en results:
```powershell
Copy-Item ..\firmware\voice_tinyml\voice_model.h "$run\previous_voice_model.h"
Copy-Item "$run\voice_model.h" ..\firmware\voice_tinyml\voice_model.h -Force
```

Carga nuevamente voice_tinyml.ino. La salida del monitor indicará v=2 y el umbral; el firmware detecta automáticamente el formato MLP antiguo o CNN nuevo. Para volver atrás, copia previous_voice_model.h a voice_model.h y vuelve a cargar el mismo sketch. Nada de esto modifica tu partida, los motores, los WAV reales ni el servidor Azure.

## 8. Evaluación de voz con la captura guiada de 3 s

Carga `../firmware/voice_tinyml/voice_tinyml.ino` actualizado con tu `voice_model.h` anterior. No modifica la CNN ni requiere nuevos datos para corregir el desfase. El protocolo g tiene ACK de inicio real y usa una ventana fija de 1,5 s recortada del audio de 3 s. El antiguo r sigue disponible. Cierra Uvicorn y cualquier cliente de MCVoice. Desde edge_voice:

```powershell
..\server\.venv\Scripts\python.exe voice_ble_console.py --no-server --words --rounds 3
```

Son 60 pruebas (3 por cada una de las 20 clases), en orden reproducible aleatorio, con CSV local de clase esperada, predicha, confianza, RMS, pico y modo. Para comparar con la captura anterior, repite con `--legacy`; no se graba audio de estas pruebas. Etiqueta ruido/desconocido de manera honesta: ruido ambiente o una palabra ajena. Distingue rechazo (ruido/desconocido) y confusión (otra palabra). Prueba a 10–20 cm, ganancia PDM del entrenamiento y sin música/buzzer de fondo; RMS/picos son indicadores, no límites universales. Si hay recorte, saturación o nivel bajo, resuelve primero captura y volumen.

Si después de la prueba guiada quedan clases problemáticas, añade 15–25 ejemplos REALES de esas clases por cada uno de 2–3 participantes diversos para train; graba con el mismo Sense, ganancia y distancia, con variaciones normales de pronunciación. Mantén otros participantes/capturas elegidos por separado para validación y test. No combines prueba con train. Conserva todos los WAV originales. La guía v2 ya compara aumento de datos y TTS español opcional; usa TTS solo como complemento y conserva arquitectura y modelo anterior si no mejora validación independiente. No hay un nuevo entrenamiento real sin tus grabaciones. 

## 9. Práctica II: protocolo de mejora frente a ruido (comparación reproducible)

Se sigue la **segunda opción** del enunciado facilitado: dataset propio etiquetado a partir del tablero. Entrenar y desplegar el modelo es trabajo adicional voluntario. No hay que implementar el enchufe para esta opción, salvo instrucción distinta del docente.

### Comprobar la captura real antes de recoger más datos

El CSV de evaluación del 20 de diciembre contenía 60 pruebas, todas en modo legado de 1,5 s: 42 etiquetas exactas, 38/54 comandos correctos, 15/54 comandos rechazados, 1/54 comando confundido (ocho → foxtrot), 6/6 negativas rechazadas como ruido o desconocido. Precisión de los comandos emitidos: 38/39. No es una evaluación de generalización ni de la nueva ventana guiada; no se conocen las condiciones por fila. Conserva este CSV como línea base de desarrollo, no como test independiente definitivo.

Cierra Uvicorn y otros clientes MCVoice. Carga voice_tinyml.ino actualizado con tu voice_model.h local (sin regenerarlo). El siguiente comando exige que el Sense anuncie captura guiada; si no, aborta con mensaje en lugar de utilizar legado:

```powershell
..\server\.venv\Scripts\python.exe voice_ble_console.py --no-server --words --rounds 3 --require-guided --condition silencio --model-id cnn_v2 --participant E01
```

Repite con `--condition ruido` (ventilador/piezas/ruido ambiente reproducible) y, si es posible, `--condition conversacion` (habla de fondo con consentimiento, sin comandos del juego). Mantén distancia, ganancia, modelo y dispositivo constantes. Usa un identificador anónimo por participante, nunca nombres. Cambia la semilla con --seed si quieres otro orden. Para comparación previa al cambio de modelo, conserva los CSV y cuenta los errores de transporte aparte (no son filas clasificadas). Las palabras de ruido y desconocido son negativas operativamente: ambas deben bloquear el comando, aunque el modelo las confunda entre sí.

Para producir un informe por sesión, usa la ruta real de su CSV:

```powershell
$csv = "results\live_ble_FECHA.csv"
..\server\.venv\Scripts\python.exe live_report.py "$csv" --output "$csv.json"
```

### Plan de recogida pequeño y dirigido (72 WAV adicionales)

Selecciona **dos participantes de entrenamiento ya asignados** entre P01–P04, no P05/P06. Con el grabador USB habitual, agrega por cada uno 6 audios nuevos de cada clase ocho, dos, eco y tres (24 por persona). Añade 6 de ruido (sin palabras) y 6 de desconocido (habla ajena al vocabulario; incluye frases breves si caben). Total 36 por persona. Graba con el Sense, misma ganancia, distancias naturales, parte en ambiente realista. No reemplaza ni borra grabaciones anteriores. No se etiquetan sonidos de otras palabras como comandos. Si solo tienes un participante libre, haz primero sus 36 y documenta esa limitación. Vuelve a cargar voice_tinyml.ino tras grabar con voice_pdm_test.ino.

### Comparación de CNN frente a ruido

En una PowerShell en edge_voice, cierra grabador y crea una nueva copia auditada. El script de síntesis es opcional, local, y almacena WAV de TTS aparte de los originales. No se cuentan como participantes reales. Un corpus externo como MLCommons Multilingual Spoken Words (CC BY 4.0, https://mlcommons.org/datasets/multilingual-spoken-words/) también puede aportar clips aislados del español; no se ha importado ni verificado la disponibilidad de todas nuestras etiquetas. Si posteriormente se incorpora, documentar edición, URL, licencia, atribución, etiqueta e identificador de clip; usar exclusivamente entrenamiento, sin mezclar con participantes propios o evaluar en esos clips.

```powershell
$clean = "results\dataset_depurado_$(Get-Date -Format yyyyMMdd_HHmmss)"
..\server\.venv\Scripts\python.exe audit_dataset.py --output "$clean"
powershell -NoProfile -ExecutionPolicy Bypass -File .\generate_synthetic.ps1
$run = "results\cnn_robust_$(Get-Date -Format yyyyMMdd_HHmmss)"
..\server\.venv\Scripts\python.exe train_voice_cnn.py --dataset "$clean" --epochs 60 --augment 4 --pdm-gain 60 --synthetic "results\synthetic_tts" --robust --output "$run"
```

Si tu ganancia PDM real no es 60, sustituye ese argumento. El flag --robust compara el aumento anterior con mezclas de ruido/habla desconocida de TRAIN a SNR aleatorio 8–20 dB con el comando dominante; conserva originales y pesos por clase, no añade WAV falsos al manifest. El benchmark secundario aplica mezclas reproducibles de 12 dB en validación y test usando negativas exclusivamente de la misma partición y deja intactas las negativas de evaluación. Compara los candidatos con validación limpia y de estrés; umbral común >=0,8, coincidente con el controlador. Selección de arquitectura, perfil de ruido, TTS, época y umbral sin consultar las métricas de test. Test se puntúa después. No es separación de voces, ni permite conversar encima del comando con garantías. El dataset es pequeño; no confundir estrés simulado con una prueba en una habitación real.

```powershell
$r = Get-Content "$run\model_report.json" -Raw | ConvertFrom-Json
$r.trials | Select-Object mode,noise_profile,shape,threshold,validation_target_met
$r.partitions.validation | Select-Object correct_command_rate,accuracy_accepted,false_trigger_on_negatives
$r.stress_conditions.partitions.validation | Select-Object correct_command_rate,accuracy_accepted,false_trigger_on_negatives
$r.validation_target_met
```

Solo si los resultados justifican probar el candidato, conserva una copia del encabezado anterior e instala manualmente (paso 7). Repite exactamente el protocolo BLE con el nuevo identificador de modelo; no elijas hiperparámetros a partir del test definitivo. Una mejora válida aumenta la tasa de comandos correctos sin aumentar comandos confundidos ni activaciones negativas. Si no mejora, restaura la anterior.

### Organización para la memoria y entrega

- dataset/: WAV reales y manifest.csv (originales privados, sin subir a Git). Partición por hablante; cotas de recogida no son máximos.
- results/dataset_depurado_FECHA/: copia auditada, informe de auditoría y recuentos.
- results/synthetic_tts/: audios sintéticos separados con procedimiento documentado.
- results/cnn_robust_FECHA/: modelo candidato, matrices, informes, arquitectura, umbral y procedencia (hash del manifest).
- results/live_ble_*.csv y sus JSON: medidas reales del dispositivo, condición, modalidad, ID anónimo y versión de modelo.
- Firmware TinyML: C++ de extracción, modelo cuantizado e inferencia local. Solo se transmite etiqueta/confianza por BLE.
- Memoria: objetivo, clases, participantes, adquisición/consentimiento, distribución y particiones, preprocesamiento, CNN, aumento (solo train), resultados y errores, latencias, limitaciones, trabajo futuro. Entregar ZIP real con manifest y WAV mediante canal privado; separar si se incluyen sintéticos, reportes o corpus externo. No mezclar train/validación/test ni presentar métricas de simulación como medidas reales. El README describe el procedimiento; aún hace falta medir el nuevo modelo con los datos del usuario.
