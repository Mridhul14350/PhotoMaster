// A small to-scale drawing of a print size's photo frame: the frame, the eye-line band and the head
// range, all taken from PRESETS. The words and numbers are HTML beside it; the SVG carries no text.
import type { Preset } from "../../core/types";
import { rangeMm, sizeName } from "./content";

type Range = [number, number];

const range = (lo?: number, hi?: number): Range | undefined =>
  lo === undefined || hi === undefined ? undefined : [lo, hi];

export function PresetDiagram({ preset: p }: { preset: Preset }) {
  const head = range(p.headMinMm, p.headMaxMm);
  const eye = range(p.eyeMinMm, p.eyeMaxMm);
  if (!head && !eye) return null;
  const W = p.widthMm;
  const H = p.heightMm;
  const m = Math.max(W, H) * 0.03;
  const y = (fromBottom: number) => H - fromBottom;

  // Where to put the head: eyes sit about halfway down the head. With an eye range the head is
  // placed around it; with only a head range it goes in the upper middle of the frame.
  const headH = head ? (head[0] + head[1]) / 2 : H * 0.62;
  const eyeMid = eye ? (eye[0] + eye[1]) / 2 : undefined;
  let chin = eyeMid !== undefined ? eyeMid - headH * 0.5 : (H - headH) * 0.55;
  chin = Math.max(H * 0.02, Math.min(chin, H - headH - H * 0.01));
  const eyeAt = eyeMid ?? chin + headH * 0.5;
  const cx = W / 2;
  const rx = Math.min(headH * 0.36, W * 0.4);
  const neck = rx * 0.42;
  const shoulder = Math.min(W * 0.48, rx * 2.6);
  const sTop = Math.min(y(chin) + headH * 0.3, H * 0.985);
  const bx = Math.min(cx + rx + W * 0.06, W - m * 2); // bracket x
  const tick = W * 0.035;
  const clip = `pgd-${p.id}`;

  const headText = rangeMm(p.headMinMm, p.headMaxMm);
  const eyeText = rangeMm(p.eyeMinMm, p.eyeMaxMm);

  return (
    <figure className="pg-figure">
      <svg
        className="pgd-svg"
        viewBox={`${-m} ${-m} ${W + 2 * m} ${H + 2 * m}`}
        role="img"
        aria-label={`Photo frame to scale, ${sizeName(p)}, with the head and eye-line ranges marked`}
      >
        <defs>
          <clipPath id={clip}>
            <rect x={0} y={0} width={W} height={H} />
          </clipPath>
        </defs>
        <rect className="pgd-frame" x={0} y={0} width={W} height={H} />
        <g clipPath={`url(#${clip})`}>
          <path
            className="pgd-body"
            d={`M ${cx - shoulder} ${H} Q ${cx - shoulder} ${sTop} ${cx - neck} ${sTop} L ${cx - neck} ${y(chin) - 1} L ${cx + neck} ${y(chin) - 1} L ${cx + neck} ${sTop} Q ${cx + shoulder} ${sTop} ${cx + shoulder} ${H} Z`}
          />
          <ellipse className="pgd-head" cx={cx} cy={y(chin + headH / 2)} rx={rx} ry={headH / 2} />
          {eye && (
            <rect
              className="pgd-eyeband"
              x={0}
              y={y(eye[1])}
              width={W}
              height={Math.max(eye[1] - eye[0], H * 0.012)}
            />
          )}
          {[-1, 1].map((k) => (
            <circle
              key={k}
              className="pgd-eye"
              cx={cx + k * rx * 0.42}
              cy={y(eyeAt)}
              r={Math.max(headH * 0.022, 0.4)}
            />
          ))}
          {head && (
            <g className="pgd-bracket">
              <line x1={bx} x2={bx} y1={y(chin)} y2={y(chin + head[1])} />
              <line x1={bx - tick} x2={bx + tick} y1={y(chin)} y2={y(chin)} />
              <line className="pgd-strong" x1={bx - tick} x2={bx + tick} y1={y(chin + head[0])} y2={y(chin + head[0])} />
              <line className="pgd-strong" x1={bx - tick} x2={bx + tick} y1={y(chin + head[1])} y2={y(chin + head[1])} />
            </g>
          )}
        </g>
      </svg>
      <ul className="pgd-legend">
        {headText && (
          <li>
            <i className="pgd-sw pgd-sw-head" aria-hidden="true" />
            <b>Head</b> <span>{headText}</span>
          </li>
        )}
        {eyeText && (
          <li>
            <i className="pgd-sw pgd-sw-eye" aria-hidden="true" />
            <b>Eye line</b> <span>{eyeText}</span>
          </li>
        )}
      </ul>
      <figcaption>Drawn to scale from the figures in the table. The head shape is only a guide.</figcaption>
    </figure>
  );
}
