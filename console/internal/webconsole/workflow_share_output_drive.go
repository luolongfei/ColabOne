package webconsole

// Local API outputs are uploaded by the desktop controller. A Drive mount in
// the remote runtime does not authorize that direct upload path.
func workflowShareHostDirectDriveReady(snap map[string]any) bool {
	status := shareAsMap(snap["drive_outputs_status"])
	if ready, present := status["can_direct_read"]; present {
		return shareAsBool(ready)
	}
	return shareAsBool(shareAsMap(snap["setup"])["drive_headless"])
}
