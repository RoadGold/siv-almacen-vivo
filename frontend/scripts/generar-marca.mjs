/*
 * Genera los recursos de marca de «Molinera Sequeiros» que usa la interfaz.
 *
 * Los originales viven en `frontend/marca/originales/` (PNG de 3 MB, sin
 * comprimir) y aquí se convierten en WebP livianos para `frontend/public/marca/`.
 *
 *   node scripts/generar-marca.mjs
 *
 * Salidas (frontend/public/marca/):
 *
 *   horizontal-claro-360.webp    360x120   versión para la cabecera
 *   horizontal-claro-640.webp    640x213   versión de mayor resolución
 *   horizontal-oscuro-360.webp   360x120   fondo verde opaco
 *   horizontal-oscuro-640.webp   640x213   fondo verde opaco
 *   acceso-claro.webp            1200x400  horizontal grande del inicio de sesión
 *   acceso-oscuro.webp           1200x400  horizontal grande del inicio de sesión
 *   sello-claro.webp             256x256   sello circular, fondo transparente
 *   sello-oscuro.webp            256x256   sello circular sobre disco crema
 *   favicon.png                  32x32     icono del navegador
 *   apple-touch-icon.png         180x180   icono para iOS
 *
 * El script es idempotente: se puede volver a ejecutar cuando cambien los
 * originales sin tocar nada más.
 */

import { mkdir } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import sharp from 'sharp';

const RAIZ = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const ORIGENES = join(RAIZ, 'frontend', 'marca', 'originales');
const DESTINO = join(RAIZ, 'frontend', 'public', 'marca');

/** Verde de marca medido en el original oscuro (esquina superior izquierda). */
const VERDE = { r: 13, g: 89, b: 57 };
/** Crema del tema oscuro: el disco sobre el que se apoya el sello. */
const CREMA = { r: 244, g: 247, b: 243 };
/** Blanco del original claro. */
const BLANCO = { r: 255, g: 255, b: 255 };

const CALIDAD_WEBP = 90;

/** ¿Es un pixel casi blanco? (el fondo del sello original). */
function esBlanco(r, g, b, tolerancia = 16) {
  return r >= 255 - tolerancia && g >= 255 - tolerancia && b >= 255 - tolerancia;
}

/**
 * Marca como transparentes los píxeles blancos conectados con el borde.
 *
 * Se usa un relleno por inundación (no un simple «quitar el blanco»): así el
 * anillo y las aves blancas del dibujo, que están encerrados por el verde,
 * se conservan intactos.
 */
function marcarFondoTransparente(rgba, ancho, alto) {
  const total = ancho * alto;
  const alpha = new Uint8Array(total).fill(255);
  const visitados = new Uint8Array(total);
  const cola = new Int32Array(total);
  let cabeza = 0;
  let colaFin = 0;

  const encolar = (indice) => {
    if (visitados[indice]) return;
    visitados[indice] = 1;
    const i = indice * 4;
    if (!esBlanco(rgba[i], rgba[i + 1], rgba[i + 2])) return;
    visitados[indice] = 1;
    alpha[indice] = 0;
    cola[colaFin++] = indice;
  };

  for (let x = 0; x < ancho; x += 1) {
    encolar(x);
    encolar((alto - 1) * ancho + x);
  }
  for (let y = 0; y < alto; y += 1) {
    encolar(y * ancho);
    encolar(y * ancho + ancho - 1);
  }

  while (cabeza < colaFin) {
    const indice = cola[cabeza++];
    const x = indice % ancho;
    const y = (indice - x) / ancho;
    if (x > 0) encolar(indice - 1);
    if (x < ancho - 1) encolar(indice + 1);
    if (y > 0) encolar(indice - ancho);
    if (y < alto - 1) encolar(indice + ancho);
  }

  // Recupera el borde suavizado: los píxeles de transición entre el blanco y
  // el verde se pintaron como fondo, pero tienen color propio.
  const corregidos = Uint8Array.from(alpha);
  for (let y = 1; y < alto - 1; y += 1) {
    for (let x = 1; x < ancho - 1; x += 1) {
      const indice = y * ancho + x;
      if (alpha[indice] !== 0) continue;
      const i = indice * 4;
      if (esBlanco(rgba[i], rgba[i + 1], rgba[i + 2], 40)) continue;
      const vecinos = [
        alpha[indice - 1],
        alpha[indice + 1],
        alpha[indice - ancho],
        alpha[indice + ancho],
      ];
      if (vecinos.some((a) => a === 255)) corregidos[indice] = 255;
    }
  }

  for (let indice = 0; indice < total; indice += 1) {
    rgba[indice * 4 + 3] = corregidos[indice];
  }
  return rgba;
}

/** Prepara el sello original: RGB con canal alfa y el fondo descartado. */
async function selloOriginal() {
  const archivo = join(ORIGENES, 'logo.png');
  const { data, info } = await sharp(archivo).ensureAlpha().raw().toBuffer({ resolveWithObject: true });
  marcarFondoTransparente(data, info.width, info.height);
  return { data, info };
}

/** Genera un horizontal de un tamaño exacto, sin deformar el original. */
async function horizontal(archivo, ancho, alto, fondo) {
  return sharp(archivo)
    .resize(ancho, alto, {
      fit: 'cover',
      position: 'centre',
      background: fondo,
    })
    .webp({ quality: CALIDAD_WEBP, effort: 6 })
    .toBuffer();
}

async function escribir(nombre, buffer) {
  const destino = join(DESTINO, nombre);
  await sharp(buffer).toFile(destino);
  return destino;
}

async function principal() {
  await mkdir(DESTINO, { recursive: true });

  const claro = join(ORIGENES, 'modo_claro.png');
  const oscuro = join(ORIGENES, 'modo_oscuro.png');

  // --- Horizontales ------------------------------------------------------
  const horizontales = [
    ['horizontal-claro-360.webp', await horizontal(claro, 360, 120, BLANCO)],
    ['horizontal-claro-640.webp', await horizontal(claro, 640, 213, BLANCO)],
    ['horizontal-oscuro-360.webp', await horizontal(oscuro, 360, 120, VERDE)],
    ['horizontal-oscuro-640.webp', await horizontal(oscuro, 640, 213, VERDE)],
    ['acceso-claro.webp', await horizontal(claro, 1200, 400, BLANCO)],
    ['acceso-oscuro.webp', await horizontal(oscuro, 1200, 400, VERDE)],
  ];
  for (const [nombre, buffer] of horizontales) {
    await escribir(nombre, buffer);
  }

  // --- Sello circular ----------------------------------------------------
  const { data, info } = await selloOriginal();
  const sello = sharp(data, { raw: { width: info.width, height: info.height, channels: 4 } });

  // Claro: el sello tal cual, con el fondo transparente.
  await escribir(
    'sello-claro.webp',
    await sello
      .clone()
      .resize(256, 256, { fit: 'inside' })
      .webp({ quality: CALIDAD_WEBP, effort: 6 })
      .toBuffer(),
  );

  // Oscuro: el sello sobre un disco crema, para que el anillo verde no se
  // funda con el fondo oscuro de la cabecera.
  const lado = info.width;
  const circulo = Buffer.from(
    `<svg width="${lado}" height="${lado}">` +
      `<circle cx="${lado / 2}" cy="${lado / 2}" r="${lado / 2}" ` +
      `fill="rgb(${CREMA.r},${CREMA.g},${CREMA.b})"/></svg>`,
  );
  const selloReducido = await sello
    .clone()
    .resize(Math.round(lado * 0.9))
    .png()
    .toBuffer();

  const disco = await sharp({
    create: {
      width: lado,
      height: lado,
      channels: 4,
      background: { r: 0, g: 0, b: 0, alpha: 0 },
    },
  })
    .composite([
      { input: circulo, top: 0, left: 0 },
      { input: selloReducido, gravity: 'centre' },
    ])
    .png()
    .toBuffer();

  await escribir(
    'sello-oscuro.webp',
    await sharp(disco)
      .resize(256, 256, { fit: 'inside' })
      .webp({ quality: CALIDAD_WEBP, effort: 6 })
      .toBuffer(),
  );

  // --- Iconos ------------------------------------------------------------
  await sharp(await sello.clone().resize(32, 32, { fit: 'inside' }).png().toBuffer()).toFile(
    join(DESTINO, 'favicon.png'),
  );
  await sharp(await sello.clone().resize(180, 180, { fit: 'inside' }).png().toBuffer()).toFile(
    join(DESTINO, 'apple-touch-icon.png'),
  );

  console.log(`✔ Recursos de marca generados en ${DESTINO}`);
}

principal().catch((error) => {
  console.error('✖ No se pudieron generar los recursos de marca:', error);
  process.exitCode = 1;
});
