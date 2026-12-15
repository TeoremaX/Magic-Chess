// Consola HMI inclinada para Seeed Round Display (Ø 39 mm) + Encoder EC11
// Imprimir boca abajo (frontal en Z=0) sin soportes

$fn = 96;

ancho = 92;
alto  = 56;
prof_inf = 12;   // Profundidad en el borde inferior (Z)
prof_sup = 46;   // Profundidad en el borde superior (Z) -> inclinación ~31°
pared = 2.4;

// Posiciones X, Y en el frontal
pant_x = 28;
pant_y = 28;
enc_x  = 69;
enc_y  = 28;

module cuerpo_exterior() {
    hull() {
        // Cara frontal en Z=0 con esquinas redondeadas
        for (x = [5, ancho - 5], y = [5, alto - 5]) {
            translate([x, y, 0]) cylinder(r = 5, h = 1);
        }
        // Base trasera inclinada
        for (x = [5, ancho - 5]) {
            translate([x, 5, prof_inf - 1]) cylinder(r = 5, h = 1);
            translate([x, alto - 5, prof_sup - 1]) cylinder(r = 5, h = 1);
        }
    }
}

difference() {
    cuerpo_exterior();

    // 1. Vaciado interior trasero (dejando pared frontal de 2.4 mm y paredes laterales de 2.6 mm)
    translate([2.6, 2.6, pared])
        cube([ancho - 5.2, alto - 5.2, prof_sup]);

    // 2. Ventana frontal pantalla (deja ver los 32.5 mm activos y retiene el disco de 39 mm)
    translate([pant_x, pant_y, -0.1])
        cylinder(d = 34.5, h = pared + 0.2);

    // 3. Rebaje trasero de encaje exacto para el disco de la Round Display (39 mm + holgura)
    translate([pant_x, pant_y, 1.2])
        cylinder(d = 39.6, h = 8.0);

    // 4. Taladro pasante para el eje roscado M7 del encoder EC11
    translate([enc_x, enc_y, -0.1])
        cylinder(d = 7.3, h = pared + 0.2);

    // 5. Ranura trasera superior para salida limpia de cables Dupont / USB
    translate([ancho/2 - 14, alto - 6, prof_sup - 12])
        cube([28, 8, 14]);
}