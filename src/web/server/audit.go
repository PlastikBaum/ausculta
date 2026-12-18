// 审计日志：append-only JSONL，只允许追加与读取。
package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

type AuditEntry struct {
	ID     string         `json:"id"`
	TS     string         `json:"ts"`
	Actor  string         `json:"actor"`
	Action string         `json:"action"`
	Target string         `json:"target"`
	Result string         `json:"result"`
	Detail map[string]any `json:"detail,omitempty"`
}

type AuditStore struct {
	mu   sync.Mutex
	path string
}

func NewAuditStore(root string) *AuditStore {
	dir := filepath.Join(root, "data")
	_ = os.MkdirAll(dir, 0o755)
	return &AuditStore{path: filepath.Join(dir, "audit.jsonl")}
}

func (a *AuditStore) Record(actor, action, target, result string, detail map[string]any) {
	entry := AuditEntry{
		ID: "aud_" + randomHex(6), TS: time.Now().Format(time.RFC3339),
		Actor: actor, Action: action, Target: target, Result: result, Detail: detail,
	}
	line, _ := json.Marshal(entry)
	a.mu.Lock()
	defer a.mu.Unlock()
	f, err := os.OpenFile(a.path, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600)
	if err != nil {
		return
	}
	_, _ = f.Write(append(line, '\n'))
	_ = f.Close()
}

// List 倒序返回，支持按操作人与动作过滤。
func (a *AuditStore) List(actor, action string, limit int) []AuditEntry {
	a.mu.Lock()
	defer a.mu.Unlock()
	raw, err := os.ReadFile(a.path)
	if err != nil {
		return nil
	}
	out := make([]AuditEntry, 0, 128)
	for _, line := range strings.Split(string(raw), "\n") {
		if strings.TrimSpace(line) == "" {
			continue
		}
		var entry AuditEntry
		if json.Unmarshal([]byte(line), &entry) != nil {
			continue
		}
		if actor != "" && entry.Actor != actor {
			continue
		}
		if action != "" && entry.Action != action {
			continue
		}
		out = append(out, entry)
	}
	for i, j := 0, len(out)-1; i < j; i, j = i+1, j-1 {
		out[i], out[j] = out[j], out[i]
	}
	if limit > 0 && len(out) > limit {
		out = out[:limit]
	}
	return out
}
