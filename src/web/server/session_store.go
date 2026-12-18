// 会话存储接口：业务只依赖这组方法，底层可换 SQLite / MySQL。
// 当前实现见 store_sqlite.go（SQLite）；换成 MySQL 只需再写一个实现。
package main

// SessionStore 是会话与事件的持久化边界。
type SessionStore interface {
	// Create 新建会话；ownerID 为空表示访客会话。
	Create(title, ownerID string) *Session

	// Append 追加一条事件，seq 在会话内单调递增。
	Append(sessionID, typ string, payload any) (Event, error)

	// Events 返回 since 之后的事件；调用方用首条 seq 判断是否断档。
	Events(sessionID string, since int64) ([]Event, error)

	// Get 取会话元信息；不存在返回 nil。
	Get(id string) *Session

	// List 列出某用户名下的会话（不含回收站）。
	List(ownerID string) []*Session

	// ListTrash 列出回收站中的会话。
	ListTrash(ownerID string) []*Session

	// Update 更新标题、置顶、归档；指针为 nil 表示不改。
	Update(id string, title *string, pinned, archived *bool) bool

	// Rename 只改标题。
	Rename(id, title string) bool

	// SetFlags 只改置顶/归档。
	SetFlags(id string, pinned, archived *bool) bool

	// Delete 软删除（进回收站）。
	Delete(id string) bool

	// Restore 从回收站恢复。
	Restore(id string) bool

	// Purge 彻底删除，不可恢复。
	Purge(id string) bool

	// PurgeExpired 清理超过 retainDays 天的回收站条目，返回清理数量。
	PurgeExpired(retainDays int) int

	// CanAccess 判断 ownerID 能否访问该会话（访客仅限访客会话）。
	CanAccess(id, ownerID string) bool
}
