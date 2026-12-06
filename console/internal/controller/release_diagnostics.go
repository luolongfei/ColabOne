package controller

import "fmt"

func (c *ColabOneController) logReleasePolicyDiagnostic(endpoint, mode string, limit float64, idle int, deadline float64, capable, shared bool, outcome string) {
	consumed, rate, balance, hasBalance, active := c.currentRunCUConsumption(nowUnixFloat())
	level := "info"
	if outcome != "applied" {
		level = "warning"
	}
	c.log(fmt.Sprintf("释放策略诊断 endpoint=%s outcome=%s mode=%s limit=%.2f consumed=%.4f rate=%.4f balance=%.4f balance_known=%t run_active=%t idle_min=%d deadline_unix=%.0f capable=%t shared=%t",
		endpoint, outcome, mode, limit, consumed, rate, balance, hasBalance, active, idle, deadline, capable, shared), "GPU", level)
}

func (c *ColabOneController) logUnexpectedRuntimeStop(endpoint string) {
	c.mu.Lock()
	mode, _, limit, _ := c.releasePolicyForEndpointLocked(endpoint)
	policy, known := c.sharePolicyApplied[endpoint]
	acct := asMap(c.data["account"])
	email := asString(acct["email"])
	c.mu.Unlock()
	run := c.cuUsage.CurrentRunSnapshot(email)
	consumed, _ := asFloat(run["consumed"])
	c.log(fmt.Sprintf("实例已从活跃列表消失，释放原因未确认 endpoint=%s mode=%s limit=%.2f consumed=%.4f run_active=%t policy_known=%t last_sent_deadline_unix=%.0f；请结合出站日志的最后一次 snapshot/configure 与 unassign 请求核对",
		endpoint, mode, limit, consumed, asBool(run["active"]), known, policy.Deadline), "GPU", "warning")
}
