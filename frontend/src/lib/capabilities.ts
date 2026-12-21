import { useApiResource } from './useApi';

/** Qué servicios externos funcionan en el servidor (público, solo sí/no): Google, la IA real y el correo. */
export type Capabilities = { google: boolean; ai: boolean; email: boolean };

/** `null` mientras no se sabe; quien lo use decide qué hacer en la duda. */
export function useCapabilities(enabled = true): Capabilities | null {
  return useApiResource<Capabilities>(enabled ? '/public/capabilities' : null).data;
}
