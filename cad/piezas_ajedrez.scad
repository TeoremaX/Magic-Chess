// ============================================================
// MAGIC CHESS - SET REFORZADO (BAJITO Y ANCHO) + PINZA M3 EXISTENTE
// Tablero: 290x290 mm | Casillas: 25 mm | Imanes: 5x2 mm
// Cuello común: Cilindro Ø 7.8 mm en Z = 22.0..27.0 mm (conos 45° sin escalones)
// ============================================================

pieza = "horquilla_test"; // Opciones: "tanda_piezas_1", "tanda_piezas_2", "set_completo",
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

// --- 3. CABALLO STAUNTON ESTILIZADO (50.5 mm, cuello y base intactos) ---
module caballo() {
    base_comun(19.0);

    // Cuerpo cónico común hasta el cuello (Z = 4.4..20.6 mm)
    translate([0, 0, 4.4])
        cylinder(h = 16.2, d1 = 16.2, d2 = 11.8);

    // Cuello cilíndrico común (Z = 20.2..28.8 mm)
    cuello_natural();

    // Cabeza esculpida por perfil lateral + biselado 3D (Z = 28.4 a 50.5 mm)
    translate([0, 0, 28.4]) {
        // Collarín de transición sobre el cono superior
        hull() {
            cylinder(h = 0.6, d = 11.8);
            translate([0, -0.4, 2.2]) scale([0.75, 1.05, 1.0]) cylinder(h = 0.6, d = 10.6);
        }

        // Silueta lateral del caballo (perfil en plano YZ extruido en X y biselado)
        intersection() {
            // 1. Perfil lateral definido (crin curvada, nuca, frente, hocico, bocado, quijada y pecho)
            translate([0, 0, 2.0])
                rotate([90, 0, 90])
                linear_extrude(height = 12.0, center = true)
                polygon([
                    [-4.6,  0.0], // Base nuca
                    [-6.4,  4.5], // Curva baja crin
                    [-6.8,  9.5], // Curva media crin
                    [-5.2, 14.0], // Cresta alta crin
                    [-2.6, 16.2], // Nuca / base orejas
                    [ 0.4, 15.8], // Frente
                    [ 5.4, 12.4], // Puente nasal
                    [ 9.4,  9.6], // Punta del hocico
                    [ 9.6,  7.6], // Labio superior
                    [ 7.4,  6.8], // Hendidura de la boca
                    [ 8.6,  5.8], // Labio inferior / barbilla
                    [ 4.2,  5.0], // Quijada marcada
                    [ 2.6,  7.2], // Garganta interior
                    [ 4.4,  2.2], // Pecho arqueado
                    [ 4.2,  0.0]  // Base pecho
                ]);

            // 2. Envolvente 3D que estrecha el hocico hacia la punta y bisela los flancos
            hull() {
                translate([0, -1.0,  2.2]) scale([0.68, 1.0, 1.0]) cylinder(h = 1.0, d = 12.5);
                translate([0, -2.5, 13.5]) scale([0.62, 1.0, 1.0]) cylinder(h = 5.0, d = 11.5);
                translate([0,  8.8,  7.5]) scale([0.42, 1.0, 1.0]) sphere(d = 8.5);
            }
        }

        // Orejas altas, puntiagudas y abiertas en V (suben hasta Z = 50.5 mm)
        for (lado = [-1, 1]) {
            translate([lado * 2.1, -2.2, 16.8])
                rotate([10, lado * -14, lado * 8])
                    hull() {
                        scale([0.55, 1.15, 1.0]) cylinder(h = 0.8, d = 3.2);
                        translate([0, 0.3, 5.4]) scale([0.45, 0.85, 1.0]) sphere(d = 1.0);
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

// --- Pinza definitiva M3 EN C INVERTIDA (máxima rigidez, correderas 6.8 x 3.6 mm y cabezas Allen 100% libres) ---
module horquilla_estatica() {
    ranura_ancho = 9.2;   // Holgura 0.7 mm/lado sobre cuello Ø 7.8 mm
    ranura_fondo = 10.5;
    pua_ancho    = 5.2;   // Púas anchas y rígidas (total 19.6 mm < 25 mm casilla)
    grosor_z     = 4.4;   // Entra holgado en los 5.0 mm rectos del cuello
    ancho_total  = ranura_ancho + 2 * pua_ancho;

    col_x        = 12.5;
    col_y        = 20.0;
    col_ancho    = 16.0;
    col_fondo    = 14.0;

    // Trazado exacto:
    // - Horquilla en Z = 0
    // - Tornillos M3 a 160.0 mm por encima de la horquilla
    // - Sale 40 mm hacia atrás (+Y) por debajo de las cabezas Allen
    // - Sube 45 mm en vertical (+Z) hasta Z = 205.0 mm
    // - Avanza hacia delante (-Y) 40 + 50 = 90 mm
    // - Baja 205.0 mm hasta la horquilla (= 160.0 mm exactos bajo los tornillos)
    caida_bajo_tornillos = 160.0;
    retroceso_trasero    = 40.0;
    subida_puente        = 45.0;
    avance_delantero     = 50.0;
    altura_techo         = caida_bajo_tornillos + subida_puente; // 205.0 mm

    placa_ancho          = 34.0;  // 6.6 mm de pared maciza por fuera de cada corredera
    placa_grosor         = 5.5;   // Placa gruesa indeformable
    placa_alto           = 23.0;  // Sube 11.5 mm sobre agujeros y baja 11.5 mm bajo agujeros

    y_col_delantera = col_y;                                      // 20.0 mm
    y_placa_trasera = y_col_delantera + avance_delantero;         // 70.0 mm
    y_placa_frente  = y_placa_trasera - placa_grosor;             // 64.5 mm
    y_subida_atras  = y_placa_trasera + retroceso_trasero;        // 110.0 mm

    // Base de la placa en Z = 148.5 mm; el brazo inferior sube solo hasta Z = 156.5 mm
    // para que las cabezas Allen (Ø 5.5 mm centradas en Z = 160.0 mm) apoyen planas sin tocar
    z_base_placa = caida_bajo_tornillos - placa_alto/2; // 148.5 mm

    difference() {
        union() {
            // 1. Cabezal de horquilla reforzado (Z = 0)
            translate([-ancho_total/2, 0, 0])
                cube([ancho_total, 15.0, grosor_z]);

            for (sx = [-ranura_ancho/2 - pua_ancho/2, ranura_ancho/2 + pua_ancho/2]) {
                translate([sx, 1.8, grosor_z])
                    scale([1, 1, 0.45])
                    rotate([0, 90, 0])
                    cylinder(h = pua_ancho, d = 2.2, center = true, $fn = 24);
            }

            // 2. Transición robusta horquilla -> columna delantera
            hull() {
                translate([-ancho_total/2, 11.5, 0])
                    cube([ancho_total, 3.5, grosor_z]);
                translate([col_x - col_ancho/2, y_col_delantera - col_fondo/2, 0])
                    cube([col_ancho, col_fondo, grosor_z + 2.0]);
            }

            // 3. Columna vertical delantera
            translate([col_x - col_ancho/2, y_col_delantera - col_fondo/2, 0])
                cube([col_ancho, col_fondo, altura_techo]);

            // 4. Tramo horizontal superior (90 mm)
            translate([col_x - col_ancho/2, y_col_delantera - col_fondo/2, altura_techo - 12.0])
                cube([col_ancho, avance_delantero + retroceso_trasero + col_fondo, 12.0]);

            // Cartela delantera (22 x 22 mm)
            for (sx = [col_x - col_ancho/2, col_x + col_ancho/2 - 4.0]) {
                translate([sx, y_col_delantera + col_fondo/2, altura_techo - 12.0])
                    rotate([90, 0, 90])
                    linear_extrude(height = 4.0)
                    polygon([[0, 0], [22.0, 0], [0, -22.0]]);
            }

            // 5. Tramo vertical trasero (sube 45 mm por detrás)
            translate([col_x - col_ancho/2, y_subida_atras - col_fondo/2, z_base_placa])
                cube([col_ancho, col_fondo, altura_techo - z_base_placa]);

            // Cartela superior trasera (18 x 18 mm)
            for (sx = [col_x - col_ancho/2, col_x + col_ancho/2 - 4.0]) {
                translate([sx, y_subida_atras - col_fondo/2, altura_techo - 12.0])
                    rotate([90, 0, 90])
                    linear_extrude(height = 4.0)
                    polygon([[0, 0], [-18.0, 0], [0, -18.0]]);
            }

            // 6. Tramo horizontal inferior (8 mm de alto en la base de la placa, debajo de las cabezas Allen)
            translate([col_x - col_ancho/2, y_placa_frente, z_base_placa])
                cube([col_ancho, retroceso_trasero + placa_grosor + col_fondo/2, 8.0]);

            // Cartela inferior trasera (18 x 18 mm)
            for (sx = [col_x - col_ancho/2, col_x + col_ancho/2 - 4.0]) {
                translate([sx, y_subida_atras - col_fondo/2, z_base_placa + 8.0])
                    rotate([90, 0, 90])
                    linear_extrude(height = 4.0)
                    polygon([[0, 0], [-18.0, 0], [0, 18.0]]);
            }

            // 7. Placa de tornillos M3 (34 x 5.5 x 23 mm) ultra rígida
            translate([col_x - placa_ancho/2, y_placa_frente, z_base_placa])
                cube([placa_ancho, placa_grosor, placa_alto]);
        }

        // Ranura principal de agarre de cuello
        translate([-ranura_ancho/2, -0.1, -0.1])
            cube([ranura_ancho, ranura_fondo + 0.1, grosor_z + 1.5]);

        // Embudo de entrada cónico a 45°
        translate([0, 0, -0.1])
            linear_extrude(height = grosor_z + 1.5)
            polygon([
                [-ranura_ancho/2 - 1.8, -0.1],
                [ ranura_ancho/2 + 1.8, -0.1],
                [ ranura_ancho/2,        2.4],
                [-ranura_ancho/2,        2.4]
            ]);

        // Correderas M3 compactas y resistentes (6.8 mm ancho x 3.6 mm alto, centros en ±7.0 mm)
        for (sx = [col_x - 7.0, col_x + 7.0]) {
            hull() {
                translate([sx - 1.6, y_placa_frente - 1.0, caida_bajo_tornillos])
                    rotate([-90, 0, 0]) cylinder(h = placa_grosor + 2.0, d = 3.6);
                translate([sx + 1.6, y_placa_frente - 1.0, caida_bajo_tornillos])
                    rotate([-90, 0, 0]) cylinder(h = placa_grosor + 2.0, d = 3.6);
            }
        }
    }
}

module horquilla_test() {
    // Tumbada de lado para máxima resistencia estructural
    translate([-100.0, -55.0, 29.5]) rotate([0, 90, 0]) horquilla_estatica();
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