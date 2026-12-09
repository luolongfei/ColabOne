package controller

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"strings"
)

// Account types are user declarations, independent of Google entitlements and CU plans.
func colabOneValidAccountType(value string) bool {
	return value == "free" || value == "pro" || value == "ultra"
}

func colabOneAccountTypeKey(email string) string {
	sum := sha256.Sum256([]byte(strings.ToLower(strings.TrimSpace(email))))
	return "account_type:" + hex.EncodeToString(sum[:])
}

func (c *ColabOneController) declaredAccountTypeForEmail(email string) string {
	if c.vault == nil {
		return ""
	}
	cleanEmail := strings.TrimSpace(email)
	if cleanEmail == "" {
		return ""
	}
	value, _ := c.vault.Get(colabOneAccountTypeKey(cleanEmail))
	kind := asString(value)
	if !colabOneValidAccountType(kind) {
		return ""
	}
	return kind
}

func (c *ColabOneController) declaredAccountType(account map[string]any) string {
	if c.vault == nil {
		return ""
	}
	creds, _ := c.vault.Get("colab")
	if !asBool(account["logged_in"]) && !asBool(creds) {
		return ""
	}
	email := asTrimmedString(account["email"])
	if email == "" {
		profile, _ := c.vault.Get("google_profile")
		email = asTrimmedString(asMap(profile)["email"])
	}
	return c.declaredAccountTypeForEmail(email)
}

func (c *ColabOneController) saveAccountType(payload map[string]any) (map[string]any, error) {
	kind := asString(payload["account_type"])
	if !colabOneValidAccountType(kind) {
		return nil, errors.New("请选择免费、Pro 或 Ultra 账号类型")
	}
	loggedIn, email, _, _, _ := c.resolveBillingAccountContext()
	if !loggedIn || email == "" || c.vault == nil {
		return nil, errors.New("请先登录 Google 账号并等待账号信息加载")
	}
	// The request carries the displayed identity: a late UI event must never
	// apply the previous account's selection to a newly signed-in account.
	expectedEmail := asTrimmedString(payload["email"])
	if expectedEmail == "" || !strings.EqualFold(expectedEmail, email) {
		return nil, errors.New("Google 账号已切换，请刷新后重试")
	}
	profile, _ := c.vault.Get("google_profile")
	if profileEmail := asTrimmedString(asMap(profile)["email"]); profileEmail != "" && !strings.EqualFold(profileEmail, email) {
		return nil, errors.New("Google 账号已切换，请刷新后重试")
	}
	// Capture the account key before writing. A concurrent account switch can
	// only leave this preference on the account the user actually selected.
	if err := c.vault.Set(colabOneAccountTypeKey(email), kind); err != nil {
		return nil, err
	}
	return map[string]any{"ok": true}, nil
}
