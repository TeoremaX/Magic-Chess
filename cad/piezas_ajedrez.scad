// ============================================================
// MAGIC CHESS v6 - SET STAUNTON + PINZA CENTRADA ANTI-COLISIÓN
// Tablero: 290x290 mm | Casillas: 25 mm | Imanes: 5x2 mm
// Agarre común: Cuello Ø 5.0 mm (Z = 12.2..15.8 mm)
// Pinza centrada v6: Horquilla 10.2 mm | Columna 5.2x4.4 mm | Retroceso 6.8 mm
// ============================================================

pieza = "ensamblaje"; // Opciones: "ensamblaje", "set_completo",
                      //           "horquilla_tumbada", "horquilla",
                      //           "tanda_piezas_1", "tanda_piezas_2",
                      //           "peon", "torre", "caballo", "alfil", "dama", "rey"
$fn = 64;

// --- Parámetros calibrables de la horquilla ---
ranura_ancho = 5.5;   // 5.5 mm nominal v6 (subir a 6.0 - 6.2 mm si quieres más holgura)
pua_ancho    = 2.35;  // Púas de 2.35 mm -> ancho total 10.2 mm con ranura 5.5 mm
grosor_z     = 3.2;   // Entra en los 3.6 mm libres del cuello (Z = 12.2..15.8 mm)

// --- Cotas mecánicas comunes de las piezas (Z cuello idéntica en las 6) ---
iman_diam     = 5.45; // Alojamiento para imán neodimio 5x2 mm
iman_prof     = 2.2;
cuello_diam   = 5.0;  // Cuello cilíndrico Ø 5.0 mm
cuello_z0     = 12.2; // Inicio del cuello
cuello_z1     = 15.8; // Fin del cuello (3.6 mm de tramo recto)
escala_z_cuerpo = 0.65; // Escala vertical v6 para alinear el cuerpo con cuello Z=12.2..15.8

// --- Base común estilizada con alojamiento para imán 5x2 mm (Z = 0..2.8 mm) ---
module base_comun(d_base = 14.6) {
    difference() {
        union() {
            cylinder(h = 0.6, d1 = d_base - 0.8, d2 = d_base);
            translate([0, 0, 0.6])
                cylinder(h = 1.5, d = d_base);
            translate([0, 0, 2.1])
                cylinder(h = 0.7, d1 = d_base, d2 = d_base - 2.2);
        }
        translate([0, 0, -0.1])
            cylinder(h = iman_prof + 0.1, d = iman_diam);
    }
}

// --- Tramo de cuello común v6 (Z = 11.2..16.8 mm) ---
module cuello_v6(d_inf = 8.4, d_sup = 8.4) {
    // Cono inferior de transición a 45° (sin soportes)
    translate([0, 0, cuello_z0 - 1.0])
        cylinder(h = 1.1, d1 = d_inf, d2 = cuello_diam);
    // Tramo cilíndrico de agarre (Z = 12.2..15.8 mm)
    translate([0, 0, cuello_z0])
        cylinder(h = cuello_z1 - cuello_z0, d = cuello_diam);
    // Cono superior de retención y transición hacia la corona
    translate([0, 0, cuello_z1 - 0.1])
        cylinder(h = 1.1, d1 = cuello_diam, d2 = d_sup);
}

// --- 1. PEÓN STAUNTON ESTILIZADO (Altura ~25.0 mm) ---
module peon() {
    base_comun(13.6);
    translate([0, 0, 2.6]) cylinder(h = 8.8, d1 = 11.2, d2 = 7.6);
    cuello_v6(8.4, 8.6);
    // Collarín y esfera superior sobre el cuello
    translate([0, 0, 16.7]) cylinder(h = 0.7, d1 = 8.4, d2 = 9.8);
    translate([0, 0, 17.4]) cylinder(h = 0.6, d1 = 9.8, d2 = 8.0);
    translate([0, 0, 21.0]) sphere(d = 9.8);
}

// --- 2. TORRE STAUNTON ESTILIZADA (Altura ~25.0 mm) ---
module torre() {
    base_comun(14.6);
    translate([0, 0, 2.6]) cylinder(h = 2.0, d1 = 12.4, d2 = 11.0);
    translate([0, 0, 4.5]) cylinder(h = 6.9, d1 = 11.0, d2 = 8.8);
    cuello_v6(8.8, 9.2);

    // Moldura y corona almenada encima del cuello (Z = 16.7..25.0 mm)
    translate([0, 0, 16.7]) cylinder(h = 1.6, d1 = 9.0, d2 = 11.2);
    difference() {
        translate([0, 0, 18.3]) cylinder(h = 6.7, d = 11.2);
        translate([0, 0, 22.8]) cylinder(h = 2.4, d = 7.4);
        for (ang = [0, 90]) {
            rotate([0, 0, ang])
                translate([-7.0, -1.4, 23.2])
                cube([14.0, 2.8, 2.0]);
        }
    }
}

// --- 3. CABALLO STAUNTON ESCULPIDO (Altura ~27.5 mm) ---
module caballo() {
    base_comun(14.6);
    translate([0, 0, 2.6]) cylinder(h = 2.0, d1 = 12.4, d2 = 10.6);
    translate([0, 0, 4.5]) cylinder(h = 6.9, d1 = 10.6, d2 = 8.4);
    cuello_v6(8.4, 8.6);

    // Cabeza y cuello esculpidos sobre el agarre (Z = 16.6..27.5 mm)
    translate([0, 0, 16.6])
    scale([0.85, 0.85, 0.56]) {
        difference() {
            intersection() {
                rotate([90, 0, 90])
                    linear_extrude(height = 10.0, center = true)
                    polygon([
                        [-3.6,  0.0], [-5.2,  3.5], [-5.6,  8.0], [-4.8, 12.8],
                        [-3.0, 17.2], [-0.8, 19.6], [ 2.2, 18.2], [ 4.8, 15.2],
                        [ 6.0, 12.8], [ 5.9, 11.2], [ 4.2, 10.5], [ 5.1,  9.5],
                        [ 2.6,  8.4], [ 1.6, 10.2], [ 3.6,  4.8], [ 3.8,  0.0]
                    ]);
                hull() {
                    translate([0, -0.4,  0.5]) scale([0.82, 1.0, 1.0]) cylinder(h = 1.5, d = 10.6);
                    translate([0, -1.6, 11.5]) scale([0.66, 1.0, 1.0]) cylinder(h = 4.0, d = 11.4);
                    translate([0, -1.2, 18.5]) scale([0.62, 1.0, 1.0]) cylinder(h = 2.5, d = 8.4);
                    translate([0,  5.3, 11.4]) scale([0.44, 1.0, 1.0]) sphere(d = 6.2);
                }
            }
            for (i = [0 : 4]) {
                tz = 4.0 + i * 3.1;
                ty = -4.9 + i * 0.35;
                translate([0, ty, tz])
                    rotate([-18 + i * 3, 0, 0])
                    cube([12.0, 1.8, 0.85], center = true);
            }
            for (lado = [-1, 1]) {
                translate([lado * 2.55, 1.8, 15.6])
                    scale([0.5, 1.2, 0.8]) sphere(d = 1.6, $fn = 24);
                translate([lado * 1.15, 5.4, 12.2])
                    sphere(d = 0.9, $fn = 20);
            }
        }
        for (lado = [-1, 1]) {
            translate([lado * 2.25, 1.8, 15.6]) sphere(d = 1.0, $fn = 20);
            translate([lado * 1.85, -1.6, 18.6])
                rotate([8, lado * -10, lado * 6])
                hull() {
                    scale([0.55, 1.1, 1.0]) cylinder(h = 0.6, d = 2.4);
                    translate([0, 0.2, 4.0]) scale([0.45, 0.8, 1.0]) sphere(d = 0.8);
                }
        }
    }
}

// --- 4. ALFIL STAUNTON ESTILIZADO (Altura ~26.5 mm) ---
module alfil() {
    base_comun(14.6);
    translate([0, 0, 2.6]) cylinder(h = 8.8, d1 = 12.0, d2 = 8.2);
    cuello_v6(8.4, 8.6);
    translate([0, 0, 16.7]) cylinder(h = 0.7, d1 = 8.4, d2 = 10.0);
    translate([0, 0, 17.4]) cylinder(h = 0.7, d1 = 10.0, d2 = 8.2);

    difference() {
        union() {
            hull() {
                translate([0, 0, 18.0]) cylinder(h = 0.4, d = 8.4);
                translate([0, 0, 21.8]) sphere(d = 10.8);
            }
            hull() {
                translate([0, 0, 21.8]) sphere(d = 10.8);
                translate([0, 0, 25.4]) sphere(d = 3.2);
            }
        }
        translate([2.8, 0, 22.8])
            rotate([0, -32, 0])
            cube([5.4, 14.0, 1.1], center = true);
    }
}

// --- 5. DAMA STAUNTON ESTILIZADA (Altura ~27.8 mm) ---
module dama() {
    base_comun(15.0);
    translate([0, 0, 2.6]) cylinder(h = 8.8, d1 = 12.6, d2 = 8.4);
    cuello_v6(8.6, 8.8);
    translate([0, 0, 16.7]) cylinder(h = 0.8, d1 = 8.6, d2 = 10.6);
    translate([0, 0, 17.5]) cylinder(h = 0.7, d1 = 10.6, d2 = 8.8);

    difference() {
        translate([0, 0, 18.2]) cylinder(h = 6.2, d1 = 9.0, d2 = 11.6);
        translate([0, 0, 22.4]) cylinder(h = 2.2, d = 8.2);
        for (ang = [0 : 45 : 135]) {
            rotate([0, 0, ang])
                translate([-7.5, -1.0, 22.8])
                cube([15.0, 2.0, 2.0]);
        }
    }
    translate([0, 0, 22.2]) cylinder(h = 3.2, d1 = 7.8, d2 = 6.4);
    translate([0, 0, 26.2]) sphere(d = 3.4);
}

// --- 6. REY STAUNTON ESTILIZADO (Altura ~29.5 mm) ---
module rey() {
    base_comun(15.4);
    translate([0, 0, 2.6]) cylinder(h = 8.8, d1 = 13.0, d2 = 8.8);
    cuello_v6(8.8, 9.0);
    translate([0, 0, 16.7]) cylinder(h = 0.9, d1 = 8.8, d2 = 11.2);
    translate([0, 0, 17.6]) cylinder(h = 0.8, d1 = 11.2, d2 = 9.0);
    translate([0, 0, 18.4]) cylinder(h = 6.2, d1 = 9.2, d2 = 11.8);
    translate([0, 0, 24.4]) cylinder(h = 1.0, d1 = 11.6, d2 = 7.0);

    // Cruz real superior
    translate([-1.2, -1.2, 25.0]) cube([2.4, 2.4, 4.5]);
    translate([-3.2, -1.2, 27.0]) cube([6.4, 2.4, 1.9]);
}

// --- PINZA CENTRADA v6 (Horquilla 10.2 mm | Columna 5.2x4.4 mm | Placa M3 28x2.5 mm) ---
module horquilla_estatica() {
    ancho_total    = ranura_ancho + 2 * pua_ancho;

    // Columna centrada justo detrás del cuello (Y = 6.9 mm -> 0 colisiones en retroceso 6.8 mm)
    col_x          = 0.0;
    col_y          = 6.9;
    col_ancho_bajo = 5.2;  // 5.2 mm en zona de piezas
    col_fondo_bajo = 4.4;  // 4.4 mm de fondo
    col_ancho_alto = 12.0; // Refuerzo de 12x12 mm por encima de las piezas
    col_fondo_alto = 12.0;
    z_fin_piezas   = 20.0; // 20 mm sobre la horquilla (= Z 32.4 mm sobre tablero, encima del Rey)

    caida_bajo_tornillos = 120.0;
    retroceso_trasero    = 36.0;
    subida_puente        = 35.0;
    avance_delantero     = 54.0;
    altura_techo         = caida_bajo_tornillos + subida_puente; // 155.0 mm

    placa_ancho          = 28.0;
    placa_grosor         = 2.5;  // 2.5 mm
    base_inferior_alto   = 2.5;  // 2.5 mm
    borde_bajo_tornillo  = 3.8;  // 3.8 mm desde la base hasta el eje de los M3
    slot_diam            = 3.6;
    placa_alto           = 14.5;

    z_base_placa    = caida_bajo_tornillos - (borde_bajo_tornillo + slot_diam / 2.0);
    y_col_delantera = col_y;
    y_placa_trasera = y_col_delantera + avance_delantero;
    y_placa_frente  = y_placa_trasera - placa_grosor;
    y_subida_atras  = y_placa_trasera + retroceso_trasero;

    difference() {
        union() {
            // 1. Cabezal horquilla (10.2 mm nominal)
            translate([-ancho_total/2, -2.5, 0])
                cube([ancho_total, 7.6, grosor_z]);

            // Chaflán superior suave en púas
            for (sx = [-ranura_ancho/2 - pua_ancho/2, ranura_ancho/2 + pua_ancho/2]) {
                translate([sx, -1.2, grosor_z])
                    scale([1, 1, 0.35])
                    rotate([0, 90, 0])
                    cylinder(h = pua_ancho, d = 1.4, center = true, $fn = 24);
            }

            // 2. Transición horquilla -> columna centrada 5.2 x 4.4 mm
            hull() {
                translate([-ancho_total/2, 3.6, 0])
                    cube([ancho_total, 1.5, grosor_z]);
                translate([col_x - col_ancho_bajo/2, y_col_delantera - col_fondo_bajo/2, 0])
                    cube([col_ancho_bajo, col_fondo_bajo, grosor_z + 2.5]);
            }

            // 3a. Tramo inferior estilizado entre piezas (5.2 x 4.4 mm)
            translate([col_x - col_ancho_bajo/2, y_col_delantera - col_fondo_bajo/2, 0])
                cube([col_ancho_bajo, col_fondo_bajo, z_fin_piezas]);

            // 3b. Transición cónica por encima de las piezas
            hull() {
                translate([col_x - col_ancho_bajo/2, y_col_delantera - col_fondo_bajo/2, z_fin_piezas - 0.1])
                    cube([col_ancho_bajo, col_fondo_bajo, 0.1]);
                translate([col_x - col_ancho_alto/2, y_col_delantera - col_fondo_alto/2, z_fin_piezas + 8.0])
                    cube([col_ancho_alto, col_fondo_alto, 0.1]);
            }

            // 3c. Tramo superior reforzado (12.0 x 12.0 mm)
            translate([col_x - col_ancho_alto/2, y_col_delantera - col_fondo_alto/2, z_fin_piezas + 8.0])
                cube([col_ancho_alto, col_fondo_alto, altura_techo - (z_fin_piezas + 8.0)]);

            // 4. Puente superior progresivo (12.0 mm -> 28.0 mm)
            hull() {
                translate([col_x - col_ancho_alto/2, y_col_delantera - col_fondo_alto/2, altura_techo - 10.0])
                    cube([col_ancho_alto, col_fondo_alto, 10.0]);
                translate([col_x - placa_ancho/2, y_subida_atras - col_fondo_alto/2, altura_techo - 10.0])
                    cube([placa_ancho, col_fondo_alto, 10.0]);
            }

            // Cartelas delanteras
            for (sx = [col_x - col_ancho_alto/2, col_x + col_ancho_alto/2 - 3.0]) {
                translate([sx, y_col_delantera + col_fondo_alto/2, altura_techo - 10.0])
                    rotate([90, 0, 90])
                    linear_extrude(height = 3.0)
                    polygon([[0, 0], [18.0, 0], [0, -18.0]]);
            }

            // 5. Tramo vertical trasero (28 mm)
            translate([col_x - placa_ancho/2, y_subida_atras - col_fondo_alto/2, z_base_placa])
                cube([placa_ancho, col_fondo_alto, altura_techo - z_base_placa]);

            // Cartelas superiores traseras
            for (sx = [col_x - placa_ancho/2, col_x + placa_ancho/2 - 3.5]) {
                translate([sx, y_subida_atras - col_fondo_alto/2, altura_techo - 10.0])
                    rotate([90, 0, 90])
                    linear_extrude(height = 3.5)
                    polygon([[0, 0], [-16.0, 0], [0, -16.0]]);
            }

            // 6. Base horizontal inferior (2.5 mm)
            translate([col_x - placa_ancho/2, y_placa_frente, z_base_placa])
                cube([placa_ancho, retroceso_trasero + placa_grosor + col_fondo_alto/2, base_inferior_alto]);

            // Cartelas inferiores traseras
            for (sx = [col_x - placa_ancho/2, col_x + placa_ancho/2 - 3.5]) {
                translate([sx, y_subida_atras - col_fondo_alto/2, z_base_placa + base_inferior_alto])
                    rotate([90, 0, 90])
                    linear_extrude(height = 3.5)
                    polygon([[0, 0], [-14.0, 0], [0, 14.0]]);
            }

            // 7. Placa de tornillos M3 (28 x 2.5 x 14.5 mm)
            translate([col_x - placa_ancho/2, y_placa_frente, z_base_placa])
                cube([placa_ancho, placa_grosor, placa_alto]);
        }

        // Ranura principal centrada en el cuello (Z = 12.2..15.8 mm)
        translate([-ranura_ancho/2, -2.6, -0.1])
            cube([ranura_ancho, 5.2, grosor_z + 1.5]);

        // Embudo de entrada a 45° para autocentrado
        translate([0, -2.5, -0.1])
            linear_extrude(height = grosor_z + 1.5)
            polygon([
                [-ranura_ancho/2 - 1.2, -0.1],
                [ ranura_ancho/2 + 1.2, -0.1],
                [ ranura_ancho/2,        1.6],
                [-ranura_ancho/2,        1.6]
            ]);

        // Correderas M3 calibradas a 3.8 mm desde la base
        for (sx = [col_x - 7.0, col_x + 7.0]) {
            hull() {
                translate([sx - 1.6, y_placa_frente - 1.0, caida_bajo_tornillos])
                    rotate([-90, 0, 0]) cylinder(h = placa_grosor + 2.0, d = slot_diam);
                translate([sx + 1.6, y_placa_frente - 1.0, caida_bajo_tornillos])
                    rotate([-90, 0, 0]) cylinder(h = placa_grosor + 2.0, d = slot_diam);
            }
        }
    }
}

// --- Pinza tumbada plana sobre su cara trasera/lateral para impresión 3D ---
module horquilla_tumbada() {
    translate([0, 0, 14.0])
        rotate([-90, 0, 0])
        horquilla_estatica();
}

// ============================================================
// TANDAS PARA IMPRIMIR POR COLOR (20 piezas por ejército)
// ============================================================

module tanda_piezas_1() {
    for (ix = [-1.5, -0.5, 0.5, 1.5]) {
        translate([ix * 28, -42.0, 0]) peon();
        translate([ix * 28, -14.0, 0]) peon();
    }
    translate([-1.5 * 28,  14.0, 0]) torre();
    translate([-0.5 * 28,  14.0, 0]) torre();
    translate([ 0.5 * 28,  14.0, 0]) torre();
    translate([ 1.5 * 28,  14.0, 0]) alfil();

    translate([-0.5 * 28,  42.0, 0]) alfil();
    translate([ 0.5 * 28,  42.0, 0]) rey();
}

module tanda_piezas_2() {
    for (ix = [-1, 0, 1]) translate([ix * 30, -16, 0]) dama();
    for (ix = [-1, 0, 1]) translate([ix * 30,  16, 0]) caballo();
}

// --- Vista de ensamblaje visual en casillas de 25 mm (para renders de memoria) ---
module ensamblaje_visual() {
    // Rejilla de 3x3 casillas de 25 mm de referencia
    for (ix = [-1 : 1], iy = [-1 : 1]) {
        color((ix + iy) % 2 == 0 ? [0.92, 0.90, 0.85] : [0.22, 0.28, 0.34])
            translate([ix * 25 - 12.5, iy * 25 - 12.5, -2.0])
            cube([25.0, 25.0, 2.0]);
    }
    // Pieza objetivo en casilla central + pinza acoplada en Z = 12.4 mm
    color([0.96, 0.95, 0.92]) torre();
    color([0.15, 0.55, 0.85]) translate([0, 0, 12.4]) horquilla_estatica();

    // Piezas adyacentes (Rey detrás a -25 mm y Dama lateral a +25 mm) para verificar 0 colisiones
    color([0.20, 0.22, 0.25]) translate([0, -25.0, 0]) rey();
    color([0.20, 0.22, 0.25]) translate([25.0, 0, 0]) dama();
}

// --- TANDA ÚNICA: EJÉRCITO COMPLETO EN UNA SOLA CAMA (20 piezas: 140x112 mm) ---
module tanda_ejercito_completo() {
    // Fila 1 y 2: 8 peones
    for (ix = [-2, -1, 0, 1, 2]) {
        if (ix < 2) {
            translate([ix * 28 + 14, -42.0, 0]) peon();
            translate([ix * 28 + 14, -14.0, 0]) peon();
        }
    }
    // Fila 3: 3 torres + 2 alfiles
    translate([-56.0, 14.0, 0]) torre();
    translate([-28.0, 14.0, 0]) torre();
    translate([  0.0, 14.0, 0]) torre();
    translate([ 28.0, 14.0, 0]) alfil();
    translate([ 56.0, 14.0, 0]) alfil();

    // Fila 4: 3 caballos + 2 damas + 1 rey + 1 alfil extra (7 piezas)
    translate([-72.0, 42.0, 0]) caballo();
    translate([-48.0, 42.0, 0]) caballo();
    translate([-24.0, 42.0, 0]) caballo();
    translate([  0.0, 42.0, 0]) dama();
    translate([ 24.0, 42.0, 0]) dama();
    translate([ 48.0, 42.0, 0]) rey();
    translate([ 72.0, 42.0, 0]) alfil();
}

if      (pieza == "ensamblaje")        ensamblaje_visual();
else if (pieza == "tanda_piezas_1")    tanda_piezas_1();
else if (pieza == "tanda_piezas_2")    tanda_piezas_2();
else if (pieza == "horquilla_tumbada") horquilla_tumbada();
else if (pieza == "horquilla")         horquilla_estatica();
else if (pieza == "peon")              peon();
else if (pieza == "torre")             torre();
else if (pieza == "caballo")           caballo();
else if (pieza == "alfil")             alfil();
else if (pieza == "dama")              dama();
else if (pieza == "rey")               rey();
else {
    translate([-62.5, 0, 0]) peon();
    translate([-37.5, 0, 0]) torre();
    translate([-12.5, 0, 0]) caballo();
    translate([ 12.5, 0, 0]) alfil();
    translate([ 37.5, 0, 0]) dama();
    translate([ 62.5, 0, 0]) rey();
    translate([  0.0, -35, 0]) horquilla_estatica();
}