//go:build !windows

package main

import (
	"context"
	"os"
	"os/exec"
	"runtime"
	"strings"
	"time"
)

// colabOneDetectOSLocale returns the active OS locale tag from POSIX locale
// environment variables, with a macOS AppleLanguages fallback for Dock/Finder
// launches where LANG is often unset.
func colabOneDetectOSLocale() string {
	for _, envKey := range []string{"LC_ALL", "LC_MESSAGES", "LANG"} {
		raw := strings.TrimSpace(os.Getenv(envKey))
		upper := strings.ToUpper(raw)
		if raw != "" && upper != "C" && upper != "POSIX" && !strings.HasPrefix(upper, "C.") && !strings.HasPrefix(upper, "POSIX.") {
			return raw
		}
	}
	if runtime.GOOS == "darwin" {
		ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
		out, err := exec.CommandContext(ctx, "/usr/bin/defaults", "read", "-g", "AppleLanguages").Output()
		cancel()
		if err == nil {
			first := ""
			for _, line := range strings.Split(string(out), "\n") {
				trimmed := strings.Trim(strings.TrimSpace(line), `",() `)
				if trimmed == "" {
					continue
				}
				if first == "" {
					first = trimmed
				}
				if _, ok := colabOneNormalizeLocale(trimmed); ok {
					return trimmed
				}
			}
			return first
		}
	}
	return ""
}
