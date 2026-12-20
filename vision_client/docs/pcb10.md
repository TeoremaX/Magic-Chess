# PCB10 — XIAO ESP32-C6, encoder y buzzer

Reconstrucción del plano de montaje de Teo del 8 de diciembre de 2026.
Es el diseño original, no una inspección eléctrica de la placa soldada.
PCB perforada: 15 columnas A–O, 21 filas. Vista frontal con USB hacia la
izquierda. Los agujeros se identifican siempre por sus coordenadas frontales.

## Vista frontal (posiciones de componentes)

```text
        A    B    C    D    E    F    G    H    I    J    K    L    M    N    O
 1      .    .    .    .    .    .    .    .    .    .    .    .    .    .    .
 2      .    .   D0   D1   D2  3V3  GND   D4   D5  GND   D6   D7    .    .    .
 3      .    .    .    .    .    .    .    .    .    .    .    .    .    .    .
 4      .    .    .    .    .    .    .    .    .    .    .    .   R1    .  GND
 5      .    .    .    .    .    .    .    .    .    .    .    .    .    .  GND
 6      .    .    .    .    .    .    .    .    .    .    .    .    .    .  GND
 7      .    .    .    .    .    .    .    .    .    .    .    .    .    .  GND
 8      .    .   D0   D1   D2   D3   D4   D5   D6    .    .    .   R1    .  GND
 9      .    .    .    .    .    .    .    .    .    .    .    .    .    .  GND
10      .    .    .    .    .    .    .    .    .    .    .    .   R2    .  GND
11      .    .    .    .    .    .    .    .    .    .    .    .    .    .  GND
12      .    .    .    .    .    .    .    .    .    .    .    .    .    .  GND
13      .    .    .    .    .    .    .    .    .    .    .    .    .    .  GND
14      .    . VBUS  GND  3V3  D10   D9   D8   D7    .    .    .   R2    .  GND
15      .    .    .    .    .    .    .    .    .    .    .    .    .    .  GND
16      .    .    .    .    .    .    .    .    .    .    .    .   R3    .  GND
17      .    .    A    B  SW1  GND  BUZ  GND   NC  3V3  GND   NC    .    C  GND
18      .    .    .    .    .    .    .    .    .    .    .    .    .    C  GND
19      .    .    .    .    .    .    .    .    .    .    .    .    .    .  GND
20      .    .    .    .    .    .    .    .    .    .    .    .   R3    .  GND
21      .    .    .    .    .    .    .    .    .    .    .    .    .    .    .
```

La tabla de coordenadas es la referencia precisa:

| Elemento | Agujeros | Función |
|---|---|---|
| XIAO fila superior | C8–I8 | D0, D1, D2, D3, D4, D5, D6 |
| XIAO fila inferior | C14–I14 | VBUS, GND, 3V3, D10, D9, D8, D7 |
| J2 | C2–E2 | D0, D1, D2 |
| J3 | F2–I2 | 3V3, GND, D4, D5 |
| J4 | J2–L2 | GND, D6, D7 |
| J5 encoder | C17–F17 | A (D8), B (D9), SWI1 (D10), GND |
| J6 buzzer | G17–I17 | D3, GND, sin conexión |
| J7 | J17–L17 | 3V3, GND, sin conexión |
| R1 | M4–M8 | 10 kΩ |
| R2 | M10–M14 | 10 kΩ |
| R3 | M16–M20 | 10 kΩ |
| C | N17–N18 | 100 nF |
| Barra GND | O4–O20 | todos esos agujeros unidos |

## Cara trasera

Al voltear la placa como una página (eje vertical), las columnas se ven
O N M L K J I H G F E D C B A; las filas no cambian.
Cada par siguiente representa un puente eléctrico, no una unión de todos
los agujeros intermedios. En una PCB perforada no conectada por pistas, las
uniones deben hacerse con conductor apropiado, aislando los cruces.

```text
O4--O5--...--O20       barra común de masa
C2--C8   D2--D8   E2--E8
F2--E14  G2--O4   H2--G8   I2--H8
J2--O5   K2--I8   L2--I14
C17--H14  D17--G14  E17--F14  F17--O15
G17--F8   H17--O16
J17--E14  K17--O17  D14--O12
M4--C17   M8--J17
M10--D17  M14--J17
M16--E17  M20--J17
N17--J17  N18--K17
```

C14 (VBUS) no tiene puente en este plano. No inyectar 5 V en entradas ni
unir 5 V y 3V3. Alimentación del XIAO por USB en esta configuración.

## Encoder mecánico sin módulo

| Contacto | PCB10 | XIAO |
|---|---|---|
| A | C17 | D8 (H14) |
| B | D17 | D9 (G14) |
| Común de rotación | F17 | GND |
| SWI1 | E17 | D10 (F14) |
| SWI2 | O19 libre, u otro GND verificado | GND |

Los dos contactos de masa (común del giro y segundo contacto del pulsador)
deben compartir masa. Si el fabricante no etiqueta los contactos, verifica
el común con continuidad antes de conectar, incluyendo los dos terminales
del pulsador (continuidad solo cuando se pulsa). Con alimentación y USB
desconectados, verifica también continuidad F17/O19/D14 y que la barra GND no
esté cortocircuitada con 3V3. Si el montaje real difiere del plano, no sueldes
en una coordenada sin comprobarla primero.

El firmware actual confirma A=D8, B=D9, SW=D10 y buzzer=D3. Véase la sección
Encoder y LED del README para comprobar el giro por USB y después por BLE.
