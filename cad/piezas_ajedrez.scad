// ============================================================
// MAGIC CHESS - SET REFORZADO (BAJITO Y ANCHO) + PINZA M3 EXISTENTE
// Tablero: 290x290 mm | Casillas: 25 mm | Imanes: 5x2 mm
// Cuello común: Cilindro Ø 7.8 mm en Z = 22.0..27.0 mm (conos 45° sin escalones)
// ============================================================

pieza = "set_completo"; // Opciones: "tanda_blancas_1", "tanda_blancas_2",
                        //           "tanda_negras_1", "tanda_negras_2", "set_completo",
                        //           "horquilla_test", "horquilla",
                        //           "peon", "torre", "caballo", "alfil", "dama", "rey"
$fn = 64;

// Cotas mecánicas comunes (INTACTAS en las 6 piezas y compatibles con la pinza ya impresa)
iman_diam   = 5.25; // Para imán neodimio 5x2 mm
iman_prof   = 2.2;
cuello_diam = 7.8;  // Cilindro liso Ø 7.8 mm (+27% rigidez; 0.7 mm holgura/lado en pinza de 9.2 mm)
cuello_z0   = 22.0; // Inicio del tramo recto del cuello
cuello_z1   = 27.0; // Fin del tramo recto (5.0 mm libres para la horquilla de 3.6 mm)

// --- Base común reforzada con alojamiento para imán 5x2 mm ---
module base_comun(d_base = 19.0) {
    difference() {
        union() {
            cylinder(h = 0.8, d1 = d_base - 0.8, d2 = d_base);
            translate([0, 0, 0.8])
                cylinder(h = 2.6, d = d_base);
            translate([0, 0, 3.4])
                cylinder(h = 1.2, d1 = d_base, d2 = d_base - 2.4);
        }
        translate([0, 0, -0.1])
            cylinder(h = iman_prof + 0.1, d = iman_diam);
    }
}

// --- Cuello cilíndrico con transiciones cónicas a 45° (sin escalones de rotura) ---
module cuello_natural() {
    // Cono inferior de refuerzo (Z = 20.2..22.2 mm)
    translate([0, 0, cuello_z0 - 1.8])
        cylinder(h = 2.0, d1 = 11.8, d2 = cuello_diam);
    // Tramo cilíndrico recto de agarre (Z = 22.0..27.0 mm)
    translate([0, 0, cuello_z0])
        cylinder(h = cuello_z1 - cuello_z0, d = cuello_diam);
    // Cono superior de retención y reparto de carga (Z = 26.8..28.8 mm)
    translate([0, 0, cuello_z1 - 0.2])
        cylinder(h = 2.0, d1 = cuello_diam, d2 = 11.8);
}

// --- 1. PEÓN REFORZADO (~38.3 mm) ---
module peon() {
    base_comun(17.5);
    translate([0, 0, 4.4]) cylinder(h = 16.2, d1 = 15.2, d2 = 11.8);
    cuello_natural();
    hull() {
        translate([0, 0, 28.6]) cylinder(h = 0.4, d = 11.8);
        translate([0, 0, 32.0]) sphere(d = 12.6);
    }
}

// --- 2. TORRE REFORZADA (41.5 mm) ---
module torre() {
    base_comun(19.5);
    translate([0, 0, 4.4]) cylinder(h = 16.2, d1 = 17.0, d2 = 11.8);
    cuello_natural();

    hull() {
        translate([0, 0, 28.6]) cylinder(h = 0.4, d = 11.8);
        translate([0, 0, 31.3]) cylinder(h = 0.5, d = 15.6);
    }
    difference() {
        translate([0, 0, 31.5]) cylinder(h = 10.0, d = 15.6);
        translate([0, 0, 37.0]) cylinder(h = 4.8,  d = 10.0);
        for (ang = [0, 90]) {
            rotate([0, 0, ang])
                translate([-9.0, -2.0, 37.8])
                cube([18.0, 4.0, 4.0]);
        }
    }
}

// --- 3. CABALLO REFORZADO (44.5 mm) ---
module caballo() {
    base_comun(19.5);
    translate([0, 0, 4.4]) cylinder(h = 16.2, d1 = 17.0, d2 = 11.8);
    cuello_natural();

    hull() {
        translate([0, 0, 28.6])   cylinder(h = 0.4, d = 11.8);
        translate([0, 0.3, 31.5]) scale([0.92, 1.08, 1.0]) cylinder(h = 0.6, d = 14.8);
    }
    hull() {
        translate([0, 0.3, 31.8]) scale([0.88, 1.12, 1.0]) cylinder(h = 0.6, d = 14.2);
        translate([0, 2.4, 39.8]) scale([0.78, 1.0, 1.0])  sphere(d = 9.8);
    }
    hull() {
        translate([0, 2.0, 39.4])  scale([0.78, 1.0, 1.0])  sphere(d = 9.6);
        translate([0, -5.4, 35.8]) scale([0.76, 0.94, 0.9]) sphere(d = 6.6);
    }
    for (sx = [-2.0, 2.0]) {
        hull() {
            translate([sx, 2.6, 41.0]) sphere(d = 2.8);
            translate([sx, 3.0, 44.5]) sphere(d = 1.4);
        }
    }
}

// --- 4. ALFIL REFORZADO (~44.9 mm) ---
module alfil() {
    base_comun(19.2);
    translate([0, 0, 4.4]) cylinder(h = 16.2, d1 = 16.6, d2 = 11.8);
    cuello_natural();

    difference() {
        union() {
            hull() {
                translate([0, 0, 28.6]) cylinder(h = 0.4, d = 11.8);
                translate([0, 0, 33.8]) sphere(d = 14.4);
            }
            hull() {
                translate([0, 0, 33.8]) sphere(d = 14.4);
                translate([0, 0, 41.2]) sphere(d = 5.2);
            }
            translate([0, 0, 43.0]) sphere(d = 3.8);
        }
        translate([3.6, 0, 36.5])
            rotate([0, -30, 0])
            cube([7.0, 17.0, 1.5], center = true);
    }
}

// --- 5. DAMA REFORZADA (~49.2 mm) ---
module dama() {
    base_comun(20.2);
    translate([0, 0, 4.4]) cylinder(h = 16.2, d1 = 17.6, d2 = 11.8);
    cuello_natural();

    hull() {
        translate([0, 0, 28.6]) cylinder(h = 0.4, d = 11.8);
        translate([0, 0, 31.2]) cylinder(h = 0.6, d = 15.6);
    }
    difference() {
        translate([0, 0, 31.6]) cylinder(h = 9.8, d1 = 15.0, d2 = 16.8);
        translate([0, 0, 37.5]) cylinder(h = 4.2, d = 11.2);
        for (ang = [0 : 45 : 135]) {
            rotate([0, 0, ang])
                translate([-9.5, -1.5, 38.0])
                cube([19.0, 3.0, 4.0]);
        }
    }
    translate([0, 0, 40.4]) sphere(d = 10.8);
    translate([0, 0, 45.4]) cylinder(h = 1.5, d1 = 4.8, d2 = 2.8);
    translate([0, 0, 47.3]) sphere(d = 3.8);
}

// --- 6. REY REFORZADO (~53.8 mm) ---
module rey() {
    base_comun(21.0);
    translate([0, 0, 4.4]) cylinder(h = 16.2, d1 = 18.4, d2 = 11.8);
    cuello_natural();

    hull() {
        translate([0, 0, 28.6]) cylinder(h = 0.4, d = 11.8);
        translate([0, 0, 31.4]) cylinder(h = 0.6, d = 16.4);
    }
    translate([0, 0, 31.8]) cylinder(h = 9.0, d1 = 15.8, d2 = 17.4);
    translate([0, 0, 40.8]) cylinder(h = 2.0, d1 = 17.2, d2 = 12.6);
    translate([0, 0, 43.0]) sphere(d = 11.0);
    // Cruz gruesa (3.6 mm) empotrada 2.8 mm dentro de la esfera superior
    translate([-1.8, -1.8, 45.5]) cube([3.6, 3.6, 8.3]);
    translate([-4.5, -1.8, 49.0]) cube([9.0, 3.6, 2.8]);
}

// --- Pinza definitiva M3 (la ya impresa: 14 mm entre centros, H=115 mm, V=152 mm) ---
module horquilla_estatica() {
    ranura_ancho = 9.2;
    ranura_fondo = 10.0;
    pua_ancho    = 3.2;
    grosor_z     = 3.6;
    ancho_total  = ranura_ancho + 2 * pua_ancho;

    col_x        = 12.5;
    col_y        = 18.5;
    col_lado     = 11.0;
    altura_torre = 152.0;
    brazo_largo  = 115.0;

    difference() {
        union() {
            translate([-ancho_total/2, 0, 0])
                cube([ancho_total, 13.5, grosor_z]);

            for (sx = [-ranura_ancho/2 - pua_ancho/2, ranura_ancho/2 + pua_ancho/2]) {
                translate([sx, 1.6, grosor_z])
                    scale([1, 1, 0.55])
                    rotate([0, 90, 0])
                    cylinder(h = pua_ancho, d = 2.4, center = true, $fn = 24);
            }

            hull() {
                translate([-ancho_total/2, 11.0, 0])
                    cube([ancho_total, 2.5, grosor_z]);
                translate([col_x - col_lado/2, col_y - col_lado/2, 0])
                    cube([col_lado, col_lado, grosor_z]);
            }

            translate([col_x - col_lado/2, col_y - col_lado/2, 0])
                cube([col_lado, col_lado, altura_torre]);

            translate([col_x - 6.5, col_y - col_lado/2, altura_torre - 9.0])
                cube([13.0, brazo_largo, 9.0]);

            translate([col_x - 3.0, col_y - col_lado/2, altura_torre])
                cube([6.0, brazo_largo - 3.0, 4.0]);

            for (sx = [col_x - 6.5, col_x + 6.5 - 3.0]) {
                translate([sx, col_y + col_lado/2, altura_torre - 9.0])
                    rotate([90, 0, 90])
                    linear_extrude(height = 3.0)
                    polygon([[0, 0], [26.0, 0], [0, -26.0]]);
            }

            translate([col_x - 10.25, col_y - col_lado/2 + brazo_largo - 3.0, altura_torre - 15.0])
                cube([20.5, 3.0, 15.0]);
        }

        translate([-ranura_ancho/2, -0.1, -0.1])
            cube([ranura_ancho, ranura_fondo + 0.1, grosor_z + 1.2]);

        translate([0, 0, -0.1])
            linear_extrude(height = grosor_z + 1.2)
            polygon([
                [-ranura_ancho/2 - 1.4, -0.1],
                [ ranura_ancho/2 + 1.4, -0.1],
                [ ranura_ancho/2,        2.0],
                [-ranura_ancho/2,        2.0]
            ]);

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

module horquilla_test() {
    translate([-78.0, -64.0, 22.75]) rotate([0, 90, 0]) horquilla_estatica();
}

// ============================================================
// TANDAS POR COLOR (16 reglamentarias + 2 reinas + 1 torre + 1 caballo)
// ============================================================

// Blancas 1 (13 piezas SIN soportes: 7 peones + 3 torres + 2 alfiles + 1 rey)
module tanda_blancas_1() {
    for (ix = [-1.5, -0.5, 0.5, 1.5]) translate([ix * 39, -58.5, 0]) peon();
    for (ix = [-1.5, -0.5, 0.5])      translate([ix * 39, -19.5, 0]) peon();
    translate([ 1.5 * 39, -19.5, 0]) torre();

    translate([-1.5 * 39,  19.5, 0]) torre();
    translate([-0.5 * 39,  19.5, 0]) torre();
    translate([ 0.5 * 39,  19.5, 0]) alfil();
    translate([ 1.5 * 39,  19.5, 0]) alfil();

    translate([-0.5 * 39,  58.5, 0]) rey();
}

// Blancas 2 (6 piezas CON soportes árbol: 3 reinas + 3 caballos)
module tanda_blancas_2() {
    for (ix = [-1, 0, 1]) translate([ix * 42, -23, 0]) dama();
    for (ix = [-1, 0, 1]) translate([ix * 42,  23, 0]) caballo();
}

// Negras 1 (14 piezas SIN soportes: 8 peones + 3 torres + 2 alfiles + 1 rey)
module tanda_negras_1() {
    for (ix = [-1.5, -0.5, 0.5, 1.5]) {
        translate([ix * 39, -58.5, 0]) peon();
        translate([ix * 39, -19.5, 0]) peon();
    }
    translate([-1.5 * 39,  19.5, 0]) torre();
    translate([-0.5 * 39,  19.5, 0]) torre();
    translate([ 0.5 * 39,  19.5, 0]) torre();
    translate([ 1.5 * 39,  19.5, 0]) alfil();

    translate([-0.5 * 39,  58.5, 0]) alfil();
    translate([ 0.5 * 39,  58.5, 0]) rey();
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