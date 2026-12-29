import { DISCLAIMER, ISSUES_URL, REPO_URL } from "../../config";
import { PageShell, Section } from "./parts";

export function AboutPage() {
  return (
    <PageShell
      id="about"
      eyebrow="About"
      title="A free passport photo tool that stays on your device."
      crumbs={[{ label: "About" }]}
      lede="PhotoMaster sizes and frames passport, visa and ID photos in your browser, shows every measurement, and makes print sheets and exact digital files. It is free, has no account or watermark, and never receives your photo."
    >
      <Section title="What it does" id="does">
        <p>
          You pick a print size, add a photo, and the studio draws the head and eye positions for
          that size on top of it. It frames the photo, checks measurements such as head height, eye
          line, centring and resolution, and exports a single photo, a print sheet, or a digital file
          at the exact pixel size and file size an upload form asks for.
        </p>
        <p>
          It never redraws your face. The only editing on offer is an optional background
          replacement, which is off by default.
        </p>
      </Section>
      <Section title="Where the numbers come from" id="data">
        <p>
          Each size page shows the figures PhotoMaster uses for one print size: millimetres, inches,
          pixels, the standard head and eye-line ranges, and how many photos fit on common paper. The
          same figures are in an open JSON file at <a href="/data/presets.json">/data/presets.json</a>.
          Start from the <a href="/2x2-photo/">2 × 2 inch</a>, <a href="/35x45-photo/">35 × 45 mm</a> or
          another size page.
        </p>
      </Section>
      <Section title="What it cannot promise" id="limits">
        <p>
          We check sizes and positions; the issuing authority decides acceptance. Expression,
          lighting, glasses, how recent the photo is and many other rules need your own eyes, so the
          studio lists them as things for you to check. Photo rules change, and the office that
          receives your photo has the final word.
        </p>
        <p className="pg-note">{DISCLAIMER}</p>
      </Section>
      <Section title="Privacy" id="privacy">
        <p>
          Your photo never leaves your device. Face detection and every export run in your browser.
          The <a href="/privacy/">privacy page</a> covers what the host logs, why there are no
          cookies or analytics, and what a saved project file contains.
        </p>
      </Section>
      <Section title="Open source and agents" id="open">
        <p>
          The code is MIT licensed and lives in{" "}
          <a href={REPO_URL} target="_blank" rel="noreferrer">the project repository</a>. The same
          geometry runs a command line tool and a local MCP server for AI assistants that work on
          files on your machine; <a href="/llms.txt">the agent guide</a> explains both. Found a wrong
          number or a broken page? <a href={ISSUES_URL} target="_blank" rel="noreferrer">Open an issue</a>.
        </p>
        <p>
          See also the <a href="/terms/">terms</a> and the <a href="/accessibility/">accessibility statement</a>.
        </p>
      </Section>
    </PageShell>
  );
}
