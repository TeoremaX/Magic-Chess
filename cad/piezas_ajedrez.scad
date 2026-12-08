// ============================================================
// MAGIC CHESS - SET COMPLETO + PINZA DEFINITIVA M3 (14 mm / H=115 mm / V=152 mm)
// Tablero: 290x290 mm | Casillas: 25 mm | Imanes: 5x2 mm
// Cuello común: 8x8 mm en Z = 30.0..35.5 mm | Recorrido Y: 7.0 mm
// ============================================================

pieza = "horquilla_test"; // Opciones: "horquilla_test", "tanda_blancas_1", "tanda_blancas_2",
                          //           "tanda_negras_1", "tanda_negras_2", "set_completo",
                          //           "horquilla", "peon", "torre", "caballo", "alfil", "dama", "rey"
$fn = 64;

// Cotas mecánicas comunes (INTACTAS en las 6 piezas)
iman_diam   = 5.25; // Para imán neodimio 5x2 mm
iman_prof   = 2.2;
cuello_lado = 8.0;
cuello_z0   = 30.0;
cuello_z1   = 35.5; // Plano exacto donde apoya la horquilla

// --- Base común con alojamiento para imán 5x2 mm ---
module base_comun(d_base = 18.0) {
    difference() {
        union() {
            cylinder(h = 0.8, d1 = d_base - 0.8, d2 = d_base);
            translate([0, 0, 0.8])
                cylinder(h = 2.8, d = d_base);
            translate([0, 0, 3.6])
                cylinder(h = 1.4, d1 = d_base, d2 = d_base - 2.6);
        }
        translate([0, 0, -0.1])
            cylinder(h = iman_prof + 0.1, d = iman_diam);
    }
}

// --- Cuello de agarre idéntico en las 6 piezas (Z = 30.0..35.5 mm) ---
module cuello_natural() {
    translate([0, 0, cuello_z0 - 0.3])
        intersection() {
            translate([-cuello_lado/2, -cuello_lado/2, 0])
                cube([cuello_lado, cuello_lado, (cuello_z1 - cuello_z0) + 0.4]);
            cylinder(h = (cuello_z1 - cuello_z0) + 0.4, d = cuello_lado * 1.18);
        }
}

// --- 1. PEÓN (44.5 mm) ---
module peon() {
    base_comun(16.2);
    translate([0, 0, 5.0])  cylinder(h = 15.0, d1 = 13.6, d2 = 8.4);
    translate([0, 0, 20.0]) cylinder(h = 7.5,  d1 = 8.4,  d2 = 7.4);
    translate([0, 0, 27.5]) cylinder(h = 1.2,  d1 = 7.6,  d2 = 11.4);
    translate([0, 0, 28.7]) cylinder(h = 1.3,  d1 = 11.4, d2 = 8.2);
    cuello_natural();
    hull() {
        translate([0, 0, cuello_z1]) cylinder(h = 0.2, d = 8.2);
        translate([0, 0, 37.8])      cylinder(h = 0.4, d = 13.2);
    }
    translate([0, 0, 38.2]) sphere(d = 13.4);
}

// --- 2. TORRE (49.0 mm) ---
module torre() {
    base_comun(18.2);
    translate([0, 0, 5.0])  cylinder(h = 22.5, d1 = 15.2, d2 = 12.4);
    translate([0, 0, 27.5]) cylinder(h = 1.3,  d1 = 12.4, d2 = 14.4);
    translate([0, 0, 28.8]) cylinder(h = 1.2,  d1 = 14.4, d2 = 8.6);
    cuello_natural();

    hull() {
        translate([0, 0, cuello_z1]) cylinder(h = 0.2, d = 8.4);
        translate([0, 0, 38.3])      cylinder(h = 0.5, d = 15.2);
    }
    difference() {
        translate([0, 0, 38.8]) cylinder(h = 10.2, d = 15.2);
        translate([0, 0, 44.5]) cylinder(h = 4.8,  d = 9.8);
        for (ang = [0, 90]) {
            rotate([0, 0, ang])
                translate([-8.5, -1.9, 45.2])
                cube([17.0, 3.8, 4.2]);
        }
    }
}

// --- 3. CABALLO (53.0 mm) ---
module caballo() {
    base_comun(18.2);
    translate([0, 0, 5.0])  cylinder(h = 22.5, d1 = 15.2, d2 = 11.6);
    translate([0, 0, 27.5]) cylinder(h = 1.3,  d1 = 11.6, d2 = 13.8);
    translate([0, 0, 28.8]) cylinder(h = 1.2,  d1 = 13.8, d2 = 8.6);
    cuello_natural();

    hull() {
        translate([0, 0, cuello_z1]) cylinder(h = 0.2, d = 8.4);
        translate([0, 0, 38.0]) scale([0.92, 1.08, 1.0]) cylinder(h = 0.6, d = 14.4);
    }
    hull() {
        translate([0, 0.4, 38.4]) scale([0.86, 1.12, 1.0]) cylinder(h = 0.6, d = 13.6);
        translate([0, 2.6, 47.8]) scale([0.74, 1.0, 1.0])  sphere(d = 9.4);
    }
    hull() {
        translate([0, 2.2, 47.4])  scale([0.74, 1.0, 1.0])  sphere(d = 9.2);
        translate([0, -5.8, 43.2]) scale([0.72, 0.92, 0.88]) sphere(d = 6.2);
    }
    for (sx = [-1.9, 1.9]) {
        hull() {
            translate([sx, 2.8, 49.0]) sphere(d = 2.6);
            translate([sx, 3.2, 53.0]) sphere(d = 1.2);
        }
    }
}

// --- 4. ALFIL (53.5 mm) ---
module alfil() {
    base_comun(17.8);
    translate([0, 0, 5.0])  cylinder(h = 22.0, d1 = 14.8, d2 = 8.4);
    translate([0, 0, 27.0]) cylinder(h = 1.1,  d = 12.4);
    translate([0, 0, 28.4]) cylinder(h = 1.1,  d = 11.0);
    translate([0, 0, 29.5]) cylinder(h = 0.5,  d1 = 11.0, d2 = 8.2);
    cuello_natural();

    difference() {
        union() {
            hull() {
                translate([0, 0, cuello_z1]) cylinder(h = 0.2, d = 8.2);
                translate([0, 0, 38.4])      cylinder(h = 0.4, d = 13.8);
            }
            hull() {
                translate([0, 0, 38.4]) cylinder(h = 0.4, d = 13.8);
                translate([0, 0, 42.5]) sphere(d = 14.2);
            }
            hull() {
                translate([0, 0, 42.5]) sphere(d = 14.2);
                translate([0, 0, 50.6]) sphere(d = 4.6);
            }
            translate([0, 0, 52.2]) sphere(d = 3.6);
        }
        translate([3.5, 0, 45.2])
            rotate([0, -30, 0])
            cube([7.0, 17.0, 1.5], center = true);
    }
}

// --- 5. DAMA (59.0 mm) ---
module dama() {
    base_comun(18.6);
    translate([0, 0, 5.0])  cylinder(h = 22.5, d1 = 15.8, d2 = 8.6);
    translate([0, 0, 27.5]) cylinder(h = 1.2,  d = 13.2);
    translate([0, 0, 28.9]) cylinder(h = 1.1,  d1 = 11.8, d2 = 8.4);
    cuello_natural();

    hull() {
        translate([0, 0, cuello_z1]) cylinder(h = 0.2, d = 8.4);
        translate([0, 0, 38.8])      cylinder(h = 0.6, d = 15.2);
    }
    difference() {
        translate([0, 0, 39.4]) cylinder(h = 11.2, d1 = 14.4, d2 = 16.4);
        translate([0, 0, 46.5]) cylinder(h = 4.5,  d = 11.0);
        for (ang = [0 : 45 : 135]) {
            rotate([0, 0, ang])
                translate([-9.5, -1.4, 47.0])
                cube([19.0, 2.8, 4.2]);
        }
    }
    translate([0, 0, 49.5]) sphere(d = 10.6);
    translate([0, 0, 55.2]) cylinder(h = 1.6, d1 = 4.5, d2 = 2.4);
    translate([0, 0, 57.5]) sphere(d = 3.8);
}

// --- 6. REY (64.0 mm) ---
module rey() {
    base_comun(19.2);
    translate([0, 0, 5.0])  cylinder(h = 22.5, d1 = 16.6, d2 = 9.6);
    translate([0, 0, 27.5]) cylinder(h = 1.3,  d = 14.0);
    translate([0, 0, 29.0]) cylinder(h = 1.1,  d1 = 12.4, d2 = 8.6);
    cuello_natural();

    hull() {
        translate([0, 0, cuello_z1]) cylinder(h = 0.2, d = 8.4);
        translate([0, 0, 39.0])      cylinder(h = 0.6, d = 16.0);
    }
    translate([0, 0, 39.6]) cylinder(h = 10.2, d1 = 15.4, d2 = 17.0);
    translate([0, 0, 49.8]) cylinder(h = 2.4,  d1 = 16.8, d2 = 12.0);
    translate([0, 0, 52.2]) sphere(d = 10.4);
    translate([-1.5, -1.5, 55.0]) cube([3.0, 3.0, 9.2]);
    translate([-4.4, -1.5, 59.2]) cube([8.8, 3.0, 2.6]);
}

// --- Pinza definitiva M3 (14 mm entre centros, alcance H=115 mm, caída V=152 mm) ---
module horquilla_estatica() {
    ranura_ancho = 9.2;   // 8.0 mm de cuello + 0.6 mm holgura por lado
    ranura_fondo = 10.0;  // Recorrido 7.0 mm + 3.0 mm margen frontal
    pua_ancho    = 3.2;   // Ancho total = 15.6 mm (cabe dentro de casilla 25 mm)
    grosor_z     = 3.6;   // Base rígida de 3.6 mm (entra limpia en el cuello de 5.5 mm)
    ancho_total  = ranura_ancho + 2 * pua_ancho;

    // Centro de la pieza agarrada: (0, 6.0) -> cruce de 4 casillas de 25 mm en (12.5, 18.5)
    col_x        = 12.5;
    col_y        = 18.5;
    col_lado     = 11.0;  // Columna de 11.0x11.0 mm en cruce de 4 casillas
    altura_torre = 152.0; // Tornillos a 144.5 mm sobre horquilla -> boquilla a ~81 mm (libra el Rey)
    brazo_largo  = 115.0; // 101 mm libres delante de la chapa azul: libra PCB, cable y ventilador 5015

    difference() {
        union() {
            // 1. Horquilla en U (centrada en X = 0)
            translate([-ancho_total/2, 0, 0])
                cube([ancho_total, 13.5, grosor_z]);

            // Tope antideslizamiento reforzado (0.65 mm) justo delante del cuello (Y = 1.6 mm)
            for (sx = [-ranura_ancho/2 - pua_ancho/2, ranura_ancho/2 + pua_ancho/2]) {
                translate([sx, 1.6, grosor_z])
                    scale([1, 1, 0.55])
                    rotate([0, 90, 0])
                    cylinder(h = pua_ancho, d = 2.4, center = true, $fn = 24);
            }

            // 2. Puente inferior plano hasta la columna en el cruce de 4 casillas
            hull() {
                translate([-ancho_total/2, 11.0, 0])
                    cube([ancho_total, 2.5, grosor_z]);
                translate([col_x - col_lado/2, col_y - col_lado/2, 0])
                    cube([col_lado, col_lado, grosor_z]);
            }

            // 3. Columna vertical en el cruce de 4 casillas
            translate([col_x - col_lado/2, col_y - col_lado/2, 0])
                cube([col_lado, col_lado, altura_torre]);

            // 4. Brazo superior horizontal largo y grueso (9 mm)
            translate([col_x - 6.5, col_y - col_lado/2, altura_torre - 9.0])
                cube([13.0, brazo_largo, 9.0]);

            // Nervio dorsal de 4 mm encima del brazo (rigidez total sin estorbar por debajo)
            translate([col_x - 3.0, col_y - col_lado/2, altura_torre])
                cube([6.0, brazo_largo - 3.0, 4.0]);

            // Cartelas triangulares de 26 mm en el codo delantero (quedan 75 mm delante de la chapa azul)
            for (sx = [col_x - 6.5, col_x + 6.5 - 3.0]) {
                translate([sx, col_y + col_lado/2, altura_torre - 9.0])
                    rotate([90, 0, 90])
                    linear_extrude(height = 3.0)
                    polygon([[0, 0], [26.0, 0], [0, -26.0]]);
            }

            // 5. Pletina trasera M3 (20.5 x 15 x 3.0 mm, separación 14.0 mm entre centros)
            translate([col_x - 10.25, col_y - col_lado/2 + brazo_largo - 3.0, altura_torre - 15.0])
                cube([20.5, 3.0, 15.0]);
        }

        // Vaciado central de la horquilla
        translate([-ranura_ancho/2, -0.1, -0.1])
            cube([ranura_ancho, ranura_fondo + 0.1, grosor_z + 1.2]);

        // Embudo de entrada en V
        translate([0, 0, -0.1])
            linear_extrude(height = grosor_z + 1.2)
            polygon([
                [-ranura_ancho/2 - 1.4, -0.1],
                [ ranura_ancho/2 + 1.4, -0.1],
                [ ranura_ancho/2,        2.0],
                [-ranura_ancho/2,        2.0]
            ]);

        // Dos correderas horizontales M3 (X = col_x ± 7.0 mm -> 14.0 mm entre centros)
        for (sx = [col_x - 7.0, col_x + 7.0]) {
            hull() {
                translate([sx - 1.2, col_y - col_lado/2 + brazo_largo - 3.6, altura_torre - 7.5])
                    rotate([-90, 0, 0]) cylinder(h = 4.5, d = 3.4);
                translate([sx + 1.2, col_y - col_lado/2 + brazo_largo - 3.6, altura_torre - 7.5])
                    rotate([-90, 0, 0]) cylinder(h = 4.5, d = 3.4);
            }
        }
    }
}

// Pinza tumbada 90° sobre su costado (apoya plana en Z = 0, centrada en cama 300x300)
module horquilla_test() {
    translate([-78.0, -64.0, 22.75]) rotate([0, 90, 0]) horquilla_estatica();
}

// ============================================================
// TANDAS POR COLOR (16 reglamentarias + 2 reinas + 1 torre + 1 caballo)
// ============================================================

// Blancas 1 (13 piezas SIN soportes: 7 peones + 3 torres + 2 alfiles + 1 rey)
module tanda_blancas_1() {
    for (ix = [-1.5, -0.5, 0.5, 1.5]) translate([ix * 38, -57, 0]) peon();
    for (ix = [-1.5, -0.5, 0.5])      translate([ix * 38, -19, 0]) peon();
    translate([ 1.5 * 38, -19, 0]) torre();

    translate([-1.5 * 38,  19, 0]) torre();
    translate([-0.5 * 38,  19, 0]) torre();
    translate([ 0.5 * 38,  19, 0]) alfil();
    translate([ 1.5 * 38,  19, 0]) alfil();

    translate([-0.5 * 38,  57, 0]) rey();
}

// Blancas 2 (6 piezas CON soportes árbol: 3 reinas + 3 caballos)
module tanda_blancas_2() {
    for (ix = [-1, 0, 1]) translate([ix * 40, -22, 0]) dama();
    for (ix = [-1, 0, 1]) translate([ix * 40,  22, 0]) caballo();
}

// Negras 1 (14 piezas SIN soportes: 8 peones + 3 torres + 2 alfiles + 1 rey)
module tanda_negras_1() {
    for (ix = [-1.5, -0.5, 0.5, 1.5]) {
        translate([ix * 38, -57, 0]) peon();
        translate([ix * 38, -19, 0]) peon();
    }
    translate([-1.5 * 38,  19, 0]) torre();
    translate([-0.5 * 38,  19, 0]) torre();
    translate([ 0.5 * 38,  19, 0]) torre();
    translate([ 1.5 * 38,  19, 0]) alfil();

    translate([-0.5 * 38,  57, 0]) alfil();
    translate([ 0.5 * 38,  57, 0]) rey();
}

// Negras 2 (6 piezas CON soportes árbol: 3 reinas + 3 caballos)
module tanda_negras_2() {
    tanda_blancas_2();
}

// --- Selector de vista ---
if      (pieza == "horquilla_test")  horquilla_test();
else if (pieza == "tanda_blancas_1") tanda_blancas_1();
else if (pieza == "tanda_blancas_2") tanda_blancas_2();
else if (pieza == "tanda_negras_1")  tanda_negras_1();
else if (pieza == "tanda_negras_2")  tanda_negras_2();
else if (pieza == "peon")            peon();
else if (pieza == "torre")           torre();
else if (pieza == "caballo")         caballo();
else if (pieza == "alfil")           alfil();
else if (pieza == "dama")            dama();
else if (pieza == "rey")             rey();
else if (pieza == "horquilla")       horquilla_estatica();
else {
    translate([-62.5, 0, 0]) peon();
    translate([-37.5, 0, 0]) torre();
    translate([-12.5, 0, 0]) caballo();
    translate([ 12.5, 0, 0]) alfil();
    translate([ 37.5, 0, 0]) dama();
    translate([ 62.5, 0, 0]) rey();
    translate([  0.0, -34, 0]) horquilla_estatica();
}