# 数据目录

```
data/
  raw/            原始数据（不入库，需自行获取）
    gps/          SNOMED CT GPS 发布包
    guidelines/   指南 PDF
  processed/      处理后产物（部分随仓库，部分需生成）
  app.db          SQLite 数据库（运行时生成）
  sessions/       旧版 JSONL 会话（已迁移，可删）
```

生成顺序：

```powershell
python src/build_kg.py          # 图谱
python src/build_bm25.py        # 文献索引
python src/build_snomed_from_gps.py
python src/fetch_icd11_local.py
python src/build_guideline_index.py
```

校验：`python src/check_data.py`
