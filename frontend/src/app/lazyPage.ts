import { lazy, type ComponentType } from 'react';

type PageOf<C> = C extends ComponentType<infer P> ? ComponentType<P> : never;

/**
 * Carga una página solo cuando se abre (un fragmento por sección): la primera carga baja mucho menos código.
 * Las páginas usan exportaciones con nombre, así que se adapta al «default» que pide React.lazy.
 */
export function lazyPage<M, K extends keyof M>(load: () => Promise<M>, name: K) {
  return lazy(async () => ({ default: (await load())[name] as unknown as PageOf<M[K]> }));
}
