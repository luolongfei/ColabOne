import { describe, expect, it } from "vitest";
import {
  formatColabOneModelDirectionPrompt,
  mixColabOneModelChips,
  mixColabOnePoseChips,
} from "./colabOneFashionPromptMixer";

function seededRng(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 0x100000000;
  };
}

describe("colabOneFashionPromptMixer", () => {
  it("generates distinct kidswear model persona chips with dedupe exclusion", () => {
    const first = mixColabOneModelChips({
      audience: "kids_all",
      count: 6,
      locale: "zh-CN",
      rng: seededRng(42),
    });
    expect(first).toHaveLength(6);
    expect(first.every((c) => c.audience.startsWith("kids_"))).toBe(true);
    expect(new Set(first.map((c) => c.text)).size).toBe(6);

    const second = mixColabOneModelChips({
      audience: "kids_all",
      count: 6,
      exclude: first.map((c) => c.text),
      locale: "zh-CN",
      rng: seededRng(99),
    });
    expect(second).toHaveLength(6);
    for (const item of second) {
      expect(first.some((prev) => prev.text === item.text)).toBe(false);
    }
  });

  it("supports English locale and targeted audiences", () => {
    const chips = mixColabOneModelChips({
      audience: "adult_female",
      count: 4,
      locale: "en-US",
      rng: seededRng(7),
    });
    expect(chips).toHaveLength(4);
    expect(chips.every((c) => c.audience === "adult_female")).toBe(true);
    expect(chips.every((c) => /cotton|basewear|sneakers/i.test(c.text))).toBe(
      true,
    );
  });

  it("generates distinct pose chips across kids and adult categories", () => {
    const kidsPoses = mixColabOnePoseChips({
      category: "kids",
      count: 5,
      locale: "zh-CN",
      rng: seededRng(11),
    });
    expect(kidsPoses).toHaveLength(5);
    expect(new Set(kidsPoses).size).toBe(5);

    const allPoses = mixColabOnePoseChips({
      category: "all",
      count: 6,
      exclude: kidsPoses,
      locale: "zh-CN",
      rng: seededRng(21),
    });
    expect(allPoses).toHaveLength(6);
    for (const p of allPoses) {
      expect(kidsPoses.includes(p)).toBe(false);
    }
  });
  it("keeps every rear pose paired with a rear camera and side poses with a side camera", () => {
    for (const category of ["adult_female", "adult_male"] as const) {
      const all: string[] = [];
      for (let seed = 0; seed < 40; seed++) {
        all.push(
          ...mixColabOnePoseChips({
            category,
            count: 10,
            locale: "en-US",
            rng: seededRng(seed),
          }),
        );
      }
      const rear = all.filter((text) =>
        /rear-view stance|full back-view stance/.test(text),
      );
      expect(rear.length).toBeGreaterThan(0);
      expect(rear.every((text) => /full-body back/.test(text))).toBe(true);
      expect(
        rear.every(
          (text) =>
            !/front framing|three-quarter framing|waist-up medium framing/.test(
              text,
            ),
        ),
      ).toBe(true);
      const side = all.filter((text) =>
        /45-degree angle|45-degree three-quarter stance/.test(text),
      );
      expect(side.length).toBeGreaterThan(0);
      expect(
        side.every(
          (text) =>
            !/front e-commerce framing|front framing|back silhouette framing/.test(
              text,
            ),
        ),
      ).toBe(true);
    }
  });

  it.each([
    ["ja-JP", /[ぁ-ゟ]/],
    ["ko-KR", /[가-힣]/],
    ["zh-TW", /歲|髮|褲/],
    ["zh-HK", /歲|髮|褲/],
  ])(
    "produces localized model and pose suggestions for %s",
    (locale, characters) => {
      const models = mixColabOneModelChips({
        audience: "adult_female",
        count: 6,
        locale,
        rng: seededRng(12),
      });
      const poses = mixColabOnePoseChips({
        category: "adult_female",
        count: 6,
        locale,
        rng: seededRng(12),
      });
      expect(models).toHaveLength(6);
      expect(poses).toHaveLength(6);
      expect(models.every((model) => characters.test(model.text))).toBe(true);
      expect(
        poses.every((pose) =>
          locale.startsWith("zh")
            ? /構圖|商品照|中景/.test(pose)
            : characters.test(pose),
        ),
      ).toBe(true);
      expect(models.every((model) => !/岁|发|图|裤/.test(model.text))).toBe(
        true,
      );
      expect(poses.every((pose) => !/构图|正面稳健|后背剪裁/.test(pose))).toBe(
        true,
      );
    },
  );

  it("keeps English metadata localized and uses English for unknown locales", () => {
    for (const locale of ["en-US", "fr-FR"]) {
      const chips = mixColabOneModelChips({
        audience: "adult_male",
        count: 6,
        locale,
        rng: seededRng(5),
      });
      expect(
        chips.every(
          (chip) => !/[\u3400-\u9fff]/.test(chip.text + chip.styleTag),
        ),
      ).toBe(true);
    }
  });

  it("fills the requested batch without duplicates even with a constant random source", () => {
    for (const locale of ["zh-CN", "en-US", "zh-TW", "ja-JP", "ko-KR"]) {
      const first = mixColabOneModelChips({
        audience: "kids_young",
        count: 10,
        locale,
        rng: () => 0,
      });
      const second = mixColabOneModelChips({
        audience: "kids_young",
        count: 10,
        locale,
        exclude: first.map((chip) => chip.text),
        rng: () => 0,
      });
      expect(first).toHaveLength(10);
      expect(second).toHaveLength(10);
      expect(new Set([...first, ...second].map((chip) => chip.text)).size).toBe(
        20,
      );
      const poses = mixColabOnePoseChips({
        category: "detail",
        count: 10,
        locale,
        rng: () => 0,
      });
      const more = mixColabOnePoseChips({
        category: "detail",
        count: 10,
        locale,
        exclude: poses,
        rng: () => 0,
      });
      expect(poses).toHaveLength(10);
      expect(more).toHaveLength(10);
      expect(new Set([...poses, ...more]).size).toBe(20);
      expect(
        [...poses, ...more].every((text) => !text.includes("undefined")),
      ).toBe(true);
    }
  });

  it("normalizes non-finite and fractional batch sizes", () => {
    expect(mixColabOneModelChips({ count: Number.NaN })).toHaveLength(6);
    expect(
      mixColabOnePoseChips({ count: Number.POSITIVE_INFINITY }),
    ).toHaveLength(6);
    expect(mixColabOneModelChips({ count: 2.7 })).toHaveLength(2);
    expect(mixColabOnePoseChips({ count: 2.7 })).toHaveLength(2);
  });

  it("applies directional style, vibe, and keywords across locales", () => {
    const formatted = formatColabOneModelDirectionPrompt({
      style: "korean",
      vibe: "cool",
      keywords: "黑长直、极简米白",
    });
    expect(formatted.styleHint).toContain("韩系");
    expect(formatted.userInput).toContain("清冷高级");
    expect(formatted.userInput).toContain("黑长直、极简米白");

    const zhChips = mixColabOneModelChips({
      audience: "adult_female",
      direction: { style: "korean", vibe: "cool", keywords: "黑长直" },
      count: 4,
      locale: "zh-CN",
      rng: seededRng(3),
    });
    expect(zhChips).toHaveLength(4);
    expect(zhChips.every((c) => c.text.includes("韩系买手店简约风"))).toBe(true);
    expect(zhChips.every((c) => c.text.includes("清冷高级松弛气场"))).toBe(true);
    expect(zhChips.every((c) => c.text.includes("黑长直"))).toBe(true);

    const enChips = mixColabOneModelChips({
      audience: "adult_female",
      direction: { style: "editorial", vibe: "cool", keywords: "sleek bun" },
      count: 4,
      locale: "en-US",
      rng: seededRng(3),
    });
    expect(enChips).toHaveLength(4);
    expect(
      enChips.every((c) => !/[\u3400-\u9fff]/.test(c.text + c.styleTag)),
    ).toBe(true);
    expect(enChips.every((c) => c.text.includes("sleek bun"))).toBe(true);
  });
});
