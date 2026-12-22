# Magic Chess — cliente de visión, BLE y juego online
Integración del cliente de Teo con Magic-Chess Cloud v2.4.0, basado en el merge de Joel en `feat/nrf52840-serial-hmi` (7356ee3). El resto del repositorio (servidor central, CAD, sensores, actuadores y HMI de Joel) no se modifica. Los dos clientes son alternativas: no arrancar `api_tablero.py` para el mismo `board_01` mientras este cliente está en una partida.

## Requisitos
Windows, Python 3.11/3.12, Node.js, Mosquitto local, Stockfish 17.1 instalado automáticamente por setup (opcional), cámara, ESP32-C6 con firmware encoder_sound_ble y nRF52840 con display_menu_ble (firmwares incluidos como referencia; si ya funcionan, no volver a flashear). Los Hall no se accionan desde este cliente; la impresora local dispone de un puente opcional, desactivado por defecto. Voz/TinyML está integrada en `edge_voice/`: el grabador tiene su servidor separado y el juego usa directamente MCVoice por BLE. No comparte los pinouts ni los puertos de la pantalla.

## Instalación segura
Desde esta carpeta (`vision_client`):
```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
notepad .\server\.env
```
El script es autónomo: crea el entorno virtual y el .env (solo si falta), descarga el modelo ChessCam fijado con SHA256, instala LiteRT desde npm y Stockfish 17.1 desde su release oficial dentro de este checkout. No consulta ninguna carpeta antigua. Si ya tienes el modelo correcto descargado, puedes usar `-ModelFile "C:\Users\User\Downloads\chesscam-mobilenetv4-320-v5-cal-fp16.tflite"`. `-Voice` instala las dependencias de entrenamiento. `-SkipStockfish` conserva la configuración existente sin instalar el motor. Comprueba que `web/public/models/chesscam.tflite` existe (~22 MB) y que Stockfish está en `tools/stockfish/stockfish.exe` (ruta relativa a server en .env). El certificado CA público se incluye. Confirma su huella SHA256 con el administrador de Azure:
```powershell
Get-FileHash .\server\certs\ca.crt -Algorithm SHA256
```
No usar el certificado si no coincide. Edita .env (sin subirlo a GitHub):
```
VISION_BOARD_ID=board_01
VISION_MQTT_HOST=127.0.0.1
VISION_MQTT_PORT=1883
VISION_MQTT_ENABLED=1
VISION_REMOTE_HOST=158.158.16.159
VISION_REMOTE_PORT=8883
VISION_REMOTE_HTTPS_URL=https://magicchess-joel.duckdns.org
VISION_REMOTE_HTTPS_CA=
VISION_REMOTE_TLS=1
VISION_REMOTE_USER=board_01
VISION_REMOTE_PASSWORD=CONTRASENA_PRIVADA
VISION_REMOTE_CA=certs/ca.crt
VISION_LICHESS_USER=TU_USUARIO
VISION_LICHESS_TOKEN=TOKEN_PRIVADO
```
Conserva VISION_TOKEN aleatorio de longitud >=16 y VISION_STOCKFISH. Si necesitas token local nuevo: `python -c "import secrets; print(secrets.token_hex(32))"`.
Si la autenticación MQTT local está desactivada, deja VISION_MQTT_USER y VISION_MQTT_PASSWORD vacíos. Mosquitto local escucha solo en loopback. Nunca abras 1883 local a Internet ni desactives la verificación TLS.

Desde `server`:
```powershell
Test-NetConnection 158.158.16.159 -Port 8883
.\.venv\Scripts\python.exe check_online.py azure
.\.venv\Scripts\python.exe check_online.py lichess
.\.venv\Scripts\python.exe check_stockfish.py
```
HTTPS y MQTT usan direcciones configurables distintas: TLS MQTT verifica CA y nombre/IP; HTTPS usa el certificado público del servidor elegido (o VISION_REMOTE_HTTPS_CA si es privado). La prueba MQTT es de lectura (CONNACK/SUBACK), no publica jugadas.

## Arranque diario con una sola terminal (BLE automático)

Enciende los tres periféricos y cierra las sesiones anteriores, incluidos
`ble_probe.py`, `encoder_probe.py` y `voice_ble_console.py`. Desde
`vision_client`:

```powershell
.\server\.venv\Scripts\python.exe .\start_magic_chess.py --auto-ble
```

El lanzador hace un escaneo de los tres roles, reutiliza Mosquitto si ya
escucha, inicia Uvicorn, los dos puentes y Vite, y muestra su salida en una
ventana. Entra en http://localhost:5173 y conecta con el token habitual.
El micrófono se conecta desde SERVIDOR; su estado PDM/modelo se comprueba por BLE.
Si falta un periférico, los puentes reintentan al encenderlo. Ctrl+C detiene
los procesos de esta sesión, sin parar un broker preexistente. No salgas
durante un envío de jugada pendiente ni mientras la impresora esté moviéndose. No instala dependencias, no cambia el
firmware ni toca el historial, dataset, modelo local, certificados o `.env`.
Si los puertos web/servidor ya están ocupados, no inicia una segunda sesión.

Con `--auto-ble` las direcciones BLE guardadas se ignoran solo para este
arranque; se busca por nombre o UUID de servicio, incluso si Windows no
muestra el nombre. Si aparecen dos periféricos del mismo rol, no se elige
uno arbitrariamente: fija la dirección del propio en Ajustes o `.env`
y arranca sin `--auto-ble`. Las direcciones fijadas no se sustituyen
silenciosamente por la de otro tablero. La detección automática no comprueba
que una placa esté físicamente alimentada ni garantiza la recepción BLE.

Para diagnosticar los tres sin ocupar las conexiones, cierra las sesiones y
ejecuta (desde `vision_client`):

```powershell
.\server\.venv\Scripts\python.exe .\server\ble_health.py --auto-ble --seconds 20 --details
```

Un rol NO VISIBLE puede estar apagado, conectado a otro cliente o no
anunciarse. Comprueba primero por USB directo, RESET y vuelve a escanear.
DETECTADO acredita un anuncio, no una conexión GATT. Comprueba cada dispositivo
con las pruebas individuales si es necesario. Para el micrófono, monitor serie
115200 y comando `s`: PDM OK, BLE=OK, modelo=OK. Conserva el
`voice_model.h` local. El encoder puede aparecer sin nombre pero con su UUID.

## Cinco terminales PowerShell
Cada comando desde la carpeta indicada. Si ya hay otro broker local escuchando en 1883, no lances dos. Tampoco abras dos servidores, ni dos puentes del mismo BLE.
1. Raíz vision_client: `& 'C:\Program Files\mosquitto\mosquitto.exe' -c "$PWD\deploy\mosquitto-local.conf" -v`
2. server: `.\.venv\Scripts\python.exe -m uvicorn menu_app:create_app --factory --host 127.0.0.1 --port 8001`
3. server: `.\.venv\Scripts\python.exe -u encoder_ble_bridge.py`
4. server: `.\.venv\Scripts\python.exe -u display_menu_ble_bridge.py`
5. web: `npm.cmd run dev`

Abre http://localhost:5173, introduce VISION_TOKEN, pulsa Conectar. Ajustes permite configurar Azure, Lichess, nombre y direcciones BLE opcionales. Los secretos son de escritura únicamente; reinicia Uvicorn y puentes después de guardar. WiFi: Windows, no desde BLE. Deja en detección automática si funciona.

## Cambiar de servidor sin recompilar
1. Finaliza la partida online y cambia el modo a Dos jugadores antes de cambiar el servidor.
2. En Ajustes establece la URL HTTPS (solo origen, sin /api), host MQTT, puerto, ruta CA del broker, usuario del tablero y contraseña de ese servidor. Por defecto: servidor de Joel, HTTPS https://magicchess-joel.duckdns.org, MQTT 158.158.16.159:8883. Si HTTPS usa una CA pública, deja su campo CA vacío. Si usa privada, proporciona el certificado correspondiente. Mantén el mismo ID de tablero; otro servidor debe registrar dicho ID y ser compatible con Magic Chess v2.
3. Pulsa Probar servidor configurado: comprueba /api/health y TLS con el nuevo broker sin enviar credenciales ni publicar jugadas. No equivale a autenticación MQTT.
4. Guarda, reinicia Uvicorn y los puentes; comprueba el perfil activo y ejecuta desde server `./.venv/Scripts/python.exe check_online.py azure` para comprobar credenciales y suscripciones.
5. Para trasladar el cliente a otro PC, clona este repositorio, ejecuta setup, configura sus credenciales locales y arranca los mismos procesos. Apaga los puentes del PC anterior. Los dispositivos BLE pueden detectarse automáticamente; puedes fijar sus direcciones desde Ajustes. La WiFi del PC se gestiona en Windows. No es necesario volver a flashear los periféricos por cambiar de servidor o PC.

## Azure
Selecciona Magic Chess · Azure, elige bot de Azure (prueba inicial recomendada) o humano, elige nivel/color si bot, nueva partida con posición física inicial. La cola asigna ID, color y rival automáticamente. En humano, ambos tableros entran en cola con IDs/credenciales diferentes y el servidor asigna colores; no es una invitación privada. Espera asignación; abre cámara e inicia/resincroniza. El tiempo es informativo, no un reloj competitivo fiable. Cuando toca tu color, mueve y confirma. El cliente publica UCI + atomic_actions + game_context (ply global en topic); ignora propio eco MQTT y espera historial HTTPS oficial. Cuando llega rival, la impresora real armada ejecuta y registra la jugada automáticamente al terminar la orden serie, sin voz, encoder, cámara posterior ni republicación. Si no está disponible, reproduce físicamente la jugada y espera la verificación visual automática (o la confirmación de respaldo por voz). Si hay pendiente incierto, no reintentar a ciegas: revisa estado Azure. Cancelar cola, abortar (antes de dos medias jugadas), rendirse, ofrecer/aceptar/rechazar/retirar tablas están disponibles en web y menú físico según el estado. Si board_01 está vinculado a una cuenta Azure, inicia sesión en **Ajustes → Cuenta Azure** con la cuenta propietaria (no con la contraseña MQTT). La sesión queda en RAM y se pierde al reiniciar. El control usa HTTPS y consulta el resultado oficial; nunca considera un PUBACK la aceptación del servidor.
Si hay una partida activa de board_01 creada desde otro cliente, no la adoptes si hay historial incompatible; finalízala desde el cliente original. No usar simultáneamente dos clientes del mismo tablero. En fallo de recuperación, compara historial Azure y posición física antes de volver a inicializar.
## Lichess
Token personal con permiso board:play, no bot:play. Crea/acepta partida estándar amistosa desde posición inicial (recomendado 30+0, empieza sin jugar todavía). Modo Lichess > Buscar mis partidas > elegir ID/color > Nueva partida. Si no aparece, ID público de 8 caracteres y color manual. Espera stream conectado. Mueve y confirma tu jugada; reproduce la del rival y espera la verificación automática. No crea desafíos ni controla el reloj. Abortar/rendirse y ofrecer/aceptar/rechazar tablas usan la Board API. Si el servidor rechaza la acción, se informa en pantalla/web sin falsificar el resultado. No usar análisis Stockfish durante partida online; el backend lo bloquea. Revisión disponible tras terminar. Consulta https://lichess.org/page/eboards.
## Coronación
Cuando peón llega a última fila (o captura en ella), la lectura completa activa el selector. Elige dama, torre, alfil o caballo, por web o girando encoder; si pulsas sin haber elegido, selecciona dama. Coloca físicamente exactamente la pieza seleccionada. No se confirma mientras la lectura sea incierta o el modelo detecte otra pieza. Tras estabilidad pulsa encoder. Para una coronación rival, el tipo viene fijado por UCI. La detección real en cámara debe validarse con las piezas del usuario.
## Encoder y LED
Consulta [el plano de PCB10](docs/pcb10.md) para el montaje por agujeros y el GND de ambos contactos del encoder.
Sube `firmware/encoder_sound_ble/encoder_sound_ble.ino` (con su .h) al XIAO ESP32-C6 con USB CDC On Boot activado, core ESP32 3.x y NimBLE-Arduino 2.x. El resto de conexiones BLE y el buzzer 3000 Hz no cambian: A→D8, B→D9, común→GND, pulsador D10/GND, buzzer protegido D3. No conectes el encoder a 5 V.
1. Cierra el puente encoder. En monitor serie 115200, nueva línea, escribe `ENC|stats`, gira diez clics despacio, escribe `ENC|stats` otra vez. Mira las diferencias en edges, clicks, invalid, lost y ble_fail. Deben recibirse 10 eventos rotate con delta del mismo signo.
2. Si salen cinco eventos con 20 flancos, prueba `ENC|2` (dos flancos por clic). Si salen veinte eventos con 40 flancos, usa `ENC|4`. Si el sentido está invertido, prueba `ENC|reverse`. Ajustes temporales: tras probar los giros exactos, escribe `ENC|save` para guardar en NVS (firmware actualizado). No guardes una configuración sin probar ambos sentidos. Si no cambia A/B hay un problema de contactos, conexión o soldadura, no de BLE.
3. Cierra monitor serie y ejecuta desde server `./.venv/Scripts/python.exe ble_probe.py encoder`. Debe mostrar un evento por clic y por pulsación. Al cabo de 30 s muestra el resumen de izquierda/derecha, pulsaciones, duplicados y saltos. El puente BLE descarta duplicados y avisa si faltan eventos, sin reproducir pulsaciones antiguas. Cierra la prueba antes de arrancar puente habitual. 
4. El LED de usuario integrado parpadea brevemente sin comunicación, se queda encendido con jugada lista, parpadea lento en espera y rápido si hay error. Se apaga con partida terminada o sin acción pendiente. Si esta revisión de placa tiene polaridad distinta, cambia LED_ACTIVE_LOW. No necesita cable extra.
5. Sin coronación pendiente, desde la pantalla principal gira hacia atrás un clic (página 0→3) para entrar al menú. Gira a las acciones al final, pulsa para abrir confirmación, gira de CANCELAR a EJECUTAR y pulsa. El menú se invalida si cambia la partida. En local se rinde el lado al turno; contra Stockfish se rinde el color elegido por el jugador. Las partidas online se resuelven desde su servidor.

## Voz y TinyML
Lee [la guía completa](edge_voice/README.md). El grabador permite elegir dos voces con más ejemplos (548 reales; 184 piloto), una sola voz o el plan compacto anterior (384 reales; 132 piloto); los originales de PC pueden importarse sin borrarlos ni duplicarlos. El Sense tiene diagnóstico PDM por USB y una prueba BLE MCVoice que funciona sin encabezado de modelo. Tras entrenar, realiza inferencia en la placa y envía solo etiqueta/confianza/métricas por BLE; el grabador WAV sigue utilizando USB. El modelo todavía no está entrenado con voces reales. No se han inventado resultados. Dataset y modelo entrenado permanecen locales, no se suben al repo público.
## Pruebas
```powershell
cd server
.\.venv\Scripts\python.exe -m unittest discover -s ..\tests
cd ..\web
npm.cmd run build
node ..\tests\test_analysis_math.mjs
# Con las dependencias de voz instaladas:
cd ..\server
.\.venv\Scripts\python.exe -m unittest discover -s ..\tests_edge
```
Pruebas simuladas de partida Azure completa y promociones incluidas. Verificación física y autenticación real desde el PC todavía necesarias. No se ha modificado la infraestructura Azure. Análisis en línea desactivado durante partidas remotas.

## Entrada híbrida: visión + voz TinyML (sin sexto terminal)

Usa los mismos cinco procesos indicados arriba. Enciende el nRF52840 Sense ya entrenado con `voice_tinyml` (por USB de alimentación o powerbank); para la captura guiada de 4 s, carga el sketch actualizado conservando el `voice_model.h` local. El firmware anterior de 1,5 s sigue funcionando como respaldo, sin ACK de inicio. Cierra **voice_ble_console.py**, el monitor serie y cualquier otro cliente conectado a MCVoice. El servidor `menu_app:create_app` busca MCVoice, comprueba PDM y modelo, y se reconecta si se pierde BLE. Si hay varios micrófonos, fija la dirección en Ajustes o `.env` (`VISION_VOICE_BLE_ADDRESS`); reinicia el servidor. No hay envío de audio: se transmiten únicamente etiqueta, confianza y diagnóstico.

- **Automático** (predeterminado): el encoder confirma una jugada visual estable; si no existe candidata y la cámara acredita la posición oficial completa durante 2 s con imágenes distintas, inicia dictado. Si falta cámara, hay dudas, un turno rival o un envío pendiente, no inicia voz. Sin micrófono, la visión normal sigue funcionando.
- **Solo visión**: se desactiva el dictado y se libera el enlace BLE del micrófono.
- **Voz a petición**: inicia desde el botón web Dictar jugada; el encoder no inicia dictado accidentalmente. Los cuatro modos se cambian durante la ejecución desde Entrada de jugadas. La selección vuelve a `VISION_INPUT_MODE` (auto/vision/assisted/fallback) al reiniciar.
- **Respaldo · voz sin visión**: se activa explícitamente si la cámara no es fiable. No se concede validez visual a esta entrada; se exige verificar personalmente la propuesta y decir una palabra CONFIRMAR independiente del dictado. Consulta el flujo específico debajo.
- En los tres modos normales, con tablero sincronizado y turno propio, pulsa encoder (auto) o Dictar jugada. No muevas piezas. En cada solicitud espera HABLA AHORA y di una palabra: `alfa, bravo, charlie, delta, eco, foxtrot, golf, hotel` y `uno ... ocho`. Para e2e4: eco / dos / eco / cuatro. Se reconoce cada palabra por separado; clase desconocida o coordenada sin jugada legal se repite, no se inventa una jugada. El firmware conserva su umbral de entrenamiento; el servidor además exige confianza >= 0.8. Tras cuatro palabras aparece la propuesta.
- Pulsa para **autorizar** (no registrar) o gira para cancelar. Si hay promoción, gira para elegir dama/torre/alfil/caballo; también se elige o cancela en web. Coloca físicamente las piezas (incluida captura, enroque, promoción, etc.). El robot no ejecuta tus jugadas locales. Cuando la cámara demuestra exactamente esa posición y la propuesta legal durante 2 s, pulsa encoder otra vez, o Confirmar jugada en web. Solo entonces el árbitro original registra y publica la jugada.
- La voz no interviene en las jugadas que ejecuta la impresora real armada: se registran al terminar correctamente. Si se reproducen a mano, los modos normales las registran tras verificación exacta y estable de las 64 casillas. Si mueves otra pieza después de autorizar, no se acepta; recoloca y repite. Si transcurren 120 s después de autorizar, cancela explícitamente y vuelve a sincronizar. El encoder gira para cancelar durante dictado/validación (en selección de promoción, girar elige; cancelar desde web). Durante escucha un nuevo giro cancela y los resultados BLE atrasados se descartan.
- Prueba primero local. Comprueba en pantalla las fases VOZ / DICTADO, PROPUESTA DE VOZ, VALIDACION FISICA. Si la cámara tiene una casilla incierta (?), corrige luz, encuadre y manos; la voz en modo normal exige las 64 lecturas completas para evitar confirmar dos estados distintos. La cámara no es infalible; verifica la propuesta y posición antes de confirmar.

### Cuando la cámara falla: respaldo por voz

1. Activa **Entrada de jugadas → Respaldo · voz sin visión** y acepta el aviso. No se cambia automáticamente por un fallo de cámara. No se necesita cámara activa ni resincronización para empezar a dictar. Los otros modos conservan sus requisitos de visión.
2. En tu turno, pulsa el encoder o Dictar jugada. Dicta las cuatro coordenadas por separado (por ejemplo, eco / dos / eco / cuatro), esperando HABLA AHORA. Comprueba la propuesta legal antes de confirmarla. Si hay promoción, elige la pieza por encoder/web y autoriza.
3. Reproduce la propuesta en el tablero físico, si corresponde. En una captura nueva e independiente, di **confirmar** solo si es correcta. Si no, di cancelar o corrige la coordenada. El botón normal Confirmar jugada no sustituye esa palabra. El respaldo no acciona motores para tus propias jugadas. Se registra la jugada en el árbitro y se señala su origen por voz, sin verificación visual.
4. Si hay una jugada recibida de Stockfish, Lichess, Azure o MQTT directo y la impresora real está armada, no hagas nada: el servidor ejecuta la jugada y la registra al terminar, incluso sin cámara. Si la impresora no puede moverla, reproduce únicamente la jugada oficial mostrada, pulsa para confirmar por voz y di confirmar cuando se solicite. Las reglas de turno, legalidad, envíos pendientes y aceptación del servidor siguen vigentes. El estado digital no se adelanta al historial oficial de Azure/Lichess.
5. Para volver a Automático o Solo visión, corrige el tablero físico según la posición oficial y consigue lectura completa y estable. No se reinicia la partida ni se reescriben jugadas confirmadas. La cámara no confirma movimientos en modo respaldo. En respaldo, la responsabilidad de que la posición inicial y tus movimientos físicos coincidan con el historial recae en el jugador; se utilizan como base del plan de la impresora.

No requiere reentrenar ni volver a cargar el firmware que ya reconoce las palabras de coordenadas, confirmar y cancelar. Se ha probado la integración con partidas simuladas locales, Stockfish (movimiento recibido), Azure y Lichess; falta verificar el hardware y servidores reales.

Pruebas de software (desde `vision_client`):
```powershell
.\server\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Diagnóstico físico, visión y estudio de partidas (actualización)

### Encoder por etapas (no cambies los pines de las PCBs a ciegas)
Con la alimentación desconectada verifica el conexionado del encoder mecánico:
A (CLK) → D8, B (DT) → D9, común de los tres contactos → GND, SW → D10 y el otro terminal del pulsador → GND. Es GPIO de 3,3 V; no inyectes 5 V. El orden real de los tres contactos depende de tu modelo: identifica el común por documentación o continuidad, normalmente es el central. D8/D9/D10 son las etiquetas del XIAO ESP32-C6; la posición física de los agujeros de PCB10 debe corresponder a sus pistas.

1. Apaga los puentes; conecta ESP32 por USB. Arduino IDE: XIAO ESP32C6, USB CDC al arranque habilitado, 115200. Sube `firmware/encoder_usb_test/encoder_usb_test.ino` para examinar los GPIO sin radio. Gira lentamente diez clics a cada lado y pulsa: deben aumentar tanto cambios A como B (y SW solo al pulsar). Si un canal queda fijo, revisa el cable, soldadura, común o continuidad. Si solo un canal falla, intercambia A/B con alimentación desconectada para distinguir el cable/contacto del GPIO.
2. Vuelve a cargar `firmware/encoder_sound_ble/encoder_sound_ble.ino`. En el monitor con fin de línea Nueva línea: `ENC|trace`, gira; observa edgesA/edgesB, invalid, clicks, lost y eventos JSON. Si el número de clics es la mitad, prueba `ENC|2`; si es el doble, `ENC|4`. Sentido contrario: `ENC|reverse`. Tras diez clics reales en cada sentido, exactamente diez eventos por lado, `ENC|save` persiste la calibración; `ENC|quiet` detiene el diagnóstico. USB y BLE son independientes.
3. Cierra el monitor y el puente encoder. En server: `.\.venv\Scripts\python.exe -u encoder_probe.py`. Debe mostrar 10 right, 10 left y 3 press para esa prueba, sin gaps. Esta prueba no usa MQTT ni publica jugadas. Para comprobar simultáneamente el buzzer sin MQTT ni partida, añade `--sound demo --seconds 30` (o `--sound sweep` para probar distintas frecuencias). El envío BLE correcto no demuestra que el buzzer suene: si no se oye, prueba `SOUND|stats`, `SOUND|demo` y `SOUND|sweep` por USB a 115200 y comprueba D3/GND según PCB10. Si funciona, cierra el probe y arranca encoder_ble_bridge.py. En Partida la web muestra el último evento recibido (incluye dirección y página). Si BLE muestra giros pero la web no, revisa MQTT local y el puente; si web muestra giros pero pantalla no cambia, revisa el puente de pantalla y el estado del menú.

### Visión y dictado
La interfaz muestra la calidad de la lectura arriba, antes de confirmar: número de casillas fiables, inciertas, discrepancias y motivo exacto que bloquea voz. Se usa una ventana corta de inferencias distintas con consenso independiente de la posición oficial y se rechaza el encuadre geométrico inválido. El árbitro puede recuperar una única jugada legal a partir de las 64 casillas fiables aunque el PGN provisional se desvíe. Las propias requieren confirmación; las del rival se registran automáticamente cuando coinciden con la esperada. No se inventan casillas a partir de FEN; las casillas movidas deben concordar con la lectura. Si hay discrepancias, no fuerces: retira la mano, recoloca o resincroniza. Cámara fija, cuatro esquinas visibles, luz difusa desde dos lados, sin sombras ni reflejos, buena separación entre piezas. Usa la cámara trasera y resolución efectiva de vídeo alta; prefieren la nitidez y encuadre al zoom digital.

### Nuevo timing de dictado
Con el sketch del Sense actualizado, el comando BLE g arma una captura de 4 s y envía un ACK de inicio con la duración real. Solo entonces aparecen HABLA AHORA en pantalla y web; la web indica el tiempo restante aproximado. Se elige exactamente la ventana continua de 1,5 s de mayor energía mediante una ventana deslizante y un segundo buffer para el mejor segmento, sin almacenar los 4 s completos (memoria casi idéntica a la versión de 3 s). Se conserva el modelo y su normalización. r sigue siendo la captura anterior de 1,5 s. La web debe indicar MCVoice · 4 s; si aparece 3 s tienes un firmware guiado anterior compatible, y legado corresponde a la versión de 1,5 s sin ACK. Hay latencia de transporte/dibujo residual; di una sola palabra inmediatamente después del aviso, evita ruidos fuertes, y espera procesando. No se envía audio ni se modifica el modelo. Corrige una coordenada errónea con el botón Corregir última palabra antes de autorizar.
Para localizar clases difíciles sigue la prueba etiquetada en edge_voice/README.md, no bajes indiscriminadamente el umbral.

### Laboratorio de partidas
Revisar partida abre un espacio independiente: calificación estimada por pérdida de expectativa del motor, índice medio por color, clasificación por jugada, gráfico navegable, salto al siguiente error, tres variantes de Stockfish, comparación de flechas sobre la posición anterior, exploración de variantes sin mover el tablero oficial, rotación del tablero, exportación CSV, y análisis rápido o detallado. El índice es una métrica propia orientativa y depende de la profundidad; no es una precisión o rating oficial externo. No se da asistencia durante partidas remotas en curso. Los resultados son estimaciones, no verdades matemáticas de la posición.


### PCB10: revisión de conectores del encoder
El sketch original encoder_esp32.ino de Magic Chess v0.3 documentaba C17=A/D8, D17=B/D9, E17=SW/D10 y F17=GND. Son coordenadas históricas, no una comprobación física de tu PCB. Si el montaje conserva ese plano, compara con las pistas/prolongaciones soldadas por detrás. El común de rotación y el retorno del pulsador deben llegar a GND. Si SWI1 y SWI2 son los dos contactos aislados del pulsador (verificar con continuidad sin alimentación), uno va a SW/D10 y el otro a GND, sin polaridad. Si son etiquetas de una placa distinta, no asumir su función. No conectar un pin de función desconocida a 5 V ni a 3,3 V; confirmar pinout y continuidad antes.



## Impresora local opcional y verificación automática del rival

El árbitro de Vision conserva el único historial local. Stockfish, Azure
(persona y bot), Lichess y MQTT directo proporcionan una jugada esperada UCI.
Con la impresora real calibrada y armada, el servidor valida la jugada,
planifica, ejecuta una sola orden y la registra tras terminar correctamente.
No necesita voz, encoder ni comprobación posterior de la cámara; no se
republica al rival. En los modos con visión se conserva la comprobación
automática de la posición **antes** de mover los motores. En respaldo sin
visión, se confía en la colocación inicial y en las jugadas locales que el
usuario ya confirmó; no se necesita cámara ni un navegador abierto.
Si no se puede ejecutar mecánicamente, se pide reproducción manual y se
conserva la verificación visual o la confirmación humana de respaldo.

Por defecto `VISION_PRINTER_MODE=off`: reproduce físicamente la jugada rival
de forma manual y espera la confirmación automática. No abrir el puerto ni
ejecutar homing. Esta función no requiere recompilar la pantalla ni la voz.

### Simulación reproducible (sin impresora ni G-code real)
Desde `vision_client/server`, edita el .env local sin subirlo:

```
VISION_PRINTER_MODE=dry-run
VISION_PRINTER_PROFILE=printer_profile.dry_run.json
```

El perfil incluido es **sintético y no corresponde a una Genius**. Arranca como
siempre. En partida local vacía y sin trabajo pendiente, pulsa Armar/homing
(simulado). Inicia una partida contra Stockfish; mueve y confirma tu jugada,
deja la cámara ver la posición previa exacta. Se genera una orden única, se
simula su ejecución y se espera una observación nueva de la posición posterior.
Mueve tú la pieza rival en este modo. Comprueba historial y estado de impresora.

### Con impresora real: pendiente de calibración y prueba física
No reutilices límites, park, offsets ni geometría Sidewinder X2. El perfil
local debe ser una copia aparte, con todos los valores **medidos en vuestra
Artillery Genius y montaje real**: límites seguros XY/Z, tamaño de casilla,
origen físico, orientación fija del tablero (no el color de la partida),
offset herramienta, desplazamiento lateral de horquilla, altura de agarre,
altura libre por encima de todas las piezas, velocidades, zona de estacionamiento
libre, puerto y baudrate probados. `serial_calibrated` solo se cambia a true
cuando se ha probado todo físicamente. El modo serial admite la horquilla
pasiva; no conecta salidas de calentadores ni automatiza otros efectores.
Con `allow_offboard=false` las capturas se reproducen manualmente; activarlo
solo con cementerio calibrado, reservado para el robot, dentro de alcance
y sin colisiones. Las coronaciones se reproducen manualmente. Despeja el
cementerio al iniciar una nueva partida. No presupongas que quepan ambos
cementerios en la Genius.

Con el perfil validado por el operador configurar
`VISION_PRINTER_MODE=serial` y la ruta absoluta de `VISION_PRINTER_PROFILE`.
Usa únicamente el servidor Vision conectado al USB; cierra el antiguo
`server_python.main`, OctoPrint u otro programa que controle ese puerto.
Nunca se arma automáticamente: con cama vacía y zona segura, en modo local
sin jugadas pulsa Armar/homing. Coloca el tablero solo una vez termine.
No introduzcas manos u objetos en el área de movimiento; mantén parada física
accesible. Inicia la partida y sincroniza la cámara.

El puente reutiliza `server_python/path_planner.py` y el transporte serie y
transferencias de `server_python/printer_driver.py`. No arranca otra GameSession.
Comprueba todos los waypoints (incluida la aproximación lateral) con el perfil
antes de ordenar nada. Captura antes de traslado, enroque en dos transferencias.
Se guarda la operación antes de dispararla; una tarea serie por vez; M400
espera la finalización mecánica, pero no demuestra que la pinza llegara a
mover la pieza. Por decisión de diseño, con impresora real armada el final
correcto de la tarea serie registra el movimiento automáticamente, sin
comprobación visual posterior. Si una pieza se cae o queda mal colocada,
detén el juego, inspecciona el tablero y recoloca antes de continuar.
En simulación sí se exige evidencia visual nueva para registrar la jugada.
Si el perfil no permite una maniobra,
no mueve nada y pide reproducción manual. La simulación y las pruebas de
software no certifican holguras, pinza, finales de carrera ni calibración.
Ante fallo o reinicio no se reenvía una orden física; detén e inspecciona,
usa Recuperar tras inspección para desarmar, y resincroniza manualmente.
No es una parada de emergencia por software; utiliza la parada física.

## Mis partidas

En el cliente de visión, conecta con el servidor y abre **Mis partidas** junto a
**Revisar partida**. Desde la primera media jugada confirmada se archiva cada
sesión local, de motor, Azure, MQTT directo o Lichess. Una cámara dudosa, una
respuesta esperada y una propuesta de voz no se guardan como jugadas. Al
reiniciar se recupera también el estado JSON anterior disponible. Las partidas
que ya se sobrescribieron antes de instalar esta versión solo pueden recuperarse
si conservas una copia o un PGN.

- Cada sesión física conserva su propio identificador, aun si repites la misma
  apertura. Los fragmentos interrumpidos aparecen como «Sin resultado».
- **Revisar** reconstruye el historial sin modificar la partida activa. Puedes
  navegar sin motor. Con Stockfish, utiliza «Analizar partida», las variantes,
  la comparación y el CSV. El motor queda bloqueado durante una partida online
  activa y en copias remotas sin resultado. Las valoraciones se calculan bajo
  demanda y el índice de acierto es una estimación propia.
- **PGN** descarga la línea principal. **Importar PGN** acepta ajedrez estándar
  en UTF-8, hasta 2 MB y 500 partidas por archivo. Conserva la posición inicial,
  jugadores, fecha, evento, resultado y jugadas. Omite variantes y anotaciones.
- **Sincronizar Lichess** consulta con HTTPS las partidas públicas finalizadas
  de VISION_LICHESS_USER sin transmitir el token. Obtiene lotes de 50 en orden
  reciente y «Traer anteriores» continúa el historial. Solo se importan partidas
  estándar con jugadas. Se deduplican por ID de Lichess y se prioriza la copia
  física. Para otros servicios, importa su exportación PGN.
- Los datos son locales al servidor y compartidos por quienes tengan su token.
  Con el servidor parado copia tanto el archivo VISION_STATE como su archivo
  hermano con extensión .archive.sqlite3. Por defecto es vision_state_v03.archive.sqlite3.
  No publiques esas copias. SQLite forma parte de Python.

Para ejecutar las pruebas HTTP del archivo en el entorno de desarrollo, instala
también pytest y httpx. Desde vision_client ejecuta
`python -m pytest -q tests/test_game_archive.py` con server en PYTHONPATH.

### Integración con la impresora Klipper de vuestro compañero

La rama de visión incorpora el planificador y controlador Moonraker de
`feat/nrf52840-serial-hmi` (42022ec6), sin modificar su servidor independiente.
Vision conserva una única partida oficial. No ejecutes simultáneamente
`server_python.main`, `test_horquilla.py` ni otra aplicación que ordene movimientos.

El perfil de movimiento es local e independiente del `.env` del servidor.
No copies el perfil encima de `.env` (ni el de la raíz ni el de Vision).
Conserva una copia de tu `calibracion_pinza.env` anterior fuera de Git
antes de actualizar una rama que aún lo seguía. Git deja de seguir ese
archivo y solo distribuye `calibracion_pinza.env.example`, basado en el
perfil de Joel (acf50f8): el ejemplo no está certificado para mover la máquina.
No sobrescribas una calibración real con el ejemplo.

Desde `vision_client` en Windows, puedes iniciar directamente:
```powershell
.\server\.venv\Scripts\python.exe .\start_magic_chess.py --auto-ble --klipper
```
Añade `--voice-local` si además quieres autorizar jugadas propias dictadas
con la pinza. El lanzador lee el perfil de la raíz, verifica el formato y
la configuración antes de escanear BLE, y jamás modifica un `.env` ni arma
la impresora automáticamente. El aparcado, las alturas y las velocidades
son los del perfil local; para el nuevo ejemplo de Joel, parque (7.7,300,55).
Comprueba físicamente que ese aparcado deja la cámara libre y que toda
maniobra cabe en vuestro montaje.

Alternativamente, para una ruta personalizada:
1. En el PC de visión, edita `vision_client/server/.env` **sin perder sus
   credenciales existentes**. Indica el archivo local con la misma calibración
   `MAGIC_*` que vuestro compañero ha probado realmente (no subas ese archivo):
   ```dotenv
   VISION_PRINTER_MODE=klipper
   VISION_KLIPPER_ENV=C:/Users/User/Documents/Magic-Chess/calibracion_pinza.env
   VISION_PRINTER_VOICE_LOCAL=0
   ```
   La ruta es un ejemplo: usa la ruta real. Se exige `MAGIC_MOTION_CALIBRATED=1`
   como atestación del operador y `MAGIC_MOONRAKER_URL` con la dirección real de
   Moonraker. Se reutilizan las mismas constantes calibradas y overrides
   de ese commit. Este modo admite la horquilla pasiva probada.
2. Dejad Klipper listo con las referencias X/Y/Z establecidas manualmente
   por quien conoce vuestro montaje. **Vision no manda G28 ni hace homing
   automáticamente en modo Klipper.** Comprobad el alcance, el aparcado
   para cámara y el cementerio; mantened una parada física accesible.
3. Inicia Vision normalmente; en una partida local vacía pulsa **Armar /
   verificar XYZ**. El servidor solo consulta Moonraker al armar y no mueve
   el cabezal. Asegúrate de que la posición inicial, el cementerio y las
   reservas coinciden con la realidad. Selecciona después Stockfish, Azure,
   Lichess o MQTT remoto. Tanto Stockfish local como Azure permiten elegir
   si juegas con blancas o negras (Azure también puede asignar color al azar).
   La impresora mueve el color rival, incluido el primer movimiento si
   empiezas con negras. El color elegido no cambia la orientación física
   del tablero: `MAGIC_BOARD_COLOR` corresponde al montaje calibrado.
4. Tu jugada física se valida como antes. El movimiento rival se ejecuta
   sin pulsación ni dictado, con precomprobación visual en los modos con
   cámara; en respaldo se confía en la colocación ya confirmada. Se espera
   M400 y el aparcado para visión antes de registrar la jugada. No introduce
   una confirmación visual posterior falsa. La cámara debe ver la posición
   oficial correcta antes del siguiente movimiento en modos con visión.
5. Opcional: `VISION_PRINTER_VOICE_LOCAL=1` hace que una jugada propia
   dictada se mueva con la horquilla al autorizarla (modo asistido), o al
   decir CONFIRMAR (respaldo). Solo se registra/envía tras finalizar la
   tarea física. Una jugada hecha a mano no se repite con la impresora.
6. Para cada nueva partida vacía el cementerio y repón las reservas
   (si la promoción automática está activada); no dejes capturas manuales
   en los huecos reservados por el robot. El inventario se guarda junto al
   estado de Vision. Si se agotan las reservas, una maniobra está fuera
   de los límites o no hay ruta válida, se indica reproducción manual
   antes de enviar G-code. No se inventan alturas o trayectorias alternativas.

Klipper se comprueba antes de cada transferencia, y el plan completo,
incluidas aproximaciones, retirada lateral y aparcado, se valida previamente
sin tráfico al controlador. Si se pierde la conexión o las referencias XYZ
durante una orden, no se reenvía ni se registra como completada; inspecciona,
desarma/recupera y resincroniza. M400 no prueba que una pieza permanezca en la
pinza. Las dimensiones y holguras reales siguen siendo responsabilidad de la
calibración física ya probada. No cambies los límites para evitar un rechazo
sin que el operador pruebe antes la maniobra correspondiente.

La calibración distingue **centro de A1** de **origen exterior**.
Con la orientación blanca fija y los pasos originales de Joel
(`MAGIC_CELL_SIZE_X_MM=27.428571`, `MAGIC_CELL_SIZE_Y_MM=26.857143`),
un centro A1 medido en X=7.70, Y=15.00 corresponde a los orígenes
X=-6.014286, Y=1.571429; H8 quedaría en X=199.70, Y=203.00.
Verifica físicamente ambos centros y pasos antes de usar estos valores.
No escribas el centro directamente en `MAGIC_BOARD_ORIGIN_X_MM` /
`MAGIC_BOARD_ORIGIN_Y_MM`: desplazaría todas las casillas medio paso.
Las alturas de A1 y H8 se expresan como `MAGIC_Z_GRAB_HEIGHT`
y `MAGIC_BOARD_Z_DELTA_RANK8_MM` (por ejemplo 15 y -4 para 15 y 11
mm respectivamente). El cementerio usa `MAGIC_GRAVEYARD_Z_MM`.
Estos ejemplos no sustituyen la calibración real.

Con la geometría predeterminada del commit del compañero, la aproximación
de 27.5 mm desde la primera fila física (centro Y=15 mm) puede salir del
rango permitido. El plan completo se rechaza; no se cambia el sentido ni se
acorta el recorrido automáticamente. Usad vuestra calibración real probada
para esa fila; si no está validada, reproducid esa jugada a mano. Después de
una partida con capturas o reservas usadas, al reiniciar Vision desarma el
robot: volved al modo local vacío, despejad el cementerio y rearmad para
una nueva partida automática.
