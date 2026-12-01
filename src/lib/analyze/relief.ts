import type { Region, Segmentation } from "./segment";

/** Solid-looking color regions can rise. Ink and narrow neutral strokes stay on the image. */
export function reliefRegions({ labels, regions, w, h }: Segmentation): Region[] {
  const area = new Uint32Array(regions.length);
  const interior = new Uint32Array(regions.length);
  const strokeWidth = 3 * Math.max(w, h) / 120;
  for (let i = 0; i < labels.length; i++) {
    const id = labels[i]!;
    if (id < 0) continue;
    area[id]!++;
    const x = i % w;
    if (x === 0 || x === w - 1 || i < w || i >= (h - 1) * w) continue;
    if (labels[i - w - 1] === id && labels[i - w] === id && labels[i - w + 1] === id &&
      labels[i - 1] === id && labels[i + 1] === id &&
      labels[i + w - 1] === id && labels[i + w] === id && labels[i + w + 1] === id) interior[id]!++;
  }

  return regions.filter((region) => {
    if (region.ink || !area[region.index]) return false;
    const width = region.bbox[2] * w;
    const height = region.bbox[3] * h;
    const length = Math.max(width, height);
    if (length > 5 * Math.min(width, height) && area[region.index]! / length < strokeWidth) return false;
    const brightest = Math.max(...region.rgb);
    const neutral = brightest - Math.min(...region.rgb) < brightest * 0.12;
    return !neutral || (brightest <= 205 && interior[region.index]! >= area[region.index]! * 0.25);
  });
}

/** Carry enclosed color details up with their surrounding surface instead of punching a hole in it. */
export function preserveSurfaceDetails<S extends Segmentation>(seg: S): S {
  const { labels, regions, w, h } = seg;
  const eligible = new Set(reliefRegions(seg).map((region) => region.index));
  const edges = regions.map(() => new Map<number, number>());
  const perimeter = new Uint32Array(regions.length);
  for (let i = 0; i < labels.length; i++) {
    const id = labels[i]!;
    if (id < 0 || regions[id]!.ink) continue;
    const x = i % w;
    const neighbors = [x > 0 ? i - 1 : -1, x < w - 1 ? i + 1 : -1, i >= w ? i - w : -1, i < w * (h - 1) ? i + w : -1];
    const counts = edges[id]!;
    for (const point of neighbors) {
      const neighbor = point >= 0 ? labels[point]! : -1;
      if (neighbor === id) continue;
      perimeter[id]!++;
      if (eligible.has(neighbor)) counts.set(neighbor, (counts.get(neighbor) ?? 0) + 1);
    }
  }

  const owners = new Map<number, number>();
  for (const region of regions) {
    const id = region.index;
    const [x, y, width, height] = region.bbox;
    for (const [neighbor, contact] of edges[id]!) {
      const enclosing = regions[neighbor]!;
      const [left, top, outerWidth, outerHeight] = enclosing.bbox;
      if (contact < perimeter[id]! * 0.8 || enclosing.area < region.area * 2.5) continue;
      if (x > left && y > top && x + width < left + outerWidth && y + height < top + outerHeight) {
        owners.set(id, neighbor);
        break;
      }
    }
  }
  if (!owners.size) return seg;

  const raisedLabels = labels.map((id) => {
    let owner = owners.get(id);
    while (owner !== undefined) {
      id = owner;
      owner = owners.get(id);
    }
    return id;
  });
  // Preserve the label IDs and count pixels after attached details join the surface.
  const areaByRegion = new Uint32Array(regions.length);
  for (const id of raisedLabels) if (id >= 0) areaByRegion[id]!++;
  return { ...seg, labels: raisedLabels, regions: regions.map((region) => ({ ...region, area: areaByRegion[region.index]! / labels.length })) };
}

type Point = [x: number, y: number];
type Edge = { start: number; end: number; direction: number };
export type Outline = { outer: Point[]; holes: Point[][] };

function signedArea(loop: Point[]) {
  return loop.reduce((area, [x, y], i) => {
    const [nx, ny] = loop[(i + 1) % loop.length]!;
    return area + x * ny - nx * y;
  }, 0) / 2;
}

function contains(loop: Point[], [x, y]: Point) {
  let inside = false;
  for (let i = 0, j = loop.length - 1; i < loop.length; j = i++) {
    const [ax, ay] = loop[j]!;
    const [bx, by] = loop[i]!;
    if ((ay > y) !== (by > y) && x < ax + (bx - ax) * (y - ay) / (by - ay)) inside = !inside;
  }
  return inside;
}

/** Trace each mask on pixel corners. Clockwise loops bound solid areas, counterclockwise loops bound holes. */
export function traceReliefOutlines({ labels, w, h }: Segmentation, regionIds: Set<number>): Map<number, Outline[]> {
  const stride = w + 1;
  const minimumOpeningArea = Math.max(8, 8 * (Math.max(w, h) / 120) ** 2);
  const byRegion = new Map<number, Edge[]>();
  for (let i = 0; i < labels.length; i++) {
    const id = labels[i]!;
    if (!regionIds.has(id)) continue;
    const x = i % w;
    const y = (i - x) / w;
    const tl = y * stride + x;
    const tr = tl + 1;
    const bl = tl + stride;
    const br = bl + 1;
    let edges = byRegion.get(id);
    if (!edges) byRegion.set(id, edges = []);
    if (y === 0 || labels[i - w] !== id) edges.push({ start: tl, end: tr, direction: 0 });
    if (x === w - 1 || labels[i + 1] !== id) edges.push({ start: tr, end: br, direction: 1 });
    if (y === h - 1 || labels[i + w] !== id) edges.push({ start: br, end: bl, direction: 2 });
    if (x === 0 || labels[i - 1] !== id) edges.push({ start: bl, end: tl, direction: 3 });
  }

  const result = new Map<number, Outline[]>();
  for (const [id, edges] of byRegion) {
    const outgoing = new Map<number, Edge[]>();
    for (const edge of edges) {
      const at = outgoing.get(edge.start);
      if (at) at.push(edge);
      else outgoing.set(edge.start, [edge]);
    }
    const used = new Set<Edge>();
    const outlines: Outline[] = [];
    const holes: Point[][] = [];
    for (const first of edges) {
      if (used.has(first)) continue;
      const loop: Point[] = [];
      let edge: Edge | undefined = first;
      let closed = false;
      while (edge) {
        used.add(edge);
        loop.push([edge.start % stride, Math.floor(edge.start / stride)]);
        if (edge.end === first.start) {
          closed = true;
          break;
        }
        const next = outgoing.get(edge.end);
        const direction: number = edge.direction;
        edge = undefined;
        // Prefer the right turn when separate pieces touch at a pixel corner.
        for (const turn of [1, 0, 3, 2]) {
          edge = next?.find((candidate) => !used.has(candidate) && candidate.direction === (direction + turn) % 4);
          if (edge) break;
        }
      }
      if (!closed || loop.length < 4) continue;
      const area = signedArea(loop);
      if (area > 0) outlines.push({ outer: loop, holes: [] });
      // Tiny enclosed markings can stay visible in the source texture without making holes in the solid.
      else if (area <= -minimumOpeningArea) holes.push(loop);
    }
    for (const hole of holes) {
      const owner = outlines.filter((outline) => contains(outline.outer, hole[0]!))
        .sort((a, b) => signedArea(a.outer) - signedArea(b.outer))[0];
      owner?.holes.push(hole);
    }
    result.set(id, outlines);
  }
  return result;
}
