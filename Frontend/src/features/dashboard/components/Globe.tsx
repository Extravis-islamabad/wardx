import { useEffect, useRef } from 'react';
import { LAND_COLUMNS, LAND_ROWS, readLand } from '@/features/dashboard/landMask';
import { cssVar, useTheme } from '@/theme';

type Point = [number, number, number];

const TILT = 0.36;
const START = -1.2;
const TURN_PER_MS = 0.00006;
const FRAME_MS = 33;
/** Decoration around the globe, as directions on a slightly bigger sphere. */
const NODES = 16;
const NODE_REACH = 1.24;
const LINK_LIMIT = 1.15;
/** Cities the arcs run between: latitude, longitude. */
const CITIES: [number, number][] = [
  [40.7, -74],
  [51.5, 0],
  [24.9, 67],
  [1.3, 103.8],
  [35.7, 139.7],
  [-23.5, -46.6],
  [-33.9, 151.2],
  [25.2, 55.3],
  [37.8, -122.4],
];
const ARCS: [number, number][] = [
  [0, 1],
  [1, 7],
  [7, 2],
  [2, 3],
  [3, 4],
  [0, 5],
  [3, 6],
  [8, 0],
  [4, 8],
];
const ARC_STEPS = 28;

const onSphere = (lat: number, lon: number): Point => {
  const a = (lat * Math.PI) / 180;
  const b = (lon * Math.PI) / 180;
  return [Math.cos(a) * Math.sin(b), Math.sin(a), Math.cos(a) * Math.cos(b)];
};

/** Land as dots at even distances: fewer per row towards the poles. */
function landDots(): Point[] {
  const isLand = readLand();
  const dots: Point[] = [];
  for (let row = 0; row < LAND_ROWS; row++) {
    const lat = 90 - (row + 0.5) * (180 / LAND_ROWS);
    const count = Math.max(1, Math.round(LAND_COLUMNS * Math.cos((lat * Math.PI) / 180)));
    for (let i = 0; i < count; i++) {
      const share = (i + 0.5) / count;
      if (isLand(row, Math.floor(share * LAND_COLUMNS))) dots.push(onSphere(lat, share * 360 - 180));
    }
  }
  return dots;
}

function arcPoints([from, to]: [number, number]): Point[] {
  const a = onSphere(...(CITIES[from] ?? [0, 0]));
  const b = onSphere(...(CITIES[to] ?? [0, 0]));
  return Array.from({ length: ARC_STEPS + 1 }, (_, i) => {
    const t = i / ARC_STEPS;
    const mid = a.map((v, k) => v * (1 - t) + (b[k] ?? 0) * t) as Point;
    const lift = (1 + 0.22 * Math.sin(Math.PI * t)) / Math.hypot(...mid);
    return mid.map((v) => v * lift) as Point;
  });
}

const nodeDirections = (): Point[] =>
  Array.from({ length: NODES }, (_, i) => {
    const y = 1 - (2 * (i + 0.5)) / NODES;
    const r = Math.sqrt(1 - y * y);
    const around = i * 2.39996;
    return [Math.cos(around) * r * NODE_REACH, y * NODE_REACH, Math.sin(around) * r * NODE_REACH];
  });

/** A turning globe with a net around it. Decoration only: it shows no data. */
export function Globe({ className }: { className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const { mode } = useTheme();

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext('2d');
    if (!canvas || !ctx) return undefined;
    const colors = { land: cssVar('--globe-land'), line: cssVar('--globe-line'), core: cssVar('--globe-core') };
    const dots = landDots();
    const arcs = ARCS.map(arcPoints);
    const nodes = nodeDirections();
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    let size = { w: 0, h: 0 };
    let frame = 0;
    let last = 0;

    const draw = (now: number) => {
      const { w, h } = size;
      if (!w || !h) return;
      const angle = START + (still ? 0 : now * TURN_PER_MS);
      const [cx, cy, radius] = [w / 2, h / 2, Math.min(w, h) / 2 / (NODE_REACH + 0.03)];
      const turn = ([x, y, z]: Point, by: number): Point => {
        const x1 = x * Math.cos(by) - z * Math.sin(by);
        const z1 = x * Math.sin(by) + z * Math.cos(by);
        return [x1, y * Math.cos(TILT) - z1 * Math.sin(TILT), y * Math.sin(TILT) + z1 * Math.cos(TILT)];
      };
      const at = ([x, y]: Point): [number, number] => [cx + x * radius, cy - y * radius];

      ctx.clearRect(0, 0, w, h);
      // The body: lit from the upper left, with a glowing rim.
      const body = ctx.createRadialGradient(cx - radius * 0.4, cy - radius * 0.5, radius * 0.1, cx, cy, radius);
      body.addColorStop(0, colors.core);
      body.addColorStop(1, 'transparent');
      ctx.fillStyle = body;
      ctx.beginPath();
      ctx.arc(cx, cy, radius, 0, Math.PI * 2);
      ctx.fill();
      ctx.save();
      ctx.strokeStyle = colors.land;
      ctx.globalAlpha = 0.55;
      ctx.lineWidth = 1.5;
      ctx.shadowColor = colors.line;
      ctx.shadowBlur = 26;
      ctx.stroke();
      ctx.restore();

      ctx.fillStyle = colors.land;
      for (const dot of dots) {
        const p = turn(dot, angle);
        if (p[2] <= 0.02) continue;
        const [x, y] = at(p);
        ctx.globalAlpha = 0.2 + 0.7 * p[2];
        const d = 1 + p[2] * 0.9;
        ctx.fillRect(x - d / 2, y - d / 2, d, d);
      }

      ctx.strokeStyle = colors.line;
      ctx.lineWidth = 1.4;
      arcs.forEach((arc, i) => {
        const points = arc.map((p) => turn(p, angle));
        points.slice(1).forEach((p, k) => {
          const before = points[k];
          if (!before || p[2] < 0) return;
          ctx.globalAlpha = 0.2 + 0.6 * p[2];
          ctx.beginPath();
          ctx.moveTo(...at(before));
          ctx.lineTo(...at(p));
          ctx.stroke();
        });
        const light = points[Math.floor(((now / 2600 + i * 0.37) % 1) * ARC_STEPS)];
        if (light && light[2] > 0 && !still) {
          ctx.globalAlpha = 1;
          ctx.beginPath();
          ctx.arc(...at(light), 2.2, 0, Math.PI * 2);
          ctx.fill();
        }
      });

      const net = nodes.map((n) => turn(n, angle * 0.6));
      net.forEach((a, i) => {
        net.slice(i + 1).forEach((b) => {
          if (Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) > LINK_LIMIT) return;
          ctx.globalAlpha = a[2] + b[2] > 0 ? 0.5 : 0.16;
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(...at(a));
          ctx.lineTo(...at(b));
          ctx.stroke();
        });
        ctx.globalAlpha = a[2] > 0 ? 1 : 0.35;
        ctx.beginPath();
        ctx.arc(...at(a), a[2] > 0 ? 3 : 2, 0, Math.PI * 2);
        ctx.fill();
      });
      ctx.globalAlpha = 1;
    };

    const tick = (now: number) => {
      if (now - last >= FRAME_MS) {
        last = now;
        draw(now);
      }
      frame = requestAnimationFrame(tick);
    };
    const observer = new ResizeObserver(([entry]) => {
      const box = entry?.contentRect;
      if (!box) return;
      const scale = Math.min(window.devicePixelRatio || 1, 2);
      size = { w: box.width, h: box.height };
      canvas.width = Math.round(box.width * scale);
      canvas.height = Math.round(box.height * scale);
      ctx.setTransform(scale, 0, 0, scale, 0, 0);
      draw(last);
    });
    observer.observe(canvas);
    if (!still) frame = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [mode]);

  return <canvas ref={ref} aria-hidden className={className} />;
}

export default Globe;
