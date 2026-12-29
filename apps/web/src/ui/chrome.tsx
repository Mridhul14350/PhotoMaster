import { createContext, useContext, useEffect, useState } from "react";
import { Moon, Sun } from "lucide-react";
import { PRESETS } from "../core/presets";
import { DEFAULT_LOCALE, LOCALES, localeOf, switchTargets, withLocale } from "../i18n";
import { strings } from "../i18n/strings";
import { sizeName, sizePath } from "./pages/content";

/**
 * The app shell (App.tsx) renders the header and footer once around every route. A page that also
 * renders <SiteHeader/> or <SiteFooter/> inside the shell gets nothing extra, so nothing shows twice.
 * Rendered on its own (for example by a prerender script), they draw themselves.
 */
export const ChromeContext = createContext(false);

type Theme = "light" | "dark";

/** The theme the page is showing right now: an explicit choice, otherwise the system setting. */
function currentTheme(): Theme {
  if (typeof document === "undefined") return "light";
  const set = document.documentElement.dataset.theme;
  if (set === "light" || set === "dark") return set;
  return typeof window !== "undefined" &&
    window.matchMedia("(prefers-color-scheme: dark)").matches
    ? "dark"
    : "light";
}

export function BrandMark() {
  return <img className="brand-mark" src="/icons/icon-192.png" width={32} height={32} alt="" />;
}

function ThemeToggle({ locale }: { locale: ReturnType<typeof localeOf> }) {
  const t = strings(locale).chrome;
  // Server render and first paint follow the system setting through CSS; the button label
  // catches up once the page is running in the browser.
  const [theme, setTheme] = useState<Theme>("light");
  useEffect(() => setTheme(currentTheme()), []);
  const flip = () => {
    const next: Theme = currentTheme() === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    setTheme(next);
  };
  return (
    <button
      className="icon-button"
      aria-label={
        theme === "dark" ? t.themeToLight : t.themeToDark
      }
      onClick={flip}
    >
      {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
    </button>
  );
}

/** `lang`/`hrefLang` for a link whose text is in the page language but whose target is English-only. */
const toEnglish = (locale: string) =>
  locale === DEFAULT_LOCALE ? {} : { hrefLang: LOCALES[DEFAULT_LOCALE].hreflang };

/**
 * `path` is the page being shown (normalized, e.g. "/es/35x45-photo/"); it selects the language of
 * the chrome and the target of the language switcher.
 */
export function SiteHeader({ force = false, path = "/" }: { force?: boolean; path?: string } = {}) {
  if (useContext(ChromeContext) && !force) return null;
  const locale = localeOf(path);
  const t = strings(locale).chrome;
  const other = switchTargets(path).filter((x) => !x.current);
  return (
    <header className={`site-header${path === "/print-studio/" ? " print-studio-header" : ""}`}>
      <div className="wrap">
        <a href="/" className="brand" aria-label={t.homeLabel} {...toEnglish(locale)}>
          <BrandMark />
          <span>
            PhotoMaster<span style={{ color: "var(--accent)" }}>.</span>
          </span>
        </a>
        <nav
          className={`site-nav${path === "/print-studio/" ? " print-studio-nav" : ""}`}
          aria-label={t.mainNav}
        >
          {path === "/studio/" ? (
            <span className="studio-nav-title">Passport Photo Studio</span>
          ) : (
            <a href="/studio/" {...toEnglish(locale)}>
              Studio
            </a>
          )}
          {path === "/print-studio/" ? (
            <span className="print-studio-nav-current" aria-current="page">
              Print Studio
            </span>
          ) : (
            <a className="nav-extra print-studio-nav-link" href="/print-studio/" {...toEnglish(locale)}>
              Print Studio
            </a>
          )}
          <a className="nav-extra" href="/about/" {...toEnglish(locale)}>
            {t.about}
          </a>
          {other.map((x) => (
            <a
              key={x.locale}
              className="nav-extra lang-link"
              href={x.path}
              lang={LOCALES[x.locale].hreflang}
              hrefLang={LOCALES[x.locale].hreflang}
            >
              {x.name}
            </a>
          ))}
          <ThemeToggle locale={locale} />
        </nav>
      </div>
    </header>
  );
}

export function SiteFooter({ force = false, path = "/" }: { force?: boolean; path?: string } = {}) {
  if (useContext(ChromeContext) && !force) return null;
  const locale = localeOf(path);
  const t = strings(locale).chrome;
  const en = toEnglish(locale);
  const targets = switchTargets(path);
  return (
    <footer className="site-footer">
      <div className="wrap">
        <nav className="footer-links" aria-label={t.footerNav}>
          <a href="/studio/" {...en}>
            Studio
          </a>
          <a href="/about/" {...en}>
            {t.about}
          </a>
          <a href="/privacy/" {...en}>
            {t.privacy}
          </a>
          <a href="/terms/" {...en}>
            {t.terms}
          </a>
          <a href="/accessibility/" {...en}>
            {t.accessibility}
          </a>
          <a href="/llms.txt" {...en}>
            {t.forAgents}
          </a>
        </nav>
        <nav className="footer-links footer-popular" aria-label={t.photoSizes}>
          <span>{t.photoSizes}:</span>
          {PRESETS.map((p) => (
            <a key={p.id} href={withLocale(sizePath(p), locale)}>
              {sizeName(p)} photo
            </a>
          ))}
        </nav>
        {targets.length > 0 && (
          <nav className="footer-links footer-lang" aria-label={t.languageLabel}>
            <span>{t.languageLabel}:</span>
            {targets.map((x) =>
              x.current ? (
                <span key={x.locale} lang={LOCALES[x.locale].hreflang} aria-current="true">
                  {x.name}
                </span>
              ) : (
                <a
                  key={x.locale}
                  href={x.path}
                  lang={LOCALES[x.locale].hreflang}
                  hrefLang={LOCALES[x.locale].hreflang}
                >
                  {x.name}
                </a>
              ),
            )}
          </nav>
        )}
        <p className="footer-legal">{t.legal}</p>
        {t.englishOnlyNote && <p className="footer-legal">{t.englishOnlyNote}</p>}
      </div>
    </footer>
  );
}
