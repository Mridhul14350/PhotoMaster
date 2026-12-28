import { DOCUMENTS, popularDocuments } from "../../core/index";
import { docPagePath, firstSentence, keySize, notDiy } from "./docInfo";
import "./home.css";

// The shell (App.tsx) renders SiteHeader / SiteFooter around every route, so
// Home renders neither. Photo intake and the document picker live in the studio.

const SHEET_PHOTOS = [0, 1, 2, 3, 4, 5];

const NO_HOME_FIRST = [
  "ca-passport",
  "de-passport",
  "in-passport",
  "fr-passport",
  "ca-pr",
  "us-naturalization",
];

export function Home() {
  const popular = popularDocuments();
  const noHome = DOCUMENTS.filter(notDiy);
  // The most searched first; the rest are one link away on the documents index.
  const noHomeShown = NO_HOME_FIRST.map((id) => noHome.find((d) => d.id === id))
    .filter((d): d is (typeof noHome)[number] => !!d)
    .concat(noHome.filter((d) => !NO_HOME_FIRST.includes(d.id)))
    .slice(0, 6);

  return (
    <div className="hm">
      <section className="hm-hero" aria-labelledby="hm-h1">
        <div className="hm-hero-copy">
          <h1 id="hm-h1">
            Passport photos, <em>measured to the millimetre.</em>
          </h1>
          <p className="hm-lede">
            Pick your document, take or upload a photo, and check every
            measurement against its published range. Free, and your photo never
            leaves your device.
          </p>
          <div className="hm-actions">
            <a className="hm-btn hm-btn--primary" href="/studio/">
              Open the photo studio
            </a>
          </div>
          <p className="hm-fine">
            Choose the document, add the photo and download the print sheet or
            the digital file, all in the studio.
          </p>
        </div>

        <figure className="hm-proof">
          <div className="hm-proof-stage">
            <div
              className="hm-sheet"
              role="img"
              aria-label="A 4 by 6 inch print sheet holding six 2 by 2 inch photos of a synthetic portrait"
            >
              {SHEET_PHOTOS.map((n) => (
                <span key={n} className="hm-sheet-photo" />
              ))}
            </div>
          </div>
          <figcaption>
            <span>Synthetic demo portrait</span>
            <span>101.6 × 152.4 mm sheet, six 50.8 mm squares</span>
          </figcaption>
        </figure>
      </section>

      <section className="hm-section" aria-labelledby="hm-how">
        <h2 id="hm-how">How it works</h2>
        <ol className="hm-steps">
          <li>
            <h3>Pick the document</h3>
            <p>
              Search {DOCUMENTS.length} passports, visas and ID photos. Each one
              carries its published size and a link to its source.
            </p>
          </li>
          <li>
            <h3>Add a photo</h3>
            <p>
              Take one or upload one. Face detection runs in your browser and
              frames the photo to the size, and you can nudge it.
            </p>
          </li>
          <li>
            <h3>Check and print</h3>
            <p>
              Every measurement is shown next to its allowed range. Download the
              print sheet or the exact digital file, and print it or upload it.
            </p>
          </li>
        </ol>
      </section>

      <section className="hm-section" aria-labelledby="hm-check">
        <h2 id="hm-check">What we check, and what you check</h2>
        <div>
          <div className="hm-cols">
            <div>
              <h3>We measure</h3>
              <ul className="hm-list">
                <li>Head height, crown to chin, against the allowed range</li>
                <li>Eye line height and centring</li>
                <li>Size and resolution, without upscaling</li>
                <li>Background evenness, shadows, lighting and sharpness</li>
              </ul>
            </div>
            <div>
              <h3>You look at</h3>
              <ul className="hm-list">
                <li>Expression, glasses and head coverings</li>
                <li>How recent the photo has to be</li>
                <li>The rules on the source page, which we link and date</li>
              </ul>
            </div>
          </div>
          <p className="hm-note">
            We check sizes and positions. The issuing authority decides
            acceptance.
          </p>
        </div>
      </section>

      <section className="hm-section" aria-labelledby="hm-docs">
        <h2 id="hm-docs">Popular documents</h2>
        <div>
          <ul className="hm-docs">
            {popular.map((d) => (
              <li key={d.id}>
                <a href={docPagePath(d)}>{d.name}</a>
                <span>{keySize(d)}</span>
              </li>
            ))}
          </ul>
          <p className="hm-more">
            <a href="/documents/">All {DOCUMENTS.length} documents, by country</a>
          </p>
        </div>
      </section>

      <section className="hm-section" aria-labelledby="hm-nodiy">
        <h2 id="hm-nodiy">Can’t be made at home</h2>
        <div>
          <p className="hm-intro">
            For these, the authority takes the photo or accepts only certain
            providers. Each page explains what to do instead.
          </p>
          <ul className="hm-docs hm-docs--why">
            {noHomeShown.map((d) => (
              <li key={d.id}>
                <a href={docPagePath(d)}>{d.name}</a>
                <span>{firstSentence(d.diyNote ?? "")}</span>
              </li>
            ))}
          </ul>
          {noHome.length > noHomeShown.length && (
            <p className="hm-more">
              <a href="/documents/">See all {noHome.length}</a>
            </p>
          )}
        </div>
      </section>

      <section className="hm-section" aria-labelledby="hm-privacy">
        <h2 id="hm-privacy">Your photo stays on your device</h2>
        <div className="hm-privacy">
          <p>
            Framing, face detection and export all run in your browser. Nothing
            is uploaded, and there are no accounts, cookies or analytics. Face
            detection runs only in your browser; we never receive your photo or
            face data.
          </p>
          <p>
            <a href="/privacy/">What the host does log</a>
          </p>
        </div>
      </section>
    </div>
  );
}
