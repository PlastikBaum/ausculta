package main

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"sync"
	"time"
)

// ShareStore 只读分享链接：token → 会话，带过期时间。
type ShareStore struct {
	mu    sync.Mutex
	path  string
	items map[string]shareItem
}

type shareItem struct {
	SessionID string `json:"session_id"`
	CreatedAt string `json:"created_at"`
	ExpiresAt string `json:"expires_at"`
	// CreatedBy 只用于审计，不对外暴露
	CreatedBy string `json:"created_by,omitempty"`
	Views     int    `json:"views"`
}

func NewShareStore(root string) *ShareStore {
	s := &ShareStore{path: filepath.Join(root, "data", "shares.json"), items: map[string]shareItem{}}
	if raw, err := os.ReadFile(s.path); err == nil {
		_ = json.Unmarshal(raw, &s.items)
	}
	return s
}

func (s *ShareStore) save() {
	raw, err := json.MarshalIndent(s.items, "", "  ")
	if err != nil {
		return
	}
	_ = os.MkdirAll(filepath.Dir(s.path), 0o755)
	_ = os.WriteFile(s.path, raw, 0o644)
}

// Create 生成分享 token，days<=0 视为 7 天。
func (s *ShareStore) Create(sessionID, by string, days int) (string, shareItem) {
	if days <= 0 {
		days = 7
	}
	buf := make([]byte, 12)
	_, _ = rand.Read(buf)
	token := hex.EncodeToString(buf)

	now := time.Now()
	item := shareItem{
		SessionID: sessionID,
		CreatedAt: now.Format(time.RFC3339),
		ExpiresAt: now.Add(time.Duration(days) * 24 * time.Hour).Format(time.RFC3339),
		CreatedBy: by,
	}
	s.mu.Lock()
	s.items[token] = item
	s.save()
	s.mu.Unlock()
	return token, item
}

// Get 取有效 token；过期返回 false 并顺手清理。
func (s *ShareStore) Get(token string) (shareItem, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	item, ok := s.items[token]
	if !ok {
		return shareItem{}, false
	}
	if ts, err := time.Parse(time.RFC3339, item.ExpiresAt); err == nil && time.Now().After(ts) {
		delete(s.items, token)
		s.save()
		return shareItem{}, false
	}
	return item, true
}

// List 列出某会话的所有有效链接（含访问次数）。
func (s *ShareStore) List(sessionID string) []map[string]any {
	s.mu.Lock()
	defer s.mu.Unlock()
	out := make([]map[string]any, 0, 4)
	for token, item := range s.items {
		if item.SessionID != sessionID {
			continue
		}
		if ts, err := time.Parse(time.RFC3339, item.ExpiresAt); err == nil && time.Now().After(ts) {
			continue
		}
		out = append(out, map[string]any{
			"token":      token,
			"url":        "/?share=" + token,
			"expires_at": item.ExpiresAt,
			"views":      item.Views,
			"created_at": item.CreatedAt,
		})
	}
	return out
}

// Touch 记录一次访问。
func (s *ShareStore) Touch(token string) {
	s.mu.Lock()
	if item, ok := s.items[token]; ok {
		item.Views++
		s.items[token] = item
		s.save()
	}
	s.mu.Unlock()
}

// RevokeOne 撤销单个链接。
func (s *ShareStore) RevokeOne(token string) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, ok := s.items[token]; !ok {
		return false
	}
	delete(s.items, token)
	s.save()
	return true
}

// Revoke 删除某个会话的所有分享链接（会话被删时调用）。
func (s *ShareStore) Revoke(sessionID string) {
	s.mu.Lock()
	for k, v := range s.items {
		if v.SessionID == sessionID {
			delete(s.items, k)
		}
	}
	s.save()
	s.mu.Unlock()
}
