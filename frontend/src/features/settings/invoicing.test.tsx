import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { json, mockSignedIn, session, SUBSCRIPTION } from '../../test/mockApi';
import { renderApp } from '../../test/renderApp';

const PERMS = ['org.read', 'billing.read', 'billing.manage', 'members.read'];
const CATALOGS = { tax_systems: { 601: 'General de Ley Personas Morales', 626: 'Régimen Simplificado de Confianza' }, cfdi_uses: { G03: 'Gastos en general', S01: 'Sin efectos fiscales' } };
const base = {
  'GET /api/organizations/current/subscription': json(200, SUBSCRIPTION),
  'GET /api/organizations/current/members': json(200, []),
  'GET /api/plans': json(200, [SUBSCRIPTION.plan]),
};

afterEach(() => vi.restoreAllMocks());

describe('Facturación (CFDI)', () => {
  it('no se ofrece si el servidor no tiene la facturación configurada', async () => {
    const fetchMock = mockSignedIn({ ...base, 'GET /api/billing/fiscal-profile': json(200, { enabled: false, profile: null, ...CATALOGS }) }, session({ permissions: PERMS }));
    renderApp('/settings');
    expect(await screen.findByText('Plan y uso')).toBeInTheDocument();
    await waitFor(() => expect(fetchMock.mock.calls.some(([u]) => u === '/api/billing/fiscal-profile')).toBe(true));
    await new Promise((r) => setTimeout(r, 30)); // que la respuesta se procese antes de comprobar que no aparece
    expect(screen.queryByRole('region', { name: 'Datos para tu factura (CFDI)' })).not.toBeInTheDocument();
  });

  it('el Líder guarda sus datos fiscales, ve el error del servidor y descarga sus facturas', async () => {
    const user = userEvent.setup();
    let sent: Record<string, unknown> | null = null;
    let calls = 0;
    mockSignedIn({
      ...base,
      'GET /api/billing/fiscal-profile': json(200, { enabled: true, profile: null, ...CATALOGS }),
      'PUT /api/billing/fiscal-profile': (body) => {
        calls += 1;
        sent = body as Record<string, unknown>;
        return calls === 1
          ? { status: 422, body: { error: { code: 'fiscal.invalid_rfc', message: 'x', field: 'rfc' } } }
          : { status: 200, body: { profile: body } };
      },
      'GET /api/billing/invoices': json(200, [{ id: 'inv-1', reference: 'RCAB12CD', status: 'issued', sat_uuid: 'UUID-1', series: 'A', folio: '7',
        total_cents: 120000, currency: 'MXN', livemode: false, created_at: '2026-11-29T10:00:00Z', issued_at: '2026-11-29T10:00:00Z' }]),
    }, session({ permissions: PERMS }));
    renderApp('/settings');
    const box = await screen.findByRole('region', { name: 'Datos para tu factura (CFDI)' });
    await user.type(within(box).getByLabelText('RFC'), 'EKU9003173C9');
    await user.type(within(box).getByLabelText('Razón social o nombre'), 'Escuela Kemper Urgate');
    await user.selectOptions(within(box).getByLabelText('Régimen fiscal'), '601');
    await user.type(within(box).getByLabelText('Código postal fiscal'), '42-501');
    await user.type(within(box).getByLabelText('Correo para recibir la factura'), 'facturas@example.com');
    await user.click(within(box).getByRole('button', { name: 'Guardar datos fiscales' }));
    expect(await within(box).findByRole('alert')).toHaveTextContent('El RFC no tiene un formato válido.');
    await user.click(within(box).getByRole('button', { name: 'Guardar datos fiscales' }));
    expect(await within(box).findByText('Datos fiscales guardados.')).toBeInTheDocument();
    expect(sent).toEqual({ rfc: 'EKU9003173C9', legal_name: 'Escuela Kemper Urgate', tax_system: '601', zip: '42501', cfdi_use: 'G03', email: 'facturas@example.com' });

    const list = within(box).getByRole('list', { name: 'Tus facturas' });
    expect(list).toHaveTextContent('A7');
    expect(within(list).getByText('De prueba')).toBeInTheDocument();
    expect(within(list).getByRole('link', { name: 'PDF' })).toHaveAttribute('href', '/api/billing/invoices/inv-1/pdf');
    expect(within(list).getByRole('link', { name: 'XML' })).toHaveAttribute('href', '/api/billing/invoices/inv-1/xml');
  });

  it('quien no es Líder ve los datos pero no puede cambiarlos', async () => {
    const profile = { rfc: 'EKU9003173C9', legal_name: 'ESCUELA KEMPER URGATE', tax_system: '601', zip: '42501', cfdi_use: 'G03', email: 'f@example.com' };
    mockSignedIn({ ...base, 'GET /api/billing/fiscal-profile': json(200, { enabled: true, profile, ...CATALOGS }), 'GET /api/billing/invoices': json(200, []) },
      session({ permissions: ['org.read', 'billing.read', 'members.read'] }));
    renderApp('/settings');
    const box = await screen.findByRole('region', { name: 'Datos para tu factura (CFDI)' });
    expect(within(box).getByLabelText('RFC')).toHaveValue('EKU9003173C9');
    expect(within(box).getByLabelText('RFC')).toBeDisabled();
    expect(within(box).queryByRole('button', { name: 'Guardar datos fiscales' })).not.toBeInTheDocument();
  });
});

describe('Panel de la plataforma: facturas', () => {
  const pay = (over: Record<string, unknown> = {}): Record<string, unknown> => ({ id: 'p-1', organization: 'Tienda Lupita', months: 3, amount_cents: 120000, currency: 'MXN', reference: 'RCAB12CD',
    status: 'confirmed', created_at: '2026-11-29T10:00:00Z', has_fiscal_profile: true, invoice: null, ...over });

  it('emite la factura de un pago confirmado solo tras confirmarlo, y muestra los errores para reintentar', async () => {
    const user = userEvent.setup();
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValue(true);
    let rows = [pay(), pay({ id: 'p-2', organization: 'Sin datos', has_fiscal_profile: false }),
      pay({ id: 'p-3', organization: 'Con error', invoice: { status: 'failed', sat_uuid: null, error_message: 'El RFC del receptor no existe.' } })];
    const fetchMock = mockSignedIn({
      'GET /api/platform/payments': () => ({ status: 200, body: rows }),
      'GET /api/platform/invoicing': json(200, { configured: true, mode: 'test' }),
      'GET /api/platform/organizations?limit=100': json(200, []),
      'GET /api/platform/metrics': json(200, { visits: [], referrers: [], signups: [], organizations: 0, paying: 0, trialing: 0 }),
      'POST /api/platform/payments/p-1/invoice': () => {
        rows = rows.map((r) => (r.id === 'p-1' ? { ...r, invoice: { status: 'issued', sat_uuid: 'UUID-1', error_message: null } } : r));
        return { status: 200, body: {} };
      },
    });
    renderApp('/platform');
    const first = (await screen.findByText(/Tienda Lupita/)).closest('li') as HTMLElement;
    await user.click(within(first).getByRole('button', { name: 'Emitir factura' }));
    expect(confirm).toHaveBeenLastCalledWith(expect.stringContaining('DE PRUEBA'));
    expect(fetchMock.mock.calls.some(([u]) => u === '/api/platform/payments/p-1/invoice')).toBe(false); // canceló el diálogo
    await user.click(within(first).getByRole('button', { name: 'Emitir factura' }));
    await waitFor(() => expect(within((screen.getByText(/Tienda Lupita/)).closest('li') as HTMLElement).getByText('Factura de prueba emitida')).toBeInTheDocument());

    const noData = (screen.getByText(/Sin datos ·/)).closest('li') as HTMLElement;
    expect(within(noData).getByText('Sin datos fiscales')).toBeInTheDocument();
    expect(within(noData).queryByRole('button', { name: 'Emitir factura' })).not.toBeInTheDocument();
    const failed = (screen.getByText(/Con error/)).closest('li') as HTMLElement;
    expect(within(failed).getByText('El RFC del receptor no existe.')).toBeInTheDocument();
    expect(within(failed).getByRole('button', { name: 'Reintentar factura' })).toBeInTheDocument();
  });

  it('sin facturación configurada no aparece ningún botón de factura', async () => {
    mockSignedIn({
      'GET /api/platform/payments': json(200, [pay()]),
      'GET /api/platform/invoicing': json(200, { configured: false, mode: null }),
      'GET /api/platform/organizations?limit=100': json(200, []),
      'GET /api/platform/metrics': json(200, { visits: [], referrers: [], signups: [], organizations: 0, paying: 0, trialing: 0 }),
    });
    renderApp('/platform');
    const row = (await screen.findByText(/Tienda Lupita/)).closest('li') as HTMLElement;
    expect(within(row).queryByRole('button', { name: /factura/i })).not.toBeInTheDocument();
  });
});
