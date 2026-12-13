// cad/caja_piezas.scad — Estuche 8x4 (32 piezas) con tapa deslizante
cols = 8;
rows = 4;
celda = 21.5;      // Holgura cómoda para base de 19.0 mm
alto_int = 56.5;   // Holgura sobre el Rey de 53.8 mm
tabique = 1.4;
pared = 2.4;
base = 2.0;

ancho = cols * celda + (cols - 1) * tabique + 2 * pared;
fondo = rows * celda + (rows - 1) * tabique + 2 * pared;
alto  = base + alto_int + 3.2;

module caja_piezas() {
    difference() {
        cube([ancho, fondo, alto]);

        // 32 compartimentos individuales
        for (c = [0 : cols - 1]) {
            for (r = [0 : rows - 1]) {
                x = pared + c * (celda + tabique);
                y = pared + r * (celda + tabique);
                translate([x, y, base])
                    cube([celda, celda, alto_int + 4.0]);
            }
        }

        // Ranura superior en cola de milano para tapa deslizante
        translate([pared - 1.0, -0.1, base + alto_int + 0.6])
            cube([ancho - 2*pared + 2.0, fondo + 0.2, 2.1]);
    }
}

module tapa_piezas() {
    translate([0, fondo + 10.0, 0])
        cube([ancho - 2*pared + 1.4, fondo - 1.0, 1.8]);
}

caja_piezas();
tapa_piezas();