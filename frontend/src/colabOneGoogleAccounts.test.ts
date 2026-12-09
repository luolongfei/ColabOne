import { describe, expect, it } from "vitest";
import {
  colabOneAccountAvatarInitial,
  colabOneAccountAvatarTone,
  colabOneMaskAccountDisplayName,
  resolveColabOneSavedAccountsMax,
  validateColabOneAccountNote,
} from "./colabOneGoogleAccounts";
import { buildColabOnePrivacyContext } from "./colabOnePrivacy";
import {
  setColabOneLocale,
  tb,
  translateColabOneBackendText,
  type ColabOneLocale,
} from "./i18n";
import {
  COLABONE_ACCOUNT_NOTE_MAX_LENGTH,
  COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS,
  createColabOneSnapshot,
} from "./types";

describe("colabOneGoogleAccounts helpers", () => {
  it("computes deterministic avatar initials and tones across Latin and CJK names", () => {
    expect(colabOneAccountAvatarInitial({ name: "alice chen", email: "a@example.com" })).toBe("A");
    expect(colabOneAccountAvatarInitial({ name: "林小明", email: "lin@example.com" })).toBe("林");
    expect(colabOneAccountAvatarInitial({ name: "", email: "bob@work.example.com" })).toBe("B");
    expect(colabOneAccountAvatarInitial({ name: "   ", email: "---" })).toBe("G");

    const toneA = colabOneAccountAvatarTone({ id: "sub_123", email: "a@example.com" });
    const toneB = colabOneAccountAvatarTone({ id: "sub_123", email: "a@example.com" });
    expect(toneA).toBe(toneB);
  });

  it("masks personal display names in privacy mode without leaking characters", () => {
    expect(colabOneMaskAccountDisplayName("")).toBe("");
    const masked = colabOneMaskAccountDisplayName("Alice Chen");
    expect(masked).toMatch(/^•{3,8}$/);
    expect(masked).not.toContain("A");
    expect(masked).not.toContain("Alice");
  });

  it("validates custom account notes against control chars and max rune length", () => {
    expect(validateColabOneAccountNote("  个人 Pro  ")).toEqual({
      valid: true,
      value: "个人 Pro",
    });
    expect(validateColabOneAccountNote("   ")).toEqual({
      valid: true,
      value: "",
    });
    expect(validateColabOneAccountNote("bad\nnote")).toEqual({
      valid: false,
      value: "bad\nnote",
      reason: "control_chars",
    });
    expect(
      validateColabOneAccountNote("字".repeat(COLABONE_ACCOUNT_NOTE_MAX_LENGTH + 1)),
    ).toEqual({
      valid: false,
      value: "字".repeat(COLABONE_ACCOUNT_NOTE_MAX_LENGTH + 1),
      reason: "too_long",
    });
    expect(
      validateColabOneAccountNote("字".repeat(COLABONE_ACCOUNT_NOTE_MAX_LENGTH)).valid,
    ).toBe(true);
  });

  it("resolves saved account max cap cleanly", () => {
    expect(resolveColabOneSavedAccountsMax(undefined)).toBe(COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS);
    expect(resolveColabOneSavedAccountsMax(0)).toBe(COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS);
    expect(resolveColabOneSavedAccountsMax(5)).toBe(5);
  });

  it("includes all saved account emails in privacy redaction context", () => {
    const snap = createColabOneSnapshot();
    snap.account.email = "active@realdomain.org";
    snap.saved_accounts = [
      {
        id: "sub_1",
        email: "active@realdomain.org",
        active: true,
        persistent_login: true,
        drive_authorized: true,
        drive_headless: true,
      },
      {
        id: "sub_2",
        email: "work-secondary@corp.io",
        active: false,
        persistent_login: true,
        drive_authorized: true,
        drive_headless: false,
      },
    ];
    const ctx = buildColabOnePrivacyContext(snap);
    expect(ctx.emails).toContain("active@realdomain.org");
    expect(ctx.emails).toContain("work-secondary@corp.io");
  });

  it("translates all multi-account backend sentinel errors across all 6 locales", () => {
    const messages = [
      "最多可保存 5 个 Google 账号，请先移除不再使用的账号后再添加",
      "未找到指定的已保存 Google 账号",
      "该账号的本机登录凭据已失效，请重新登录",
      "退出登录前请先释放当前实例",
      "移除当前账号前请先释放当前实例",
      "账号备注不能超过 32 个字符",
      "账号备注包含不支持的控制字符",
      "已切换 Google 账号",
      "已退出当前 Google 账号（登录凭据已保留在已保存列表中）",
      "已移除本地保存的 Google 账号",
      "迁移文件中的 Google 账号名称包含非法控制字符",
      "迁移文件中的 Google 账号名称超出长度限制",
      "正在取消 Google 登录",
      "已请求取消 Google 登录",
      "已取消 Google 登录",
    ];
    const locales: ColabOneLocale[] = ["zh-CN", "en-US", "zh-TW", "zh-HK", "ja-JP", "ko-KR"];
    try {
      for (const locale of locales) {
        setColabOneLocale(locale, { persist: false, syncNative: false });
        for (const msg of messages) {
          const translated = translateColabOneBackendText(msg, locale);
          expect(translated.length).toBeGreaterThan(0);
          expect(tb(msg)).toBe(translated);
          if (locale !== "zh-CN") {
            expect(translated, `${locale} missing translation for ${msg}`).not.toBe(msg);
          }
        }
      }
    } finally {
      setColabOneLocale("zh-CN", { persist: false, syncNative: false });
    }
  });
});
