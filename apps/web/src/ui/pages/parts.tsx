import type { ReactNode } from "react";
import { LOCALES, type Locale } from "../../i18n";
import { strings } from "../../i18n/strings";
import type { Faq } from "./content";
import "./pages.css";

export function PageShell({
  id,
  eyebrow,
  title,
  lede,
  crumbs,
  children,
  locale = "en",
}: {
  id: string;
  eyebrow?: string;
  title: ReactNode;
  lede?: ReactNode;
  crumbs?: { href?: string; label: string }[];
  children: ReactNode;
  locale?: Locale;
}) {
  const t = strings(locale).shell;
  return (
    <main
      id="main"
      className="content-page pg"
      data-pp-page={id}
      lang={LOCALES[locale].hreflang}
      dir={LOCALES[locale].dir}
    >
      {crumbs && (
        <nav className="pg-crumbs" aria-label={t.breadcrumb}>
          <ol>
            <li>
              <a href="/">{t.home}</a>
            </li>
            {crumbs.map((c) => (
              <li key={c.label}>
                {c.href ? <a href={c.href}>{c.label}</a> : <span aria-current="page">{c.label}</span>}
              </li>
            ))}
          </ol>
        </nav>
      )}
      <header className="pg-head">
        <div className="pg-head-text">
          {eyebrow && <div className="eyebrow pg-eyebrow">{eyebrow}</div>}
          <h1 className="page-title pg-title">{title}</h1>
          {lede && <p className="lede pg-lede">{lede}</p>}
        </div>
      </header>
      <div className="pg-body">{children}</div>
    </main>
  );
}

export function Section({
  title,
  id,
  children,
}: {
  title: string;
  id?: string;
  children: ReactNode;
}) {
  return (
    <section className="pg-section" aria-labelledby={id}>
      <h2 id={id}>{title}</h2>
      {children}
    </section>
  );
}

export function SpecTable({
  caption,
  rows,
}: {
  caption: string;
  rows: [string, ReactNode][];
}) {
  return (
    <table className="pg-table pg-spec">
      <caption>{caption}</caption>
      <tbody>
        {rows.map(([k, v]) => (
          <tr key={k}>
            <th scope="row">{k}</th>
            <td>{v}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function FaqList({ items }: { items: Faq[] }) {
  return (
    <div className="pg-faq">
      {items.map((f) => (
        <div key={f.q} className="pg-faq-item">
          <h3>{f.q}</h3>
          <p>{f.a}</p>
        </div>
      ))}
    </div>
  );
}
