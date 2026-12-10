import { describe, expect, it } from "vitest";
import {
  buildColabOneCollectionURL,
  parseColabOneHubQuery,
} from "./colabOneHubQuery";

describe("parseColabOneHubQuery", () => {
  it("recognizes Hugging Face collection URLs and shorthand slugs", () => {
    expect(
      parseColabOneHubQuery(
        "https://huggingface.co/collections/nokeepai/qwen4-35b-a3b-unbound",
      ),
    ).toEqual({
      kind: "collection",
      owner: "nokeepai",
      slug: "qwen4-35b-a3b-unbound",
      canonicalQuery: "collections/nokeepai/qwen4-35b-a3b-unbound",
      url: "https://huggingface.co/collections/nokeepai/qwen4-35b-a3b-unbound",
    });

    expect(
      parseColabOneHubQuery(
        "  https://www.huggingface.co/collections/nokeepai/qwen4-35b-a3b-unbound-6b148161b7a2319cda1ecd64/?tab=models#top  ",
      ),
    ).toEqual({
      kind: "collection",
      owner: "nokeepai",
      slug: "qwen4-35b-a3b-unbound-6b148161b7a2319cda1ecd64",
      canonicalQuery:
        "collections/nokeepai/qwen4-35b-a3b-unbound-6b148161b7a2319cda1ecd64",
      url: "https://huggingface.co/collections/nokeepai/qwen4-35b-a3b-unbound-6b148161b7a2319cda1ecd64",
    });

    expect(
      parseColabOneHubQuery(
        "https://hf.co/collections/nokeepai/qwen4-35b-a3b-unbound/",
      ),
    ).toEqual({
      kind: "collection",
      owner: "nokeepai",
      slug: "qwen4-35b-a3b-unbound",
      canonicalQuery: "collections/nokeepai/qwen4-35b-a3b-unbound",
      url: "https://huggingface.co/collections/nokeepai/qwen4-35b-a3b-unbound",
    });

    expect(
      parseColabOneHubQuery("collections/nokeepai/qwen4-35b-a3b-unbound"),
    ).toEqual({
      kind: "collection",
      owner: "nokeepai",
      slug: "qwen4-35b-a3b-unbound",
      canonicalQuery: "collections/nokeepai/qwen4-35b-a3b-unbound",
      url: "https://huggingface.co/collections/nokeepai/qwen4-35b-a3b-unbound",
    });
  });

  it("recognizes model repository URLs on huggingface.co and hf.co, plus direct slugs", () => {
    expect(
      parseColabOneHubQuery(
        "https://huggingface.co/nokeepai/Qwen4-35B-A3B-Unbound-GGUF/blob/main/Q4_K_M/Qwen4-35B-A3B-Unbound-Q4_K_M-00001-of-00002.gguf",
      ),
    ).toEqual({
      kind: "repo",
      repo: "nokeepai/Qwen4-35B-A3B-Unbound-GGUF",
      preferredFile:
        "Q4_K_M/Qwen4-35B-A3B-Unbound-Q4_K_M-00001-of-00002.gguf",
      fromUrl: true,
    });

    expect(
      parseColabOneHubQuery("https://hf.co/nokeepai/Qwen4-35B-A3B-Unbound-FP8"),
    ).toEqual({
      kind: "repo",
      repo: "nokeepai/Qwen4-35B-A3B-Unbound-FP8",
      preferredFile: "",
      fromUrl: true,
    });

    expect(
      parseColabOneHubQuery("nokeepai/Qwen4-35B-A3B-Unbound-GGUF"),
    ).toEqual({
      kind: "repo",
      repo: "nokeepai/Qwen4-35B-A3B-Unbound-GGUF",
      preferredFile: "",
      fromUrl: false,
    });
  });

  it("rejects reserved Hugging Face namespaces, path traversal, and untrusted hosts", () => {
    expect(
      parseColabOneHubQuery("https://huggingface.co/collections/nokeepai"),
    ).toEqual({
      kind: "text",
      query: "https://huggingface.co/collections/nokeepai",
    });
    expect(
      parseColabOneHubQuery("https://huggingface.co/datasets/org"),
    ).toEqual({
      kind: "text",
      query: "https://huggingface.co/datasets/org",
    });
    expect(
      parseColabOneHubQuery("https://huggingface.co/collections/../etc"),
    ).toEqual({
      kind: "text",
      query: "https://huggingface.co/collections/../etc",
    });
    expect(
      parseColabOneHubQuery("https://evil.example/collections/nokeepai/qwen4"),
    ).toEqual({
      kind: "text",
      query: "https://evil.example/collections/nokeepai/qwen4",
    });
    expect(parseColabOneHubQuery("collections/nokeepai")).toEqual({
      kind: "text",
      query: "collections/nokeepai",
    });
    expect(buildColabOneCollectionURL("..", "slug")).toBe(
      "https://huggingface.co/",
    );
  });
});
