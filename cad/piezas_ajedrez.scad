// ============================================================
// MAGIC CHESS v6.3 - ZERO-SUPPORT STAUNTON + RANURA FONDO ANCHO
// ============================================================

pieza = "placa_tornillos_prueba";
$fn = 64;

// --- Parámetros calibrables de la horquilla ---
ranura_ancho       = 6.2;   // Ancho en la garganta de entrada (mm)
ranura_fondo_ancho = 6.7;   // Ancho en la parte más profunda (+0.5 mm de holgura)
pua_ancho          = 2.45;  // Ancho total cabezal = 11.1 mm (pared mínima 2.2 mm al fondo)
grosor_z           = 3.2;

// --- Cotas mecánicas comunes de las piezas ---
iman_diam   = 5.25;
iman_prof   = 2.25;
cuello_diam = 5.0;
cuello_z0   = 12.0;
cuello_z1   = 15.6;

module base_comun(d_base = 14.6) {
    difference() {
        union() {
            cylinder(h = 0.6, d1 = d_base - 0.8, d2 = d_base);
            translate([0, 0, 0.6]) cylinder(h = 1.5, d = d_base);
            translate([0, 0, 2.1]) cylinder(h = 0.7, d1 = d_base, d2 = d_base - 2.2);
        }
        translate([0, 0, -0.1]) cylinder(h = iman_prof + 0.1, d = iman_diam);
    }
}

module cuello_v6(d_inf = 8.2, d_sup = 8.2) {
    translate([0, 0, cuello_z0 - 1.0]) cylinder(h = 1.1, d1 = d_inf, d2 = cuello_diam);
    translate([0, 0, cuello_z0])       cylinder(h = cuello_z1 - cuello_z0, d = cuello_diam);
    translate([0, 0, cuello_z1 - 0.1]) cylinder(h = 1.9, d1 = cuello_diam, d2 = d_sup);
}

// --- 1. PEÓN (0 soportes) ---
module peon() {
    base_comun(13.6);
    translate([0, 0, 2.6]) cylinder(h = 8.6, d1 = 11.2, d2 = 7.6);
    cuello_v6(8.2, 8.2);
    translate([0, 0, 17.3]) cylinder(h = 1.0, d1 = 8.2, d2 = 9.8);
    translate([0, 0, 18.2]) cylinder(h = 0.7, d1 = 9.8, d2 = 7.8);
    translate([0, 0, 21.7]) sphere(d = 9.6);
}

// --- 2. TORRE (0 soportes) ---
module torre() {
    base_comun(14.6);
    translate([0, 0, 2.6]) cylinder(h = 2.0, d1 = 12.4, d2 = 11.0);
    translate([0, 0, 4.5]) cylinder(h = 6.7, d1 = 11.0, d2 = 8.4);
    cuello_v6(8.4, 8.2);

    translate([0, 0, 17.3]) cylinder(h = 1.8, d1 = 8.2, d2 = 10.8);
    difference() {
        translate([0, 0, 19.0]) cylinder(h = 6.4, d = 10.8);
        translate([0, 0, 23.2]) cylinder(h = 2.4, d = 7.2);
        for (ang = [0, 90]) {
            rotate([0, 0, ang]) translate([-7.0, -1.4, 23.6]) cube([14.0, 2.8, 2.0]);
        }
    }
}

// --- 3. CABALLO (0 soportes) ---
module caballo() {
    base_comun(14.6);
    translate([0, 0, 2.6]) cylinder(h = 2.0, d1 = 12.4, d2 = 10.6);
    translate([0, 0, 4.5]) cylinder(h = 6.7, d1 = 10.6, d2 = 8.4);
    cuello_v6(8.4, 8.2);

    translate([0, 0, 17.3])
    scale([0.85, 0.85, 0.56]) {
        difference() {
            intersection() {
                rotate([90, 0, 90])
                    linear_extrude(height = 10.0, center = true)
                    polygon([
                        [-3.6,  0.0], [ 3.8,  0.0], [ 3.0,  4.5], [ 2.6,  7.5],
                        [ 4.2,  9.5], [ 5.6, 11.3], [ 5.8, 12.8], [ 4.5, 15.2],
                        [ 2.0, 18.2], [-0.8, 19.6], [-3.0, 17.2], [-4.8, 12.8],
                        [-5.4,  8.0], [-5.0,  3.5]
                    ]);
                hull() {
                    translate([0, -0.4,  0.5]) scale([0.82, 1.0, 1.0]) cylinder(h = 1.5, d = 10.6);
                    translate([0, -1.4, 11.5]) scale([0.66, 1.0, 1.0]) cylinder(h = 4.0, d = 11.2);
                    translate([0, -1.0, 18.5]) scale([0.62, 1.0, 1.0]) cylinder(h = 2.5, d = 8.4);
                    translate([0,  5.0, 11.8]) scale([0.44, 1.0, 1.0]) sphere(d = 5.8);
                }
            }
            for (i = [0 : 4]) {
                tz = 4.0 + i * 3.1;
                ty = -4.9 + i * 0.35;
                translate([0, ty, tz]) rotate([-18 + i * 3, 0, 0]) cube([12.0, 1.8, 0.65], center = true);
            }
            for (lado = [-1, 1]) {
                translate([lado * 2.55, 1.8, 15.6]) scale([0.5, 1.2, 0.8]) sphere(d = 1.6, $fn = 24);
                translate([lado * 1.15, 5.2, 12.4]) sphere(d = 0.9, $fn = 20);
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

// --- 4. ALFIL STAUNTON DE MITRA (0 soportes) ---
module alfil() {
    base_comun(14.6);
    translate([0, 0, 2.6]) cylinder(h = 1.8, d1 = 12.2, d2 = 10.6);
    translate([0, 0, 4.3]) cylinder(h = 6.9, d1 = 10.6, d2 = 8.2);
    cuello_v6(8.2, 8.2);

    translate([0, 0, 17.3]) cylinder(h = 1.1, d1 = 8.2, d2 = 10.0);
    translate([0, 0, 18.3]) cylinder(h = 0.7, d1 = 10.0, d2 = 7.6);

    difference() {
        union() {
            translate([0, 0, 18.9])
                rotate_extrude($fn = 64)
                polygon([
                    [0.0, 0.0], [3.8, 0.0], [4.5, 1.8], [4.6, 3.2],
                    [4.0, 5.0], [2.8, 6.6], [1.4, 7.8], [0.0, 8.4]
                ]);
            translate([0, 0, 27.5]) sphere(d = 2.4, $fn = 32);
        }
        translate([2.2, 0, 23.6])
            rotate([0, -35, 0])
            cube([4.8, 12.0, 0.95], center = true);
    }
}

// --- 5. DAMA (0 soportes) ---
module dama() {
    base_comun(15.0);
    translate([0, 0, 2.6]) cylinder(h = 8.6, d1 = 12.6, d2 = 8.4);
    cuello_v6(8.4, 8.2);
    translate([0, 0, 17.3]) cylinder(h = 1.2, d1 = 8.2, d2 = 10.2);
    translate([0, 0, 18.4]) cylinder(h = 0.7, d1 = 10.2, d2 = 8.6);

    difference() {
        translate([0, 0, 19.0]) cylinder(h = 6.0, d1 = 8.6, d2 = 11.2);
        translate([0, 0, 23.0]) cylinder(h = 2.2, d = 8.0);
        for (ang = [0 : 45 : 135]) {
            rotate([0, 0, ang]) translate([-7.5, -1.0, 23.4]) cube([15.0, 2.0, 2.0]);
        }
    }
    translate([0, 0, 22.8]) cylinder(h = 3.2, d1 = 7.6, d2 = 6.2);
    translate([0, 0, 26.8]) sphere(d = 3.2);
}

// --- 6. REY (0 soportes, cruz Staunton reforzada) ---
module rey() {
    base_comun(15.4);
    translate([0, 0, 2.6]) cylinder(h = 8.6, d1 = 13.0, d2 = 8.8);
    cuello_v6(8.6, 8.2);
    translate([0, 0, 17.3]) cylinder(h = 1.3, d1 = 8.2, d2 = 10.4);
    translate([0, 0, 18.5]) cylinder(h = 0.7, d1 = 10.4, d2 = 8.8);
    translate([0, 0, 19.1]) cylinder(h = 6.0, d1 = 8.8, d2 = 11.4);
    translate([0, 0, 25.0]) cylinder(h = 1.0, d1 = 11.4, d2 = 7.0);

    // Pedestal sobre la corona para asentar bien la cruz
    translate([0, 0, 25.8]) cylinder(h = 0.6, d1 = 7.0, d2 = 4.6);

    // Cruz Staunton 0 soportes (espesor Y = 2.4 mm)
    translate([0, 0, 26.2]) {
        // Poste vertical (Z = 26.2 a Z = 32.0)
        translate([-1.2, -1.2, 0.0]) cube([2.4, 2.4, 5.8]);
        // Remate biselado superior (Z = 32.0 a Z = 32.4)
        hull() {
            translate([-1.2, -1.2, 5.7]) cube([2.4, 2.4, 0.1]);
            translate([-0.8, -0.8, 6.2]) cube([1.6, 1.6, 0.1]);
        }
        // Cartelas a 45° bajo los brazos (sin voladizo de 90°)
        hull() {
            translate([-1.2, -1.2, 1.4]) cube([2.4, 2.4, 0.1]);
            translate([-3.4, -1.2, 2.8]) cube([6.8, 2.4, 0.1]);
        }
        // Travesaño horizontal recto y bien definido
        translate([-3.4, -1.2, 2.8]) cube([6.8, 2.4, 1.8]);
    }
}

// --- PINZA COMPLETA v6.2 ---
module horquilla_estatica() {
    ancho_total    = ranura_ancho + 2 * pua_ancho;
    col_x          = 0.0;
    largo_cabezal  = 15.2;
    largo_ranura   = 10.4;
    col_y          = largo_cabezal - 0.7;
    col_ancho_bajo = 5.2;
    col_fondo_bajo = 4.4;
    col_ancho_alto = 12.0;
    col_fondo_alto = 12.0;
    z_fin_piezas   = 20.0;

    caida_bajo_tornillos = 120.0;
    retroceso_trasero    = 36.0;
    subida_puente        = 35.0;
    avance_delantero     = 54.0;
    altura_techo         = caida_bajo_tornillos + subida_puente;

    placa_ancho          = 22.0;
    placa_grosor         = 1.4;
    base_inferior_alto   = 1.8;
    borde_bajo_tornillo  = 3.8;
    slot_diam            = 3.5;
    placa_alto           = 15.5;

    z_base_placa    = caida_bajo_tornillos - (borde_bajo_tornillo + slot_diam / 2.0);
    y_col_delantera = col_y;
    y_placa_trasera = y_col_delantera + avance_delantero;
    y_placa_frente  = y_placa_trasera - placa_grosor;
    y_subida_atras  = y_placa_trasera + retroceso_trasero;

    difference() {
        union() {
            translate([-ancho_total/2, -2.5, 0])
                cube([ancho_total, largo_cabezal, grosor_z]);

            for (sx = [-ranura_ancho/2 - pua_ancho/2, ranura_ancho/2 + pua_ancho/2]) {
                translate([sx, largo_ranura / 2 - 2.0, grosor_z])
                    rotate([90, 0, 0]) scale([1, 0.35, 1])
                    cylinder(h = largo_ranura, d = 1.4, center = true, $fn = 24);
            }

            hull() {
                translate([-ancho_total/2, largo_cabezal - 4.0, 0])
                    cube([ancho_total, 1.5, grosor_z]);
                translate([col_x - col_ancho_bajo/2, y_col_delantera - col_fondo_bajo/2, 0])
                    cube([col_ancho_bajo, col_fondo_bajo, grosor_z + 2.5]);
            }
            translate([col_x - col_ancho_bajo/2, y_col_delantera - col_fondo_bajo/2, 0])
                cube([col_ancho_bajo, col_fondo_bajo, z_fin_piezas]);
            hull() {
                translate([col_x - col_ancho_bajo/2, y_col_delantera - col_fondo_bajo/2, z_fin_piezas - 0.1])
                    cube([col_ancho_bajo, col_fondo_bajo, 0.1]);
                translate([col_x - col_ancho_alto/2, y_col_delantera - col_fondo_alto/2, z_fin_piezas + 8.0])
                    cube([col_ancho_alto, col_fondo_alto, 0.1]);
            }
            translate([col_x - col_ancho_alto/2, y_col_delantera - col_fondo_alto/2, z_fin_piezas + 8.0])
                cube([col_ancho_alto, col_fondo_alto, altura_techo - (z_fin_piezas + 8.0)]);
            hull() {
                translate([col_x - col_ancho_alto/2, y_col_delantera - col_fondo_alto/2, altura_techo - 10.0])
                    cube([col_ancho_alto, col_fondo_alto, 10.0]);
                translate([col_x - placa_ancho/2, y_subida_atras - col_fondo_alto/2, altura_techo - 10.0])
                    cube([placa_ancho, col_fondo_alto, 10.0]);
            }
            for (sx = [col_x - col_ancho_alto/2, col_x + col_ancho_alto/2 - 3.0]) {
                translate([sx, y_col_delantera + col_fondo_alto/2, altura_techo - 10.0])
                    rotate([90, 0, 90]) linear_extrude(height = 3.0)
                    polygon([[0, 0], [18.0, 0], [0, -18.0]]);
            }
            translate([col_x - placa_ancho/2, y_subida_atras - col_fondo_alto/2, z_base_placa])
                cube([placa_ancho, col_fondo_alto, altura_techo - z_base_placa]);
            for (sx = [col_x - placa_ancho/2, col_x + placa_ancho/2 - 3.5]) {
                translate([sx, y_subida_atras - col_fondo_alto/2, altura_techo - 10.0])
                    rotate([90, 0, 90]) linear_extrude(height = 3.5)
                    polygon([[0, 0], [-16.0, 0], [0, -16.0]]);
            }
            translate([col_x - placa_ancho/2, y_placa_frente, z_base_placa])
                cube([placa_ancho, retroceso_trasero + placa_grosor + col_fondo_alto/2, base_inferior_alto]);
            for (sx = [col_x - placa_ancho/2, col_x + placa_ancho/2 - 3.5]) {
                translate([sx, y_subida_atras - col_fondo_alto/2, z_base_placa + base_inferior_alto])
                    rotate([90, 0, 90]) linear_extrude(height = 3.5)
                    polygon([[0, 0], [-14.0, 0], [0, 14.0]]);
            }
            translate([col_x - placa_ancho/2, y_placa_frente, z_base_placa])
                cube([placa_ancho, placa_grosor, placa_alto]);
        }

        ranura_horquilla(largo_ranura);

        for (sx = [col_x - 7.0, col_x + 7.0]) {
            hull() {
                translate([sx - 1.1, y_placa_frente - 1.0, caida_bajo_tornillos + 2.0]) rotate([-90, 0, 0]) cylinder(h = placa_grosor + 2.0, d = slot_diam);
                translate([sx + 1.1, y_placa_frente - 1.0, caida_bajo_tornillos + 2.0]) rotate([-90, 0, 0]) cylinder(h = placa_grosor + 2.0, d = slot_diam);
            }
        }
    }
}

module horquilla_tumbada() {
    translate([0, 0, 11.0]) rotate([-90, 0, 0]) horquilla_estatica();
}

module tanda_ejercito_completo() {
    for (ix = [-2, -1, 0, 1, 2]) {
        if (ix < 2) {
            translate([ix * 28 + 14, -42.0, 0]) peon();
            translate([ix * 28 + 14, -14.0, 0]) peon();
        }
    }
    translate([-56.0, 14.0, 0]) torre();
    translate([-28.0, 14.0, 0]) torre();
    translate([  0.0, 14.0, 0]) torre();
    translate([ 28.0, 14.0, 0]) alfil();
    translate([ 56.0, 14.0, 0]) alfil();

    translate([-72.0, 42.0, 0]) caballo();
    translate([-48.0, 42.0, 0]) caballo();
    translate([-24.0, 42.0, 0]) caballo();
    translate([  0.0, 42.0, 0]) dama();
    translate([ 24.0, 42.0, 0]) dama();
    translate([ 48.0, 42.0, 0]) rey();
    translate([ 72.0, 42.0, 0]) alfil();
}

// --- CABEZAL DE PRUEBA (Aspas x2 + fondo más ancho 6.7 mm + eje Z fino) ---
module enganche_pinza_prueba() {
    ancho_total    = ranura_ancho + 2 * pua_ancho; // 11.1 mm
    largo_cabezal  = 15.2;  // Aspas el doble de largas
    largo_ranura   = 10.4;  // Ranura doble de larga
    col_y          = largo_cabezal - 0.7;
    col_ancho_bajo = 5.2;
    col_fondo_bajo = 4.4;
    alto_eje_z     = 24.0;

    difference() {
        union() {
            translate([-ancho_total/2, -2.5, 0])
                cube([ancho_total, largo_cabezal, grosor_z]);

            for (sx = [-ranura_ancho/2 - pua_ancho/2, ranura_ancho/2 + pua_ancho/2]) {
                translate([sx, largo_ranura / 2 - 2.0, grosor_z])
                    rotate([90, 0, 0]) scale([1, 0.35, 1])
                    cylinder(h = largo_ranura, d = 1.4, center = true, $fn = 24);
            }

            hull() {
                translate([-ancho_total/2, largo_cabezal - 4.0, 0])
                    cube([ancho_total, 1.5, grosor_z]);
                translate([-col_ancho_bajo/2, col_y - col_fondo_bajo/2, 0])
                    cube([col_ancho_bajo, col_fondo_bajo, grosor_z + 2.5]);
            }

            translate([-col_ancho_bajo/2, col_y - col_fondo_bajo/2, 0])
                cube([col_ancho_bajo, col_fondo_bajo, alto_eje_z]);
        }

        ranura_horquilla(largo_ranura);
    }
}

module tanda_prueba_completa() {
    translate([-34.0, -17.0, 0]) peon();
    translate([  0.0, -17.0, 0]) torre();
    translate([ 34.0, -17.0, 0]) caballo();

    translate([-34.0,  17.0, 0]) alfil();
    translate([  0.0,  17.0, 0]) dama();
    translate([ 34.0,  17.0, 0]) rey();

    translate([ 66.0, -8.0, 0]) enganche_pinza_prueba();
}


// --- PLACA DE PRUEBA v6.3: FORMA EN L (14 mm entre centros, pared 4.5 mm, base 2.0 mm x 5.0 mm saliente) ---
module placa_tornillos_prueba() {
    ancho_placa          = 22.0;  // Igual que antes
    alto_placa           = 15.5;  // Igual que antes
    grosor_pared         = 4.5;   // Antes 1.4 mm
    labio_alto           = 2.0;   // Grosor de la base (antes 1.8 mm)
    labio_saliente       = 5.0;   // Pestaña libre de 5.0 mm (medio centímetro)
    labio_fondo          = grosor_pared + labio_saliente; // 9.5 mm totales
    altura_huecos        = 7.6;   // Misma altura desde la base (Y = 0)
    diam_tornillo        = 2.5;   // Antes 3.5 mm (-1.0 mm de alto)
    slot_medio_recorrido = 0.1;   // Antes 1.1 mm -> ancho total 2.7 mm (-3.0 mm)

    difference() {
        union() {
            // Pared donde entran los tornillos (apoyada plana en Z = 0 para 0 soportes)
            translate([-ancho_placa / 2, 0, 0])
                cube([ancho_placa, alto_placa, grosor_pared]);
            // Base inferior en L (grosor 2.0 mm, sobresale 5.0 mm desde la pared)
            translate([-ancho_placa / 2, 0, 0])
                cube([ancho_placa, labio_alto, labio_fondo]);
        }
        // Huecos ajustados a 14.0 mm entre centros (X = -7.0 y +7.0)
        for (sx = [-7.0, 7.0]) {
            hull() {
                translate([sx - slot_medio_recorrido, altura_huecos, -0.5])
                    cylinder(h = grosor_pared + 1.0, d = diam_tornillo, $fn = 32);
                translate([sx + slot_medio_recorrido, altura_huecos, -0.5])
                    cylinder(h = grosor_pared + 1.0, d = diam_tornillo, $fn = 32);
            }
        }
    }
}


// --- EJÉRCITO COMPLETO DE 16 PIEZAS (UN BANDO) EN CUADRÍCULA ---
module ejercito_16_piezas() {
    paso = 34.0;
    // Fila 1 (Y = -51): 4 Peones
    for (i = [0:3]) translate([(i - 1.5) * paso, -1.5 * paso, 0]) peon();
    // Fila 2 (Y = -17): 4 Peones
    for (i = [0:3]) translate([(i - 1.5) * paso, -0.5 * paso, 0]) peon();
    // Fila 3 (Y = +17): 2 Torres + 2 Caballos
    translate([-1.5 * paso, 0.5 * paso, 0]) torre();
    translate([-0.5 * paso, 0.5 * paso, 0]) caballo();
    translate([ 0.5 * paso, 0.5 * paso, 0]) caballo();
    translate([ 1.5 * paso, 0.5 * paso, 0]) torre();
    // Fila 4 (Y = +51): 2 Alfiles + Dama + Rey
    translate([-1.5 * paso, 1.5 * paso, 0]) alfil();
    translate([-0.5 * paso, 1.5 * paso, 0]) dama();
    translate([ 0.5 * paso, 1.5 * paso, 0]) rey();
    translate([ 1.5 * paso, 1.5 * paso, 0]) alfil();
}


// --- TANDA NOCTURNA: 16 PIEZAS + HORQUILLA TUMBADA AL LADO ---
module tanda_16_y_horquilla() {
    ejercito_16_piezas();
    // Horquilla tumbada plana (Z=0) colocada a la derecha del ejército sin tocarse
    translate([105.0, -55.0, 11.0])
        rotate([-90, 0, 0])
        horquilla_estatica();
}

if      (pieza == "tanda_16_y_horquilla")    tanda_16_y_horquilla();
else if      (pieza == "ejercito_16_piezas")      ejercito_16_piezas();
else if      (pieza == "placa_tornillos_prueba")  placa_tornillos_prueba();
else if      (pieza == "cabezal_prueba")          enganche_pinza_prueba();
else if (pieza == "tanda_prueba_completa")   tanda_prueba_completa();
else if (pieza == "tanda_ejercito_completo") tanda_ejercito_completo();
else if (pieza == "horquilla_tumbada")       horquilla_tumbada();
else if (pieza == "horquilla")               horquilla_estatica();
else if (pieza == "peon")                    peon();
else if (pieza == "torre")                   torre();
else if (pieza == "caballo")                 caballo();
else if (pieza == "alfil")                   alfil();
else if (pieza == "dama")                    dama();
else if (pieza == "rey")                     rey();
else                                         cabezal_prueba();