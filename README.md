# EvidenceBase · AI 工程资料问答与检索评估

把学习笔记、官方文档和项目 README 放进个人知识库。提问后可以查看模型读到了哪些段落、实际引用了哪些段落，以及检索策略变化如何影响结果。适合单人在本机使用，向量化、重排和生成依赖远程模型。

[新手第一课与接手指南](docs/MENTOR.md) · [使用与排障](docs/RUNBOOK.md) · [演示、面试与验收](docs/HANDOVER.md) · [逐阶段实验记录](docs/DELIVERY.md) · [历史命令](docs/CLI_REFERENCE.md)

## 在 Windows 上启动

安装 Git 与 Docker Desktop，启动 Linux 引擎。在 PowerShell 中进入仓库根目录。首次克隆可用 `git clone https://github.com/zhoufanbeibei/evidencebase.git`，然后执行 `cd evidencebase`。

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
# 在 .env 或当前进程中设置 DASHSCOPE_API_KEY，已有密钥无需重复填写
docker compose up -d --build --wait api ui
docker compose ps
```

打开[工作台](http://127.0.0.1:8502)。想先了解效果，可直接进「实验对照」浏览历史结果。想问自己的资料，先在「资料管理」导入一份可发给模型的笔记，再到「知识问答」选择「个人资料库」。导入与提问可能计费。实验库需[单独建库](docs/RUNBOOK.md)，已有库无需重复初始化。

## 一次问答经过哪些模块

```mermaid
flowchart TD
    A[公开清单或个人上传] --> B[解析与切分 · 来源和版本]
    B --> C[Milvus Lite 向量]
    B --> D[文本块与 BM25]
    B --> E[SQLite 关系图]
    Q[问题] --> R[策略选择 · 改写或拆分]
    R --> C
    R --> D
    R --> E
    C --> F[按策略合并 · RRF 或图谱增强]
    D --> F
    E --> F
    F --> G[可选重排 · 上下文预算]
    G --> H[生成与引用解析]
    H --> I[工作台 · 请求记录]
```

Compose 中 FastAPI 独占实验向量库，Streamlit 独立维护个人库。图中展示可选分支，Dense 可直接选块。Neo4j、LightRAG 另有独立实验。查看 [API](http://127.0.0.1:8001/docs) 或[实现边界](docs/HANDOVER.md)。

## 如何判断优化有效

| 数据与对照 | 观察结果 | 解读 |
|---|---|---|
| [原始 30 题复跑](experiments/release/phase334.json) · Dense → Hybrid | 来源 Hit@5 从 29/30 到 30/30 | Hybrid 仍有一题只找齐部分来源 |
| [工程开发集](experiments/ranking/engineering_v2.json) · 原问重排 → [拆分重排](experiments/ranking/phase31_decompose.json) | 来源 Recall@5 从 80.36% 到 89.29% | 140 道正例，多来源题受益，MRR 略降 |
| 拆分重排 → [Adaptive](experiments/ranking/phase31_adaptive.json) | 重排调用 140 → 44，重排 Token 降低 68.31% | 来源 Recall@5 持平，MRR 从 0.8788 降到 0.8400 |

Hit 只需命中一个标注来源，Recall 对每题计算找回的来源占比再取均值。两者都不能代表答案准确率。上表为审核前的历史实验。

**[审核后评估与复现](docs/REVIEWED.md)** · 在 35 道保留正例上，原问重排到拆分重排，来源 Recall@5 从 85.71% 提升到 92.86%。Adaptive 保持该召回率，重排 Token 相对拆分全量重排减少 68.20%，MRR 从 0.9143 降至 0.8833。另测 5 道拒答题。

**[Phase 34 证据诊断](docs/PHASE34.md)** · 同一批 35 道回归正例中，Adaptive 找齐了 31 题的文档、24 题的标注块。打开实验对照中的「精确证据块对照」查看分策略指标和缺失块。

**[Phase 35 证据扩展消融与盲测](docs/PHASE35.md)** · 勾选压缩后可比较相邻块和父块扩展。25 道新单来源题中，父块加预算分配的短语可见数从 23 降至 19，故默认关闭扩展。

## 离线复核

在 Python 3.11 环境、仓库根目录运行，无需密钥或已有向量库。

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q
python scripts/check_release.py
```

检查已保存的 1520 组历史和 1414 组新增问题与策略结果、发布复跑排名、来源隔离、重排用量、引用范围和交付链接。CI 使用同一入口。在线复测见[交付记录](docs/DELIVERY.md)。
