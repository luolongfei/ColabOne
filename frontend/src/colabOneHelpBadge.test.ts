import { afterEach, describe, expect, it, vi } from "vitest";
import { createRenderer, h, nextTick, reactive, ssrContextKey, type Component } from "vue";
import ColabOneHelpBadge from "./ColabOneHelpBadge.vue";
import { setColabOneLocale } from "./i18n";

vi.mock("ant-design-vue", () => ({ Popover: {} }));
vi.mock("@phosphor-icons/vue", () => ({ PhQuestion: {} }));

const renderer = createRenderer<object, object>({
  patchProp() {},
  insert() {},
  remove() {},
  createElement: () => ({}),
  createText: () => ({}),
  createComment: () => ({}),
  setText() {},
  setElementText() {},
  parentNode: () => null,
  nextSibling: () => null,
});

function mountSetupState(component: Component, initialProps: Record<string, unknown>) {
  const props = reactive(initialProps);
  const bare = { ...component, render: () => null };
  const app = renderer.createApp({ render: () => h(bare, props) });
  app.provide(ssrContextKey, { modules: new Set() });
  app.mount({});
  const state = (app as any)._instance.subTree.component.setupState;
  return { state, props, unmount: () => app.unmount() };
}

async function readLocalSource(relPath: string): Promise<string> {
  const fsSpecifier = "node:fs";
  const { readFileSync } = (await import(
    /* @vite-ignore */ fsSpecifier
  )) as unknown as {
    readFileSync: (path: URL, encoding: string) => string;
  };
  return readFileSync(new URL(relPath, import.meta.url), "utf8");
}

describe("ColabOneHelpBadge & Anime Studio self-review regressions", () => {
  afterEach(() => {
    setColabOneLocale("zh-CN", { persist: false, syncNative: false });
  });

  it("resolves accessible aria labels and avoids double-toggling popover open state", async () => {
    const { state, props, unmount } = mountSetupState(ColabOneHelpBadge, {
      title: "2D 画风怎么选？",
    });
    expect(state.open).toBe(false);
    expect(state.resolvedAria).toBe("了解「2D 画风怎么选？」");
    expect(state.itemSeparator).toBe("：");

    setColabOneLocale("en-US", { persist: false, syncNative: false });
    await nextTick();
    expect(state.resolvedAria).toBe("About 2D 画风怎么选？");
    expect(state.itemSeparator).toBe(": ");

    props.title = "";
    await nextTick();
    expect(state.resolvedAria).toBe("View help details");

    setColabOneLocale("ko-KR", { persist: false, syncNative: false });
    await nextTick();
    expect(state.itemSeparator).toBe(": ");

    props.ariaLabel = "自定义说明";
    await nextTick();
    expect(state.resolvedAria).toBe("自定义说明");
    unmount();

    const badgeSrc = await readLocalSource("./ColabOneHelpBadge.vue");
    expect(badgeSrc).toContain(`:trigger="['hover', 'click']"`);
    expect(badgeSrc).toContain(`:destroy-tooltip-on-hide="true"`);
    expect(badgeSrc).toContain(`@click.prevent.stop`);
    expect(badgeSrc).toContain(`:aria-expanded="open"`);
    expect(badgeSrc).toContain(`aria-haspopup="dialog"`);
    expect(badgeSrc).not.toContain(`open = !open`);
  });

  it("enforces anime modal race guards, ResizeObserver sync, and clean label semantics", async () => {
    const editSrc = await readLocalSource("./ColabOneAnimeImageEditModal.vue");
    expect(editSrc).toContain("editSessionId");
    expect(editSrc).toContain("new ResizeObserver");
    expect(editSrc).toContain("if (!brushEnabled.value || comparingOriginal.value) return;");

    const castSrc = await readLocalSource("./ColabOneAnimeCastStudio.vue");
    expect(castSrc).toContain("selectItemReqId");
    expect(castSrc).toContain("watch(activeCategory,");
    expect(castSrc).toContain("watch(editTtsEngine,");

    const sbSrc = await readLocalSource("./ColabOneAnimeStoryboardStudio.vue");
    expect(sbSrc).toContain("normalizeCameraMotionValue");
    expect(sbSrc).toContain(`baseProj.keyframe_engine === "colab_flux2"`);
    // HelpBadge buttons must not be nested inside <label> toggle wrappers.
    expect(sbSrc).not.toMatch(/<label>(?:(?!<\/label>)[\s\S])*<ColabOneHelpBadge/);

    const runtimePresetsSrc = await readLocalSource("./RuntimeParamPresets.vue");
    expect(runtimePresetsSrc).toContain("models.engineHelpTitle");
    expect(runtimePresetsSrc).toContain("models.specHelpTitle");
    expect(runtimePresetsSrc).toContain("models.kvHelpTitle");
    expect(runtimePresetsSrc).not.toMatch(
      /<label[^>]*>(?:(?!<\/label>)[\s\S])*<ColabOneHelpBadge/,
    );
  });
});
