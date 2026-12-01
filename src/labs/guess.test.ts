import { describe, expect, it } from "vitest";
import { guessTemplate } from "./templates";

describe("guessTemplate", () => {
  it("does not call an electrochemical or solar cell an animal cell", () => {
    expect(guessTemplate("electrochemical cell.png")?.id).not.toBe("animal-cell");
    expect(guessTemplate("Daniell cell diagram")?.id).not.toBe("animal-cell");
    expect(guessTemplate("solar-cell.jpg")).toBeNull();
  });
  it("still recognises a biology cell", () => {
    expect(guessTemplate("animal cell.png")?.id).toBe("animal-cell");
    expect(guessTemplate("cell membrane and nucleus")?.id).toBe("animal-cell");
  });
});
