// ============================================================
// MAGIC CHESS - SET REFORZADO (BAJITO Y ANCHO) + PINZA M3 EXISTENTE
// Tablero: 290x290 mm | Casillas: 25 mm | Imanes: 5x2 mm
// Cuello común: Cilindro Ø 7.8 mm en Z = 22.0..27.0 mm (conos 45° sin escalones)
// ============================================================

pieza = "set_completo"; // Opciones: "tanda_piezas_1", "tanda_piezas_2", "set_completo",
                        //           "horquilla_test", "horquilla",
                        //           "peon", "torre", "caballo", "alfil", "dama", "rey"
$fn = 64;

// Cotas mecánicas comunes (INTACTAS en las 6 piezas y compatibles con la pinza ya impresa)
iman_diam   = 5.45; // Para imán neodimio 5x2 mm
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

// --- 3. CABALLO REFORZADO (48.0 mm, cuello y base intactos) ---
module caballo() {
    base_comun(19.0);

    // Cuerpo inferior robusto desde la base (Z = 4.5 mm) hasta el inicio del cuello (Z = 20.4 mm)
    translate([0, 0, 4.5])
        cylinder(h = 15.9, d1 = 16.2, d2 = 11.8);

    // Cuello cilíndrico común (Z = 20.2..28.8 mm) compatible con la horquilla estática
    cuello_natural();

    // Cabeza esculpida, crin y orejas grandes sobre el cono superior (Z = 28.5 a 48.0 mm, sin soportes)
    translate([0, 0, 28.5]) {
        // 1. Nuca y arranque del cuello esculpido
        hull() {
            cylinder(d = 10.6, h = 1.2);
            translate([0, -1.6, 6.8]) scale([0.85, 1.15, 1.0]) sphere(d = 10.0);
            translate([0, -0.4, 12.2]) scale([0.80, 1.05, 1.0]) sphere(d = 8.4);
        }

        // 2. Cráneo y hocico inclinado hacia delante (+Y)
        hull() {
            translate([0, -0.4, 12.2]) scale([0.80, 1.05, 1.0]) sphere(d = 8.4);
            translate([0,  4.0, 10.0]) scale([0.72, 0.90, 0.85]) sphere(d = 6.4);
            translate([0,  7.2,  7.5]) scale([0.62, 0.78, 0.75]) sphere(d = 4.8);
        }

        // 3. Mandíbula y pecho delantero
        hull() {
            translate([0,  1.0,  1.0]) sphere(d = 8.6);
            translate([0,  3.4,  7.8]) scale([0.68, 0.85, 0.85]) sphere(d = 5.4);
            translate([0,  6.5,  6.8]) scale([0.55, 0.70, 0.65]) sphere(d = 4.0);
        }

        // 4. Crin dorsal con crestas marcadas (-Y)
        for (i = [0 : 4]) {
            z_crin = 2.0 + i * 2.3;
            y_crin = -4.0 - sin(i * 35) * 1.1;
            hull() {
                translate([0, y_crin + 1.8, z_crin]) sphere(d = 3.2);
                translate([0, y_crin,       z_crin + 0.8]) scale([0.45, 1.0, 1.1]) sphere(d = 2.8);
            }
        }

        // 5. Orejas grandes, afiladas y abiertas en V (suben hasta Z ~ 48 mm, bien por debajo de z_travel_safe = 62 mm)
        for (lado = [-1, 1]) {
            translate([lado * 2.1, -1.3, 14.0])
                rotate([12, lado * -14, lado * 10])
                    hull() {
                        scale([0.65, 1.15, 1.0]) sphere(d = 2.7);
                        translate([0, 0.3, 5.0]) scale([0.45, 0.85, 1.0]) sphere(d = 1.1);
                    }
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
// TANDAS PARA IMPRIMIR POR COLOR (20 piezas por ejército)
// ============================================================

// Tanda 1 (14 piezas SIN soportes: 8 peones + 3 torres + 2 alfiles + 1 rey)
module tanda_piezas_1() {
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

// Tanda 2 (6 piezas CON soportes árbol: 3 reinas + 3 caballos)
module tanda_piezas_2() {
    for (ix = [-1, 0, 1]) translate([ix * 42, -23, 0]) dama();
    for (ix = [-1, 0, 1]) translate([ix * 42,  23, 0]) caballo();
}

// --- Selector de vista ---
if      (pieza == "tanda_piezas_1") tanda_piezas_1();
else if (pieza == "tanda_piezas_2") tanda_piezas_2();
else if (pieza == "horquilla_test") horquilla_test();
else if (pieza == "horquilla")      horquilla_estatica();
else if (pieza == "peon")           peon();
else if (pieza == "torre")          torre();
else if (pieza == "caballo")        caballo();
else if (pieza == "alfil")          alfil();
else if (pieza == "dama")           dama();
else if (pieza == "rey")            rey();
else {
    translate([-62.5, 0, 0]) peon();
    translate([-37.5, 0, 0]) torre();
    translate([-12.5, 0, 0]) caballo();
    translate([ 12.5, 0, 0]) alfil();
    translate([ 37.5, 0, 0]) dama();
    translate([ 62.5, 0, 0]) rey();
    translate([  0.0, -34, 0]) horquilla_estatica();
}