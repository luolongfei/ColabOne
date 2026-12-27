package activity

import (
	"strings"
	"testing"
)

func TestShortDramaH3ActivityRedaction(t *testing.T) {
	for _, raw := range []string{`{"minimax_api_key":"example-private-value"}`, `_h3_authorization=example-private-value`, `map[_h3_authorization:example-private-value]`} {
		if strings.Contains(SafeMessage(raw), "example-private-value") {
			t.Error("sensitive H3 material was not redacted")
		}
	}
}
