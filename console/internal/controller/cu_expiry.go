package controller

import (
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
	"math"
	"sort"
	"strings"
	"time"
)

const (
	colabOneCUDefaultValidityDays        = 90
	colabOneCUMinValidityDays            = 1
	colabOneCUMaxValidityDays            = 365
	colabOneCUDetectedTopupMinCU         = 5.0
	colabOneCUDetectedTopupMergeSec      = 600
	colabOneCUPlanCalibrateBeforeDays    = 2
	colabOneCUPlanCalibrateAfterDays     = 5
	colabOneCUPlanPendingVerifyGraceDays = 3
	colabOneCUExpiryWarningDays          = 14
	colabOneCUExpiryCriticalDays         = 3
	colabOneCUExpiryNotifyDays7          = 7
	colabOneCUExpiryNotifyDays3          = 3
	colabOneCUExpiryNotifyMinCU          = 1.0
	colabOneCUMaxGrantLotsPerAccount     = 256
	colabOneCUMaxPlanLookbackMonths      = 240
	colabOneCUPlanNoteMaxRunes           = 120
	colabOneCUMaxMonthlyCU               = 1_000_000.0
)

// Known recurring CU plan preset identifiers.
const (
	ColabOneCUPlanPresetNone         = "none"
	ColabOneCUPlanPresetUltra20x     = "ultra_20x"
	ColabOneCUPlanPresetUltra5x      = "ultra_5x"
	ColabOneCUPlanPresetAIPro        = "ai_pro"
	ColabOneCUPlanPresetAIPlus       = "ai_plus"
	ColabOneCUPlanPresetColabProPlus = "colab_pro_plus"
	ColabOneCUPlanPresetColabPro     = "colab_pro"
	ColabOneCUPlanPresetCustom       = "custom"
)

// Known grant lot source tags.
const (
	ColabOneCUGrantSourcePlanBackfill  = "plan_backfill"
	ColabOneCUGrantSourcePlanConfirmed = "plan_confirmed"
	ColabOneCUGrantSourcePlanScheduled = "plan_scheduled"
	ColabOneCUGrantSourceDetectedTopup = "detected_topup"
	ColabOneCUGrantSourceManualTopup   = "manual_topup"
)

// ColabOneCUPlanConfig configures one Google account's primary monthly CU plan
// for local 90-day batch expiration estimation and automatic monthly grant tracking.
type ColabOneCUPlanConfig struct {
	Preset       string  `json:"preset"`
	MonthlyCU    float64 `json:"monthly_cu"`
	StartDate    string  `json:"start_date"`
	AutoRenew    bool    `json:"auto_renew"`
	ValidityDays int     `json:"validity_days,omitempty"`
	ConfiguredAt int64   `json:"configured_at,omitempty"`
	UpdatedAt    int64   `json:"updated_at,omitempty"`
}

// ColabOneCUGrantLot persists one CU grant or top-up batch tracked for expiry estimation.
type ColabOneCUGrantLot struct {
	ID            string  `json:"id"`
	Source        string  `json:"source"`
	CycleDate     string  `json:"cycle_date,omitempty"`
	GrantDate     string  `json:"grant_date"`
	GrantTS       int64   `json:"grant_ts,omitempty"`
	Amount        float64 `json:"amount"`
	ExpiresDate   string  `json:"expires_date"`
	Confirmed     bool    `json:"confirmed,omitempty"`
	Calibrated    bool    `json:"calibrated,omitempty"`
	PendingVerify bool    `json:"pending_verify,omitempty"`
	Note          string  `json:"note,omitempty"`
	Dismissed     bool    `json:"dismissed,omitempty"`
}

// ColabOneCUExpiryLotView is the computed FIFO view of one grant lot returned to the UI.
type ColabOneCUExpiryLotView struct {
	ID            string  `json:"id"`
	Source        string  `json:"source"`
	CycleDate     string  `json:"cycle_date,omitempty"`
	GrantDate     string  `json:"grant_date"`
	GrantTS       int64   `json:"grant_ts,omitempty"`
	Amount        float64 `json:"amount"`
	RemainingCU   float64 `json:"remaining_cu"`
	UsedCU        float64 `json:"used_cu"`
	ExpiresDate   string  `json:"expires_date"`
	DaysLeft      int     `json:"days_left"`
	Confirmed     bool    `json:"confirmed"`
	Calibrated    bool    `json:"calibrated"`
	PendingVerify bool    `json:"pending_verify"`
	Exhausted     bool    `json:"exhausted"`
	Note          string  `json:"note,omitempty"`
	Urgency       string  `json:"urgency"`
}

// ColabOneCUNextGrant describes the next expected recurring monthly CU grant.
type ColabOneCUNextGrant struct {
	Date      string  `json:"date"`
	Amount    float64 `json:"amount"`
	DaysUntil int     `json:"days_until"`
}

// ColabOneCUExpirySummary is the full computed CU expiry projection attached to
// controller snapshots and billing.usage queries.
type ColabOneCUExpirySummary struct {
	Configured       bool                      `json:"configured"`
	Plan             *ColabOneCUPlanConfig     `json:"plan,omitempty"`
	TodayDate        string                    `json:"today_date"`
	CurrentBalance   *float64                  `json:"current_balance,omitempty"`
	NextExpiring     *ColabOneCUExpiryLotView  `json:"next_expiring,omitempty"`
	NextGrant        *ColabOneCUNextGrant      `json:"next_grant,omitempty"`
	Lots             []ColabOneCUExpiryLotView `json:"lots"`
	PendingLots      []ColabOneCUExpiryLotView `json:"pending_lots"`
	ActiveBatchCount int                       `json:"active_batch_count"`
	UnattributedCU   float64                   `json:"unattributed_cu"`
	Urgency          string                    `json:"urgency"`
}

// ColabOneCUExpiryAlert describes one deduplicated 7-day or 3-day expiry reminder to emit.
type ColabOneCUExpiryAlert struct {
	DedupeKey   string
	Threshold   int // 7 or 3
	LotID       string
	GrantDate   string
	ExpiresDate string
	DaysLeft    int
	RemainingCU float64
	Amount      float64
	Account     string
}

func (v ColabOneCUExpiryLotView) ToMap() map[string]any {
	m := map[string]any{
		"id":             v.ID,
		"source":         v.Source,
		"grant_date":     v.GrantDate,
		"amount":         v.Amount,
		"remaining_cu":   v.RemainingCU,
		"used_cu":        v.UsedCU,
		"expires_date":   v.ExpiresDate,
		"days_left":      v.DaysLeft,
		"confirmed":      v.Confirmed,
		"calibrated":     v.Calibrated,
		"pending_verify": v.PendingVerify,
		"exhausted":      v.Exhausted,
		"urgency":        v.Urgency,
	}
	if v.CycleDate != "" {
		m["cycle_date"] = v.CycleDate
	}
	if v.GrantTS > 0 {
		m["grant_ts"] = v.GrantTS
	}
	if v.Note != "" {
		m["note"] = v.Note
	}
	return m
}

// ToMap converts the summary into a plain JSON-safe map consistent with
// Snapshot() and billing.usage payloads.
func (s ColabOneCUExpirySummary) ToMap() map[string]any {
	lots := make([]map[string]any, 0, len(s.Lots))
	for _, lot := range s.Lots {
		lots = append(lots, lot.ToMap())
	}
	pending := make([]map[string]any, 0, len(s.PendingLots))
	for _, lot := range s.PendingLots {
		pending = append(pending, lot.ToMap())
	}
	out := map[string]any{
		"configured":         s.Configured,
		"today_date":         s.TodayDate,
		"lots":               lots,
		"pending_lots":       pending,
		"active_batch_count": s.ActiveBatchCount,
		"unattributed_cu":    s.UnattributedCU,
		"urgency":            s.Urgency,
	}
	if s.Plan != nil {
		out["plan"] = map[string]any{
			"preset":        s.Plan.Preset,
			"monthly_cu":    s.Plan.MonthlyCU,
			"start_date":    s.Plan.StartDate,
			"auto_renew":    s.Plan.AutoRenew,
			"validity_days": s.Plan.ValidityDays,
			"configured_at": s.Plan.ConfiguredAt,
			"updated_at":    s.Plan.UpdatedAt,
		}
	}
	if s.CurrentBalance != nil {
		out["current_balance"] = *s.CurrentBalance
	}
	if s.NextExpiring != nil {
		out["next_expiring"] = s.NextExpiring.ToMap()
	}
	if s.NextGrant != nil {
		out["next_grant"] = map[string]any{
			"date":       s.NextGrant.Date,
			"amount":     s.NextGrant.Amount,
			"days_until": s.NextGrant.DaysUntil,
		}
	}
	return out
}

func colabOneCUPlanPresetMonthlyCU(preset string) (float64, bool) {
	switch strings.ToLower(strings.TrimSpace(preset)) {
	case ColabOneCUPlanPresetUltra20x:
		return 2000, true
	case ColabOneCUPlanPresetUltra5x:
		return 1000, true
	case ColabOneCUPlanPresetAIPro:
		return 200, true
	case ColabOneCUPlanPresetAIPlus:
		return 50, true
	case ColabOneCUPlanPresetColabProPlus:
		return 600, true
	case ColabOneCUPlanPresetColabPro:
		return 100, true
	case ColabOneCUPlanPresetNone:
		return 0, true
	case ColabOneCUPlanPresetCustom:
		return 0, true
	default:
		return 0, false
	}
}

func normalizeColabOneCUValidityDays(days int) int {
	if days <= 0 {
		return colabOneCUDefaultValidityDays
	}
	if days < colabOneCUMinValidityDays {
		return colabOneCUMinValidityDays
	}
	if days > colabOneCUMaxValidityDays {
		return colabOneCUMaxValidityDays
	}
	return days
}

func parseColabOneCUDate(raw string) (time.Time, bool) {
	trimmed := strings.TrimSpace(raw)
	if len(trimmed) != 10 {
		return time.Time{}, false
	}
	t, err := time.Parse("2006-01-02", trimmed)
	if err != nil {
		return time.Time{}, false
	}
	return time.Date(t.Year(), t.Month(), t.Day(), 0, 0, 0, 0, time.UTC), true
}

func addDaysColabOneCUDate(dateStr string, days int) string {
	t, ok := parseColabOneCUDate(dateStr)
	if !ok {
		return ""
	}
	return t.AddDate(0, 0, days).Format("2006-01-02")
}

func diffDaysColabOneCUDate(fromStr, toStr string) int {
	t1, ok1 := parseColabOneCUDate(fromStr)
	t2, ok2 := parseColabOneCUDate(toStr)
	if !ok1 || !ok2 {
		return 0
	}
	return int(math.Round(t2.Sub(t1).Hours() / 24.0))
}

func addMonthsClampedColabOneCUDate(start time.Time, months int) string {
	y, m, d := start.Date()
	firstOfTarget := time.Date(y, m+time.Month(months), 1, 0, 0, 0, 0, time.UTC)
	ty, tm, _ := firstOfTarget.Date()
	lastDay := time.Date(ty, tm+1, 0, 0, 0, 0, 0, time.UTC).Day()
	if d > lastDay {
		d = lastDay
	}
	return time.Date(ty, tm, d, 0, 0, 0, 0, time.UTC).Format("2006-01-02")
}

func resolveColabOneCULocation(timezone string, utcOffsetSec *int) *time.Location {
	if tz := strings.TrimSpace(timezone); tz != "" {
		if loaded, err := time.LoadLocation(tz); err == nil && loaded != nil {
			return loaded
		}
	}
	if utcOffsetSec != nil {
		off := *utcOffsetSec
		if off >= -14*3600 && off <= 14*3600 {
			return time.FixedZone("", off)
		}
	}
	return time.Local
}

func colabOneCUExpiryUrgency(daysLeft int, remainingCU float64) string {
	if remainingCU <= 0.01 {
		return "none"
	}
	if daysLeft <= colabOneCUExpiryCriticalDays {
		return "critical"
	}
	if daysLeft <= colabOneCUExpiryWarningDays {
		return "warning"
	}
	return "healthy"
}

func roundColabOneCUDisplay(v float64) float64 {
	if math.IsNaN(v) || math.IsInf(v, 0) || v <= 0 {
		return 0
	}
	r := math.Round(v*100) / 100
	if r < 0.005 {
		return 0
	}
	return r
}

func sanitizeColabOneCUPlanConfig(raw *ColabOneCUPlanConfig) *ColabOneCUPlanConfig {
	if raw == nil {
		return nil
	}
	preset := strings.ToLower(strings.TrimSpace(raw.Preset))
	presetCU, ok := colabOneCUPlanPresetMonthlyCU(preset)
	if !ok {
		return nil
	}
	monthly := raw.MonthlyCU
	if c, okClean := colabOneCleanFloat(monthly); !okClean || c < 0 || c > colabOneCUMaxMonthlyCU {
		monthly = 0
	}
	if preset != ColabOneCUPlanPresetCustom && preset != ColabOneCUPlanPresetNone {
		monthly = presetCU
	}
	if preset == ColabOneCUPlanPresetNone {
		monthly = 0
	}
	startDate := strings.TrimSpace(raw.StartDate)
	if startDate != "" {
		if parsed, okDate := parseColabOneCUDate(startDate); okDate {
			startDate = parsed.Format("2006-01-02")
		} else {
			startDate = ""
		}
	}
	if preset != ColabOneCUPlanPresetNone && (monthly <= 0 || startDate == "") {
		return nil
	}
	return &ColabOneCUPlanConfig{
		Preset:       preset,
		MonthlyCU:    colabOneRoundCU(monthly),
		StartDate:    startDate,
		AutoRenew:    raw.AutoRenew && preset != ColabOneCUPlanPresetNone,
		ValidityDays: normalizeColabOneCUValidityDays(raw.ValidityDays),
		ConfiguredAt: raw.ConfiguredAt,
		UpdatedAt:    raw.UpdatedAt,
	}
}

func sanitizeColabOneCUGrantLot(raw ColabOneCUGrantLot) (ColabOneCUGrantLot, bool) {
	id := strings.TrimSpace(raw.ID)
	if id == "" {
		return ColabOneCUGrantLot{}, false
	}
	src := strings.TrimSpace(raw.Source)
	switch src {
	case ColabOneCUGrantSourcePlanBackfill,
		ColabOneCUGrantSourcePlanConfirmed,
		ColabOneCUGrantSourcePlanScheduled,
		ColabOneCUGrantSourceDetectedTopup,
		ColabOneCUGrantSourceManualTopup:
	default:
		return ColabOneCUGrantLot{}, false
	}
	grantDate, okGrant := parseColabOneCUDate(raw.GrantDate)
	if !okGrant {
		return ColabOneCUGrantLot{}, false
	}
	grantDateStr := grantDate.Format("2006-01-02")
	expDateStr := strings.TrimSpace(raw.ExpiresDate)
	if parsedExp, okExp := parseColabOneCUDate(expDateStr); okExp && !parsedExp.Before(grantDate) {
		expDateStr = parsedExp.Format("2006-01-02")
	} else {
		expDateStr = addDaysColabOneCUDate(grantDateStr, colabOneCUDefaultValidityDays)
	}
	cycleDateStr := strings.TrimSpace(raw.CycleDate)
	if cycleDateStr != "" {
		if parsedCycle, okCycle := parseColabOneCUDate(cycleDateStr); okCycle {
			cycleDateStr = parsedCycle.Format("2006-01-02")
		} else {
			cycleDateStr = ""
		}
	}
	amt, okAmt := colabOneCleanFloat(raw.Amount)
	if !okAmt || amt < 0 || amt > colabOneCUMaxMonthlyCU {
		return ColabOneCUGrantLot{}, false
	}
	if amt <= 0 && !raw.Dismissed {
		return ColabOneCUGrantLot{}, false
	}
	note := strings.TrimSpace(raw.Note)
	if runes := []rune(note); len(runes) > colabOneCUPlanNoteMaxRunes {
		note = string(runes[:colabOneCUPlanNoteMaxRunes])
	}
	grantTS := raw.GrantTS
	if grantTS < 0 || float64(grantTS) > colabOneCUMaxValidUnixSec {
		grantTS = 0
	}
	return ColabOneCUGrantLot{
		ID:            id,
		Source:        src,
		CycleDate:     cycleDateStr,
		GrantDate:     grantDateStr,
		GrantTS:       grantTS,
		Amount:        colabOneRoundCU(amt),
		ExpiresDate:   expDateStr,
		Confirmed:     raw.Confirmed,
		Calibrated:    raw.Calibrated,
		PendingVerify: raw.PendingVerify && !raw.Confirmed && !raw.Dismissed,
		Note:          note,
		Dismissed:     raw.Dismissed,
	}, true
}

func randomColabOneCULotSuffix() string {
	var b [6]byte
	if _, err := rand.Read(b[:]); err == nil {
		return hex.EncodeToString(b[:])
	}
	return fmt.Sprintf("%x", time.Now().UnixNano())
}

func calibratedPlanAmount(observedTopup, nominalMonthlyCU float64, offlineGap bool) float64 {
	if nominalMonthlyCU <= 0 {
		return colabOneRoundCU(observedTopup)
	}
	// Minor burn during the 30s poll window or during an offline gap can reduce
	// the net positive balance jump slightly below the nominal monthly grant.
	if observedTopup >= nominalMonthlyCU*0.85 && observedTopup <= nominalMonthlyCU*1.05 {
		return colabOneRoundCU(nominalMonthlyCU)
	}
	if offlineGap && observedTopup < nominalMonthlyCU {
		return colabOneRoundCU(nominalMonthlyCU)
	}
	return colabOneRoundCU(observedTopup)
}

func (s *ColabOneCUUsageStore) nowUnixSec() int64 {
	if s != nil && s.nowFn != nil {
		return int64(math.Floor(s.nowFn()))
	}
	return int64(math.Floor(nowUnixFloat()))
}

func (s *ColabOneCUUsageStore) rememberLocationLocked(timezone string, utcOffsetSec *int) (*time.Location, bool) {
	if tz := strings.TrimSpace(timezone); tz != "" {
		if loaded, err := time.LoadLocation(tz); err == nil && loaded != nil {
			s.preferredLoc = loaded
			if s.preferredTimezone != tz {
				s.preferredTimezone = tz
				s.dirty = true
				return loaded, true
			}
			return loaded, false
		}
	}
	if utcOffsetSec != nil {
		off := *utcOffsetSec
		if off >= -14*3600 && off <= 14*3600 {
			loc := time.FixedZone("", off)
			s.preferredLoc = loc
			return loc, false
		}
	}
	if s.preferredLoc != nil {
		return s.preferredLoc, false
	}
	return time.Local, false
}

// SetPreferredLocation remembers the desktop/browser IANA timezone or UTC offset
// so Snapshot() and background expiry alerts align with the user's calendar dates.
func (s *ColabOneCUUsageStore) SetPreferredLocation(timezone string, utcOffsetSec *int) {
	if s == nil {
		return
	}
	tz := strings.TrimSpace(timezone)
	if tz == "" && utcOffsetSec == nil {
		return
	}
	s.mu.Lock()
	_, _ = s.rememberLocationLocked(tz, utcOffsetSec)
	s.mu.Unlock()
}

func (s *ColabOneCUUsageStore) effectiveLocationLocked(timezone string, utcOffsetSec *int) *time.Location {
	if strings.TrimSpace(timezone) != "" || utcOffsetSec != nil {
		return resolveColabOneCULocation(timezone, utcOffsetSec)
	}
	if s.preferredLoc != nil {
		return s.preferredLoc
	}
	return time.Local
}

// recordObservedTopupLocked runs under s.mu when RecordSample observes a genuine
// balance jump (either online/<=24h topupTotal or >24h offline positive jump).
func (s *ColabOneCUUsageStore) recordObservedTopupLocked(
	acct *ColabOneCUUsageAccountData,
	prevTS float64,
	cleanTS float64,
	topupCU float64,
	offlineGap bool,
) bool {
	if acct == nil || topupCU < colabOneCUDetectedTopupMinCU {
		return false
	}
	loc := s.effectiveLocationLocked("", nil)
	nowSec := int64(math.Floor(cleanTS))
	obsDate := time.Unix(nowSec, 0).In(loc).Format("2006-01-02")
	prevDate := obsDate
	if prevTS > 0 {
		prevDate = time.Unix(int64(math.Floor(prevTS)), 0).In(loc).Format("2006-01-02")
	}

	// Try to match and calibrate an active recurring plan cycle first.
	if acct.Plan != nil && acct.Plan.MonthlyCU > 0 && acct.Plan.StartDate != "" {
		validity := normalizeColabOneCUValidityDays(acct.Plan.ValidityDays)
		minRatio := 0.70
		if offlineGap || (prevTS > 0 && cleanTS-prevTS > colabOneCUOnlineGapMaxSec) {
			minRatio = 0.35
		}
		minMatch := math.Max(colabOneCUDetectedTopupMinCU, acct.Plan.MonthlyCU*minRatio)

		if topupCU >= minMatch {
			startParsed, okStart := parseColabOneCUDate(acct.Plan.StartDate)
			if okStart {
				upperBound := addDaysColabOneCUDate(obsDate, colabOneCUPlanCalibrateBeforeDays)
				bestCycle := ""
				bestDist := 999999
				var spannedCycles []string
				for k := 0; k < colabOneCUMaxPlanLookbackMonths; k++ {
					if k > 0 && !acct.Plan.AutoRenew {
						break
					}
					cDate := addMonthsClampedColabOneCUDate(startParsed, k)
					if cDate > upperBound {
						break
					}
					// Skip cycles already calibrated or dismissed.
					lotID := "plan:" + cDate
					existingIdx := findGrantLotIndexLocked(acct, lotID)
					if existingIdx >= 0 {
						ex := acct.GrantLots[existingIdx]
						if ex.Dismissed || ex.Calibrated {
							continue
						}
					}
					// Check date window match: either within [-2d, +5d] of observed date,
					// or spanned by an offline gap [prevDate, obsDate].
					diff := diffDaysColabOneCUDate(cDate, obsDate) // positive when observed after cycle date
					inWindow := diff >= -colabOneCUPlanCalibrateBeforeDays && diff <= colabOneCUPlanCalibrateAfterDays
					spannedOffline := offlineGap && cDate >= addDaysColabOneCUDate(prevDate, -1) && cDate <= obsDate
					if !inWindow && !spannedOffline {
						continue
					}
					if spannedOffline {
						spannedCycles = append(spannedCycles, cDate)
					}
					absDist := diff
					if absDist < 0 {
						absDist = -absDist
					}
					if absDist < bestDist {
						bestDist = absDist
						bestCycle = cDate
					}
				}
				if offlineGap && len(spannedCycles) > 1 && topupCU >= acct.Plan.MonthlyCU*1.35 {
					// App was offline across multiple recurring monthly billing cycles and the
					// observed jump exceeds a single monthly grant: calibrate each spanned cycle
					// at nominal monthly CU instead of lumping the multi-month jump onto one cycle.
					nominal := colabOneRoundCU(acct.Plan.MonthlyCU)
					for _, cDate := range spannedCycles {
						lotID := "plan:" + cDate
						updatedLot := ColabOneCUGrantLot{
							ID:            lotID,
							Source:        ColabOneCUGrantSourcePlanConfirmed,
							CycleDate:     cDate,
							GrantDate:     cDate,
							GrantTS:       nowSec,
							Amount:        nominal,
							ExpiresDate:   addDaysColabOneCUDate(cDate, validity),
							Confirmed:     true,
							Calibrated:    true,
							PendingVerify: false,
						}
						if idx := findGrantLotIndexLocked(acct, lotID); idx >= 0 {
							updatedLot.Note = acct.GrantLots[idx].Note
							acct.GrantLots[idx] = updatedLot
						} else {
							acct.GrantLots = append(acct.GrantLots, updatedLot)
						}
					}
					expectedTotal := float64(len(spannedCycles)) * nominal
					surplus := topupCU - expectedTotal
					if topupCU > expectedTotal*1.05 && surplus >= colabOneCUDetectedTopupMinCU {
						acct.GrantLots = append(acct.GrantLots, ColabOneCUGrantLot{
							ID:          fmt.Sprintf("topup:%d:%s", nowSec, randomColabOneCULotSuffix()[:6]),
							Source:      ColabOneCUGrantSourceDetectedTopup,
							GrantDate:   obsDate,
							GrantTS:     nowSec,
							Amount:      colabOneRoundCU(surplus),
							ExpiresDate: addDaysColabOneCUDate(obsDate, validity),
							Confirmed:   true,
						})
					}
					return true
				}
				if bestCycle != "" {
					lotID := "plan:" + bestCycle
					effectiveGrantDate := obsDate
					if offlineGap && diffDaysColabOneCUDate(bestCycle, obsDate) > 1 {
						// App was closed across the renewal day: anchor to scheduled cycle date.
						effectiveGrantDate = bestCycle
					}
					amt := calibratedPlanAmount(topupCU, acct.Plan.MonthlyCU, offlineGap)
					updatedLot := ColabOneCUGrantLot{
						ID:            lotID,
						Source:        ColabOneCUGrantSourcePlanConfirmed,
						CycleDate:     bestCycle,
						GrantDate:     effectiveGrantDate,
						GrantTS:       nowSec,
						Amount:        amt,
						ExpiresDate:   addDaysColabOneCUDate(effectiveGrantDate, validity),
						Confirmed:     true,
						Calibrated:    true,
						PendingVerify: false,
					}
					if idx := findGrantLotIndexLocked(acct, lotID); idx >= 0 {
						updatedLot.Note = acct.GrantLots[idx].Note
						acct.GrantLots[idx] = updatedLot
					} else {
						acct.GrantLots = append(acct.GrantLots, updatedLot)
					}
					return true
				}
			}
		}
	}

	// Otherwise record as an automatically detected one-off top-up lot (merging rapid splits).
	for i := len(acct.GrantLots) - 1; i >= 0; i-- {
		lot := &acct.GrantLots[i]
		if lot.Dismissed || lot.Source != ColabOneCUGrantSourceDetectedTopup {
			continue
		}
		if lot.GrantTS > 0 && math.Abs(float64(nowSec-lot.GrantTS)) <= colabOneCUDetectedTopupMergeSec {
			lot.Amount = colabOneRoundCU(lot.Amount + topupCU)
			lot.GrantTS = nowSec
			return true
		}
	}

	validity := colabOneCUDefaultValidityDays
	if acct.Plan != nil && acct.Plan.ValidityDays > 0 {
		validity = normalizeColabOneCUValidityDays(acct.Plan.ValidityDays)
	}
	acct.GrantLots = append(acct.GrantLots, ColabOneCUGrantLot{
		ID:          fmt.Sprintf("topup:%d:%s", nowSec, randomColabOneCULotSuffix()[:6]),
		Source:      ColabOneCUGrantSourceDetectedTopup,
		GrantDate:   obsDate,
		GrantTS:     nowSec,
		Amount:      colabOneRoundCU(topupCU),
		ExpiresDate: addDaysColabOneCUDate(obsDate, validity),
		Confirmed:   true,
	})
	return true
}

func findGrantLotIndexLocked(acct *ColabOneCUUsageAccountData, id string) int {
	if acct == nil || id == "" {
		return -1
	}
	for i := range acct.GrantLots {
		if acct.GrantLots[i].ID == id {
			return i
		}
	}
	return -1
}

// findMatchingBucketTopupLocked inspects historical 30-minute buckets near cycleStr
// to see if Google already delivered a matching real top-up.
func findMatchingBucketTopupLocked(
	acct *ColabOneCUUsageAccountData,
	cycleStr string,
	minCU float64,
	loc *time.Location,
	claimedDates map[string]bool,
) (obsDate string, obsTS int64, totalTopup float64, found bool) {
	if acct == nil || len(acct.Buckets) == 0 {
		return "", 0, 0, false
	}
	winStart := addDaysColabOneCUDate(cycleStr, -colabOneCUPlanCalibrateBeforeDays)
	winEnd := addDaysColabOneCUDate(cycleStr, colabOneCUPlanCalibrateAfterDays)

	daySum := make(map[string]float64)
	dayTS := make(map[string]int64)
	for ts, b := range acct.Buckets {
		if b == nil || b.Topup < colabOneCUDetectedTopupMinCU {
			continue
		}
		d := time.Unix(ts, 0).In(loc).Format("2006-01-02")
		if d < winStart || d > winEnd || claimedDates[d] {
			continue
		}
		daySum[d] += b.Topup
		if ts > dayTS[d] {
			dayTS[d] = ts
		}
	}
	bestDate := ""
	bestDist := 999999
	for d, sum := range daySum {
		if sum < minCU {
			continue
		}
		dist := diffDaysColabOneCUDate(cycleStr, d)
		if dist < 0 {
			dist = -dist
		}
		if dist < bestDist {
			bestDist = dist
			bestDate = d
		}
	}
	if bestDate == "" {
		return "", 0, 0, false
	}
	return bestDate, dayTS[bestDate], daySum[bestDate], true
}

// findMatchingDetectedTopupLotLocked locates an already-captured detected_topup lot near
// cycleStr (e.g., from a >24h offline jump, pre-plan observation, or plan edit) so it can
// be promoted cleanly into plan:<cycleStr> without double-counting.
func findMatchingDetectedTopupLotLocked(
	acct *ColabOneCUUsageAccountData,
	cycleStr string,
	minCU float64,
	claimedDates map[string]bool,
) int {
	if acct == nil || len(acct.GrantLots) == 0 {
		return -1
	}
	winStart := addDaysColabOneCUDate(cycleStr, -colabOneCUPlanCalibrateBeforeDays)
	winEnd := addDaysColabOneCUDate(cycleStr, colabOneCUPlanCalibrateAfterDays)

	bestIdx := -1
	bestDist := 999999
	for i, lot := range acct.GrantLots {
		if lot.Dismissed || lot.Source != ColabOneCUGrantSourceDetectedTopup {
			continue
		}
		if lot.Amount < minCU || lot.GrantDate < winStart || lot.GrantDate > winEnd || claimedDates[lot.GrantDate] {
			continue
		}
		dist := diffDaysColabOneCUDate(cycleStr, lot.GrantDate)
		if dist < 0 {
			dist = -dist
		}
		if dist < bestDist {
			bestDist = dist
			bestIdx = i
		}
	}
	return bestIdx
}

// hasObservationCoverageAroundCycleLocked returns:
//   - hadPreSample: whether balance was observed within 7 days before cycleStr
//   - continuousPostGrace: whether ColabOne observed balance both shortly before cycleStr
//     and after cycleStr + graceDays without an offline gap exceeding 36 hours across the window.
func hasObservationCoverageAroundCycleLocked(
	acct *ColabOneCUUsageAccountData,
	cycleStr string,
	graceDays int,
	loc *time.Location,
) (hadPreSample bool, continuousPostGrace bool) {
	if acct == nil {
		return false, false
	}
	cParsed, ok := parseColabOneCUDate(cycleStr)
	if !ok {
		return false, false
	}
	cycleStart := time.Date(cParsed.Year(), cParsed.Month(), cParsed.Day(), 0, 0, 0, 0, loc).Unix()
	preWinStart := cycleStart - 7*86400
	graceEnd := cycleStart + int64(graceDays+1)*86400

	sampleTS := make([]int64, 0, 16)
	for ts, b := range acct.Buckets {
		if b == nil || (!b.HasBalance && b.Samples <= 0) {
			continue
		}
		if ts >= preWinStart && ts < cycleStart {
			hadPreSample = true
		}
		if ts >= cycleStart-2*86400 && ts <= graceEnd+2*86400 {
			sampleTS = append(sampleTS, ts)
		}
	}
	if acct.LastAnchor != nil && acct.LastAnchor.HasBalance && acct.LastAnchor.TS > 0 {
		aTS := int64(math.Floor(acct.LastAnchor.TS))
		if aTS >= preWinStart && aTS < cycleStart {
			hadPreSample = true
		}
		if aTS >= cycleStart-2*86400 && aTS <= graceEnd+2*86400 {
			sampleTS = append(sampleTS, aTS)
		}
	}
	if len(sampleTS) < 2 {
		return hadPreSample, false
	}
	sort.Slice(sampleTS, func(i, j int) bool { return sampleTS[i] < sampleTS[j] })
	if sampleTS[0] >= cycleStart || sampleTS[len(sampleTS)-1] < graceEnd {
		return hadPreSample, false
	}
	const maxAllowedGap int64 = 36 * 3600
	prev := sampleTS[0]
	for _, ts := range sampleTS[1:] {
		if ts > cycleStart && prev < graceEnd && (ts-prev) > maxAllowedGap {
			return hadPreSample, false
		}
		prev = ts
	}
	return hadPreSample, true
}

// reconcilePlanCyclesLocked ensures recurring plan grant lots are up to date through todayStr.
// Returns true if acct.GrantLots was mutated.
func (s *ColabOneCUUsageStore) reconcilePlanCyclesLocked(
	acct *ColabOneCUUsageAccountData,
	nowSec int64,
	loc *time.Location,
	balance float64,
	hasBalance bool,
) bool {
	if acct == nil || acct.Plan == nil || acct.Plan.MonthlyCU <= 0 || acct.Plan.StartDate == "" {
		return false
	}
	startParsed, ok := parseColabOneCUDate(acct.Plan.StartDate)
	if !ok {
		return false
	}
	todayStr := time.Unix(nowSec, 0).In(loc).Format("2006-01-02")
	configuredAt := acct.Plan.ConfiguredAt
	if configuredAt <= 0 {
		configuredAt = nowSec
	}
	configuredStr := time.Unix(configuredAt, 0).In(loc).Format("2006-01-02")
	validity := normalizeColabOneCUValidityDays(acct.Plan.ValidityDays)
	minBucketMatch := math.Max(colabOneCUDetectedTopupMinCU, acct.Plan.MonthlyCU*0.65)

	claimedDates := make(map[string]bool)
	for _, lot := range acct.GrantLots {
		if lot.Calibrated && lot.GrantDate != "" && !lot.Dismissed {
			claimedDates[lot.GrantDate] = true
		}
	}

	mutated := false
	for k := 0; k < colabOneCUMaxPlanLookbackMonths; k++ {
		if k > 0 && !acct.Plan.AutoRenew {
			break
		}
		cycleStr := addMonthsClampedColabOneCUDate(startParsed, k)
		if cycleStr > todayStr {
			break
		}
		expStr := addDaysColabOneCUDate(cycleStr, validity)
		if diffDaysColabOneCUDate(todayStr, expStr) < -30 {
			continue
		}

		lotID := "plan:" + cycleStr
		idx := findGrantLotIndexLocked(acct, lotID)
		if idx >= 0 {
			ex := acct.GrantLots[idx]
			if ex.Dismissed || ex.Confirmed || ex.Calibrated {
				continue
			}
		}

		// Check if historical buckets already contain a matching real topup.
		if obsDate, obsTS, obsTopup, found := findMatchingBucketTopupLocked(acct, cycleStr, minBucketMatch, loc, claimedDates); found {
			claimedDates[obsDate] = true
			amt := calibratedPlanAmount(obsTopup, acct.Plan.MonthlyCU, false)
			updated := ColabOneCUGrantLot{
				ID:            lotID,
				Source:        ColabOneCUGrantSourcePlanConfirmed,
				CycleDate:     cycleStr,
				GrantDate:     obsDate,
				GrantTS:       obsTS,
				Amount:        amt,
				ExpiresDate:   addDaysColabOneCUDate(obsDate, validity),
				Confirmed:     true,
				Calibrated:    true,
				PendingVerify: false,
			}
			if idx >= 0 {
				updated.Note = acct.GrantLots[idx].Note
				acct.GrantLots[idx] = updated
			} else {
				acct.GrantLots = append(acct.GrantLots, updated)
			}
			// Deduplicate any auto-detected topup lot on the same calibrated date.
			deduped := acct.GrantLots[:0]
			for _, lot := range acct.GrantLots {
				if lot.Source == ColabOneCUGrantSourceDetectedTopup && !lot.Dismissed && lot.GrantDate == obsDate &&
					(math.Abs(lot.Amount-obsTopup) <= math.Max(10.0, obsTopup*0.20) ||
						math.Abs(lot.Amount-amt) <= math.Max(10.0, amt*0.20)) {
					continue
				}
				deduped = append(deduped, lot)
			}
			acct.GrantLots = deduped
			mutated = true
			continue
		}

		// Also promote any already-captured detected_topup lot in the renewal window
		// (for example, from a >24h offline jump or pre-plan observation) to avoid double-counting.
		if detectedIdx := findMatchingDetectedTopupLotLocked(acct, cycleStr, minBucketMatch, claimedDates); detectedIdx >= 0 {
			matched := acct.GrantLots[detectedIdx]
			claimedDates[matched.GrantDate] = true
			amt := calibratedPlanAmount(matched.Amount, acct.Plan.MonthlyCU, false)
			updated := ColabOneCUGrantLot{
				ID:            lotID,
				Source:        ColabOneCUGrantSourcePlanConfirmed,
				CycleDate:     cycleStr,
				GrantDate:     matched.GrantDate,
				GrantTS:       matched.GrantTS,
				Amount:        amt,
				ExpiresDate:   addDaysColabOneCUDate(matched.GrantDate, validity),
				Confirmed:     true,
				Calibrated:    true,
				PendingVerify: false,
				Note:          matched.Note,
			}
			if idx >= 0 {
				if updated.Note == "" {
					updated.Note = acct.GrantLots[idx].Note
				}
				acct.GrantLots[idx] = updated
				// Remove the absorbed detected_topup lot.
				acct.GrantLots = append(acct.GrantLots[:detectedIdx], acct.GrantLots[detectedIdx+1:]...)
			} else {
				// Replace the detected_topup lot in-place with the calibrated plan lot.
				acct.GrantLots[detectedIdx] = updated
			}
			mutated = true
			continue
		}

		// Historical cycle on or before the date user configured the plan: backfill cleanly.
		if cycleStr <= configuredStr {
			if idx < 0 {
				acct.GrantLots = append(acct.GrantLots, ColabOneCUGrantLot{
					ID:            lotID,
					Source:        ColabOneCUGrantSourcePlanBackfill,
					CycleDate:     cycleStr,
					GrantDate:     cycleStr,
					Amount:        colabOneRoundCU(acct.Plan.MonthlyCU),
					ExpiresDate:   expStr,
					Confirmed:     false,
					PendingVerify: false,
				})
				mutated = true
			}
			continue
		}

		// Future cycle reached after ConfiguredAt without an observed topup yet.
		daysSince := diffDaysColabOneCUDate(cycleStr, todayStr)
		hadPreSample, continuousPostGrace := hasObservationCoverageAroundCycleLocked(acct, cycleStr, colabOneCUPlanPendingVerifyGraceDays, loc)

		pendingVerify := false
		if daysSince <= colabOneCUPlanPendingVerifyGraceDays {
			// During [cycleDate, cycleDate+3d], wait for real Google deposit if we were
			// polling before the renewal date (avoid prematurely shifting expiry before grant lands).
			if hadPreSample {
				pendingVerify = true
			} else if hasBalance && balance < acct.Plan.MonthlyCU*0.5 {
				pendingVerify = true
			}
		} else {
			// Past grace window: if ColabOne was continuously polling and saw zero top-up,
			// keep PendingVerify=true to guard against canceled plans or shifted grant days.
			// If app was offline across the renewal window, auto-credit as scheduled.
			if continuousPostGrace {
				pendingVerify = true
			}
		}

		if idx < 0 {
			acct.GrantLots = append(acct.GrantLots, ColabOneCUGrantLot{
				ID:            lotID,
				Source:        ColabOneCUGrantSourcePlanScheduled,
				CycleDate:     cycleStr,
				GrantDate:     cycleStr,
				Amount:        colabOneRoundCU(acct.Plan.MonthlyCU),
				ExpiresDate:   expStr,
				Confirmed:     false,
				PendingVerify: pendingVerify,
			})
			mutated = true
		} else if acct.GrantLots[idx].Source == ColabOneCUGrantSourcePlanScheduled &&
			acct.GrantLots[idx].PendingVerify != pendingVerify {
			acct.GrantLots[idx].PendingVerify = pendingVerify
			mutated = true
		}
	}
	return mutated
}

func (s *ColabOneCUUsageStore) computeExpirySummaryLocked(
	acct *ColabOneCUUsageAccountData,
	nowSec int64,
	loc *time.Location,
	curBalance *float64,
) (ColabOneCUExpirySummary, bool) {
	todayStr := time.Unix(nowSec, 0).In(loc).Format("2006-01-02")
	out := ColabOneCUExpirySummary{
		TodayDate:   todayStr,
		Lots:        []ColabOneCUExpiryLotView{},
		PendingLots: []ColabOneCUExpiryLotView{},
		Urgency:     "none",
	}

	var bal float64
	hasBal := false
	if curBalance != nil {
		if clean, ok := colabOneCleanFloat(*curBalance); ok && clean >= 0 {
			bal = clean
			hasBal = true
		}
	}
	if !hasBal && acct != nil && acct.LastAnchor != nil && acct.LastAnchor.HasBalance {
		if clean, ok := colabOneCleanFloat(acct.LastAnchor.Balance); ok && clean >= 0 {
			bal = clean
			hasBal = true
		}
	}
	if hasBal {
		rounded := roundColabOneCUDisplay(bal)
		out.CurrentBalance = &rounded
	}

	if acct == nil {
		return out, false
	}

	mutated := false
	if s.reconcilePlanCyclesLocked(acct, nowSec, loc, bal, hasBal) {
		s.dirty = true
		mutated = true
	}

	if acct.Plan != nil {
		planCopy := *acct.Plan
		out.Plan = &planCopy
		if planCopy.Preset != "" && planCopy.Preset != ColabOneCUPlanPresetNone && planCopy.MonthlyCU > 0 && planCopy.StartDate != "" {
			out.Configured = true
		}
	}

	// Collect unexpired eligible lots and pending verification lots.
	eligible := make([]ColabOneCUGrantLot, 0, len(acct.GrantLots))
	pending := make([]ColabOneCUGrantLot, 0)
	for _, lot := range acct.GrantLots {
		if lot.Dismissed || lot.Amount <= 0 {
			continue
		}
		if lot.PendingVerify {
			if lot.ExpiresDate >= todayStr {
				pending = append(pending, lot)
			}
			continue
		}
		if lot.GrantDate <= todayStr && lot.ExpiresDate >= todayStr {
			eligible = append(eligible, lot)
		}
	}

	if len(eligible) > 0 || len(pending) > 0 {
		out.Configured = true
	}

	// Sort eligible lots NEWEST first for FIFO reverse-fill from real Google balance.
	sort.Slice(eligible, func(i, j int) bool {
		if eligible[i].GrantDate != eligible[j].GrantDate {
			return eligible[i].GrantDate > eligible[j].GrantDate
		}
		if eligible[i].ExpiresDate != eligible[j].ExpiresDate {
			return eligible[i].ExpiresDate > eligible[j].ExpiresDate
		}
		return eligible[i].ID > eligible[j].ID
	})

	rem := bal
	if !hasBal {
		rem = 0
	}

	activeViews := make([]ColabOneCUExpiryLotView, 0, len(eligible))
	exhaustedViews := make([]ColabOneCUExpiryLotView, 0)

	for _, lot := range eligible {
		daysLeft := diffDaysColabOneCUDate(todayStr, lot.ExpiresDate)
		if daysLeft < 0 {
			daysLeft = 0
		}
		alloc := 0.0
		if hasBal && rem > 0 {
			alloc = math.Min(rem, lot.Amount)
			rem -= alloc
		}
		remainingDisplay := roundColabOneCUDisplay(alloc)
		usedDisplay := 0.0
		if hasBal {
			usedDisplay = roundColabOneCUDisplay(math.Max(0, lot.Amount-alloc))
		}
		exhausted := hasBal && remainingDisplay <= 0.01
		view := ColabOneCUExpiryLotView{
			ID:            lot.ID,
			Source:        lot.Source,
			CycleDate:     lot.CycleDate,
			GrantDate:     lot.GrantDate,
			GrantTS:       lot.GrantTS,
			Amount:        roundColabOneCUDisplay(lot.Amount),
			RemainingCU:   remainingDisplay,
			UsedCU:        usedDisplay,
			ExpiresDate:   lot.ExpiresDate,
			DaysLeft:      daysLeft,
			Confirmed:     lot.Confirmed,
			Calibrated:    lot.Calibrated,
			PendingVerify: false,
			Exhausted:     exhausted,
			Note:          lot.Note,
			Urgency:       colabOneCUExpiryUrgency(daysLeft, remainingDisplay),
		}
		if !exhausted && remainingDisplay > 0.01 {
			activeViews = append(activeViews, view)
		} else {
			exhaustedViews = append(exhaustedViews, view)
		}
	}

	// Unattributed surplus when real Google balance exceeds known unexpired lots.
	if hasBal && rem > 0.01 {
		out.UnattributedCU = roundColabOneCUDisplay(rem)
	}

	// Sort active lots soonest-expiring first so NextExpiring is activeViews[0].
	sort.Slice(activeViews, func(i, j int) bool {
		if activeViews[i].ExpiresDate != activeViews[j].ExpiresDate {
			return activeViews[i].ExpiresDate < activeViews[j].ExpiresDate
		}
		if activeViews[i].GrantDate != activeViews[j].GrantDate {
			return activeViews[i].GrantDate < activeViews[j].GrantDate
		}
		return activeViews[i].ID < activeViews[j].ID
	})

	// Sort exhausted unexpired lots newest grant first for clean visual context.
	sort.Slice(exhaustedViews, func(i, j int) bool {
		if exhaustedViews[i].GrantDate != exhaustedViews[j].GrantDate {
			return exhaustedViews[i].GrantDate > exhaustedViews[j].GrantDate
		}
		return exhaustedViews[i].ID > exhaustedViews[j].ID
	})

	out.ActiveBatchCount = len(activeViews)
	if len(activeViews) > 0 {
		first := activeViews[0]
		out.NextExpiring = &first
		out.Urgency = first.Urgency
	}

	out.Lots = make([]ColabOneCUExpiryLotView, 0, len(activeViews)+len(exhaustedViews))
	out.Lots = append(out.Lots, activeViews...)
	out.Lots = append(out.Lots, exhaustedViews...)

	// Pending verification lots sorted newest cycle first.
	sort.Slice(pending, func(i, j int) bool {
		if pending[i].CycleDate != pending[j].CycleDate {
			return pending[i].CycleDate > pending[j].CycleDate
		}
		return pending[i].ID > pending[j].ID
	})
	for _, lot := range pending {
		daysLeft := diffDaysColabOneCUDate(todayStr, lot.ExpiresDate)
		if daysLeft < 0 {
			daysLeft = 0
		}
		out.PendingLots = append(out.PendingLots, ColabOneCUExpiryLotView{
			ID:            lot.ID,
			Source:        lot.Source,
			CycleDate:     lot.CycleDate,
			GrantDate:     lot.GrantDate,
			GrantTS:       lot.GrantTS,
			Amount:        roundColabOneCUDisplay(lot.Amount),
			RemainingCU:   0,
			UsedCU:        0,
			ExpiresDate:   lot.ExpiresDate,
			DaysLeft:      daysLeft,
			Confirmed:     false,
			Calibrated:    false,
			PendingVerify: true,
			Exhausted:     false,
			Note:          lot.Note,
			Urgency:       "none",
		})
	}

	// Next expected recurring grant date when AutoRenew is enabled.
	if acct.Plan != nil && acct.Plan.AutoRenew && acct.Plan.MonthlyCU > 0 && acct.Plan.StartDate != "" {
		if startParsed, ok := parseColabOneCUDate(acct.Plan.StartDate); ok {
			for k := 0; k < colabOneCUMaxPlanLookbackMonths; k++ {
				cDate := addMonthsClampedColabOneCUDate(startParsed, k)
				if cDate > todayStr {
					out.NextGrant = &ColabOneCUNextGrant{
						Date:      cDate,
						Amount:    roundColabOneCUDisplay(acct.Plan.MonthlyCU),
						DaysUntil: diffDaysColabOneCUDate(todayStr, cDate),
					}
					break
				}
			}
		}
	}

	return out, mutated
}

// ExpirySummary computes the account's current CU expiration summary without mutating persisted files unless needed.
func (s *ColabOneCUUsageStore) ExpirySummary(
	email string,
	curBalance *float64,
	timezone string,
	utcOffsetSec *int,
) ColabOneCUExpirySummary {
	nowSec := s.nowUnixSec()
	if s == nil {
		loc := resolveColabOneCULocation(timezone, utcOffsetSec)
		return ColabOneCUExpirySummary{
			TodayDate:   time.Unix(nowSec, 0).In(loc).Format("2006-01-02"),
			Lots:        []ColabOneCUExpiryLotView{},
			PendingLots: []ColabOneCUExpiryLotView{},
			Urgency:     "none",
		}
	}

	s.mu.Lock()
	loc, tzChanged := s.rememberLocationLocked(timezone, utcOffsetSec)
	accountKey := colabOneCUAccountKey(email)
	if accountKey == "" {
		accountKey = s.activeAccountKey
	}
	if accountKey == "" {
		accountKey = colabOneCUDefaultAccountKey
	}
	acct := s.accounts[accountKey]
	summary, mutated := s.computeExpirySummaryLocked(acct, nowSec, loc, curBalance)
	shouldFlush := mutated || (tzChanged && len(s.accounts) > 0)
	s.mu.Unlock()

	if shouldFlush {
		_ = s.Flush()
	}
	return summary
}

// SaveCUPlan validates and saves the account's recurring CU plan, reconciles grant lots,
// flushes cu_usage.json, and returns the updated expiry summary.
func (s *ColabOneCUUsageStore) SaveCUPlan(
	email string,
	preset string,
	monthlyCU float64,
	startDate string,
	autoRenew bool,
	validityDays int,
	curBalance *float64,
	timezone string,
	utcOffsetSec *int,
) (ColabOneCUExpirySummary, error) {
	if s == nil {
		return ColabOneCUExpirySummary{}, errors.New("CU 历史存储不可用")
	}
	normPreset := strings.ToLower(strings.TrimSpace(preset))
	presetCU, okPreset := colabOneCUPlanPresetMonthlyCU(normPreset)
	if !okPreset {
		return ColabOneCUExpirySummary{}, errors.New("不支持的订阅套餐类型")
	}
	var parsedStart time.Time
	if normPreset == ColabOneCUPlanPresetNone {
		monthlyCU = 0
		autoRenew = false
		startDate = ""
	} else {
		if normPreset != ColabOneCUPlanPresetCustom {
			monthlyCU = presetCU
		}
		if c, okClean := colabOneCleanFloat(monthlyCU); !okClean || c <= 0 || c > colabOneCUMaxMonthlyCU {
			return ColabOneCUExpirySummary{}, errors.New("每月发放 CU 数量无效")
		}
		var okDate bool
		parsedStart, okDate = parseColabOneCUDate(startDate)
		if !okDate {
			return ColabOneCUExpirySummary{}, errors.New("请选择有效的套餐开通日期")
		}
		startDate = parsedStart.Format("2006-01-02")
	}

	nowSec := s.nowUnixSec()
	s.mu.Lock()
	loc, _ := s.rememberLocationLocked(timezone, utcOffsetSec)
	if normPreset != ColabOneCUPlanPresetNone {
		todayStr := time.Unix(nowSec, 0).In(loc).Format("2006-01-02")
		// Allow +1 day tolerance for cross-timezone or minor local clock skew while
		// rejecting future renewal dates accidentally entered as plan start dates.
		maxStart := addDaysColabOneCUDate(todayStr, 1)
		if startDate > maxStart {
			s.mu.Unlock()
			return ColabOneCUExpirySummary{}, errors.New("套餐开通日期不能晚于今天")
		}
	}
	accountKey := s.resolveAccountKeyLocked(email, float64(nowSec))
	acct := s.ensureAccountLocked(accountKey)

	configuredAt := nowSec
	if acct.Plan != nil && acct.Plan.ConfiguredAt > 0 &&
		acct.Plan.Preset == normPreset && acct.Plan.StartDate == startDate {
		configuredAt = acct.Plan.ConfiguredAt
	}

	if normPreset == ColabOneCUPlanPresetNone {
		acct.Plan = &ColabOneCUPlanConfig{
			Preset:       ColabOneCUPlanPresetNone,
			MonthlyCU:    0,
			StartDate:    "",
			AutoRenew:    false,
			ValidityDays: normalizeColabOneCUValidityDays(validityDays),
			ConfiguredAt: configuredAt,
			UpdatedAt:    nowSec,
		}
		// Drop unconfirmed plan-generated cycles; convert calibrated real topups to
		// detected_topup so they stay editable/deletable without a stale plan: prefix.
		kept := make([]ColabOneCUGrantLot, 0, len(acct.GrantLots))
		for _, lot := range acct.GrantLots {
			if strings.HasPrefix(lot.ID, "plan:") {
				if lot.Calibrated && !lot.Dismissed {
					cp := lot
					grantTS := cp.GrantTS
					if grantTS <= 0 {
						grantTS = nowSec
					}
					cp.ID = fmt.Sprintf("topup:%d:%s", grantTS, randomColabOneCULotSuffix()[:6])
					cp.Source = ColabOneCUGrantSourceDetectedTopup
					cp.CycleDate = ""
					cp.Calibrated = false
					kept = append(kept, cp)
				}
				continue
			}
			kept = append(kept, lot)
		}
		acct.GrantLots = kept
	} else {
		wasAutoRenew := acct.Plan != nil && acct.Plan.AutoRenew
		planChanged := acct.Plan == nil ||
			acct.Plan.Preset != normPreset ||
			acct.Plan.StartDate != startDate ||
			math.Abs(acct.Plan.MonthlyCU-monthlyCU) > colabOneCUEpsilon ||
			normalizeColabOneCUValidityDays(acct.Plan.ValidityDays) != normalizeColabOneCUValidityDays(validityDays)
		if planChanged {
			// Reset configuredAt to nowSec when the user changes plan/start date so historical
			// cycles <= today backfill cleanly, and purge stale uncalibrated plan cycles.
			configuredAt = nowSec
			kept := make([]ColabOneCUGrantLot, 0, len(acct.GrantLots))
			for _, lot := range acct.GrantLots {
				if strings.HasPrefix(lot.ID, "plan:") {
					// Convert calibrated real topup lots to detected_topup so real observed
					// grants are never lost and can be re-promoted if the new plan matches.
					if lot.Calibrated && !lot.Dismissed {
						cp := lot
						grantTS := cp.GrantTS
						if grantTS <= 0 {
							grantTS = nowSec
						}
						cp.ID = fmt.Sprintf("topup:%d:%s", grantTS, randomColabOneCULotSuffix()[:6])
						cp.Source = ColabOneCUGrantSourceDetectedTopup
						cp.CycleDate = ""
						cp.Calibrated = false
						kept = append(kept, cp)
					}
					continue
				}
				kept = append(kept, lot)
			}
			acct.GrantLots = kept
		} else if wasAutoRenew != autoRenew {
			if !autoRenew {
				// User turned off auto-renew (e.g. canceled subscription): preserve all
				// already-credited past batches, and clear unconfirmed PendingVerify cycles
				// so the canceled cycle does not keep prompting.
				kept := make([]ColabOneCUGrantLot, 0, len(acct.GrantLots))
				for _, lot := range acct.GrantLots {
					if strings.HasPrefix(lot.ID, "plan:") && lot.PendingVerify && !lot.Confirmed {
						continue
					}
					kept = append(kept, lot)
				}
				acct.GrantLots = kept
			} else {
				// Re-enabling auto-renew: refresh configuredAt so intermediate past cycles
				// <= today backfill cleanly while preserving existing calibrated/confirmed lots.
				configuredAt = nowSec
			}
		}
		acct.Plan = &ColabOneCUPlanConfig{
			Preset:       normPreset,
			MonthlyCU:    colabOneRoundCU(monthlyCU),
			StartDate:    startDate,
			AutoRenew:    autoRenew,
			ValidityDays: normalizeColabOneCUValidityDays(validityDays),
			ConfiguredAt: configuredAt,
			UpdatedAt:    nowSec,
		}
	}

	summary, _ := s.computeExpirySummaryLocked(acct, nowSec, loc, curBalance)
	s.pruneAccountLocked(acct, nowSec)
	s.dirty = true
	s.mu.Unlock()

	if err := s.Flush(); err != nil {
		return summary, err
	}
	return summary, nil
}

// ClearCUPlan removes the account's recurring CU plan (and optionally manual/detected lots).
func (s *ColabOneCUUsageStore) ClearCUPlan(
	email string,
	clearLots bool,
	curBalance *float64,
	timezone string,
	utcOffsetSec *int,
) (ColabOneCUExpirySummary, error) {
	if s == nil {
		return ColabOneCUExpirySummary{}, errors.New("CU 历史存储不可用")
	}
	nowSec := s.nowUnixSec()
	s.mu.Lock()
	loc, _ := s.rememberLocationLocked(timezone, utcOffsetSec)
	accountKey := colabOneCUAccountKey(email)
	if accountKey == "" {
		accountKey = s.activeAccountKey
	}
	if accountKey == "" {
		accountKey = colabOneCUDefaultAccountKey
	}
	acct := s.accounts[accountKey]
	if acct != nil {
		acct.Plan = nil
		if clearLots {
			acct.GrantLots = nil
			acct.ExpiryNotified = nil
		} else {
			kept := make([]ColabOneCUGrantLot, 0, len(acct.GrantLots))
			for _, lot := range acct.GrantLots {
				if strings.HasPrefix(lot.ID, "plan:") {
					continue
				}
				kept = append(kept, lot)
			}
			acct.GrantLots = kept
		}
		s.dirty = true
	}
	summary, _ := s.computeExpirySummaryLocked(acct, nowSec, loc, curBalance)
	s.mu.Unlock()

	if err := s.Flush(); err != nil {
		return summary, err
	}
	return summary, nil
}

// AddManualGrantLot records one manual CU top-up / Pay-As-You-Go batch.
func (s *ColabOneCUUsageStore) AddManualGrantLot(
	email string,
	grantDate string,
	amount float64,
	validityDays int,
	note string,
	curBalance *float64,
	timezone string,
	utcOffsetSec *int,
) (ColabOneCUExpirySummary, error) {
	if s == nil {
		return ColabOneCUExpirySummary{}, errors.New("CU 历史存储不可用")
	}
	parsedDate, okDate := parseColabOneCUDate(grantDate)
	if !okDate {
		return ColabOneCUExpirySummary{}, errors.New("请选择有效的到账日期")
	}
	cleanAmt, okAmt := colabOneCleanFloat(amount)
	if !okAmt || cleanAmt <= 0 || cleanAmt > colabOneCUMaxMonthlyCU {
		return ColabOneCUExpirySummary{}, errors.New("补录的 CU 数量必须大于 0")
	}
	nowSec := s.nowUnixSec()
	grantStr := parsedDate.Format("2006-01-02")
	validity := normalizeColabOneCUValidityDays(validityDays)
	cleanNote := strings.TrimSpace(note)
	if runes := []rune(cleanNote); len(runes) > colabOneCUPlanNoteMaxRunes {
		cleanNote = string(runes[:colabOneCUPlanNoteMaxRunes])
	}

	s.mu.Lock()
	effLoc, _ := s.rememberLocationLocked(timezone, utcOffsetSec)
	todayStr := time.Unix(nowSec, 0).In(effLoc).Format("2006-01-02")
	if grantStr > todayStr {
		s.mu.Unlock()
		return ColabOneCUExpirySummary{}, errors.New("补录到账日期不能晚于今天")
	}
	accountKey := s.resolveAccountKeyLocked(email, float64(nowSec))
	acct := s.ensureAccountLocked(accountKey)
	acct.GrantLots = append(acct.GrantLots, ColabOneCUGrantLot{
		ID:          fmt.Sprintf("manual:%d:%s", nowSec, randomColabOneCULotSuffix()),
		Source:      ColabOneCUGrantSourceManualTopup,
		GrantDate:   grantStr,
		GrantTS:     nowSec,
		Amount:      colabOneRoundCU(cleanAmt),
		ExpiresDate: addDaysColabOneCUDate(grantStr, validity),
		Confirmed:   true,
		Note:        cleanNote,
	})
	summary, _ := s.computeExpirySummaryLocked(acct, nowSec, effLoc, curBalance)
	s.pruneAccountLocked(acct, nowSec)
	s.dirty = true
	s.mu.Unlock()

	if err := s.Flush(); err != nil {
		return summary, err
	}
	return summary, nil
}

// ConfirmGrantLot confirms a pending monthly plan lot (optionally updating its grant date/amount).
func (s *ColabOneCUUsageStore) ConfirmGrantLot(
	email string,
	lotID string,
	grantDate string,
	amount float64,
	curBalance *float64,
	timezone string,
	utcOffsetSec *int,
) (ColabOneCUExpirySummary, error) {
	if s == nil {
		return ColabOneCUExpirySummary{}, errors.New("CU 历史存储不可用")
	}
	cleanID := strings.TrimSpace(lotID)
	if cleanID == "" {
		return ColabOneCUExpirySummary{}, errors.New("缺少批次标识")
	}
	if math.IsNaN(amount) || math.IsInf(amount, 0) || amount < 0 || amount > colabOneCUMaxMonthlyCU {
		return ColabOneCUExpirySummary{}, errors.New("确认的 CU 数量无效")
	}
	nowSec := s.nowUnixSec()

	s.mu.Lock()
	loc, _ := s.rememberLocationLocked(timezone, utcOffsetSec)
	accountKey := colabOneCUAccountKey(email)
	if accountKey == "" {
		accountKey = s.activeAccountKey
	}
	if accountKey == "" {
		accountKey = colabOneCUDefaultAccountKey
	}
	acct := s.accounts[accountKey]
	idx := findGrantLotIndexLocked(acct, cleanID)
	if idx < 0 {
		s.mu.Unlock()
		return ColabOneCUExpirySummary{}, errors.New("未找到对应的 CU 批次")
	}
	lot := &acct.GrantLots[idx]
	validity := colabOneCUDefaultValidityDays
	if acct.Plan != nil && acct.Plan.ValidityDays > 0 {
		validity = normalizeColabOneCUValidityDays(acct.Plan.ValidityDays)
	}
	if strings.TrimSpace(grantDate) != "" {
		parsed, ok := parseColabOneCUDate(grantDate)
		if !ok {
			s.mu.Unlock()
			return ColabOneCUExpirySummary{}, errors.New("请选择有效的到账日期")
		}
		todayStr := time.Unix(nowSec, 0).In(loc).Format("2006-01-02")
		grantStr := parsed.Format("2006-01-02")
		if grantStr > addDaysColabOneCUDate(todayStr, 1) {
			s.mu.Unlock()
			return ColabOneCUExpirySummary{}, errors.New("确认的到账日期不能晚于今天")
		}
		lot.GrantDate = grantStr
	}
	if amount > 0 {
		lot.Amount = colabOneRoundCU(amount)
	}
	lot.ExpiresDate = addDaysColabOneCUDate(lot.GrantDate, validity)
	lot.PendingVerify = false
	lot.Confirmed = true
	lot.Dismissed = false
	if strings.HasPrefix(lot.ID, "plan:") {
		lot.Source = ColabOneCUGrantSourcePlanConfirmed
	}
	summary, _ := s.computeExpirySummaryLocked(acct, nowSec, loc, curBalance)
	s.dirty = true
	s.mu.Unlock()

	if err := s.Flush(); err != nil {
		return summary, err
	}
	return summary, nil
}

// DeleteGrantLot removes a manual/detected lot or dismisses a recurring plan cycle lot.
func (s *ColabOneCUUsageStore) DeleteGrantLot(
	email string,
	lotID string,
	curBalance *float64,
	timezone string,
	utcOffsetSec *int,
) (ColabOneCUExpirySummary, error) {
	if s == nil {
		return ColabOneCUExpirySummary{}, errors.New("CU 历史存储不可用")
	}
	cleanID := strings.TrimSpace(lotID)
	if cleanID == "" {
		return ColabOneCUExpirySummary{}, errors.New("缺少批次标识")
	}
	nowSec := s.nowUnixSec()

	s.mu.Lock()
	loc, _ := s.rememberLocationLocked(timezone, utcOffsetSec)
	accountKey := colabOneCUAccountKey(email)
	if accountKey == "" {
		accountKey = s.activeAccountKey
	}
	if accountKey == "" {
		accountKey = colabOneCUDefaultAccountKey
	}
	acct := s.accounts[accountKey]
	idx := findGrantLotIndexLocked(acct, cleanID)
	if idx < 0 {
		s.mu.Unlock()
		return ColabOneCUExpirySummary{}, errors.New("未找到对应的 CU 批次")
	}
	if strings.HasPrefix(acct.GrantLots[idx].ID, "plan:") {
		acct.GrantLots[idx].Dismissed = true
		acct.GrantLots[idx].PendingVerify = false
	} else {
		acct.GrantLots = append(acct.GrantLots[:idx], acct.GrantLots[idx+1:]...)
	}
	summary, _ := s.computeExpirySummaryLocked(acct, nowSec, loc, curBalance)
	s.dirty = true
	s.mu.Unlock()

	if err := s.Flush(); err != nil {
		return summary, err
	}
	return summary, nil
}

// CollectDueExpiryAlerts checks whether the account's soonest expiring lot crosses the
// 7-day or 3-day reminder thresholds and atomically marks returned alerts as dispatched
// so each lot triggers at most once per expiry date and threshold across restarts.
func (s *ColabOneCUUsageStore) CollectDueExpiryAlerts(
	email string,
	curBalance *float64,
) []ColabOneCUExpiryAlert {
	if s == nil {
		return nil
	}
	nowSec := s.nowUnixSec()

	s.mu.Lock()
	loc := s.effectiveLocationLocked("", nil)
	accountKey := colabOneCUAccountKey(email)
	if accountKey == "" {
		accountKey = s.activeAccountKey
	}
	if accountKey == "" {
		accountKey = colabOneCUDefaultAccountKey
	}
	acct := s.accounts[accountKey]
	if acct == nil {
		s.mu.Unlock()
		return nil
	}
	summary, mutated := s.computeExpirySummaryLocked(acct, nowSec, loc, curBalance)
	if !summary.Configured || summary.NextExpiring == nil {
		s.mu.Unlock()
		if mutated {
			_ = s.Flush()
		}
		return nil
	}

	var alerts []ColabOneCUExpiryAlert
	if acct.ExpiryNotified == nil {
		acct.ExpiryNotified = make(map[string]int64)
	}

	for _, lot := range summary.Lots {
		if lot.Exhausted || lot.RemainingCU < colabOneCUExpiryNotifyMinCU || lot.DaysLeft > colabOneCUExpiryNotifyDays7 {
			continue
		}
		lotKeyPrefix := lot.ID + ":" + lot.ExpiresDate
		var threshold int
		var key string
		if lot.DaysLeft <= colabOneCUExpiryNotifyDays3 {
			threshold = colabOneCUExpiryNotifyDays3
			key = lotKeyPrefix + ":3d"
		} else {
			threshold = colabOneCUExpiryNotifyDays7
			key = lotKeyPrefix + ":7d"
		}
		if _, already := acct.ExpiryNotified[key]; already {
			continue
		}
		acct.ExpiryNotified[key] = nowSec
		if threshold == colabOneCUExpiryNotifyDays3 {
			// Suppress older 7d reminder once 3d alert has been triggered for this expiry date.
			if _, had7 := acct.ExpiryNotified[lotKeyPrefix+":7d"]; !had7 {
				acct.ExpiryNotified[lotKeyPrefix+":7d"] = nowSec
			}
		}
		alerts = append(alerts, ColabOneCUExpiryAlert{
			DedupeKey:   accountKey + ":" + key,
			Threshold:   threshold,
			LotID:       lot.ID,
			GrantDate:   lot.GrantDate,
			ExpiresDate: lot.ExpiresDate,
			DaysLeft:    lot.DaysLeft,
			RemainingCU: lot.RemainingCU,
			Amount:      lot.Amount,
			Account:     strings.TrimSpace(email),
		})
		s.dirty = true
	}

	shouldFlush := len(alerts) > 0 || mutated
	s.mu.Unlock()

	if shouldFlush {
		_ = s.Flush()
	}
	return alerts
}

func pruneColabOneCUGrantLotsLocked(acct *ColabOneCUUsageAccountData, nowSec int64, loc *time.Location) {
	if acct == nil {
		return
	}
	todayStr := time.Unix(nowSec, 0).In(loc).Format("2006-01-02")
	if len(acct.GrantLots) > 0 {
		kept := make([]ColabOneCUGrantLot, 0, len(acct.GrantLots))
		for _, lot := range acct.GrantLots {
			ageSinceExpiry := diffDaysColabOneCUDate(lot.ExpiresDate, todayStr)
			if lot.Dismissed {
				if ageSinceExpiry <= 150 {
					kept = append(kept, lot)
				}
				continue
			}
			if ageSinceExpiry <= 365 {
				kept = append(kept, lot)
			}
		}
		if len(kept) > colabOneCUMaxGrantLotsPerAccount {
			sort.Slice(kept, func(i, j int) bool {
				if kept[i].GrantDate != kept[j].GrantDate {
					return kept[i].GrantDate > kept[j].GrantDate
				}
				return kept[i].ID > kept[j].ID
			})
			kept = kept[:colabOneCUMaxGrantLotsPerAccount]
		}
		acct.GrantLots = kept
	}
	if len(acct.ExpiryNotified) > 0 {
		cutoff := nowSec - 180*86400
		for k, sentAt := range acct.ExpiryNotified {
			if sentAt > 0 && sentAt < cutoff {
				delete(acct.ExpiryNotified, k)
			}
		}
	}
}
