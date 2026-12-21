import { useApiResource } from './useApi';

/** Qué funciona en el servidor (público, solo sí/no): Google, la IA real, el correo, el contacto y el pago de Premium. */
export type Capabilities = { google: boolean; ai: boolean; email: boolean; contact: boolean; payments: boolean };

/** `null` mientras no se sabe; quien lo use decide qué hacer en la duda. */
export function useCapabilities(enabled = true): Capabilities | null {
  return useApiResource<Capabilities>(enabled ? '/public/capabilities' : null).data;
}
