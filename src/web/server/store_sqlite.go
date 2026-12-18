// SQLite 实现：单文件、事务、易备份；接口与 session_store.go 一致。
// 换 MySQL 只需再写一个实现，业务代码不动。
package main

import (
	"crypto/rand"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"sync"
	"time"

	_ "modernc.org/sqlite"
)

type SQLiteStore struct {
	db *sql.DB

	// 访客会话只存内存：匿名数据不落盘
	mu    sync.Mutex
	guest map[string]*memSession
}

type memSession struct {
	sess   *Session
	events []Event
	next   int64
}

func NewSQLiteStore(root string) (*SQLiteStore, error) {
	if err := os.MkdirAll(filepath.Join(root, "data"), 0o755); err != nil {
		return nil, err
	}
	path := filepath.Join(root, "data", "app.db")
	db, err := sql.Open("sqlite", path+"?_pragma=journal_mode(WAL)&_pragma=busy_timeout(5000)&_pragma=foreign_keys(1)")
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(4)
	s := &SQLiteStore{db: db, guest: map[string]*memSession{}}
	if err := s.migrate(); err != nil {
		return nil, err
	}
	s.PurgeGuestRows()
	return s, nil
}

func (s *SQLiteStore) migrate() error {
	_, err := s.db.Exec(`
CREATE TABLE IF NOT EXISTS sessions (
  id          TEXT PRIMARY KEY,
  owner_id    TEXT NOT NULL DEFAULT '',
  title       TEXT NOT NULL,
  turn_count  INTEGER NOT NULL DEFAULT 0,
  created_at  TEXT NOT NULL,
  last_active TEXT NOT NULL,
  pinned      INTEGER NOT NULL DEFAULT 0,
  archived    INTEGER NOT NULL DEFAULT 0,
  deleted_at  TEXT NOT NULL DEFAULT '',
  next_seq    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_sessions_owner ON sessions(owner_id, deleted_at);

CREATE TABLE IF NOT EXISTS events (
  rowid_pk   INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL,
  seq        INTEGER NOT NULL,
  id         TEXT NOT NULL,
  type       TEXT NOT NULL,
  payload    TEXT NOT NULL,
  ts         TEXT NOT NULL,
  UNIQUE(session_id, seq)
);
CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id, seq);
`)
	return err
}

// PurgeGuestRows 删除历史上误落库的访客会话（owner_id 为空）。
func (s *SQLiteStore) PurgeGuestRows() {
	_, _ = s.db.Exec(`DELETE FROM events WHERE session_id IN (SELECT id FROM sessions WHERE owner_id = '')`)
	_, _ = s.db.Exec(`DELETE FROM sessions WHERE owner_id = ''`)
}

func newID(prefix string) string {
	buf := make([]byte, 8)
	_, _ = rand.Read(buf)
	return prefix + hex.EncodeToString(buf)
}

func now() string { return time.Now().Format(time.RFC3339) }

func (s *SQLiteStore) Create(title, ownerID string) *Session {
	t := now()
	sess := &Session{
		ID: newID("sess_"), OwnerID: ownerID, Title: title,
		CreatedAt: t, LastActive: t, Ephemeral: ownerID == "",
	}
	if ownerID == "" {
		s.mu.Lock()
		s.guest[sess.ID] = &memSession{sess: sess}
		s.mu.Unlock()
		return sess
	}
	_, _ = s.db.Exec(`INSERT INTO sessions(id, owner_id, title, created_at, last_active)
		VALUES(?,?,?,?,?)`, sess.ID, ownerID, title, t, t)
	return sess
}

func (s *SQLiteStore) Append(sessionID, typ string, payload any) (Event, error) {
	s.mu.Lock()
	if mem, ok := s.guest[sessionID]; ok {
		defer s.mu.Unlock()
		raw, _ := json.Marshal(payload)
		mem.next++
		ev := Event{Seq: mem.next, ID: newID("ev_"), Type: typ, Payload: json.RawMessage(raw), TS: now()}
		mem.events = append(mem.events, ev)
		mem.sess.LastActive = ev.TS
		if typ == "assistant" {
			mem.sess.TurnCount++
		}
		return ev, nil
	}
	s.mu.Unlock()

	raw, _ := json.Marshal(payload)
	var seq int64
	err := s.db.QueryRow(`SELECT next_seq FROM sessions WHERE id = ?`, sessionID).Scan(&seq)
	if err == sql.ErrNoRows {
		return Event{}, os.ErrNotExist
	}
	if err != nil {
		return Event{}, err
	}
	seq++
	ev := Event{Seq: seq, ID: newID("ev_"), Type: typ, Payload: json.RawMessage(raw), TS: now()}

	tx, err := s.db.Begin()
	if err != nil {
		return Event{}, err
	}
	defer func() { _ = tx.Rollback() }()

	if _, err := tx.Exec(`INSERT INTO events(session_id, seq, id, type, payload, ts)
		VALUES(?,?,?,?,?,?)`, sessionID, ev.Seq, ev.ID, ev.Type, string(raw), ev.TS); err != nil {
		return Event{}, err
	}
	if typ == "assistant" {
		_, err = tx.Exec(`UPDATE sessions SET next_seq = ?, last_active = ?, turn_count = turn_count + 1
			WHERE id = ?`, seq, ev.TS, sessionID)
	} else {
		_, err = tx.Exec(`UPDATE sessions SET next_seq = ?, last_active = ? WHERE id = ?`,
			seq, ev.TS, sessionID)
	}
	if err != nil {
		return Event{}, err
	}
	if err := tx.Commit(); err != nil {
		return Event{}, err
	}
	return ev, nil
}

func (s *SQLiteStore) Events(sessionID string, since int64) ([]Event, error) {
	s.mu.Lock()
	if mem, ok := s.guest[sessionID]; ok {
		out := make([]Event, 0, len(mem.events))
		for _, ev := range mem.events {
			if ev.Seq > since {
				out = append(out, ev)
			}
		}
		s.mu.Unlock()
		return out, nil
	}
	s.mu.Unlock()

	rows, err := s.db.Query(`SELECT seq, id, type, payload, ts FROM events
		WHERE session_id = ? AND seq > ? ORDER BY seq`, sessionID, since)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	out := make([]Event, 0, 32)
	for rows.Next() {
		var ev Event
		var payload string
		if err := rows.Scan(&ev.Seq, &ev.ID, &ev.Type, &payload, &ev.TS); err != nil {
			return nil, err
		}
		ev.Payload = json.RawMessage(payload)
		out = append(out, ev)
	}
	return out, rows.Err()
}

func (s *SQLiteStore) scanSession(row interface{ Scan(...any) error }) *Session {
	var (
		sess                    Session
		pinned, archived        int
		deletedAt, lastActive   string
		createdAt, title, owner string
		id                      string
		turnCount               int
	)
	if err := row.Scan(&id, &owner, &title, &turnCount, &createdAt, &lastActive,
		&pinned, &archived, &deletedAt); err != nil {
		return nil
	}
	sess = Session{
		ID: id, OwnerID: owner, Title: title, TurnCount: turnCount,
		CreatedAt: createdAt, LastActive: lastActive,
		Pinned: pinned == 1, Archived: archived == 1, DeletedAt: deletedAt,
		Ephemeral: owner == "",
	}
	return &sess
}

const sessionCols = `id, owner_id, title, turn_count, created_at, last_active, pinned, archived, deleted_at`

func (s *SQLiteStore) Get(id string) *Session {
	s.mu.Lock()
	if mem, ok := s.guest[id]; ok {
		copied := *mem.sess
		s.mu.Unlock()
		return &copied
	}
	s.mu.Unlock()

	row := s.db.QueryRow(`SELECT `+sessionCols+` FROM sessions WHERE id = ?`, id)
	return s.scanSession(row)
}

func (s *SQLiteStore) List(ownerID string) []*Session {
	return s.list(`SELECT `+sessionCols+` FROM sessions WHERE owner_id = ? AND deleted_at = ''`, ownerID)
}

func (s *SQLiteStore) ListTrash(ownerID string) []*Session {
	return s.list(`SELECT `+sessionCols+` FROM sessions WHERE owner_id = ? AND deleted_at <> ''
		ORDER BY deleted_at DESC`, ownerID)
}

func (s *SQLiteStore) list(query, ownerID string) []*Session {
	rows, err := s.db.Query(query, ownerID)
	if err != nil {
		return nil
	}
	defer rows.Close()
	out := make([]*Session, 0, 16)
	for rows.Next() {
		if sess := s.scanSession(rows); sess != nil {
			out = append(out, sess)
		}
	}
	sort.SliceStable(out, func(i, j int) bool {
		if out[i].Pinned != out[j].Pinned {
			return out[i].Pinned
		}
		return out[i].LastActive > out[j].LastActive
	})
	return out
}

func (s *SQLiteStore) Update(id string, title *string, pinned, archived *bool) bool {
	res, err := s.db.Exec(`UPDATE sessions SET
		title = COALESCE(NULLIF(?, ''), title),
		pinned = CASE WHEN ? IS NULL THEN pinned ELSE ? END,
		archived = CASE WHEN ? IS NULL THEN archived ELSE ? END
		WHERE id = ?`,
		derefStr(title), boolPtrInt(pinned), boolPtrInt(pinned),
		boolPtrInt(archived), boolPtrInt(archived), id)
	if err != nil {
		return false
	}
	n, _ := res.RowsAffected()
	return n > 0
}

func (s *SQLiteStore) Rename(id, title string) bool { return s.Update(id, &title, nil, nil) }

func (s *SQLiteStore) SetFlags(id string, pinned, archived *bool) bool {
	return s.Update(id, nil, pinned, archived)
}

func (s *SQLiteStore) Delete(id string) bool {
	_, err := s.db.Exec(`UPDATE sessions SET deleted_at = ?, pinned = 0, archived = 0 WHERE id = ?`, now(), id)
	return err == nil
}

func (s *SQLiteStore) Restore(id string) bool {
	_, err := s.db.Exec(`UPDATE sessions SET deleted_at = '' WHERE id = ?`, id)
	return err == nil
}

func (s *SQLiteStore) Purge(id string) bool {
	tx, err := s.db.Begin()
	if err != nil {
		return false
	}
	defer func() { _ = tx.Rollback() }()
	if _, err := tx.Exec(`DELETE FROM events WHERE session_id = ?`, id); err != nil {
		return false
	}
	res, err := tx.Exec(`DELETE FROM sessions WHERE id = ?`, id)
	if err != nil {
		return false
	}
	n, _ := res.RowsAffected()
	if err := tx.Commit(); err != nil {
		return false
	}
	return n > 0
}

func (s *SQLiteStore) PurgeExpired(retainDays int) int {
	if retainDays <= 0 {
		return 0
	}
	cutoff := time.Now().Add(-time.Duration(retainDays) * 24 * time.Hour).Format(time.RFC3339)
	rows, err := s.db.Query(`SELECT id FROM sessions WHERE deleted_at <> '' AND deleted_at < ?`, cutoff)
	if err != nil {
		return 0
	}
	var ids []string
	for rows.Next() {
		var id string
		if rows.Scan(&id) == nil {
			ids = append(ids, id)
		}
	}
	rows.Close()
	for _, id := range ids {
		s.Purge(id)
	}
	return len(ids)
}

func (s *SQLiteStore) CanAccess(id, ownerID string) bool {
	sess := s.Get(id)
	if sess == nil {
		return false
	}
	return sess.OwnerID == ownerID
}

func derefStr(p *string) string {
	if p == nil {
		return ""
	}
	return *p
}

func boolPtrInt(p *bool) any {
	if p == nil {
		return nil
	}
	if *p {
		return 1
	}
	return 0
}

// ImportLegacy 把旧的 data/sessions 目录导入 SQLite（仅首次迁移用）。
func (s *SQLiteStore) ImportLegacy(root string) (int, error) {
	dir := filepath.Join(root, "data", "sessions")
	entries, err := os.ReadDir(dir)
	if err != nil {
		return 0, nil // 没有旧数据
	}
	imported := 0
	for _, e := range entries {
		if !e.IsDir() {
			continue
		}
		id := e.Name()
		if s.Get(id) != nil {
			continue // 已导入
		}
		meta := readMeta(dir, id)
		events, _ := readEvents(filepath.Join(dir, id, "events.jsonl"))
		if len(events) == 0 {
			continue
		}
		title := id
		owner := ""
		pinned, archived, deletedAt := 0, 0, ""
		if meta != nil {
			if meta.OwnerID == "" {
				continue // 访客会话不导入：匿名数据不落盘
			}
			title, owner = meta.Title, meta.OwnerID
			deletedAt = meta.DeletedAt
			if meta.Pinned {
				pinned = 1
			}
			if meta.Archived {
				archived = 1
			}
		}
		if _, err := s.db.Exec(`INSERT OR IGNORE INTO sessions
			(id, owner_id, title, created_at, last_active, pinned, archived, deleted_at)
			VALUES(?,?,?,?,?,?,?,?)`,
			id, owner, title, events[0].TS, events[len(events)-1].TS, pinned, archived, deletedAt); err != nil {
			continue
		}
		turns := 0
		for _, ev := range events {
			if _, err := s.db.Exec(`INSERT OR IGNORE INTO events(session_id, seq, id, type, payload, ts)
				VALUES(?,?,?,?,?,?)`, id, ev.Seq, ev.ID, ev.Type, string(ev.Payload), ev.TS); err != nil {
				continue
			}
			if ev.Type == "assistant" {
				turns++
			}
		}
		_, _ = s.db.Exec(`UPDATE sessions SET next_seq = ?, turn_count = ? WHERE id = ?`,
			events[len(events)-1].Seq, turns, id)
		imported++
	}
	return imported, nil
}

var _ SessionStore = (*SQLiteStore)(nil)

func init() { _ = fmt.Sprintf }
