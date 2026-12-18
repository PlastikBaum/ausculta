// 运行统计：脱敏对象分布与模型 token 用量（按模型、按天分桶）。
package main

import (
	"encoding/json"
	"sync"
	"time"
)

type dayUsage struct {
	Calls  int `json:"calls"`
	Tokens int `json:"tokens"`
}

type modelUsage struct {
	Calls      int
	Prompt     int
	Completion int
	Days       map[string]*dayUsage // YYYY-MM-DD -> usage
}

type runStats struct {
	mu sync.Mutex

	deidCount map[string]int // 脱敏类型 -> 次数
	deidCalls int
	asks      int

	models   map[string]*modelUsage
	lastCall time.Time
}

func newRunStats() *runStats {
	return &runStats{deidCount: map[string]int{}, models: map[string]*modelUsage{}}
}

func (s *runStats) recordDeid(types []string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.asks++
	if len(types) > 0 {
		s.deidCalls++
		for _, t := range types {
			s.deidCount[t]++
		}
	}
}

// recordUsage 从引擎返回的 meta 里取 model_version 与 usage，按天累加。
func (s *runStats) recordUsage(raw []byte) {
	var payload struct {
		Meta struct {
			ModelVersion string `json:"model_version"`
			Usage        *struct {
				PromptTokens     int `json:"prompt_tokens"`
				CompletionTokens int `json:"completion_tokens"`
				TotalTokens      int `json:"total_tokens"`
			} `json:"usage"`
		} `json:"meta"`
	}
	if json.Unmarshal(raw, &payload) != nil || payload.Meta.Usage == nil {
		return
	}
	model := payload.Meta.ModelVersion
	if model == "" {
		model = "unknown"
	}
	total := payload.Meta.Usage.TotalTokens
	if total == 0 {
		total = payload.Meta.Usage.PromptTokens + payload.Meta.Usage.CompletionTokens
	}

	s.mu.Lock()
	defer s.mu.Unlock()
	bucket, ok := s.models[model]
	if !ok {
		bucket = &modelUsage{Days: map[string]*dayUsage{}}
		s.models[model] = bucket
	}
	bucket.Calls++
	bucket.Prompt += payload.Meta.Usage.PromptTokens
	bucket.Completion += payload.Meta.Usage.CompletionTokens

	today := time.Now().Format("2006-01-02")
	day, ok := bucket.Days[today]
	if !ok {
		day = &dayUsage{}
		bucket.Days[today] = day
	}
	day.Calls++
	day.Tokens += total
	s.lastCall = time.Now()
}

func (s *runStats) deidSnapshot() map[string]any {
	s.mu.Lock()
	defer s.mu.Unlock()
	return map[string]any{
		"types":      s.deidCount,
		"deid_calls": s.deidCalls,
		"asks":       s.asks,
	}
}

// usageSnapshot 返回按模型分组的近 30 天序列。
func (s *runStats) usageSnapshot() map[string]any {
	s.mu.Lock()
	defer s.mu.Unlock()

	dates := make([]string, 0, 30)
	for i := 29; i >= 0; i-- {
		dates = append(dates, time.Now().AddDate(0, 0, -i).Format("2006-01-02"))
	}

	out := make([]map[string]any, 0, len(s.models))
	for name, bucket := range s.models {
		calls := make([]int, len(dates))
		tokens := make([]int, len(dates))
		for i, d := range dates {
			if day, ok := bucket.Days[d]; ok {
				calls[i] = day.Calls
				tokens[i] = day.Tokens
			}
		}
		out = append(out, map[string]any{
			"model":        name,
			"calls":        bucket.Calls,
			"tokens":       bucket.Prompt + bucket.Completion,
			"prompt":       bucket.Prompt,
			"completion":   bucket.Completion,
			"dates":        dates,
			"calls_series": calls,
			"token_series": tokens,
		})
	}

	last := ""
	if !s.lastCall.IsZero() {
		last = s.lastCall.Format("2006-01-02 15:04:05")
	}
	return map[string]any{"models": out, "last_call": last}
}
