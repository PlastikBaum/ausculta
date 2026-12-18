# Ausculta · 心血管临床决策辅助问答系统

> 医学大数据分析 · 实验二（课程项目，第 21 组）

Ausculta 是一个面向医生的**证据型问答系统**：回答不是凭模型记忆生成，而是先在本地语料里检索（NICE 结构化推荐条款、中英文指南片段、PubMed 摘要、心血管知识图谱），再让模型在有引用约束下归纳，最后逐句核对引用与数值。

## 功能

- **证据化问答**：三路召回（推荐条款 / 中文指南 / 英文指南与文献）+ LLM 重排；答案固定四节（结论 / 依据 / 不确定 / 需结合临床判断）
- **指南原文要点**：命中的 NICE 推荐条款原文照录在答案最前，不经模型改写；中外指南冲突时并列呈现
- **引用与数值校验**：每个论断带 `[n]`；数字必须能在被引证据中找到；无依据句子经二次核查删除
- **域外拒答**：不属于已收录 7 个主题的问题，明确声明范围并用通用医学常识作答（不挂引用）
- **知识图谱**：2337 节点 / 3204 边，图谱路径与 ICD-10/ICD-11/SNOMED 编码映射
- **会话系统**：SQLite 存储（`SessionStore` 接口可换 MySQL）、置顶/归档/回收站/搜索/排序、标题自动生成、每 6 轮摘要、增量事件拉取
- **账号与安全**：PBKDF2 密码、令牌哈希存储、设备列表、每账号最多 10 个令牌、限流（10 次/分钟 + 全局并发 2）、脱敏确认闸门
- **分享与导出**：7 天有效分享链接（可撤销、统计访问）、只读分享页、打印视图与 PDF 导出
- **管理后台**：7 天趋势、审计记录、脱敏统计
- **运行自愈**：`scripts/doctor.ps1` + 计划任务每 5 分钟检查并重启服务
- **同问题缓存**：按内容指纹失效

## 技术栈

| 层 | 选型 |
|---|---|
| 前端 | React 19 + Vite |
| 网关 | Go 1.27 + Gin（无状态，按请求拉起引擎） |
| 引擎 | Python（检索 / 重排 / 生成 / 校验） |
| 存储 | SQLite（WAL） |
| 模型 | DeepSeek API（`deepseek-flash` / `deepseek-v4-pro`） |

## 快速开始

```powershell
# 1. 依赖与数据自检
pip install -r requirements.txt
python src/check_data.py

# 2. 构建
cd src/web/client && npm install && npm run build && cd ../../..
cd src/web/server && go build -o clinicalqa.exe . && cd ../../..

# 3. 配置模型 Key（未配置则退化为抽取式回答）
$env:DEEPSEEK_API_KEY = "sk-..."

# 4. 启动
.\scripts\launch.ps1        # 自检 → 启动服务 → 打开浏览器
```

默认地址 `http://localhost:8090`；默认账号 `admin / Admin@1234`、`doctor01 / Doctor@1234`。

## 数据

原始数据与受限语料**不随仓库分发**，详见 `docs/数据许可.md`。需要自备的有：CMeIE 三元组、PubMed 摘要、SNOMED CT GPS、指南原文 PDF。公开可再分发的部分：NICE 推荐条款（OGL，需署名）、CC-BY 指南解读。

## 评测与门禁

```powershell
python tests\eval_quality_v2.py --gate          # 60 题评测 + 门禁
powershell -File scripts\test_all.ps1           # 全部测试（含门禁）
```

阈值在 `tests/gate_thresholds.json`（作答率 0.85 / 引用覆盖 0.35 / 剂量数值可核 0.80 / 通用作答 0.80）。

## 目录

```
data/        原始与处理后语料、SQLite 库
docs/        需求与实现文档、数据许可、方向指导
reports/     评测结果（JSON）与图件（figures/）
scripts/     启动、自检、测试、出图脚本
src/         引擎、网关、前端源码
tests/       接口 / 界面 / 访客 / 引擎单测 / 评测
```

## 许可与声明

- 代码仅用于课程学习与研究，不等同于医疗器械软件。
- 系统输出为**证据整理**，不构成诊疗意见；临床决策由医生结合患者情况作出。
- 引用数据须遵守各自许可（见 `docs/数据许可.md`），本项目不随库分发受限数据。
