import { describe, expect, it } from "vitest";
import {
  COLABONE_ANIME_EDIT_QUICK_CHIPS,
  COLABONE_ANIME_STORY_PRESETS,
  mixColabOneAnimeChips,
} from "./colabOneAnimePromptMixer";

describe("colabOneAnimePromptMixer", () => {
  it("mixes diverse character chips across archetypes and respects exclude list", () => {
    const first = mixColabOneAnimeChips({
      category: "character",
      archetype: "all",
      count: 6,
    });
    expect(first).toHaveLength(6);
    expect(new Set(first.map((c) => c.text)).size).toBe(6);
    for (const chip of first) {
      expect(chip.text.length).toBeGreaterThan(15);
      expect(chip.suggestedName.length).toBeGreaterThan(2);
    }

    const second = mixColabOneAnimeChips({
      category: "character",
      archetype: "guofeng",
      count: 4,
      exclude: first.map((c) => c.text),
    });
    expect(second).toHaveLength(4);
    for (const chip of second) {
      expect(chip.archetype).toBe("guofeng");
    }
  });

  it("provides curated scene, prop, story, and edit tweak inspirations", () => {
    const scenes = mixColabOneAnimeChips({ category: "scene", count: 5 });
    const props = mixColabOneAnimeChips({ category: "prop", count: 5 });
    expect(scenes).toHaveLength(5);
    expect(props).toHaveLength(5);
    expect(COLABONE_ANIME_STORY_PRESETS.length).toBeGreaterThanOrEqual(4);
    expect(COLABONE_ANIME_EDIT_QUICK_CHIPS.character.length).toBeGreaterThanOrEqual(5);
    expect(COLABONE_ANIME_EDIT_QUICK_CHIPS.keyframe.length).toBeGreaterThanOrEqual(3);
  });
});
