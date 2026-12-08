// ============================================================
// MAGIC CHESS - SET COMPLETO + EXPORTACIÓN POR TANDAS
// Tablero: 290x290 mm | Casillas: 25 mm | Imanes: 5x2 mm
// Cuello común: 8x8 mm en Z = 30.0..35.5 mm | Recorrido Y: 7.0 mm
// ============================================================

pieza = "tanda_1_peones"; // Opciones: "tanda_1_peones", "tanda_2_mayores", "tanda_3_caballos_horquilla",
                          //           "set_completo", "horquilla", "peon", "torre", "caballo", "alfil", "dama", "rey"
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

// --- Pinza estática en cuello de cisne (cero colisiones en 360°) ---
module horquilla_estatica() {
    ranura_ancho = 9.2;  // 8.0 mm de cuello + 0.6 mm holgura por lado
    ranura_fondo = 10.0; // Recorrido 7.0 mm + 3.0 mm margen frontal
    pua_ancho    = 3.2;  // Ancho total = 15.6 mm (cabe dentro de casilla 25 mm)
    grosor_z     = 2.6;
    ancho_total  = ranura_ancho + 2 * pua_ancho;
    altura_torre = 38.0; // Eleva el brazo a Z ≈ 71 mm (7 mm sobre el Rey de 64 mm)

    difference() {
        union() {
            // 1. Base de la horquilla en U
            translate([-ancho_total/2, 0, 0])
                cube([ancho_total, ranura_fondo + 7.0, grosor_z]);

            // Tope antideslizamiento de 0.45 mm en las puntas
            for (sx = [-ranura_ancho/2 - pua_ancho/2, ranura_ancho/2 + pua_ancho/2]) {
                translate([sx, 2.3, grosor_z])
                    scale([1, 1, 0.38])
                    rotate([0, 90, 0])
                    cylinder(h = pua_ancho, d = 2.4, center = true, $fn = 24);
            }

            // 2. Torre vertical dentro de la propia casilla
            translate([-ancho_total/2, ranura_fondo + 0.5, 0])
                cube([ancho_total, 6.5, altura_torre]);

            // Cartelas triangulares laterales para dar rigidez
            for (sx = [-ancho_total/2, ancho_total/2 - 2.6]) {
                translate([sx, ranura_fondo + 0.5, grosor_z])
                    rotate([90, 0, 90])
                    linear_extrude(height = 2.6)
                    polygon([[0, 0], [-4.5, 0], [0, 12.0]]);
            }

            // 3. Brazo superior hacia el carro del extrusor
            translate([-7.5, ranura_fondo + 0.5, altura_torre - 4.0])
                cube([15.0, 44.0, 4.0]);

            // 4. Pletina trasera con correderas M3 (32 mm entre centros)
            translate([-20.0, ranura_fondo + 42.5, altura_torre - 5.0])
                cube([40.0, 14.0, 5.0]);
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

        // Correderas M3 para ajustar nivel y distancia en el carro
        for (sx = [-16, 16]) {
            hull() {
                translate([sx, ranura_fondo + 47.5, altura_torre - 6.0]) cylinder(h = 7, d = 3.4);
                translate([sx, ranura_fondo + 51.5, altura_torre - 6.0]) cylinder(h = 7, d = 3.4);
            }
        }
    }
}

// ============================================================
// TANDAS LISTAS PARA IMPRIMIR EN PLATO (separación >= 38 mm)
// ============================================================

// Tanda 1: 8 peones (para completar un color entero en 1 tanda)
module tanda_1_peones() {
    for (ix = [-1.5, -0.5, 0.5, 1.5])
        for (iy = [-0.5, 0.5])
            translate([ix * 38, iy * 38, 0]) peon();
}

// Tanda 2: 2 torres + 2 alfiles + 1 dama + 1 rey (6 piezas, SIN soportes)
module tanda_2_mayores() {
    translate([-40, -20, 0]) torre();
    translate([  0, -20, 0]) alfil();
    translate([ 40, -20, 0]) dama();
    translate([-40,  20, 0]) torre();
    translate([  0,  20, 0]) alfil();
    translate([ 40,  20, 0]) rey();
}

// Tanda 3: 2 caballos + 1 horquilla tumbada de costado (CON soportes árbol)
module tanda_3_caballos_horquilla() {
    translate([-22, -24, 0]) caballo();
    translate([ 22, -24, 0]) caballo();
    // Horquilla rotada 90° sobre su costado para máxima resistencia de capa
    translate([-19,  12, 20.0]) rotate([0, 90, 0]) horquilla_estatica();
}

// --- Selector de vista ---
if      (pieza == "tanda_1_peones")             tanda_1_peones();
else if (pieza == "tanda_2_mayores")            tanda_2_mayores();
else if (pieza == "tanda_3_caballos_horquilla") tanda_3_caballos_horquilla();
else if (pieza == "peon")                       peon();
else if (pieza == "torre")                      torre();
else if (pieza == "caballo")                    caballo();
else if (pieza == "alfil")                      alfil();
else if (pieza == "dama")                       dama();
else if (pieza == "rey")                        rey();
else if (pieza == "horquilla")                  horquilla_estatica();
else {
    translate([-62.5, 0, 0]) peon();
    translate([-37.5, 0, 0]) torre();
    translate([-12.5, 0, 0]) caballo();
    translate([ 12.5, 0, 0]) alfil();
    translate([ 37.5, 0, 0]) dama();
    translate([ 62.5, 0, 0]) rey();
    translate([  0.0, -34, 0]) horquilla_estatica();
}