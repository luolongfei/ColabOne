package controller

import (
	"context"
	"encoding/json"
	"errors"
	"strings"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/auth"
)

// controllerAuthVaultAdapter adapts controller.VaultStore to auth.VaultStore
// for unit tests or callers whose AuthClient does not directly implement
// ColabOneAccountManager.
type controllerAuthVaultAdapter struct {
	v VaultStore
}

func (a *controllerAuthVaultAdapter) GetJSON(name string, dest any) (bool, error) {
	if a == nil || a.v == nil {
		return false, nil
	}
	raw, ok := a.v.Get(name)
	if !ok || raw == nil {
		return false, nil
	}
	b, err := json.Marshal(raw)
	if err != nil {
		return false, err
	}
	if err := json.Unmarshal(b, dest); err != nil {
		return false, err
	}
	return true, nil
}

func (a *controllerAuthVaultAdapter) Set(name string, value any) error {
	if a == nil || a.v == nil {
		return nil
	}
	b, err := json.Marshal(value)
	if err != nil {
		return err
	}
	var normalized any
	if err := json.Unmarshal(b, &normalized); err != nil {
		return err
	}
	return a.v.Set(name, normalized)
}

func (a *controllerAuthVaultAdapter) Delete(name string) error {
	if a == nil || a.v == nil {
		return nil
	}
	return a.v.Delete(name)
}

func (c *ColabOneController) accountManager() ColabOneAccountManager {
	if mgr, ok := c.auth.(ColabOneAccountManager); ok && mgr != nil {
		return mgr
	}
	if c.vault == nil {
		return nil
	}
	return auth.NewColabOneAuth(&controllerAuthVaultAdapter{v: c.vault})
}

func (c *ColabOneController) hasRunningRuntimeOrSessions() bool {
	if len(c.vaultSessions()) > 0 {
		return true
	}
	c.mu.Lock()
	rtState := asString(asMap(c.data["runtime"])["state"])
	c.mu.Unlock()
	return rtState != "" && rtState != "stopped"
}

func (c *ColabOneController) savedAccountToMap(item auth.ColabOneSavedAccount) map[string]any {
	out := map[string]any{
		"id":               item.ID,
		"email":            item.Email,
		"name":             item.Name,
		"note":             item.Note,
		"active":           item.Active,
		"account_type":     c.declaredAccountTypeForEmail(item.Email),
		"persistent_login": item.PersistentLogin,
		"drive_authorized": item.DriveAuthorized,
		"drive_headless":   item.DriveHeadless,
	}
	if item.AddedAt > 0 {
		out["added_at"] = item.AddedAt
	}
	if item.LastUsedAt > 0 {
		out["last_used_at"] = item.LastUsedAt
	}
	return out
}

func (c *ColabOneController) savedAccountsSnapshot() ([]map[string]any, *auth.ColabOneSavedAccount) {
	mgr := c.accountManager()
	if mgr == nil {
		return []map[string]any{}, nil
	}
	items, _ := mgr.SavedAccounts()
	out := make([]map[string]any, 0, len(items))
	var active *auth.ColabOneSavedAccount
	for i := range items {
		item := items[i]
		out = append(out, c.savedAccountToMap(item))
		if item.Active && active == nil {
			cp := item
			active = &cp
		}
	}
	return out, active
}

func (c *ColabOneController) checkCanAddSavedAccount() error {
	c.vaultConfigMu.Lock()
	defer c.vaultConfigMu.Unlock()
	mgr := c.accountManager()
	if mgr == nil {
		return nil
	}
	items, _ := mgr.SavedAccounts()
	if len(items) >= auth.COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS {
		return auth.ErrMaxSavedAccountsReached
	}
	return nil
}

func (c *ColabOneController) switchGoogleAccount(ctx context.Context, payload map[string]any) (map[string]any, error) {
	accountID := asTrimmedString(payload["account_id"])
	if accountID == "" {
		return nil, auth.ErrSavedAccountNotFound
	}
	if !c.opBusy.CompareAndSwap(false, true) {
		return nil, errors.New("请等待当前操作完成")
	}
	c.opGen.Add(1)
	defer func() {
		c.opGen.Add(1)
		c.opBusy.Store(false)
	}()

	if c.hasRunningRuntimeOrSessions() {
		return nil, auth.ErrActiveSessionsExist
	}
	mgr := c.accountManager()
	if mgr == nil {
		return nil, errors.New("AuthClient 未配置")
	}

	c.vaultConfigMu.Lock()
	if c.hasRunningRuntimeOrSessions() {
		c.vaultConfigMu.Unlock()
		return nil, auth.ErrActiveSessionsExist
	}
	prevItems, prevActiveID := mgr.SavedAccounts()
	if prevActiveID != "" && prevActiveID == accountID {
		for _, item := range prevItems {
			if item.ID == accountID {
				c.vaultConfigMu.Unlock()
				return map[string]any{
					"ok":        true,
					"unchanged": true,
					"account":   c.savedAccountToMap(item),
				}, nil
			}
		}
	}
	switched, err := mgr.SwitchAccount(accountID)
	c.vaultConfigMu.Unlock()
	if err != nil {
		return nil, err
	}

	accountPatch := map[string]any{
		"logged_in":  true,
		"email":      switched.Email,
		"account_id": switched.ID,
	}
	if switched.Name != "" {
		accountPatch["name"] = switched.Name
	}
	if switched.Note != "" {
		accountPatch["note"] = switched.Note
	}

	// Only call ResetAccountState externally if c.auth is a separate mock that did
	// not run SwitchAccount directly.
	_, authIsMgr := c.auth.(ColabOneAccountManager)
	c.resetAccountStateForSwitch(accountPatch, !authIsMgr)
	c.log("已切换 Google 账号", "登录", "info")
	c.triggerBackgroundDriveOutputsSync()

	if c.provider != nil {
		acctGen, beforeCreds := c.snapshotAccountGuard()
		c.spawn(func() {
			refreshCtx, cancel := context.WithTimeout(c.rootCtx, 25*time.Second)
			defer cancel()
			account, refreshErr := c.provider.Account(refreshCtx)
			if refreshErr != nil {
				if c.isShuttingDown(refreshCtx) {
					return
				}
				if c.accountGuardMatches(acctGen, beforeCreds) {
					errMsg, backoffSec := formatMonitorAccountError(refreshErr)
					now := nowUnixFloat()
					c.mu.Lock()
					if c.accountGen.Load() == acctGen {
						c.lastAuth = now + backoffSec - 30
					}
					c.mu.Unlock()
					if c.accountGen.Load() == acctGen {
						c.Update(map[string]any{"error": errMsg})
						if isAuthLikeErrorMessage(errMsg) || isAuthLikeErrorMessage(refreshErr.Error()) {
							c.notifyAuthInterventionRequired("google_account", errMsg)
						}
					}
				}
				return
			}
			if c.isShuttingDown(refreshCtx) {
				return
			}
			if !c.applyAccountRefreshIfCurrent(acctGen, beforeCreds, account, nowUnixFloat()) {
				return
			}
			if asBool(account["logged_in"]) {
				c.triggerBackgroundDriveOutputsSync()
			}
			c.observerWake.Set()
		})
	}

	return map[string]any{
		"ok":      true,
		"account": c.savedAccountToMap(*switched),
	}, nil
}

func (c *ColabOneController) logoutGoogleAccount(_ context.Context) (map[string]any, error) {
	if !c.opBusy.CompareAndSwap(false, true) {
		return nil, errors.New("请等待当前操作完成")
	}
	c.opGen.Add(1)
	defer func() {
		c.opGen.Add(1)
		c.opBusy.Store(false)
	}()

	if c.hasRunningRuntimeOrSessions() {
		return nil, auth.ErrLogoutActiveSessionsExist
	}
	mgr := c.accountManager()
	if mgr == nil {
		return nil, errors.New("AuthClient 未配置")
	}

	c.vaultConfigMu.Lock()
	if c.hasRunningRuntimeOrSessions() {
		c.vaultConfigMu.Unlock()
		return nil, auth.ErrLogoutActiveSessionsExist
	}
	_, err := mgr.Logout()
	c.vaultConfigMu.Unlock()
	if err != nil {
		return nil, err
	}

	_, authIsMgr := c.auth.(ColabOneAccountManager)
	c.resetAccountStateForSwitch(map[string]any{"logged_in": false}, !authIsMgr)
	c.log("已退出当前 Google 账号（登录凭据已保留在已保存列表中）", "登录", "info")
	return map[string]any{"ok": true}, nil
}

func (c *ColabOneController) removeSavedGoogleAccount(_ context.Context, payload map[string]any) (map[string]any, error) {
	accountID := asTrimmedString(payload["account_id"])
	if accountID == "" {
		return nil, auth.ErrSavedAccountNotFound
	}
	if !c.opBusy.CompareAndSwap(false, true) {
		return nil, errors.New("请等待当前操作完成")
	}
	c.opGen.Add(1)
	defer func() {
		c.opGen.Add(1)
		c.opBusy.Store(false)
	}()

	mgr := c.accountManager()
	if mgr == nil {
		return nil, errors.New("AuthClient 未配置")
	}

	c.vaultConfigMu.Lock()
	_, activeID := mgr.SavedAccounts()
	if activeID != "" && activeID == accountID && c.hasRunningRuntimeOrSessions() {
		c.vaultConfigMu.Unlock()
		return nil, auth.ErrRemoveActiveSessionsExist
	}
	_, wasActive, err := mgr.RemoveAccount(accountID)
	c.vaultConfigMu.Unlock()
	if err != nil {
		return nil, err
	}

	if wasActive {
		_, authIsMgr := c.auth.(ColabOneAccountManager)
		c.resetAccountStateForSwitch(map[string]any{"logged_in": false}, !authIsMgr)
	}
	c.log("已移除本地保存的 Google 账号", "登录", "info")
	return map[string]any{
		"ok":         true,
		"was_active": wasActive,
	}, nil
}

func (c *ColabOneController) saveGoogleAccountNote(payload map[string]any) (map[string]any, error) {
	accountID := asTrimmedString(payload["account_id"])
	if accountID == "" {
		return nil, auth.ErrSavedAccountNotFound
	}
	note := asString(payload["note"])
	mgr := c.accountManager()
	if mgr == nil {
		return nil, errors.New("AuthClient 未配置")
	}

	c.vaultConfigMu.Lock()
	updated, err := mgr.SaveAccountNote(accountID, note)
	c.vaultConfigMu.Unlock()
	if err != nil {
		return nil, err
	}
	if updated.Active {
		c.mu.Lock()
		if acct := asMap(c.data["account"]); acct != nil {
			if updated.Note != "" {
				acct["note"] = updated.Note
			} else {
				delete(acct, "note")
			}
		}
		c.mu.Unlock()
	}
	return map[string]any{
		"ok":      true,
		"account": c.savedAccountToMap(*updated),
	}, nil
}

func normalizeProfileNameFromVault(profile map[string]any) string {
	return strings.TrimSpace(asString(profile["name"]))
}
