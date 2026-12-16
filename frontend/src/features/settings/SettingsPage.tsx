import { useEffect } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useApiResource } from '../../lib/useApi';
import { DICTIONARIES, LANGUAGES, THEMES, usePreferences, type MotionPreference, type Theme } from '../../app/preferences';
import { useThemeSwitch } from '../../app/useThemeSwitch';
import { PLANETS, type Planet } from '../../config/ambient';
import { Card } from '../../components/ui/Card';
import { SecuritySection } from './SecuritySection';
import { SystemStatus } from './SystemStatus';
import { FloatersSettings } from '../floaters/FloatersSettings';
import { PageHeader } from '../modules/PageHeader';
import { AccountSection, AuditSection, PasswordSection, DataSection, MembersSection, OrganizationSection, PlanSection } from './AccountSections';

function PlatformLink() {
  const { t } = usePreferences();
  const me = useApiResource<{ admin: boolean }>('/platform/me');
  if (!me.data?.admin) return null;
  return (
    <Card title={t.growth.platformTitle} subtitle={t.growth.platformLead}>
      <Link className="rc-btn rc-btn--glass" to="/platform">{t.growth.platformTitle}</Link>
    </Card>
  );
}

export function SettingsPage() {
  const { t, lang, setLang, motion, setMotion, planet, setPlanet, theme } = usePreferences();
  const switchTheme = useThemeSwitch();
  const { hash } = useLocation();
  useEffect(() => {
    if (!hash) return;
    // La sección se carga de forma asíncrona: se reintenta brevemente hasta encontrarla.
    let tries = 0;
    const id = window.setInterval(() => {
      const el = document.getElementById(hash.slice(1));
      if (el || ++tries > 20) {
        window.clearInterval(id);
        el?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    }, 100);
    return () => window.clearInterval(id);
  }, [hash]);
  const motions: { id: MotionPreference; label: string }[] = [
    { id: 'system', label: t.settings.motionSystem },
    { id: 'reduced', label: t.settings.motionReduced },
  ];
  const planetNames: Record<Planet, string> = { earth: t.settings.planetEarth, saturn: t.settings.planetSaturn, mars: t.settings.planetMars };
  const themeNames: Record<Theme, string> = { dark: t.settings.themeDark, light: t.settings.themeLight };
  return (
    <>
      <PageHeader eyebrow={t.nav.sectionPlatform} title={t.settings.title} lead={t.settings.description} />
      <div className="rc-grid rc-grid--2">
        <AccountSection />
        <PasswordSection />
        <SecuritySection />
        <PlatformLink />
        <OrganizationSection />
        <MembersSection />
        <PlanSection />
        <AuditSection />
        <Card title={t.settings.language} subtitle={t.settings.languageHint}>
          <div className="rc-segmented" role="group" aria-label={t.settings.language}>
            {LANGUAGES.map((l) => (
              <button key={l} type="button" lang={l} aria-pressed={lang === l} onClick={() => setLang(l)}>{DICTIONARIES[l].meta.languageName}</button>
            ))}
          </div>
        </Card>
        <Card title={t.settings.motion} subtitle={t.settings.motionHint}>
          <div className="rc-segmented" role="group" aria-label={t.settings.motion}>
            {motions.map((m) => (
              <button key={m.id} type="button" aria-pressed={motion === m.id} onClick={() => setMotion(m.id)}>{m.label}</button>
            ))}
          </div>
        </Card>
        <Card title={t.settings.theme} subtitle={t.settings.themeHint}>
          <div className="rc-segmented" role="group" aria-label={t.settings.theme}>
            {THEMES.map((th) => (
              <button key={th} type="button" aria-pressed={theme === th} onClick={(e) => switchTheme(th, e.currentTarget)}>{themeNames[th]}</button>
            ))}
          </div>
        </Card>
        <Card title={t.settings.planet} subtitle={t.settings.planetHint}>
          <div className="rc-segmented" role="group" aria-label={t.settings.planet}>
            {PLANETS.map((p) => (
              <button key={p} type="button" aria-pressed={planet === p} onClick={() => setPlanet(p)}>{planetNames[p]}</button>
            ))}
          </div>
        </Card>
        <FloatersSettings />
        <DataSection />
        <SystemStatus />
      </div>
    </>
  );
}
