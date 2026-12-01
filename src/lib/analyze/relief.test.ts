import { describe, expect, it } from "vitest";
import { preserveSurfaceDetails, reliefRegions, traceReliefOutlines } from "./relief";
import { segmentPixels, type Segmentation } from "./segment";

describe("uploaded diagram relief", () => {
  it("keeps a grey solid and filters black ink and a long grey leader line", () => {
    const w = 72;
    const h = 45;
    const pixels = new Uint8ClampedArray(w * h * 4).fill(255);
    function fill(x: number, y: number, width: number, height: number, rgb: [number, number, number]) {
      for (let row = y; row < y + height; row++) {
        for (let column = x; column < x + width; column++) pixels.set(rgb, (row * w + column) * 4);
      }
    }
    fill(8, 7, 20, 18, [165, 171, 169]);
    // A thicker endpoint widens the bounding box, while the leader still has a thin body.
    fill(31, 10, 28, 1, [165, 171, 169]);
    fill(31, 9, 2, 4, [165, 171, 169]);
    fill(8, 32, 51, 2, [40, 40, 40]);
    const seg = segmentPixels(pixels, w, h);
    expect(seg.regions).toHaveLength(3);
    const solids = reliefRegions(seg);
    expect(solids).toHaveLength(1);
    expect(solids[0]?.bbox).toEqual([8 / w, 7 / h, 20 / w, 18 / h]);
  });

  it("keeps a large opening and separates components touching only at a corner", () => {
    const w = 13;
    const h = 13;
    const labels = new Int16Array(w * h).fill(-1);
    for (let y = 1; y < 8; y++) {
      for (let x = 1; x < 8; x++) {
        if (x < 3 || x > 5 || y < 3 || y > 5) labels[y * w + x] = 0;
      }
    }
    for (let y = 8; y < 12; y++) {
      for (let x = 8; x < 12; x++) labels[y * w + x] = 0;
    }
    const seg: Segmentation = { labels, w, h, regions: [] };
    const outlines = traceReliefOutlines(seg, new Set([0])).get(0);
    expect(outlines?.map(({ outer, holes }) => [outer.length, holes.length])).toEqual([[28, 1], [16, 0]]);
  });

  it("keeps repeated small cells beyond the former fourteen-region limit", () => {
    const w = 100;
    const h = 70;
    const pixels = new Uint8ClampedArray(w * h * 4).fill(255);
    for (let y = 7; y < 54; y += 10) {
      for (let x = 7; x < 75; x += 10) {
        for (let row = y; row < y + 5; row++) {
          for (let column = x; column < x + 5; column++) pixels.set([68, 165, 117], (row * w + column) * 4);
        }
      }
    }
    const seg = segmentPixels(pixels, w, h);
    expect(reliefRegions(seg)).toHaveLength(35);
  });

  it("raises an enclosed color detail with its host and keeps an isolated cell", () => {
    const w = 48;
    const h = 34;
    const pixels = new Uint8ClampedArray(w * h * 4).fill(255);
    function fill(x: number, y: number, size: number, rgb: [number, number, number]) {
      for (let row = y; row < y + size; row++) {
        for (let column = x; column < x + size; column++) pixels.set(rgb, (row * w + column) * 4);
      }
    }
    fill(5, 5, 21, [62, 153, 103]);
    fill(12, 12, 6, [63, 210, 221]);
    fill(33, 14, 6, [63, 210, 221]);
    const seg = segmentPixels(pixels, w, h);
    const outside = seg.labels[6 * w + 6];
    const inside = 14 * w + 14;
    const separate = 15 * w + 35;
    expect(seg.labels[inside]).not.toBe(outside);
    const raised = preserveSurfaceDetails(seg);
    expect(raised.labels[inside]).toBe(outside);
    expect(raised.labels[separate]).toBe(seg.labels[separate]);
    expect(reliefRegions(raised)).toHaveLength(2);
  });
});
