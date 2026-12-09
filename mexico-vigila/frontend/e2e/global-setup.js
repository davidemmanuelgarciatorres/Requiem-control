import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '../..');
export const E2E_PASSWORD = 'contraseña-e2e-ficticia';

// Crea cuentas de prueba (ficticias) directamente en la base temporal de e2e.
export default function globalSetup() {
  const py = process.env.MV_PYTHON || path.join(root, 'backend/.venv/bin/python');
  const db = path.join(here, '../test-results/e2e-var/e2e.sqlite3');
  const code = `
import sys; sys.path.insert(0, "${root}/backend")
from app.core.db import Database
from app.core.security import hash_password, iso, utcnow
db = Database(__import__("pathlib").Path("${db}")); db.migrate()
with db.transaction() as c:
    for u, r in (("moderacion-e2e", "moderador"), ("edicion-e2e", "editor")):
        c.execute("INSERT OR IGNORE INTO users(username,password_hash,role,created_at) VALUES (?,?,?,?)", (u, hash_password("${E2E_PASSWORD}"), r, iso(utcnow())))
`;
  execFileSync(py, ['-c', code], { stdio: 'inherit' });
}
