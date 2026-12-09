import { describe, expect, it, vi } from "vitest";
import { createRenderer, createSSRApp, h, ssrContextKey, type Component } from "vue";
import { renderToString } from "vue/server-renderer";
import ColabOneWizardStepper, {
  type ColabOneWizardStepItem,
} from "./ColabOneWizardStepper.vue";

async function readLocalSource(relPath: string): Promise<string> {
  const fsSpecifier = "node:fs";
  const { readFileSync } = (await import(
    /* @vite-ignore */ fsSpecifier
  )) as unknown as {
    readFileSync: (path: URL, encoding: string) => string;
  };
  return readFileSync(new URL(relPath, import.meta.url), "utf8");
}

const noopRenderer = createRenderer<object, object>({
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

function extractClassSets(html: string, requiredToken: string): Set<string>[] {
  const matches = html.match(/class="([^"]*)"/g) || [];
  return matches
    .map((m) => new Set(m.slice(7, -1).split(/\s+/).filter(Boolean)))
    .filter((set) => set.has(requiredToken));
}

describe("ColabOneWizardStepper", () => {
  it("renders Ant Design outlined steps, inline connectors, and official 90-degree loading arc", async () => {
    const steps: ColabOneWizardStepItem[] = [
      { id: "setup", title: "设定与引擎", subtitle: "林渊 · Seedream 4.5", done: true },
      { id: "hero", title: "主定妆照", subtitle: "正在生成候选...", busy: true },
      { id: "views", title: "多视角与微调", subtitle: "锁脸扩图与画廊", optional: true },
      { id: "voice", title: "配音与保存", subtitle: "中文 · 国漫少年" },
    ];

    const app = createSSRApp({
      render: () =>
        h(ColabOneWizardStepper as Component, {
          steps,
          activeId: "hero",
          testId: "cast-stepper",
          stepTestIdPrefix: "cast-step",
          onSelect: vi.fn(),
        }),
    });

    const html = await renderToString(app);

    const stepClasses = extractClassSets(html, "co-wizard-step-item");
    expect(stepClasses).toHaveLength(4);
    expect(stepClasses[0].has("is-done")).toBe(true);
    expect(stepClasses[1].has("is-active")).toBe(true);
    expect(stepClasses[1].has("is-busy")).toBe(true);
    expect(stepClasses[3].has("is-last")).toBe(true);

    expect(html).toContain('data-testid="cast-step-setup"');
    expect(html).toContain('data-testid="cast-step-hero"');
    expect(html).toContain('aria-current="step"');

    // Busy step renders the official Ant Design LoadingOutlined 90-degree arc SVG
    expect((html.match(/co-wizard-spin/g) || []).length).toBe(1);
    expect(html).toContain("M988 548c-19.9 0-36-16.1-36-36");

    // 3 inline 1px connectors for 4 steps, with only the first connector filled
    const connectors = extractClassSets(html, "co-wizard-step-connector");
    expect(connectors).toHaveLength(3);
    expect(connectors[0].has("is-filled")).toBe(true);
    expect(connectors[1].has("is-filled")).toBe(false);
    expect(connectors[2].has("is-filled")).toBe(false);

    // Optional label renders cleanly inline
    expect(html).toContain("co-wizard-step-opt");
    expect(html).toContain("可选");

    // Compact mobile summary reflects the active step index, total, busy state, and subtitle
    expect(html).toContain('data-testid="cast-stepper-mobile-summary"');
    const summaryClasses = extractClassSets(html, "co-wizard-mobile-summary");
    expect(summaryClasses).toHaveLength(1);
    expect(summaryClasses[0].has("is-busy")).toBe(true);
    expect(html).toContain("2/4");
    expect(html).toContain("正在生成候选...");
  });

  it("surfaces optional label in mobile summary when active step is optional and omits summary when empty", async () => {
    const optionalSteps: ColabOneWizardStepItem[] = [
      { id: "hero", title: "设定与主定妆", subtitle: "已选主图", done: true },
      { id: "views", title: "多视角与微调", subtitle: "锁脸扩图与画廊", optional: true },
      { id: "voice", title: "配音与保存", subtitle: "中文 · 少年" },
    ];
    const htmlOpt = await renderToString(
      createSSRApp({
        render: () =>
          h(ColabOneWizardStepper as Component, {
            steps: optionalSteps,
            activeId: "views",
            testId: "anime-cast-stepper",
          }),
      }),
    );
    expect(htmlOpt).toContain('data-testid="anime-cast-stepper-mobile-summary"');
    expect(htmlOpt).toContain("co-wizard-mobile-opt");
    expect(htmlOpt).toContain("2/3");
    expect(htmlOpt).toContain("锁脸扩图与画廊");

    const plainSteps: ColabOneWizardStepItem[] = [
      { id: "media", title: "导入与裁剪", done: true },
      { id: "save", title: "保存音色" },
    ];
    const htmlPlain = await renderToString(
      createSSRApp({
        render: () =>
          h(ColabOneWizardStepper as Component, {
            steps: plainSteps,
            activeId: "save",
            compact: true,
          }),
      }),
    );
    expect(htmlPlain).not.toContain("co-wizard-mobile-summary");
  });

  it("keeps mobile horizontal layout, connector geometry, specificity reset, and hover guard in CSS", async () => {
    const src = await readLocalSource("./ColabOneWizardStepper.vue");
    expect(src).toContain("@container (max-width: 680px)");
    expect(src).toContain(".co-wizard-step-item:not(:first-child)");
    expect(src).toContain("grid-auto-flow: column;");
    expect(src).toContain("left: calc(50% + 16px);");
    expect(src).toContain("right: calc(-50% + 16px);");
    expect(src).toContain("box-sizing: border-box;");
    expect(src).toContain("@media (hover: hover)");
    expect(src).toContain("@media (pointer: coarse) and (max-height: 540px)");
  });

  it("supports compact sizing and removes spinner once idle", async () => {
    const steps: ColabOneWizardStepItem[] = [
      { id: "media", title: "导入与裁剪", done: true },
      { id: "extract", title: "音轨分离", done: true },
      { id: "save", title: "保存音色" },
    ];

    const app = createSSRApp({
      render: () =>
        h(ColabOneWizardStepper as Component, {
          steps,
          activeId: "save",
          compact: true,
        }),
    });

    const html = await renderToString(app);
    const roots = extractClassSets(html, "co-wizard-stepper");
    expect(roots).toHaveLength(1);
    expect(roots[0].has("is-compact")).toBe(true);
    expect((html.match(/co-wizard-spin/g) || []).length).toBe(0);

    const connectors = extractClassSets(html, "co-wizard-step-connector");
    expect(connectors).toHaveLength(2);
    expect(connectors.every((c) => c.has("is-filled"))).toBe(true);
  });

  it("supports keyboard navigation across steps via ArrowRight, ArrowLeft, Home, and End", () => {
    const onSelect = vi.fn();
    const steps: ColabOneWizardStepItem[] = [
      { id: "setup", title: "设定" },
      { id: "hero", title: "主图" },
      { id: "views", title: "多视角" },
    ];
    const bare: Component = {
      ...(ColabOneWizardStepper as Component),
      render: () => null,
    };
    const app = noopRenderer.createApp({
      render: () =>
        h(bare, {
          steps,
          activeId: "setup",
          onSelect,
        }),
    });
    app.provide(ssrContextKey, { modules: new Set() });
    app.mount({});
    const setupState = (app as any)._instance.subTree.component.setupState;

    const focusSpy = vi.fn();
    const fakeEvent = (key: string) =>
      ({
        key,
        preventDefault: vi.fn(),
        currentTarget: {
          closest: () => ({
            querySelectorAll: () => [
              { focus: focusSpy },
              { focus: focusSpy },
              { focus: focusSpy },
            ],
          }),
        },
      }) as unknown as KeyboardEvent;

    setupState.handleStepKeydown(fakeEvent("ArrowRight"), 0);
    expect(onSelect).toHaveBeenLastCalledWith("hero");

    setupState.handleStepKeydown(fakeEvent("ArrowLeft"), 0);
    expect(onSelect).toHaveBeenLastCalledWith("views");

    setupState.handleStepKeydown(fakeEvent("End"), 0);
    expect(onSelect).toHaveBeenLastCalledWith("views");

    setupState.handleStepKeydown(fakeEvent("Home"), 2);
    expect(onSelect).toHaveBeenLastCalledWith("setup");
    expect(focusSpy).toHaveBeenCalledTimes(4);

    app.unmount();
  });
});
