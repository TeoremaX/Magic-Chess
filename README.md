# Magic Chess ♟️ — Tablero de Ajedrez Inteligente, Modular y Robotizado

**Magic Chess** es un prototipo de tablero de ajedrez físico inteligente y autónomo diseñado bajo una arquitectura modular distribuida. El sistema combina sensórica magnética de efecto Hall, actuación cartesiana con efector final impreso en 3D, interfaz circular embarcada y un núcleo de reglas en Python capaz de conectar partidas locales, motores de inteligencia artificial y tableros remotos o plataformas online (como Lichess) mediante un contrato estandarizado **MQTT JSON v2.0**.

---

## 1. Objetivos y Visión del Proyecto

El objetivo principal de **Magic Chess** es cerrar la brecha entre el ajedrez físico tradicional y el juego conectado o asistido por IA sin alterar la experiencia táctil de mover piezas reales:

* **Juego híbrido natural:** El usuario mueve sus propias piezas manualmente sobre el tablero físico; el sistema detecta cada jugada en tiempo real y responde moviendo físicamente las piezas del oponente (incluyendo capturas al cementerio).
* **Interoperabilidad independiente del hardware:** Gracias al protocolo **MQTT JSON v2.0**, un tablero Magic Chess puede conectarse tanto a rivales humanos en plataformas online como a otros tableros inteligentes físicos heterogéneos.
* **Modularidad y tolerancia a fallos:** La separación estricta entre control en tiempo real (ESP32), lógica de partida (Raspberry Pi) y cómputo pesado (PC opcional) permite jugar en local sin conexión a Internet ni ordenadores externos.

---

## 2. Arquitectura del Sistema

El sistema se divide en cuatro capas desacopladas que se comunican mediante mensajes estructurados:

```text
+-----------------------------------------------------------------------+
|                       CAPA DE CÓMPUTO EXTERNO (Opcional)              |
|  [ PC Worker (engine_worker / engine_core) ]                          |
|   Búsqueda Alfa-Beta + heurística experimental GRASP (RCL)            |
+-----------------------------------+-----------------------------------+
                                    | MQTT (JSON v2.0)
+-----------------------------------v-----------------------------------+
|                   NÚCLEO DE ORQUESTACIÓN (Raspberry Pi)               |
|  [ server_python ]                                                    |
|   • Estado oficial de la partida (python-chess)                       |
|   • Planificador conservador de trayectorias libres de colisión       |
|   • Adaptadores de red: Lichess API / Tablero remoto / HTTP           |
+-----------------------------------+-----------------------------------+
                                    | MQTT (Comandos físicos internos)
+-----------------------------------v-----------------------------------+
|                CONTROL EN TIEMPO REAL E INTERFAZ (ESP32)              |
|  [ firmware_esp32 ]                                                   |
|   • Escaneo de matriz 8x8 de sensores Hall A3144 (Shift Registers)    |
|   • Control de motores paso a paso (XY) y actuador/servo              |
|   • HMI local: Pantalla circular TFT 240x240 + Encoder rotatorio      |
+-----------------------------------------------------------------------+
