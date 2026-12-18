# Magic Chess — cliente de visión, BLE y juego online
Integración del cliente de Teo con Magic-Chess Cloud v2.4.0, verificado contra el contrato de `feat/nrf52840-serial-hmi` en d8fe0c8. El resto del repositorio (servidor central, CAD, sensores, actuadores y HMI de Joel) no se modifica. Los dos clientes son alternativas: no arrancar `api_tablero.py` para el mismo `board_01` mientras este cliente está en una partida.

## Requisitos
Windows, Python 3.11/3.12, Node.js, Mosquitto local, Stockfish externo opcional, cámara, ESP32-C6 con firmware encoder_sound_ble y nRF52840 con display_menu_ble (firmwares incluidos como referencia; si ya funcionan, no volver a flashear). Los sensores Hall y motores no se accionan desde este cliente. Voz/TinyML se mantiene fuera de esta integración.

## Instalación segura
Desde esta carpeta (`vision_client`):
```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
notepad .\server\.env
```
El script conserva el proyecto anterior, copia su .env local solamente si no existe uno nuevo, recupera el modelo local y prepara LiteRT con la versión instalada de npm, no con descargas CDN. No copia estado de partidas ni otros prototipos. Si la ruta anterior es distinta, añade `-OldProject "C:\ruta"`. Comprueba que `web/public/models/chesscam.tflite` existe (~22 MB) y que la ruta de Stockfish apunta al ejecutable real. El certificado CA público se incluye. Confirma su huella SHA256 con el administrador de Azure:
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
HTTPS y MQTT usan direcciones distintas: TLS MQTT verifica CA e IP; HTTPS usa certificado público para magicchess-joel.duckdns.org. La prueba MQTT es de lectura (CONNACK/SUBACK), no publica jugadas.

## Cinco terminales PowerShell
Cada comando desde la carpeta indicada. Si ya hay otro broker local escuchando en 1883, no lances dos. Tampoco abras dos servidores, ni dos puentes del mismo BLE.
1. Raíz vision_client: `& 'C:\Program Files\mosquitto\mosquitto.exe' -c "$PWD\deploy\mosquitto-local.conf" -v`
2. server: `.\.venv\Scripts\python.exe -m uvicorn menu_app:create_app --factory --host 127.0.0.1 --port 8001`
3. server: `.\.venv\Scripts\python.exe -u encoder_ble_bridge.py`
4. server: `.\.venv\Scripts\python.exe -u display_menu_ble_bridge.py`
5. web: `npm.cmd run dev`

Abre http://localhost:5173, introduce VISION_TOKEN, pulsa Conectar. Ajustes permite configurar Azure, Lichess, nombre y direcciones BLE opcionales. Los secretos son de escritura únicamente; reinicia Uvicorn y puentes después de guardar. WiFi: Windows, no desde BLE. Deja en detección automática si funciona.

## Azure
Selecciona Magic Chess · Azure, elige bot de Azure (prueba inicial recomendada) o humano, elige nivel/color si bot, nueva partida con posición física inicial. La cola asigna ID, color y rival automáticamente. En humano, ambos tableros entran en cola con IDs/credenciales diferentes y el servidor asigna colores; no es una invitación privada. Espera asignación; abre cámara e inicia/resincroniza. El tiempo es informativo, no un reloj competitivo fiable. Cuando toca tu color, mueve y confirma. El cliente publica UCI + atomic_actions + game_context (ply global en topic); ignora propio eco MQTT y espera historial HTTPS oficial. Cuando llega rival, reproduce física y confirma, sin republicar. Si hay pendiente incierto, no reintentar a ciegas: revisa estado Azure. Cancelar cola, rendirse y solicitar/responder tablas están disponibles desde la web. No se puede abandonar un juego en curso por el menú físico.
Si hay una partida activa de board_01 creada desde otro cliente, no la adoptes si hay historial incompatible; finalízala desde el cliente original. No usar simultáneamente dos clientes del mismo tablero. En fallo de recuperación, compara historial Azure y posición física antes de volver a inicializar.
## Lichess
Token personal con permiso board:play, no bot:play. Crea/acepta partida estándar amistosa desde posición inicial (recomendado 30+0, empieza sin jugar todavía). Modo Lichess > Buscar mis partidas > elegir ID/color > Nueva partida. Si no aparece, ID público de 8 caracteres y color manual. Espera stream conectado. Mueve/confirmar y reproduce rival. No crea desafíos ni controla reloj/abandono/tablas de Lichess; esos controles siguen en Lichess. No usar análisis Stockfish durante partida online; el backend lo bloquea. Revisión disponible tras terminar. Consulta https://lichess.org/page/eboards.
## Coronación
Cuando peón llega a última fila (o captura en ella), la lectura completa activa el selector. Elige dama, torre, alfil o caballo, por web o girando encoder; si pulsas sin haber elegido, selecciona dama. Coloca físicamente exactamente la pieza seleccionada. No se confirma mientras la lectura sea incierta o el modelo detecte otra pieza. Tras estabilidad pulsa encoder. Para una coronación rival, el tipo viene fijado por UCI. La detección real en cámara debe validarse con las piezas del usuario.
## Pruebas
```powershell
cd server
.\.venv\Scripts\python.exe -m unittest discover -s ..\tests
cd ..\web
npm.cmd run build
node ..\tests\test_analysis_math.mjs
```
Pruebas simuladas de partida Azure completa y promociones incluidas. Verificación física y autenticación real desde el PC todavía necesarias. No se ha modificado la infraestructura Azure. Análisis en línea desactivado durante partidas remotas.
