package main

import (
	"os"
	"path/filepath"
	"testing"
)

func newTestStore(t *testing.T) (*SQLiteStore, string) {
	t.Helper()
	root := t.TempDir()
	s, err := NewSQLiteStore(root)
	if err != nil {
		t.Fatalf("初始化失败: %v", err)
	}
	t.Cleanup(func() { _ = s.db.Close() })
	return s, root
}

func TestCreateAppendAndReadEvents(t *testing.T) {
	s, _ := newTestStore(t)
	sess := s.Create("测试会话", "admin")
	if sess.ID == "" {
		t.Fatal("会话 ID 为空")
	}

	for _, typ := range []string{"user", "assistant", "user", "assistant"} {
		if _, err := s.Append(sess.ID, typ, map[string]string{"text": "x"}); err != nil {
			t.Fatalf("写入失败: %v", err)
		}
	}

	events, err := s.Events(sess.ID, 0)
	if err != nil {
		t.Fatalf("读取失败: %v", err)
	}
	if len(events) != 4 {
		t.Fatalf("事件数应为 4，实际 %d", len(events))
	}
	for i, ev := range events {
		if ev.Seq != int64(i+1) {
			t.Fatalf("seq 应连续，第 %d 条为 %d", i, ev.Seq)
		}
	}

	got := s.Get(sess.ID)
	if got.TurnCount != 2 {
		t.Fatalf("轮次应为 2，实际 %d", got.TurnCount)
	}

	// 增量读取
	tail, _ := s.Events(sess.ID, 2)
	if len(tail) != 2 {
		t.Fatalf("since=2 应返回 2 条，实际 %d", len(tail))
	}
}

func TestGuestSessionsStayInMemory(t *testing.T) {
	s, root := newTestStore(t)
	guest := s.Create("匿名会话", "")
	if _, err := s.Append(guest.ID, "user", map[string]string{"text": "高血压"}); err != nil {
		t.Fatalf("访客写入失败: %v", err)
	}

	events, _ := s.Events(guest.ID, 0)
	if len(events) != 1 {
		t.Fatalf("访客会话应可读，实际 %d 条", len(events))
	}

	// 数据库里不应出现访客会话
	rows, err := s.db.Query(`SELECT COUNT(*) FROM sessions WHERE owner_id = ''`)
	if err != nil {
		t.Fatalf("查询失败: %v", err)
	}
	defer rows.Close()
	var count int
	for rows.Next() {
		_ = rows.Scan(&count)
	}
	if count != 0 {
		t.Fatalf("访客会话不应落库，实际 %d 条", count)
	}

	if _, err := os.Stat(filepath.Join(root, "data", "app.db")); err != nil {
		t.Fatalf("数据库文件应存在: %v", err)
	}
}

func TestDeleteRestorePurge(t *testing.T) {
	s, _ := newTestStore(t)
	sess := s.Create("待删会话", "admin")
	_, _ = s.Append(sess.ID, "assistant", map[string]string{"text": "答"})

	if !s.Delete(sess.ID) {
		t.Fatal("软删除失败")
	}
	if len(s.List("admin")) != 0 {
		t.Fatal("软删除后不应出现在列表")
	}
	if len(s.ListTrash("admin")) != 1 {
		t.Fatal("回收站应有 1 条")
	}
	if !s.Restore(sess.ID) {
		t.Fatal("恢复失败")
	}
	if len(s.List("admin")) != 1 {
		t.Fatal("恢复后应回到列表")
	}
	if !s.Purge(sess.ID) {
		t.Fatal("彻底删除失败")
	}
	if s.Get(sess.ID) != nil {
		t.Fatal("彻底删除后不应能取到")
	}
}

func TestOwnershipIsolation(t *testing.T) {
	s, _ := newTestStore(t)
	sess := s.Create("甲的会话", "userA")

	if !s.CanAccess(sess.ID, "userA") {
		t.Fatal("所有者应可访问")
	}
	if s.CanAccess(sess.ID, "userB") {
		t.Fatal("他人不应可访问")
	}
	if len(s.List("userB")) != 0 {
		t.Fatal("他人列表不应包含该会话")
	}
}

func TestPinnedSortsFirst(t *testing.T) {
	s, _ := newTestStore(t)
	first := s.Create("普通", "admin")
	second := s.Create("置顶", "admin")
	yes := true
	s.SetFlags(second.ID, &yes, nil)
	_, _ = s.Append(first.ID, "assistant", map[string]string{"text": "新"})

	list := s.List("admin")
	if len(list) != 2 || list[0].ID != second.ID {
		t.Fatalf("置顶会话应排在最前，实际顺序: %+v", list[0].Title)
	}
}
