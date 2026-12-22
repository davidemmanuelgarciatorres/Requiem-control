import type { Pos } from './areas';
import type { Rect } from './types';

/** Inicio → Buscar y seleccionar → Ir a especial, como Excel. `objects` (los objetos de dibujo) se resuelve en la
 * página; el resto lo busca el servidor (`POST …/sheets/{sid}/special`). */
export type SpecialKind =
  | 'constants' | 'formulas' | 'blanks' | 'region' | 'objects'
  | 'row_diff' | 'col_diff' | 'precedents' | 'dependents' | 'last_cell' | 'visible' | 'cond_formats' | 'validation';
/** Tipos de valor de Constantes y Fórmulas: números, texto, valores lógicos y errores. */
export type ValueType = 'n' | 's' | 'b' | 'e';
export const VALUE_TYPES: ValueType[] = ['n', 's', 'b', 'e'];

export type SpecialChoice = { kind: SpecialKind; types: ValueType[]; levels: 'direct' | 'all'; same: boolean };
export const DEFAULT_SPECIAL: SpecialChoice = { kind: 'constants', types: [...VALUE_TYPES], levels: 'direct', same: false };

/** Las opciones en dos columnas, como el cuadro de Excel. */
export const SPECIAL_COLUMNS: SpecialKind[][] = [
  ['constants', 'formulas', 'blanks', 'region', 'objects'],
  ['row_diff', 'col_diff', 'precedents', 'dependents', 'last_cell', 'visible', 'cond_formats', 'validation'],
];

export type SpecialRequest = {
  kind: Exclude<SpecialKind, 'objects'>;
  types: ValueType[];
  ranges?: number[][];
  active: [number, number];
  levels: 'direct' | 'all';
  same: boolean;
};
export type SpecialResult = { revision: number; areas: [number, number, number, number][]; cells: number };

/** Lo que se manda al servidor. Con una sola celda elegida (`single`), no van rangos: como Excel, se busca en toda la
 * hoja usada (y en la región actual, para las diferencias); con un rango o varias áreas, solo dentro de lo elegido. */
export function specialRequest(choice: SpecialChoice, areas: Rect[], active: Pos, single: boolean): SpecialRequest {
  if (choice.kind === 'objects') throw new Error('Los objetos se eligen en la página.');
  const usesTypes = choice.kind === 'constants' || choice.kind === 'formulas';
  return {
    kind: choice.kind,
    types: usesTypes ? choice.types : [...VALUE_TYPES],
    ...(single ? {} : { ranges: areas.map((x) => [x.r0, x.c0, x.r1, x.c1]) }),
    active: [active.r, active.c],
    levels: choice.levels,
    same: choice.same,
  };
}

/** Lo que pide cada opción para poder buscar (Constantes y Fórmulas, al menos un tipo de valor). */
export const canSearch = (choice: SpecialChoice): boolean =>
  (choice.kind !== 'constants' && choice.kind !== 'formulas') || choice.types.length > 0;

export const toRects = (list: [number, number, number, number][]): Rect[] => list.map(([r0, c0, r1, c1]) => ({ r0, c0, r1, c1 }));
