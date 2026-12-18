// 运行指标：调用次数、延迟、概率分桶。不保存任何输入字段。
package main

import (
	"sync"
	"time"
)

type usageCounter struct {
	mu        sync.Mutex
	startedAt time.Time
	total     int
	failed    int
	latencyMs []int64
	buckets   map[string]int
	lastCall  time.Time
}

func newUsageCounter() *usageCounter {
	return &usageCounter{
		startedAt: time.Now(),
		buckets:   map[string]int{"low": 0, "mid": 0, "high": 0},
	}
}

func (u *usageCounter) Record(latency time.Duration, prob float64, ok bool) {
	u.mu.Lock()
	defer u.mu.Unlock()
	u.total++
	u.lastCall = time.Now()
	if !ok {
		u.failed++
		return
	}
	u.latencyMs = append(u.latencyMs, latency.Milliseconds())
	switch {
	case prob < 0.1225:
		u.buckets["low"]++
	case prob < 0.245:
		u.buckets["mid"]++
	default:
		u.buckets["high"]++
	}
}

func (u *usageCounter) Snapshot() map[string]any {
	u.mu.Lock()
	defer u.mu.Unlock()

	var avg, p95 int64
	if n := len(u.latencyMs); n > 0 {
		var sum int64
		for _, v := range u.latencyMs {
			sum += v
		}
		avg = sum / int64(n)
		sorted := make([]int64, n)
		copy(sorted, u.latencyMs)
		for i := 1; i < len(sorted); i++ {
			for j := i; j > 0 && sorted[j] < sorted[j-1]; j-- {
				sorted[j], sorted[j-1] = sorted[j-1], sorted[j]
			}
		}
		idx := int(float64(n)*0.95) - 1
		if idx < 0 {
			idx = 0
		}
		p95 = sorted[idx]
	}

	last := ""
	if !u.lastCall.IsZero() {
		last = u.lastCall.Format("2006-01-02 15:04:05")
	}
	return map[string]any{
		"total":          u.total,
		"failed":         u.failed,
		"avg_latency_ms": avg,
		"p95_latency_ms": p95,
		"buckets":        u.buckets,
		"last_call":      last,
		"uptime_seconds": int(time.Since(u.startedAt).Seconds()),
	}
}
