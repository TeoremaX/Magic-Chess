// cad/caja_hmi.scad — Consola HMI modular (1 o 2 pantallas GC9A01A + EC11 + XIAO nRF52840)
num_pantallas = 2;     // Cambia a 1 o 2 según las pantallas que montes
angulo_cara   = 35;    // Inclinación de lectura (imprime boca abajo sin soportes)

diam_activo   = 34.4;  // Ventana frontal para GC9A01A 1.28"
diam_pcb      = 40.4;  // Rebaje interior para el módulo circular (Seeed / Waveshare)
sep_pantallas = 52.0;  // Distancia entre centros de pantallas
pared         = 2.6;
alto_caja     = 34.0;
fondo_caja    = 62.0;

ancho_total = (num_pantallas == 1) ? 92.0 : 92.0 + sep_pantallas;

module caja_hmi() {
    difference() {
        // Cuerpo principal biselado
        hull() {
            cube([ancho_total, fondo_caja, 4.0]);
            translate([0, 6.0, alto_caja - 4.0])
                cube([ancho_total, fondo_caja - 12.0, 4.0]);
        }

        // Vaciado interior
        translate([pared, pared, pared])
            cube([ancho_total - 2*pared, fondo_caja - 2*pared, alto_caja]);

        // Huecos para 1 o 2 pantallas circulares GC9A01A
        for (i = [0 : num_pantallas - 1]) {
            cx = 28.0 + i * sep_pantallas;
            cy = fondo_caja / 2;
            // Ventana frontal visible
            translate([cx, cy, -0.1])
                cylinder(h = pared + 0.2, d = diam_activo, $fn = 64);
            // Rebaje trasero para encajar el PCB
            translate([cx, cy, 1.4])
                cylinder(h = pared, d = diam_pcb, $fn = 64);
        }

        // Taladro para Encoder Rotatorio EC11 (eje 7 mm + muesca antigiro)
        ex = ancho_total - 22.0;
        ey = fondo_caja / 2;
        translate([ex, ey, -0.1])
            cylinder(h = pared + 0.2, d = 7.3, $fn = 32);
        translate([ex - 1.2, ey + 5.8, 1.0])
            cube([2.4, 2.0, pared]);

        // Paso trasero cable USB-C (XIAO nRF52840 -> Raspberry Pi)
        translate([ancho_total/2 - 6.0, fondo_caja - pared - 0.1, alto_caja - 12.0])
            cube([12.0, pared + 0.2, 6.5]);
    }
}

module tapa_trasera_hmi() {
    translate([0, fondo_caja + 12.0, 0]) {
        cube([ancho_total - 2*pared - 0.5, fondo_caja - 2*pared - 0.5, 2.2]);
        translate([4.0, 4.0, 2.2])
            cube([ancho_total - 2*pared - 8.5, fondo_caja - 2*pared - 8.5, 2.5]);
    }
}

caja_hmi();
tapa_trasera_hmi();