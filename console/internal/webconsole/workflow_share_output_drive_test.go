package webconsole

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
)

func TestWorkflowShareDriveExportReadinessMatchesOutputStorage(t *testing.T) {
	const localID = "11112222333344445555666677778888"
	const remoteID = "99990000aaaabbbbccccddddeeeeffff"
	for _, tc := range []struct {
		name        string
		runtime     string
		mounted     bool
		direct      bool
		permission  bool
		localReady  bool
		remoteReady bool
	}{
		{name: "local API works while GPU is stopped", runtime: "stopped", direct: true, permission: true, localReady: true},
		{name: "remote mount does not authorize local uploads", runtime: "ready", mounted: true, permission: true, remoteReady: true},
		{name: "direct upload does not authorize remote export", runtime: "ready", direct: true, permission: true, localReady: true},
		{name: "generic Drive setup does not authorize direct upload", runtime: "stopped", permission: true},
		{name: "revoked export permission blocks both storage types", runtime: "ready", mounted: true, direct: true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			hostSnap := map[string]any{
				"runtime": map[string]any{
					"state":        tc.runtime,
					"id":           "runtime-drive-test",
					"drive":        map[string]any{"connected": tc.mounted, "mount_path": "private-drive-mount"},
					"capabilities": []string{"comfyui_drive_export"},
				},
				"setup":                map[string]any{"drive": true, "drive_headless": true},
				"drive_outputs_status": map[string]any{"can_direct_read": tc.direct, "error": "private-drive-status"},
				"workflows":            []map[string]any{{"id": "fashion-tryon-h3", "name": "Fashion"}},
				"comfy_outputs": []map[string]any{
					{"id": localID, "storage": "local_api", "workflow_id": "fashion-tryon-h3", "filename": "local.png"},
					{"id": remoteID, "storage": "runtime", "workflow_id": "fashion-tryon-h3", "filename": "remote.png"},
				},
			}
			raw, err := json.Marshal(hostSnap)
			if err != nil {
				t.Fatal(err)
			}
			var exported atomic.Int32
			wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
				ConfigDir: t.TempDir(),
				Vault:     newMemoryVault(),
				CallBridge: func(_ context.Context, action string, _ map[string]any) (string, error) {
					if action == "snapshot" {
						return string(raw), nil
					}
					if action == "comfyui.output.export_drive" {
						exported.Add(1)
						return `{"ok":true,"already_exists":false,"drive_path":"private-export-path"}`, nil
					}
					return `{"ok":true}`, nil
				},
			})
			defer wc.Close()
			share, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
				Label: "Drive storage policy", WorkflowIDs: []string{"fashion-tryon-h3"}, TTLMode: WorkflowShareTTL24h,
				AllowGPUUse: boolPtr(false), AllowDriveExport: &tc.permission,
			})
			if err != nil {
				t.Fatal(err)
			}
			wc.mu.Lock()
			wc.shareOutputOwners[localID] = colabOneShareOutputOwner{ShareID: share.ID, Storage: "local_api"}
			wc.shareOutputOwners[remoteID] = colabOneShareOutputOwner{ShareID: share.ID, Storage: "runtime"}
			wc.mu.Unlock()
			host := "127.0.0.1:3232"
			cookie := activateShareCookie(t, wc.Handler(), host, extractShareKeyFromURL(t, share.URL))
			req := httptest.NewRequest(http.MethodGet, "http://"+host+"/api/share/snapshot", nil)
			req.AddCookie(cookie)
			rec := httptest.NewRecorder()
			wc.Handler().ServeHTTP(rec, req)
			if rec.Code != http.StatusOK {
				t.Fatalf("snapshot status %d: %s", rec.Code, rec.Body.String())
			}
			var snapshot map[string]any
			if err := json.Unmarshal(rec.Body.Bytes(), &snapshot); err != nil {
				t.Fatal(err)
			}
			meta := shareAsMap(snapshot["share"])
			if shareAsBool(meta["local_api_drive_export_ready"]) != tc.localReady || shareAsBool(meta["drive_export_ready"]) != tc.remoteReady {
				t.Fatalf("unexpected export readiness: %+v", meta)
			}
			for _, secret := range []string{"private-drive-mount", "private-drive-status", "drive_outputs_status", "drive_headless"} {
				if strings.Contains(rec.Body.String(), secret) {
					t.Fatalf("snapshot leaked %q", secret)
				}
			}
			for _, output := range []struct {
				id    string
				ready bool
			}{{localID, tc.localReady}, {remoteID, tc.remoteReady}} {
				res := doShareCommand(t, wc.Handler(), host, cookie, "comfyui.output.export_drive", map[string]any{"id": output.id}, nil)
				want := http.StatusBadRequest
				if !tc.permission {
					want = http.StatusForbidden
				} else if output.ready {
					want = http.StatusOK
				}
				if res.Code != want {
					t.Fatalf("export %s status %d, want %d: %s", output.id, res.Code, want, res.Body.String())
				}
				if strings.Contains(res.Body.String(), "private-export-path") {
					t.Fatal("export response leaked host Drive path")
				}
			}
			wantCalls := int32(0)
			if tc.localReady {
				wantCalls++
			}
			if tc.remoteReady {
				wantCalls++
			}
			if exported.Load() != wantCalls {
				t.Fatalf("got %d export calls, want %d", exported.Load(), wantCalls)
			}
		})
	}
}
