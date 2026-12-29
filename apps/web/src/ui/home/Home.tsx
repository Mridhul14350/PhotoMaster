import { PRESETS } from "../../core/index";
import { headRange, presetPagePath } from "./presetInfo";
import "./home.css";

// The shell (App.tsx) renders SiteHeader / SiteFooter around every route, so
// Home renders neither. Photo intake and the size picker live in the studio.

const SHEET_PHOTOS = [0, 1, 2, 3, 4, 5];

export function Home() {
  return (
    <div className="hm">
      <section className="hm-hero" aria-labelledby="hm-h1">
        <div className="hm-hero-copy">
          <h1 id="hm-h1">
            Passport photos, <em>sized exactly.</em>
          </h1>
          <p className="hm-lede">
            Take or upload a photo, and check every measurement against its
            head range. Every measurement shown, your face never edited. Free,
            and your photo never leaves your device.
          </p>
          <div className="hm-actions">
            <a className="hm-btn hm-btn--primary" href="/studio/">
              Open the photo studio
            </a>
          </div>
          <p className="hm-fine">
            Choose the size, add the photo and download the print sheet or the
            single photo, all in the studio.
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
            <h3>Pick the size</h3>
            <p>
              Choose one of {PRESETS.length} print sizes. Each one shows the
              head height range the photo is checked against.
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
              print sheet or the single photo, and print it at actual size.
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
                <li>The rules of the office that will receive the photo</li>
              </ul>
            </div>
          </div>
          <p className="hm-note">
            We check sizes and positions. The issuing authority decides
            acceptance.
          </p>
        </div>
      </section>

      <section className="hm-section" aria-labelledby="hm-sizes">
        <h2 id="hm-sizes">Print sizes</h2>
        <div>
          <ul className="hm-docs">
            {PRESETS.map((p) => (
              <li key={p.id}>
                <a href={presetPagePath(p)}>{p.name}</a>
                <span>head {headRange(p)}</span>
              </li>
            ))}
          </ul>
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
