import { describe, expect, it } from "vitest";
import {
  COLABONE_ANIME_EDIT_QUICK_CHIPS,
  COLABONE_ANIME_STORY_PRESETS,
  formatColabOneAnimeDirectionPrompt,
  mixColabOneAnimeChips,
  resolveColabOneAnimeArchetypeHint,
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

  it("supports directional filters and custom keywords for character, scene, and prop", () => {
    const direction = {
      genderAge: "girl" as const,
      worldTheme: "cyber" as const,
      vibe: "aloof" as const,
      keywords: "银发、太刀、蓝白配",
    };
    const prompt = formatColabOneAnimeDirectionPrompt("character", direction);
    expect(prompt).toContain("少女");
    expect(prompt).toContain("赛博都市");
    expect(prompt).toContain("清冷高岭");
    expect(prompt).toContain("银发、太刀、蓝白配");
    expect(resolveColabOneAnimeArchetypeHint(direction)).toBe("cyber");

    const chips = mixColabOneAnimeChips({
      category: "character",
      direction,
      count: 6,
    });
    expect(chips).toHaveLength(6);
    expect(chips.every((c) => c.text.includes("银发、太刀、蓝白配"))).toBe(true);
    expect(chips.every((c) => c.archetype === "cyber")).toBe(true);

    const scenePrompt = formatColabOneAnimeDirectionPrompt("scene", {
      sceneLighting: "night",
      sceneSetting: "guofeng",
      keywords: "灯笼",
    });
    expect(scenePrompt).toContain("夜景霓虹");
    expect(scenePrompt).toContain("古风仙境");
    expect(scenePrompt).toContain("灯笼");
    const scenes = mixColabOneAnimeChips({
      category: "scene",
      direction: { sceneLighting: "night", sceneSetting: "guofeng", keywords: "灯笼" },
      count: 4,
    });
    expect(scenes).toHaveLength(4);
    expect(scenes.every((c) => c.text.includes("灯笼"))).toBe(true);

    const propPrompt = formatColabOneAnimeDirectionPrompt("prop", {
      propType: "weapon",
      propEffect: "crystal",
      keywords: "星蓝结晶",
    });
    expect(propPrompt).toContain("冷兵器");
    expect(propPrompt).toContain("水晶玉石");
    expect(propPrompt).toContain("星蓝结晶");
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
