package colabclient

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"net"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"
)

const (
	defaultPublicAPIWaitTimeout    = 30 * time.Second
	defaultPublicAPIWaitRetryDelay = 1 * time.Second
	defaultPublicAPIMaxWaitPolls   = 10

	grpcCodeInvalidArgument    = 3
	grpcCodeDeadlineExceeded   = 4
	grpcCodeNotFound           = 5
	grpcCodeAlreadyExists      = 6
	grpcCodePermissionDenied   = 7
	grpcCodeResourceExhausted  = 8
	grpcCodeFailedPrecondition = 9
	grpcCodeUnavailable        = 14
	grpcCodeUnauthenticated    = 16
)

// ColabOnePublicRuntimeSpec describes the requested or allocated runtime spec
// on the Colab Public API (colaboratory.googleapis.com/v1beta/runtimes).
type ColabOnePublicRuntimeSpec struct {
	Variant     string `json:"variant,omitempty"`
	Accelerator string `json:"accelerator,omitempty"`
	Shape       string `json:"shape,omitempty"`
}

// ColabOnePublicConnectionInfo holds proxy connection details returned by the
// Colab Public API. Endpoint is marked COLAB_INTERNAL and may be omitted for
// non-internal OAuth clients.
type ColabOnePublicConnectionInfo struct {
	ExpireTime string `json:"expireTime,omitempty"`
	Endpoint   string `json:"endpoint,omitempty"`
	URL        string `json:"url,omitempty"`
	Token      string `json:"token,omitempty"`
}

// String redacts Token and proxy URL tokens.
func (c ColabOnePublicConnectionInfo) String() string {
	return fmt.Sprintf(
		"ColabOnePublicConnectionInfo{ExpireTime:%q, Endpoint:%q, URL:%q, Token:%q}",
		c.ExpireTime,
		c.Endpoint,
		redactedProxyURL(c.URL),
		redactedTokenValue(c.Token),
	)
}

// GoString redacts Token when formatted with %#v.
func (c ColabOnePublicConnectionInfo) GoString() string {
	return c.String()
}

// ColabOnePublicRuntime models a Runtime resource from colaboratory.googleapis.com.
type ColabOnePublicRuntime struct {
	Name           string                       `json:"name,omitempty"`
	Version        string                       `json:"version,omitempty"`
	ConnectionInfo ColabOnePublicConnectionInfo `json:"connectionInfo,omitempty"`
	RuntimeSpec    ColabOnePublicRuntimeSpec    `json:"runtimeSpec,omitempty"`
}

// ColabOnePublicStatusDetail captures structured google.rpc.ErrorInfo entries.
type ColabOnePublicStatusDetail struct {
	Type     string            `json:"@type,omitempty"`
	Reason   string            `json:"reason,omitempty"`
	Domain   string            `json:"domain,omitempty"`
	Metadata map[string]string `json:"metadata,omitempty"`
}

// ColabOnePublicStatus models a google.rpc.Status error payload in LRO responses.
type ColabOnePublicStatus struct {
	Code    int                          `json:"code"`
	Message string                       `json:"message"`
	Details []ColabOnePublicStatusDetail `json:"details,omitempty"`
}

// ColabOnePublicOperation models a google.longrunning.Operation for runtime creation.
type ColabOnePublicOperation struct {
	Name     string                 `json:"name,omitempty"`
	Done     bool                   `json:"done,omitempty"`
	Error    *ColabOnePublicStatus  `json:"error,omitempty"`
	Response *ColabOnePublicRuntime `json:"response,omitempty"`
}

// ColabOnePublicOperationError represents a structured error from the Colab
// Public API (either direct HTTP error envelope or LRO operation.error).
type ColabOnePublicOperationError struct {
	Code              int
	Reason            string
	Message           string
	HTTPStatus        int
	Method            string
	URL               string
	OperationDone     bool
	RetryAfterSeconds int
}

func (e *ColabOnePublicOperationError) Error() string {
	if e == nil {
		return "<nil>"
	}
	msg := strings.TrimSpace(e.Message)
	if msg == "" {
		if e.Reason != "" {
			msg = e.Reason
		} else if e.HTTPStatus > 0 {
			msg = http.StatusText(e.HTTPStatus)
		} else {
			msg = fmt.Sprintf("gRPC code %d", e.Code)
		}
	}
	if e.Reason != "" && !strings.Contains(strings.ToUpper(msg), strings.ToUpper(e.Reason)) {
		msg = fmt.Sprintf("%s (%s)", msg, e.Reason)
	}
	if e.HTTPStatus > 0 {
		return fmt.Sprintf("Colab Public API error (HTTP %d): %s", e.HTTPStatus, msg)
	}
	return fmt.Sprintf("Colab Public API error (code %d): %s", e.Code, msg)
}

// HTTPStatusCode returns the mapped HTTP status code for retry/classification logic.
func (e *ColabOnePublicOperationError) HTTPStatusCode() int {
	if e == nil {
		return 0
	}
	return e.HTTPStatus
}

// Unwrap exposes ErrTooManyAssignments when Google reports TOO_MANY_ACTIVE_RUNTIMES.
func (e *ColabOnePublicOperationError) Unwrap() error {
	if e == nil {
		return nil
	}
	if strings.EqualFold(strings.TrimSpace(e.Reason), "TOO_MANY_ACTIVE_RUNTIMES") {
		return ErrTooManyAssignments
	}
	return nil
}

// PublicAPIErrorReason returns the structured google.rpc.ErrorInfo reason if err
// contains a ColabOnePublicOperationError.
func PublicAPIErrorReason(err error) string {
	var opErr *ColabOnePublicOperationError
	if errors.As(err, &opErr) {
		return strings.ToUpper(strings.TrimSpace(opErr.Reason))
	}
	return ""
}

// IsTerminalPublicOperationFailure reports whether Google definitively completed
// the LRO with an error (done=true) or explicitly rejected capacity, meaning the
// caller MUST rotate requestId + runtimeId before retrying instead of replaying
// the failed AIP-155 idempotency key.
func IsTerminalPublicOperationFailure(err error) bool {
	var opErr *ColabOnePublicOperationError
	if errors.As(err, &opErr) && opErr != nil {
		if opErr.OperationDone {
			return true
		}
		if strings.EqualFold(strings.TrimSpace(opErr.Reason), "ACCELERATOR_UNAVAILABLE") {
			return true
		}
	}
	return false
}

// PublicAPIRetryAfter extracts a positive Retry-After duration reported by
// Google Colab Public API HTTP 429/503 responses, or 0 if absent.
func PublicAPIRetryAfter(err error) time.Duration {
	var opErr *ColabOnePublicOperationError
	if errors.As(err, &opErr) && opErr != nil && opErr.RetryAfterSeconds > 0 {
		return time.Duration(opErr.RetryAfterSeconds) * time.Second
	}
	return 0
}

// IsStalePublicAPIQuotaProjectReason reports whether reason indicates that the
// cached X-Goog-User-Project quota project is disabled, deleted, or denied.
func IsStalePublicAPIQuotaProjectReason(reason string) bool {
	switch strings.ToUpper(strings.TrimSpace(reason)) {
	case "SERVICE_DISABLED", "USER_PROJECT_DENIED", "USER_PROJECT_INVALID", "CONSUMER_INVALID":
		return true
	default:
		return false
	}
}

// ResolvePublicAPIShape maps accelerator and highMem intent to the Colab Public
// API RuntimeSpec.shape field. Only CPU/T4/A100 offer SHAPE_HIGHMEM; all other
// accelerators (including G4, L4, H100) require SHAPE_STANDARD.
func ResolvePublicAPIShape(accelerator string, highMem bool) string {
	acc := strings.ToUpper(strings.TrimSpace(accelerator))
	switch acc {
	case "", AcceleratorNone, AcceleratorT4, AcceleratorA100:
		if highMem {
			return PublicAPIShapeHighMem
		}
		return PublicAPIShapeStandard
	default:
		return PublicAPIShapeStandard
	}
}

func isTransientPublicAPIWaitError(ctx context.Context, err error) bool {
	if err == nil {
		return false
	}
	if ctx != nil && ctx.Err() != nil {
		return false
	}
	if errors.Is(err, context.Canceled) {
		return false
	}
	var opErr *ColabOnePublicOperationError
	if errors.As(err, &opErr) {
		switch opErr.HTTPStatus {
		case http.StatusBadGateway, http.StatusServiceUnavailable, http.StatusGatewayTimeout:
			return true
		default:
			return false
		}
	}
	var reqErr *ColabOneRequestError
	if errors.As(err, &reqErr) {
		switch reqErr.StatusCode {
		case http.StatusBadGateway, http.StatusServiceUnavailable, http.StatusGatewayTimeout:
			return true
		default:
			return false
		}
	}
	var netErr net.Error
	if errors.As(err, &netErr) || errors.Is(err, context.DeadlineExceeded) || errors.Is(err, io.ErrUnexpectedEOF) || errors.Is(err, io.EOF) {
		return true
	}
	return false
}

// NormalizePublicAPIVariant maps internal ColabOne variant strings ("GPU",
// "TPU", "DEFAULT") to Colab Public API enum values ("VARIANT_GPU", etc.).
func NormalizePublicAPIVariant(variant string) string {
	switch strings.ToUpper(strings.TrimSpace(variant)) {
	case VariantGPU, PublicAPIVariantGPU:
		return PublicAPIVariantGPU
	case VariantTPU, PublicAPIVariantTPU:
		return PublicAPIVariantTPU
	case VariantDefault, "CPU", PublicAPIVariantCPU, "":
		return PublicAPIVariantCPU
	default:
		return strings.ToUpper(strings.TrimSpace(variant))
	}
}

func publicAPIVariantToInternal(variant string) string {
	switch strings.ToUpper(strings.TrimSpace(variant)) {
	case PublicAPIVariantGPU, VariantGPU:
		return VariantGPU
	case PublicAPIVariantTPU, VariantTPU:
		return VariantTPU
	case PublicAPIVariantCPU, VariantDefault, "CPU", "":
		return VariantDefault
	default:
		return normalizeVariantString(variant)
	}
}

func publicAPIShapeToInternal(shape string) string {
	switch strings.ToUpper(strings.TrimSpace(shape)) {
	case PublicAPIShapeHighMem, ShapeHighRAM, "HM", "HIGH-RAM", "HIGHMEM":
		return ShapeHighRAM
	default:
		return ShapeStandard
	}
}

func parsePublicExpireSeconds(expireTime string, now time.Time) int {
	trimmed := strings.TrimSpace(expireTime)
	if trimmed == "" {
		return 3600
	}
	parsed, err := time.Parse(time.RFC3339Nano, trimmed)
	if err != nil {
		parsed, err = time.Parse(time.RFC3339, trimmed)
		if err != nil {
			return 3600
		}
	}
	secs := int(math.Floor(parsed.UTC().Sub(now.UTC()).Seconds()))
	if secs < 0 {
		return 0
	}
	return secs
}

func runtimeFallbackEndpoint(runtimeName string) string {
	clean := strings.TrimSpace(runtimeName)
	clean = strings.TrimPrefix(clean, "/")
	clean = strings.TrimPrefix(clean, "runtimes/")
	return strings.TrimSpace(clean)
}

// ToAssignment converts a Colab Public API Runtime into a ColabOneAssignment.
func (r ColabOnePublicRuntime) ToAssignment() ColabOneAssignment {
	ep := strings.TrimSpace(r.ConnectionInfo.Endpoint)
	if ep == "" {
		ep = runtimeFallbackEndpoint(r.Name)
	}
	accel := strings.TrimSpace(r.RuntimeSpec.Accelerator)
	if accel == "" {
		accel = AcceleratorNone
	}
	return ColabOneAssignment{
		Endpoint:     ep,
		RuntimeName:  strings.TrimSpace(r.Name),
		Accelerator:  accel,
		Variant:      publicAPIVariantToInternal(r.RuntimeSpec.Variant),
		MachineShape: publicAPIShapeToInternal(r.RuntimeSpec.Shape),
		RuntimeProxyInfo: ColabOneRuntimeProxyInfo{
			Token:                 r.ConnectionInfo.Token,
			TokenExpiresInSeconds: parsePublicExpireSeconds(r.ConnectionInfo.ExpireTime, time.Now().UTC()),
			URL:                   r.ConnectionInfo.URL,
		},
	}
}

// ToListedAssignment converts a Colab Public API Runtime into a ColabOneListedAssignment.
func (r ColabOnePublicRuntime) ToListedAssignment() ColabOneListedAssignment {
	a := r.ToAssignment()
	return ColabOneListedAssignment{
		Accelerator:      a.Accelerator,
		Endpoint:         a.Endpoint,
		RuntimeName:      a.RuntimeName,
		Variant:          a.Variant,
		MachineShape:     a.MachineShape,
		RuntimeProxyInfo: a.RuntimeProxyInfo,
	}
}

func normalizePublicRuntimeName(raw string) (string, error) {
	trimmed := strings.TrimPrefix(strings.TrimSpace(raw), "/")
	if trimmed == "" {
		return "", errors.New("colabclient: runtime name is required")
	}
	id := trimmed
	if strings.HasPrefix(trimmed, "runtimes/") {
		id = strings.TrimPrefix(trimmed, "runtimes/")
	}
	if !isSafePublicResourceSegment(id) {
		return "", fmt.Errorf("colabclient: invalid runtime name %q", raw)
	}
	return "runtimes/" + id, nil
}

func normalizePublicOperationName(raw string) (string, error) {
	trimmed := strings.TrimPrefix(strings.TrimSpace(raw), "/")
	if !strings.HasPrefix(trimmed, "operations/") {
		return "", fmt.Errorf("colabclient: invalid operation name %q", raw)
	}
	id := strings.TrimPrefix(trimmed, "operations/")
	if !isSafePublicResourceSegment(id) {
		return "", fmt.Errorf("colabclient: invalid operation name %q", raw)
	}
	return "operations/" + id, nil
}

func isSafePublicResourceSegment(seg string) bool {
	if len(seg) == 0 || len(seg) > 192 {
		return false
	}
	if seg == "." || seg == ".." {
		return false
	}
	for i := 0; i < len(seg); i++ {
		ch := seg[i]
		isAlpha := (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z')
		isDigit := ch >= '0' && ch <= '9'
		isAllowed := isAlpha || isDigit || ch == '-' || ch == '_' || ch == '.'
		if !isAllowed {
			return false
		}
	}
	return true
}

func extractPublicStatusReason(details []ColabOnePublicStatusDetail, msg string) string {
	for _, d := range details {
		if r := strings.ToUpper(strings.TrimSpace(d.Reason)); r != "" {
			return r
		}
	}
	low := strings.ToLower(msg)
	switch {
	case strings.Contains(low, "too_many_active_runtimes") || strings.Contains(low, "too many active"):
		return "TOO_MANY_ACTIVE_RUNTIMES"
	case strings.Contains(low, "denylisted"):
		return "DENYLISTED"
	case strings.Contains(low, "quota_exceeded_usage_time"):
		return "QUOTA_EXCEEDED_USAGE_TIME"
	case strings.Contains(low, "service_disabled") || strings.Contains(low, "has not been used in project") || strings.Contains(low, "it is disabled"):
		return "SERVICE_DISABLED"
	case strings.Contains(low, "user_project_denied") || strings.Contains(low, "permission denied on resource project") || strings.Contains(low, "does not have required permission to use project"):
		return "USER_PROJECT_DENIED"
	case strings.Contains(low, "consumer_invalid"):
		return "CONSUMER_INVALID"
	}
	return ""
}

func mapGRPCStatusToOperationError(st *ColabOnePublicStatus, method, reqURL string) *ColabOnePublicOperationError {
	if st == nil {
		return &ColabOnePublicOperationError{
			Code:          grpcCodeUnavailable,
			Message:       "unknown operation error",
			HTTPStatus:    http.StatusServiceUnavailable,
			Method:        method,
			URL:           reqURL,
			OperationDone: true,
		}
	}
	reason := extractPublicStatusReason(st.Details, st.Message)
	httpStatus := http.StatusInternalServerError
	switch st.Code {
	case grpcCodeInvalidArgument:
		httpStatus = http.StatusBadRequest
	case grpcCodeDeadlineExceeded:
		httpStatus = http.StatusGatewayTimeout
	case grpcCodeNotFound:
		httpStatus = http.StatusNotFound
	case grpcCodeAlreadyExists:
		httpStatus = http.StatusConflict
	case grpcCodePermissionDenied:
		httpStatus = http.StatusForbidden
	case grpcCodeResourceExhausted:
		httpStatus = http.StatusTooManyRequests
	case grpcCodeFailedPrecondition:
		switch reason {
		case "TOO_MANY_ACTIVE_RUNTIMES":
			httpStatus = http.StatusPreconditionFailed
		case "DENYLISTED":
			httpStatus = http.StatusForbidden
		case "QUOTA_EXCEEDED_USAGE_TIME":
			httpStatus = http.StatusTooManyRequests
		default:
			// Matches colab-vscode v2: FAILED_PRECONDITION without the above
			// permanent reasons signals accelerator/capacity unavailability.
			httpStatus = http.StatusServiceUnavailable
			if reason == "" {
				reason = "ACCELERATOR_UNAVAILABLE"
			}
		}
	case grpcCodeUnavailable:
		httpStatus = http.StatusServiceUnavailable
	case grpcCodeUnauthenticated:
		httpStatus = http.StatusUnauthorized
	}
	return &ColabOnePublicOperationError{
		Code:          st.Code,
		Reason:        reason,
		Message:       strings.TrimSpace(st.Message),
		HTTPStatus:    httpStatus,
		Method:        method,
		URL:           reqURL,
		OperationDone: true,
	}
}

func parsePublicAPIHTTPError(statusCode int, method, reqURL, fallbackReason string, body []byte) error {
	var envelope struct {
		Error *struct {
			Code    int                          `json:"code"`
			Message string                       `json:"message"`
			Status  string                       `json:"status"`
			Details []ColabOnePublicStatusDetail `json:"details"`
		} `json:"error"`
	}
	if len(bytes.TrimSpace(body)) > 0 && json.Unmarshal(body, &envelope) == nil && envelope.Error != nil {
		reason := extractPublicStatusReason(envelope.Error.Details, envelope.Error.Message)
		mappedHTTP := statusCode
		if reason == "TOO_MANY_ACTIVE_RUNTIMES" {
			mappedHTTP = http.StatusPreconditionFailed
		} else if reason == "DENYLISTED" {
			mappedHTTP = http.StatusForbidden
		} else if reason == "QUOTA_EXCEEDED_USAGE_TIME" {
			mappedHTTP = http.StatusTooManyRequests
		} else if statusCode == http.StatusBadRequest && strings.EqualFold(envelope.Error.Status, "FAILED_PRECONDITION") {
			mappedHTTP = http.StatusServiceUnavailable
			if reason == "" {
				reason = "ACCELERATOR_UNAVAILABLE"
			}
		}
		return &ColabOnePublicOperationError{
			Code:       envelope.Error.Code,
			Reason:     reason,
			Message:    strings.TrimSpace(envelope.Error.Message),
			HTTPStatus: mappedHTTP,
			Method:     method,
			URL:        reqURL,
		}
	}
	return &ColabOneRequestError{
		StatusCode: statusCode,
		Method:     method,
		URL:        reqURL,
		Reason:     fallbackReason,
		Body:       string(body),
	}
}

func (c *ColabOneColabClient) doPublicJSON(
	ctx context.Context,
	method, rawURL, quotaProject string,
	payload any,
	dest any,
) error {
	if ctx == nil {
		ctx = context.Background()
	}
	var bodyReader io.Reader
	if payload != nil {
		encoded, err := json.Marshal(payload)
		if err != nil {
			return err
		}
		bodyReader = bytes.NewReader(encoded)
	}
	req, err := http.NewRequestWithContext(ctx, method, rawURL, bodyReader)
	if err != nil {
		return err
	}
	if payload != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	if qp := strings.TrimSpace(quotaProject); qp != "" {
		req.Header.Set(HeaderGoogUserProject, qp)
	}

	resp, err := c.DoAuthorized(ctx, req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()

	if resp.StatusCode < http.StatusOK || resp.StatusCode >= http.StatusMultipleChoices {
		bodyBytes, _ := io.ReadAll(io.LimitReader(resp.Body, maxColabErrorBodyBytes))
		reqURL := rawURL
		if resp.Request != nil && resp.Request.URL != nil {
			reqURL = resp.Request.URL.String()
		}
		httpErr := parsePublicAPIHTTPError(resp.StatusCode, method, reqURL, responseReason(resp), bodyBytes)
		if rawRA := strings.TrimSpace(resp.Header.Get("Retry-After")); rawRA != "" {
			if secs, convErr := strconv.Atoi(rawRA); convErr == nil && secs > 0 {
				if secs > 120 {
					secs = 120
				}
				var opErr *ColabOnePublicOperationError
				if errors.As(httpErr, &opErr) && opErr != nil {
					opErr.RetryAfterSeconds = secs
				}
			}
		}
		return httpErr
	}

	if dest == nil {
		_, _ = io.Copy(io.Discard, io.LimitReader(resp.Body, maxColabResponseBytes))
		return nil
	}

	bodyBytes, err := io.ReadAll(io.LimitReader(resp.Body, maxColabResponseBytes))
	if err != nil {
		return err
	}
	cleaned := bytes.TrimSpace(StripXSSIPrefix(bodyBytes))
	if len(cleaned) == 0 {
		return fmt.Errorf("colabclient: empty JSON response from %s %s", method, rawURL)
	}
	if err := json.Unmarshal(cleaned, dest); err != nil {
		return fmt.Errorf("colabclient: failed to decode response from %s %s: %w", method, rawURL, err)
	}
	return nil
}

// ListPublicRuntimes lists active Colab runtimes from GET /v1beta/runtimes.
func (c *ColabOneColabClient) ListPublicRuntimes(ctx context.Context, quotaProject string) ([]ColabOnePublicRuntime, error) {
	endpoint := c.colabPublicAPIDomain + "/v1beta/runtimes"
	var payload struct {
		Runtimes []ColabOnePublicRuntime `json:"runtimes"`
	}
	if err := c.doPublicJSON(ctx, http.MethodGet, endpoint, quotaProject, nil, &payload); err != nil {
		return nil, err
	}
	if payload.Runtimes == nil {
		return []ColabOnePublicRuntime{}, nil
	}
	return payload.Runtimes, nil
}

// GetPublicRuntime fetches one Colab runtime from GET /v1beta/{runtimeName}.
func (c *ColabOneColabClient) GetPublicRuntime(ctx context.Context, runtimeName, quotaProject string) (*ColabOnePublicRuntime, error) {
	cleanName, err := normalizePublicRuntimeName(runtimeName)
	if err != nil {
		return nil, err
	}
	endpoint := c.colabPublicAPIDomain + "/v1beta/" + cleanName
	var rt ColabOnePublicRuntime
	if err := c.doPublicJSON(ctx, http.MethodGet, endpoint, quotaProject, nil, &rt); err != nil {
		return nil, err
	}
	return &rt, nil
}

// DeletePublicRuntime deletes a Colab runtime via DELETE /v1beta/{runtimeName}?allowMissing=true.
func (c *ColabOneColabClient) DeletePublicRuntime(ctx context.Context, runtimeName, quotaProject string) error {
	cleanName, err := normalizePublicRuntimeName(runtimeName)
	if err != nil {
		return err
	}
	endpoint := c.colabPublicAPIDomain + "/v1beta/" + cleanName + "?allowMissing=true"
	return c.doPublicJSON(ctx, http.MethodDelete, endpoint, quotaProject, nil, nil)
}

// CreatePublicRuntime allocates a new Colab runtime via the Colab Public API
// LRO flow: POST /v1beta/runtimes?runtimeId=...&requestId=... followed by
// polling GET /v1/{operation.name}:wait until done.
func (c *ColabOneColabClient) CreatePublicRuntime(
	ctx context.Context,
	runtimeID string,
	requestID string,
	variant string,
	accelerator string,
	shape string,
	quotaProject string,
) (*ColabOnePublicRuntime, error) {
	cleanID := strings.TrimSpace(runtimeID)
	if !isSafePublicResourceSegment(cleanID) {
		return nil, fmt.Errorf("colabclient: invalid runtimeID %q", runtimeID)
	}
	if ctx == nil {
		ctx = context.Background()
	}

	spec := ColabOnePublicRuntimeSpec{
		Variant:     NormalizePublicAPIVariant(variant),
		Accelerator: AcceleratorNone,
		Shape:       PublicAPIShapeStandard,
	}
	if acc := strings.ToUpper(strings.TrimSpace(accelerator)); acc != "" && acc != AcceleratorNone {
		spec.Accelerator = acc
	}
	if sh := strings.TrimSpace(shape); sh != "" {
		spec.Shape = sh
	}

	base, err := url.Parse(c.colabPublicAPIDomain + "/v1beta/runtimes")
	if err != nil {
		return nil, err
	}
	q := base.Query()
	q.Set("runtimeId", cleanID)
	if reqID := strings.TrimSpace(requestID); reqID != "" {
		q.Set("requestId", reqID)
	}
	base.RawQuery = q.Encode()

	reqBody := map[string]any{
		"runtimeSpec": spec,
	}

	var op ColabOnePublicOperation
	if err := c.doPublicJSON(ctx, http.MethodPost, base.String(), quotaProject, reqBody, &op); err != nil {
		var opErr *ColabOnePublicOperationError
		var reqErr *ColabOneRequestError
		isConflict := (errors.As(err, &opErr) && opErr.HTTPStatus == http.StatusConflict) ||
			(errors.As(err, &reqErr) && reqErr.StatusCode == http.StatusConflict)
		if isConflict {
			if existing, getErr := c.GetPublicRuntime(ctx, "runtimes/"+cleanID, quotaProject); getErr == nil && existing != nil && strings.TrimSpace(existing.ConnectionInfo.URL) != "" {
				return existing, nil
			}
		}
		return nil, err
	}

	waitTimeout := c.publicAPIWaitTimeout
	if waitTimeout <= 0 {
		waitTimeout = defaultPublicAPIWaitTimeout
	}
	maxPolls := c.publicAPIMaxPolls
	if maxPolls <= 0 {
		maxPolls = defaultPublicAPIMaxWaitPolls
	}
	waitSec := int(math.Ceil(waitTimeout.Seconds()))
	if waitSec < 1 {
		waitSec = 1
	}

	waitRetryDelay := c.publicAPIWaitRetryDelay
	if waitRetryDelay <= 0 {
		waitRetryDelay = defaultPublicAPIWaitRetryDelay
	}
	const (
		maxConsecutiveWaitErrors = 2
		maxTotalWaitErrors       = 4
	)
	consecutiveWaitErrors := 0
	totalWaitErrors := 0

	for poll := 0; !op.Done && poll < maxPolls; poll++ {
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		opName, nameErr := normalizePublicOperationName(op.Name)
		if nameErr != nil {
			return nil, nameErr
		}
		waitURL := fmt.Sprintf("%s/v1/%s:wait?timeout=%ds", c.colabPublicAPIDomain, opName, waitSec)
		started := time.Now()
		var nextOp ColabOnePublicOperation
		if err := c.doPublicJSON(ctx, http.MethodGet, waitURL, quotaProject, nil, &nextOp); err != nil {
			if isTransientPublicAPIWaitError(ctx, err) &&
				consecutiveWaitErrors < maxConsecutiveWaitErrors &&
				totalWaitErrors < maxTotalWaitErrors {
				consecutiveWaitErrors++
				totalWaitErrors++
				poll--
				timer := time.NewTimer(waitRetryDelay)
				select {
				case <-ctx.Done():
					timer.Stop()
					return nil, ctx.Err()
				case <-timer.C:
				}
				continue
			}
			return nil, err
		}
		consecutiveWaitErrors = 0
		if nextOp.Name == "" {
			nextOp.Name = op.Name
		}
		op = nextOp
		if !op.Done && time.Since(started) < 250*time.Millisecond {
			timer := time.NewTimer(250 * time.Millisecond)
			select {
			case <-ctx.Done():
				timer.Stop()
				return nil, ctx.Err()
			case <-timer.C:
			}
		}
	}

	if !op.Done {
		return nil, &ColabOnePublicOperationError{
			Code:       grpcCodeDeadlineExceeded,
			Reason:     "OPERATION_TIMEOUT",
			Message:    "Colab Public API runtime allocation operation timed out",
			HTTPStatus: http.StatusGatewayTimeout,
			Method:     http.MethodGet,
			URL:        c.colabPublicAPIDomain + "/v1/" + op.Name + ":wait",
		}
	}

	if op.Error != nil {
		if op.Error.Code == grpcCodeAlreadyExists {
			if existing, getErr := c.GetPublicRuntime(ctx, "runtimes/"+cleanID, quotaProject); getErr == nil && existing != nil && strings.TrimSpace(existing.ConnectionInfo.URL) != "" {
				return existing, nil
			}
		}
		return nil, mapGRPCStatusToOperationError(op.Error, http.MethodPost, base.String())
	}

	if op.Response != nil &&
		strings.TrimSpace(op.Response.ConnectionInfo.URL) != "" &&
		strings.TrimSpace(op.Response.ConnectionInfo.Token) != "" {
		if op.Response.Name == "" {
			op.Response.Name = "runtimes/" + cleanID
		}
		return op.Response, nil
	}

	rtName := "runtimes/" + cleanID
	if op.Response != nil && strings.TrimSpace(op.Response.Name) != "" {
		rtName = strings.TrimSpace(op.Response.Name)
	}
	return c.GetPublicRuntime(ctx, rtName, quotaProject)
}
