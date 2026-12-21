import { screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { json, mockSignedIn, session } from '../../test/mockApi';
import { renderApp } from '../../test/renderApp';

const unverified = () => {
  const s = session();
  return { ...s, user: { ...s.user, email_verified: false } };
};
const caps = (email: boolean) => json(200, { google: false, ai: false, email, contact: false, payments: false });
const base = {
  'GET /api/reality/model': json(200, { profile: {} }),
  'GET /api/datasets': json(200, []),
  'GET /api/simulations': json(200, []),
};

describe('getting started checklist', () => {
  it('leaves out «Confirma tu correo» when the server cannot send email', async () => {
    mockSignedIn({ ...base, 'GET /api/public/capabilities': caps(false) }, unverified());
    renderApp('/help');
    const list = await screen.findByLabelText('Primeros pasos');
    expect(await within(list).findByText('Importa tus primeros datos')).toBeInTheDocument();
    expect(within(list).queryByText('Confirma tu correo')).not.toBeInTheDocument();
    expect(within(list).getByText('0 / 4')).toBeInTheDocument();
  });

  it('includes it when email works', async () => {
    mockSignedIn({ ...base, 'GET /api/public/capabilities': caps(true) }, unverified());
    renderApp('/help');
    const list = await screen.findByLabelText('Primeros pasos');
    expect(await within(list).findByText('Confirma tu correo')).toBeInTheDocument();
    expect(within(list).getByText('0 / 5')).toBeInTheDocument();
  });
});
