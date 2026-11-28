/**
 * Pruebas de los recursos de marca: qué archivo se usa en cada tema y cuándo
 * el horizontal de la cabecera cede el paso al sello circular.
 */

import { describe, expect, it } from 'vitest';
import {
  ALTO_HORIZONTAL,
  ANCHO_HORIZONTAL,
  HOLGURA_HORIZONTAL,
  RECURSOS,
  cabeHorizontal,
  recursoAcceso,
  recursoHorizontal,
  recursoSello,
} from './recursos';

describe('recursos de marca', () => {
  it('cada tema tiene su propio archivo', () => {
    expect(recursoHorizontal('claro')).toBe(RECURSOS.horizontal.claro[640]);
    expect(recursoHorizontal('oscuro')).toBe(RECURSOS.horizontal.oscuro[640]);
    expect(recursoSello('claro')).toBe(RECURSOS.sello.claro);
    expect(recursoSello('oscuro')).toBe(RECURSOS.sello.oscuro);
    expect(recursoAcceso('claro')).toBe(RECURSOS.acceso.claro);
    expect(recursoAcceso('oscuro')).toBe(RECURSOS.acceso.oscuro);
  });

  it('los archivos son distintos entre temas', () => {
    expect(recursoSello('claro')).not.toBe(recursoSello('oscuro'));
    expect(recursoAcceso('claro')).not.toBe(recursoAcceso('oscuro'));
    expect(recursoHorizontal('claro')).not.toBe(recursoHorizontal('oscuro'));
  });

  it('el horizontal mantiene la proporción del original (3:1)', () => {
    expect(ANCHO_HORIZONTAL).toBe(ALTO_HORIZONTAL * 3);
  });
});

describe('el horizontal de la cabecera', () => {
  it('entra cuando hay espacio de sobra', () => {
    expect(cabeHorizontal(600)).toBe(true);
  });

  it('cede el paso al sello cuando falta espacio', () => {
    expect(cabeHorizontal(ANCHO_HORIZONTAL + HOLGURA_HORIZONTAL - 1)).toBe(false);
  });

  it('justo en el límite mínimo entra', () => {
    expect(cabeHorizontal(ANCHO_HORIZONTAL + HOLGURA_HORIZONTAL)).toBe(true);
  });

  it('con una ventana muy estrecha no cabe', () => {
    expect(cabeHorizontal(0)).toBe(false);
    expect(cabeHorizontal(120)).toBe(false);
  });
});
