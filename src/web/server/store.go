// 旧版 JSONL 存储已由 store_sqlite.go 取代；本文件只保留类型定义与导入辅助。
package main

import (
	"encoding/json"
	"os"
	"path/filepath"
)

type Event struct {
	Seq     int64           `json:"seq"`
	ID      string          `json:"id"`
	Type    string          `json:"type"` // user | assistant | error
	Payload json.RawMessage `json:"payload"`
	TS      string          `json:"ts"`
}

// Session 的元信息，列表页只需要这些。

type Session struct {
	ID         string  `json:"id"`
	OwnerID    string  `json:"owner_id"` // 空字符串代表访客会话
	Title      string  `json:"title"`
	TurnCount  int     `json:"turn_count"`
	CreatedAt  string  `json:"created_at"`
	LastActive string  `json:"last_active"`
	NextSeq    int64   `json:"-"`
	Ephemeral  bool    `json:"-"`
	Pinned     bool    `json:"pinned"`
	Archived   bool    `json:"archived"`
	DeletedAt  string  `json:"deleted_at"` // 非空表示在回收站
	MemEvents  []Event `json:"-"`          // 访客会话不落盘，事件留在内存
}

type sessionMeta struct {
	OwnerID   string `json:"owner_id"`
	Title     string `json:"title"`
	CreatedAt string `json:"created_at"`
	Pinned    bool   `json:"pinned"`
	Archived  bool   `json:"archived"`
	DeletedAt string `json:"deleted_at"`
}

func metaPath(root, id string) string {
	return filepath.Join(root, id, "meta.json")
}

func readMeta(root, id string) *sessionMeta {
	raw, err := os.ReadFile(metaPath(root, id))
	if err != nil {
		return nil
	}
	var m sessionMeta
	if json.Unmarshal(raw, &m) != nil {
		return nil
	}
	return &m
}

func readEvents(path string) ([]Event, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var events []Event
	for _, line := range splitLines(raw) {
		if len(line) == 0 {
			continue
		}
		var ev Event
		if err := json.Unmarshal(line, &ev); err != nil {
			continue
		}
		events = append(events, ev)
	}
	return events, nil
}

func splitLines(raw []byte) [][]byte {
	var out [][]byte
	start := 0
	for i, b := range raw {
		if b == '\n' {
			out = append(out, raw[start:i])
			start = i + 1
		}
	}
	if start < len(raw) {
		out = append(out, raw[start:])
	}
	return out
}
