//go:build !windows

package previs

import "os/exec"

func hideWindow(*exec.Cmd) {}
