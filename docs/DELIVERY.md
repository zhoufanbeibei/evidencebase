# EvidenceBase 交付与验收

依据 [项目说明](PROJECT_BRIEF.md)、[评估计划](EVALUATION_PLAN.md)。1abfbcd 仅通过核心研发验收。目标是本人能用真实学习资料提问、解释、优化、评估并复现，复杂 Agent 单独立项。

| 阶段 | 退出条件 |
|---|---|
| 28 | 干净克隆恢复校验原文、建库、真实问答，验证本地及容器启动，移除机器路径及固定密码 |
| 29 | 多源格式与页码可追溯，隔离个人资料，目标约 200 文档 |
| 30 | 保留原 30 题，扩展独立开发/测试集，覆盖多跳、版本、拒答等，补排序、成本、人工审核及 Ragas 对照 |
| 31 | 自动路由、过滤、拆分及上下文优化，同题验证质量与代价 |
| 32 | 删除、更新后所有启用后端不可命中旧数据，异常可恢复，记录成本与耗时 |
| 33 | 问答、资料管理、调试、图谱、实验和监控可演示，完成复现、面试及发布材料 |

每阶段验证后做一次聚焦提交，推送 GitHub、核对 SHA 和 CI。明确待验项，禁止以离线测试替代在线验收。历史 12 份资料、177 块、30 题（24 单跳、5 对比、1 多跳）。旧 Recall@5 实为来源 Hit@5，29/30 到 30/30。LightRAG 缓存、生成流程和批次差异限制横向比较。

## 28–29 复现记录

隔离导出目录通过原文校验、sync 和真实 Hybrid 问答，使用已安装的 Conda 环境。Compose API 和 UI 镜像构建及健康探测通过。旧 Neo4j 容器沿用原端口绑定，新建容器才采用回环地址。不要向公网开放。

运行以下命令生成独立的本地扩展语料。下载固定版本 All-in-RAG、FastAPI 与 Pydantic 的源码压缩包，读取筛选后的 Markdown，按文件哈希去重。本次 207 篇、2801 块。原始语料遵循各上游许可，个人资料勿放入 Git。

```powershell
python scripts/expand_data.py
python -m evidencebase ingest --manifest data/manifests/engineering.jsonl --output data/chunks/engineering.jsonl
```

ingest 和 sync 支持有文本层的 PDF（逐页）、DOCX 段落及表格、HTML、Python 顶层定义和 UTF-8 文本。空白或扫描 PDF 页需预处理。未实现图片语义识别。扩展库向量化需单独运行 sync，使用独立的 state、chunks 和 uri，按模型计费。

## 30 来源级评估

experiments/ranking/regression.json 使用原始 30 题、Top-5、RRF 60。读取 dense/hybrid.source_metrics。按块排名，重复来源只奖励首次，Precision 分母固定为 K，Recall 分母为标注来源数，nDCG 按二元相关性计算。空标注跳过，拒答需单独评估。旧顶层 recall_at_k 仅兼容历史。延迟为分阶段耗时，不含批量嵌入。Hybrid Hit 30/30、完整覆盖 29/30，q030 未找齐来源。独立人工题集与 Ragas 仍待验。

## 31 复合问题与来源范围

ask --strategy hybrid --rewrite auto --document-id rag-intro 限制词法和向量候选，API 同名字段 document_id。auto 依据问号、分号、换行保留原问题并追加至多两个子问题，单问题原样保留。仅实现规则拆分，未自动切换检索后端。真实回归见 experiments/ranking/auto.json。

## 32 同步安全

全量导入成功才替换 JSONL。sync 先嵌入、写入，再删失效 ID。build-graph 按完整 chunks 快照刷新 SQLite 并清理移除文档与抽取缓存，空快照会清空图，请勿传部分文件。sync 后需手动刷新图，外部 Neo4j 和 LightRAG 暂未联动。跨库写入仍非原子操作。

## 33 演示与交接

1. 在 README 的基础库执行首次运行，在 UI 打开资料浏览，展开 rag-intro 的文本块。切换到 data/chunks/engineering.jsonl 可离线查看扩展库和 BM25 排序。切回基础库后使用问答，勿混用不同库的向量和块。
2. 选择关键词调试，搜索 chunk_overlap。再用知识问答比较 Hybrid 和 Dense 的证据，区分候选块与答案实际引用。
3. 图谱探索选择已建 SQLite 的实体，检查方向、关系与证据。实验对照比较历史 30 题，最后打开请求监控查看耗时。请求日志保存原问题，避免录入敏感资料。
4. 面试案例：q003 通过 BM25 补回目标文档，q030 命中部分来源。auto 平均 1.4 条查询，Hybrid MRR 从 0.9833 降为 0.9500，保持 original 默认。不可将此小样本外推为整体准确率。

未结项。仍需独立评估题与人工核验、语义路由、成本与缓存实验、外部图谱同步、可写资料管理和发布验收。

## 扩展库回归

```powershell
python -m evidencebase sync --manifest data/manifests/engineering.jsonl --chunks data/chunks/engineering.jsonl --uri data/engineering.db --state data/index/engineering.json
python -m evidencebase evaluate-retrieval --with-rerank --questions data/eval/questions.jsonl --chunks data/chunks/engineering.jsonl --uri data/engineering.db --output experiments/ranking/outputs/local.json
```

界面同时设置 data/engineering.db 和 data/chunks/engineering.jsonl，选择 Hybrid。试问 How do FastAPI background tasks work? 扩展库未构建匹配图谱，请勿混用基础图。

固定原题和 800/120 切分，扩展到 207 份文档、2801 块。Hybrid Hit@5 保持 30/30，MRR 从 0.9833 降到 0.8611。候选 10 重排后 MRR 回升至 0.9000，q025 被漏掉，Hit@5 降至 29/30，重排阶段均耗时 442.92 ms（含候选构建）。原题仅标注初始教程，新增相关文档也可能被计为不相关，需补全标注再作决策。

## 30 第一轮开发集基线

保留 questions.jsonl 原 30 题。新增 [开发集](../data/eval/engineering_dev.jsonl) 160 题和测试集 40 题，各有 20 / 5 道无答案题。模型根据工程库文本起草正例，另编写私有运行状态等负例。两组标注文档 ID 互斥，共用检索库。已检查题目重复、来源、证据块及答案短语原文匹配。仍需人工核对语义、其他有效来源和问题自然度。multi_hop 包含并列双问题，不能据此宣称具备多步推理能力。测试集只检查标注，冻结至选型完成。

沿用上节的 207 文档索引，在项目根目录运行。后两条会调用千问，另存复测结果。

```powershell
python -m pytest -q
python -m evidencebase evaluate-retrieval --questions data/eval/engineering_dev.jsonl --chunks data/chunks/engineering.jsonl --uri data/engineering.db --output experiments/ranking/outputs/dev_local.json
python -m evidencebase evaluate-answers --questions data/eval/refusal_probe.jsonl --chunks data/chunks/engineering.jsonl --uri data/engineering.db --strategy hybrid --output experiments/answer_eval/outputs/probe_local.json
```

[检索报告](../experiments/ranking/engineering_dev.json) 排除无答案题后计 140 题。Top-5 以文档为单位，任一来源命中看 source_metrics.hit_at_k，平均来源召回看 source_metrics.recall_at_k。外层 recall_at_k 沿用旧命名，表示任一命中。

| 方法 | 任一命中 | 平均来源召回 | 全部命中 | MRR | nDCG@5 | multi_hop 全部命中 |
|---|---:|---:|---:|---:|---:|---:|
| Dense | 130/140 | 79.64% | 93/140 | 0.7968 | 0.7441 | 6/32 |
| Hybrid | 125/140 | 75.36% | 86/140 | 0.7551 | 0.6987 | 4/32 |

[Hybrid 拒答抽查](../experiments/answer_eval/refusal_probe.json) 取开发集全部负例及每类首道正例。前 120 字规则在 20/20 道负例和 1/6 道正例中检出拒答措辞。初版只识别 11/20，补充“没有足够的证据”等表达后对原回答重算，存在在样本上调规则的偏差。需人工判断部分拒答和编造，不能当作准确率。正例答案短语覆盖均值 66.67%。检查 eng083 可看到 Hybrid 仅召回两个标注来源中的一个，排名第五，回答表示证据不足。

下一步先审核双来源漏召回、补充同义答案及有效来源，再记录调用成本、做 Ragas 对照并冻结评估版本。更改标注后重跑相同基线。当前保留默认策略。

## 30 第二轮：重排、失败定位与 Ragas 抽查

沿用 800/120 切分、原始问题、RRF K=60。与上轮相比，两份输入文件哈希相同，140 题的 Dense、Hybrid 前五个块及顺序逐题一致。测试集未运行。

[检索结果](../experiments/ranking/engineering_rerank.json) 和 [固定候选分析](../experiments/ranking/rerank_audit.json) 如下。原 Hybrid 每路只取 5 条，评估重排贡献应使用后两行，它们共用每路取 10 条再融合得到的同一候选池。

| Top-5 | Hit | 平均来源召回 | 全部来源命中 | MRR | nDCG |
|---|---:|---:|---:|---:|---:|
| Dense | 130/140 | 79.64% | 93/140 | 0.7968 | 0.7441 |
| 原 Hybrid | 125/140 | 75.36% | 86/140 | 0.7551 | 0.6987 |
| 融合候选前五 | 125/140 | 75.36% | 86/140 | 0.7494 | 0.6944 |
| qwen3-rerank | 130/140 | 79.64% | 93/140 | 0.8717 | 0.7888 |

10 题覆盖来源数增加，130 题持平。重排后仍有 47 题共缺 54 个标注来源，全部在候选池外。multi_hop 找齐 6/32。不同来源可支持同一答案，按文档 ID 计算的遗漏不等于无法作答。暂不更改默认策略。

140 题共享 text-embedding-v4 批量向量化，耗时 3231 ms、6772 Token。重排 API 返回 453017 Token，逐题见 rerank_tokens。按[百炼中国内地标准价](https://help.aliyun.com/zh/model-studio/model-pricing)两者各 0.5 元/百万 Token 估算，合计 0.229895 元，均摊每题 3284.21 Token、0.001642 元。未计免费额度、生成和评审，缺失用量记 null。重排含候选构建的 p50/p95 为 416.5/464.6 ms，不含向量化。原 Hybrid 的计时仅含额外关键词检索与融合，不能直接相减。

[评审结果](../experiments/answer_eval/ragas_probe.json) 使用已保存的 Hybrid 六道正例回答及当时召回块的正文。Ragas 0.4.4 + qwen4-35b-a3b 给出上下文相关性 0.8333、忠实度 0.8930，短语覆盖 0.6667。忠实度衡量回答能否得到上下文支持，部分拒答也可能得高分。样本很小，同系列模型评审有偏差，不外推到全库。

### 待人工确认的标注问题

- eng083 需限定 JSON Lines，泛称流式数据存在多种内容类型。第一子问缺少 openapi_tags 证据，应按子问判定拒答。
- eng093 的 fastapi-9648b44b90cf5c40-0010 同样给出 [tool.fastapi] 下的入口配置。应把它列作第一子问的替代来源，直接追加到必需来源会错误提高难度。这道题是并列双问，需复核 comparison 标签。
- eng107 原文含 cookies、headers 和 status code，回答也提到了三项，英文短语 extract the cookies 没有匹配到中文回答，规则给了零分。需分事实补充同义表达。
- eng035、eng051、eng139、eng163 的证据短语经抽查能在对应原文找到，仍待独立人工审核。正式冻结前先审核再重跑，保留本轮原始报告。

### 复验

在项目根目录使用 evidencebase 环境。第一条离线重放，要求本地 chunks 文件与报告哈希一致。第二条及最后一条调用千问。Ragas 单独安装，避免修改服务依赖。

```powershell
python -m evidencebase.evaluation.rerank_audit experiments/ranking/engineering_rerank.json data/chunks/engineering.jsonl experiments/ranking/outputs/audit.json
python -m evidencebase evaluate-retrieval --with-rerank --questions data/eval/engineering_dev.jsonl --chunks data/chunks/engineering.jsonl --uri data/engineering.db --output experiments/ranking/outputs/rerank.json
$env:UV_CACHE_DIR="$PWD\data\index\uv-cache"
uv venv --python 3.11 data/index/ragas-uv
uv pip install --python data/index/ragas-uv/Scripts/python.exe ragas==0.4.4 python-dotenv
$env:RAGAS_DO_NOT_TRACK="true"
& data/index/ragas-uv/Scripts/python.exe scripts/ragas_probe.py experiments/answer_eval/refusal_probe.json data/chunks/engineering.jsonl experiments/answer_eval/outputs/ragas.json
```

如已有该隔离环境，跳过建环境和安装步骤。

## 30 第三轮：v2 候选标注与审核

[开发集 v2](../data/eval/engineering_dev_v2.jsonl) 保留 160 题及原 ID，仅修订下列三题。v1 和 40 道留出题不变，未运行留出集。v2 未经人工验收，不作正式冻结。

- eng083 限定逐行 JSON Lines，与 eng093 均归入 compound 并列双问。facts 外层逐项计分，内层任一同义短语命中即可。明确写出的 application/jsonl 保留斜杠。旧题仍沿用原短语规则。
- eng093 的 alternatives 以必需文档 ID 为键，值为替代证据块 ID 列表。检查每块包含原文锚点后，同题中该文档映射回对应来源组。主来源和替代来源同时出现也只计一次。按文档计分仍可能命中无关块。
- eng107 独立检查 cookie、响应头和状态码。answer_points 在这三题中保留为原文验证锚点。短语匹配无法判断否定、编造或语义完整性。

[检索复跑](../experiments/ranking/engineering_v2.json) 使用上一轮相同参数。140 道可回答题中，三种方法与 v1 相比均只有 eng093 的命中状态改变，属于标注修订。新旧版本之间不计算算法收益。

| Top-5 | Hit | 平均来源召回 | 全部命中 | MRR | nDCG |
|---|---:|---:|---:|---:|---:|
| Dense | 131/140 | 80.36% | 94/140 | 0.8051 | 0.7513 |
| Hybrid | 126/140 | 76.07% | 87/140 | 0.7632 | 0.7052 |
| 重排 | 131/140 | 80.36% | 94/140 | 0.8824 | 0.7975 |

[固定候选分析](../experiments/ranking/audit_v2.json) 同池前五 MRR 0.7575，重排后 0.8824。46 题仍缺 52 个标注来源，均未进入候选池。[三题 Hybrid 真实问答](../experiments/answer_eval/revised_v2.json) 中 eng083 拒答，事实命中 0/2，eng093 为 2/2，eng107 为 3/3。原回答修正引用解析后重计，支持带 chunk_id 前缀的引用，排除行内代码中的类型下标。引用 ID 合法不保证内容有依据。

### 人工审核操作

项目根目录激活 evidencebase 后运行。第一组离线，表格仅保存在本机，已有同名文件时请换文件名以保护审核记录。

```powershell
python -m pytest -q
python -m evidencebase.evaluation.rerank_audit experiments/ranking/engineering_v2.json data/chunks/engineering.jsonl experiments/ranking/outputs/check_v2.json
python scripts/review_dev.py experiments/ranking/outputs/review_copy.csv
```

Excel 打开 CSV，先检查前三题，再看候选缺失题，最后核对负例是否确实缺少证据。逐项对照问题、原文、要点及来源。把“待审”改成“通过”“修改”或“剔除”，在建议修改列填写理由、替代证据块 ID 或准确表述。建议另存为 xlsx。表格不自动修改题库。审核后逐条应用修改，校验来源隔离并重新评估，再冻结正式版本。

以下命令调用千问，结果另存。问答为重新生成，可能波动。

```powershell
python -m evidencebase evaluate-retrieval --with-rerank --questions data/eval/engineering_dev_v2.jsonl --chunks data/chunks/engineering.jsonl --uri data/engineering.db --output experiments/ranking/outputs/v2.json
python -c "import json,pathlib; p=pathlib.Path('data/eval/engineering_dev_v2.jsonl'); pathlib.Path('data/index/revised.jsonl').write_text('\n'.join(s for s in p.read_text('utf8').splitlines() if json.loads(s)['id'] in ('eng083','eng093','eng107')),encoding='utf8')"
python -m evidencebase evaluate-answers --questions data/index/revised.jsonl --chunks data/chunks/engineering.jsonl --uri data/engineering.db --strategy hybrid --output experiments/answer_eval/outputs/revised_v2.json
```

## 31 第一轮：并列子问与候选分配

CLI、API、Streamlit 源码支持 rewrite=decompose，默认 original 不变。旧 auto 保留原问题并按标点切分，再做跨查询 RRF。新策略根据标点及并列连接词生成 2–3 个去重子问，其他情况使用原问。每路 Hybrid 仍用 RRF；跨路按顺序轮流选取未出现的 chunk_id，重排使用完整原问。实际 Dense、Hybrid、Rerank 问答对拆分问题批量向量化，至多三个线程并行召回。Graph 仍串行。规则不调用改写模型，不处理依赖上一步答案的推理。本轮路由只决定是否拆分，检索后端由使用者指定。

### 同题实测

v2 候选开发集 140 道正例，未使用测试题。复用 [original](../experiments/ranking/engineering_v2.json)，新增 [auto](../experiments/ranking/phase31_auto.json) 和 [decompose](../experiments/ranking/phase31_decompose.json)。统一 800/120、RRF K=60、候选 10、qwen3-rerank 前五。输入哈希一致。双来源题包含并列问题，不能当成链式推理准确率。

| 改写 | 拆分题数 | 双来源找齐 | Hit@5 | 平均来源召回 | MRR | nDCG@5 | 向量 / 重排 Token | 重排阶段均值 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| original | 0 | 13/56 | 93.57% | 80.36% | 0.8824 | 0.7975 | 6774 / 452967 | 426.8 |
| auto | 41 | 30/56 | 95.00% | 87.14% | 0.8919 | 0.8461 | 9489 / 448526 | 441.6 |
| decompose | 46 | 36/56 | 95.00% | 89.29% | 0.8788 | 0.8525 | 6706 / 440408 | 418.7 |

沿用上节单价假设，三组检索分别约 0.230、0.229、0.224 元。耗时含候选构建，不含批量向量化和回答生成。单次实验同时改变拆分规则、融合和执行方式，无法独立归因于并发。无重排 Hybrid 的 Hit@5 从 auto 的 92.86% 降至 decompose 的 90.71%。

相对 original，25 题来源召回增加，eng073 退步。eng083 重排找齐两个标注块，实际回答仍待验证。eng043 和 eng173 属于单来源题，也触发了拆分。仍有 23 题未找齐，25 个来源未进候选，另有 eng079、eng090 各丢失一个已进池来源。下一轮优先检查共享上下文缺失与重排覆盖。

### 验收

项目根目录激活 evidencebase 后，以下命令离线执行。对照脚本检查问题及语料哈希、模型、参数与 ID 顺序。

```powershell
python -m pytest -q
python scripts/compare_routes.py
python -m evidencebase.evaluation.rerank_audit experiments/ranking/phase31_decompose.json data/chunks/engineering.jsonl experiments/ranking/outputs/phase31_audit.json
```

本轮检索完成后，千问在三题问答复测中返回 HTTP 400，后续请求提示检查账户状态并指向 overdue-payment。账户可用后再运行以下在线命令。Docker 旧镜像需重新构建才包含新选项。

```powershell
python -m evidencebase ask --strategy rerank --rewrite decompose --chunks data/chunks/engineering.jsonl --uri data/engineering.db --question "在FastAPI中，为接口文档里的路由标签补充描述性元信息时要通过哪个参数传入，而以流式方式逐行返回 JSON Lines 数据时响应应采用哪种内容类型？"
python -m evidencebase evaluate-retrieval --rewrite decompose --with-rerank --questions data/eval/engineering_dev_v2.jsonl --chunks data/chunks/engineering.jsonl --uri data/engineering.db --output experiments/ranking/outputs/decompose.json
```

验收 eng083 时检查是否命中两个子问、回答是否包含 openapi_tags 和 application/jsonl，以及每个结论的引用。仅命中文档不足以判定回答成功。

### Phase 31 对话模型切换

本地 .env 和 Compose 使用 QWEN_CHAT_MODEL=qwen4-max、QWEN_CHAT_FALLBACK_MODEL=glm-5.4。正常请求只用首选模型。模型不存在、额度用尽、限流或常见服务端故障时，OpenAI SDK 的重试结束后，QwenChatProvider 在本次请求内改用备用模型一次并记录告警。账户欠费 Arrearage、密钥无效和一般参数错误直接返回。下次请求仍优先主模型。备用也失败时向调用方返回错误。留空备用变量可关闭切换。

免费额度由百炼控制台管理，请保持两个模型的“免费额度用尽即停”开启。程序不查询实时余额，不更改计费选项。Embedding 和 Rerank 依旧需要各自可用的专用模型。独立 Ragas 脚本固定使用主模型，避免混用评审。修改 .env 后用 docker compose up -d --force-recreate api ui 重新载入配置。离线验证可运行 python -m pytest tests/test_chat_fallback.py -q。

### Phase 31 账户恢复后复测

[三题在线报告](../experiments/answer_eval/phase31_decompose.json) 使用 v2 的 eng083、eng093、eng107，策略 decompose + rerank，主模型 qwen4-max。三题分别命中 2/2、2/2、3/3 个短语要点，均未触发拒答检测。每题召回块及顺序与上轮检索报告一致，14 个题内去重引用均来自各自的召回列表。此前拒答的 eng083 此次给出了 openapi_tags 和 application/jsonl。Docker API 另测该题返回两个子问及相同五个块。

本次抽查仅确认链路恢复，生成模型和策略均有变化，无法单独归因。三个样本不适合估算尾延迟，报告中的 answer_p95 沿用旧版向下取整实现，本轮不用于性能判断。备用 glm-5.4 用项目默认参数独立调用成功，显式关闭思考会被拒绝。向量化与重排也均恢复。未核实实际账单扣费。

## 31 第二轮：按问题选择检索路径

在知识问答页选择 adaptive。CLI 与 POST /ask 也接受 strategy=adaptive，返回 route 说明实际路径。该策略内置拆分，仅接受默认 original 或 decompose。默认检索配置保持原样。

- 单问只做向量检索。分号前缺少疑问词时保留整句，避免拆散背景和问题（eng043、eng173）。
- 并列子问走并行 Hybrid，均衡取候选并按原问重排。Top-K=5，候选 10，RRF K=60。
- 如指定 document_id，优先走 Hybrid，向量与关键词两路都限制文档。未知 ID 报错。当前仅支持明确文档 ID，不自动猜测版本、来源。

### 开发集对照

[本轮报告](../experiments/ranking/phase31_adaptive.json) 对照 [上一轮](../experiments/ranking/phase31_decompose.json)，验证问题、语料哈希、模型和题序。共 140 道可回答题，未跑留出集。adaptive 走 Dense 96 次、重排 44 次，文档过滤单独验收。

| 方案 | 重排次数 | 向量 / 重排 Token | Hit@5 | 平均来源召回 | 全部命中 | MRR | nDCG@5 |
|---|---:|---:|---:|---:|---:|---:|---:|
| decompose 全量重排 | 140 | 6706 / 440408 | 95.00% | 89.29% | 117/140 | 0.8788 | 0.8525 |
| adaptive | 44 | 6708 / 139580 | 95.00% | 89.29% | 117/140 | 0.8400 | 0.8248 |
| adaptive 强制保留每路第一块 | 44 | 复用同批结果 | 95.00% | 88.93% | 116/140 | 0.8400 | 0.8231 |

两种主策略每题来源召回分数一致，双来源题均找齐 36/56。重排 Token 降低 68.31%，向量与重排合计下降 67.28%，不含生成和其他实验。MRR 降低 0.0388。对排序敏感的场景仍建议比较全量重排。本次按题请求向量，预建索引后的检索均值 274 ms，和上轮分阶段计时口径不同。

[补词试验](../experiments/ranking/phase31_context_trial.json) 将首个子问中唯一出现的框架名补入缺少框架名的后续子问。报告中的 unprotected 表示补词后直接重排，adaptive 表示另加每路前两块中排名最高者保护。两组召回均为 87.86%。相对不补词，eng062 改善，eng059、eng067、eng068、eng070 退步。未上线该规则。本轮 protected 强制留首块改动 8 题，eng061 从两来源降为一来源，故只保留为离线实验。

[真实问答](../experiments/answer_eval/phase31_adaptive.json) 中 eng083、eng093 走重排，eng107 走 Dense，7 个短语要点均命中，不能外推到全部问题。问答 p95 改用向上取整排名。新版 Docker /ask 验证 eng083、eng107 前五块与报告一致，eng107 限定 fastapi-ae99fa6bc737c809 后走 Hybrid，三块均来自指定文档。

### Windows 验收

本机 Docker UI 使用 data/engineering.db 与 data/chunks/engineering.jsonl。先问“FastAPI 如何启动？如何定义路径参数？”，再问“FastAPI 如何启动？”，观察策略从 rerank 变为 dense。下列第一组离线，最后一条调用千问。不要在本机 CLI 与 Docker 同时打开同一 Milvus Lite 库。本次在 D 盘保留约 24 MiB 的独立评测副本 data/index/route31.db，仅用于本轮固定快照。

```powershell
python -m pytest -q
(Get-Content experiments/ranking/phase31_adaptive.json -Raw -Encoding utf8 | ConvertFrom-Json).scores | ConvertTo-Json
python scripts/evaluate_adaptive.py data/index/route31.db experiments/ranking/outputs/adaptive_local.json
```

## 31 第三轮：证据预算、引用检查与生成用量

知识问答页可勾选“压缩证据上下文”。默认关闭。API /ask 的 context_bytes 和 CLI --context-bytes 仅限制传给生成模型的证据字符串，含 ID 和分隔符。UTF-8 字节便于本地精确限长，实际输入 Token 还包含提示词和问题，按服务商 usage 统计。没有设置硬性模型 Token 上限。

按排名保留块 ID 和原文，标题与 URL 留在界面。去除重复正文和同文档 32–256 字符的首尾重叠，余量不足时按行或句保留能放下的单元。若检索有结果却没有单元能放下，返回错误提示增加预算。截取可能遗漏前提或切断代码，完整模式适合核对原文。

原 hits 和 citations 仍表示召回候选。generation.context_ids 记录送入模型的块，cited_ids 为回答中解析到的引用，outside_context 标出越界 ID。在线仅作 ID 检查，跳过行内代码和 Markdown 链接。内容支持度由离线千问评审对照实际上下文逐条检查并给出整体分数，不能代替人工审核。generation_ms 含拼接与生成，total_ms 包含检索，不含 HTTP 传输。estimated_cny 只对 qwen4-max 按[北京标准价](https://help.aliyun.com/zh/model-studio/model-pricing)每百万输入 10 元、输出 30 元估算，不含检索，未折算免费额度和缓存优惠。其他模型仍记录用量。

### 同一批证据重放

[对照报告](../experiments/answer_eval/phase31_context.json) 使用开发集 7 道正例，固定上轮 adaptive 各题前五块。共 21 次生成和 21 次评审，均为 qwen4-max。先跑完整和 3000 两组，发现 eng083 退步后补跑 4096。报告对旧回答统一重新提取引用、按实际用量计算估价。

| 证据模式 | 输入 / 输出 Token | 要点命中 | 完整性 / 5 | 引用准确性 / 5 | 7 次生成估价 |
|---|---:|---:|---:|---:|---:|
| 完整 | 10388 / 4527 | 11/12 | 5.00 | 4.86 | 0.23969 元 |
| 3000 字节 | 6523 / 4054 | 10/12 | 4.43 | 4.86 | 0.18685 元 |
| 4096 字节 | 7977 / 4671 | 11/12 | 5.00 | 4.57 | 0.21990 元 |

4096 组输入下降 23.21%，生成估价下降 8.26%，另计三组评审估价共 0.72727 元。21 个回答均无越界 ID，但有引用只支持部分断言。eng051 三组都有一项英文短语未命中。eng083 的 application/jsonl 所在块在 3000 组被排除，4096 组恢复。7 道题在 4096 组都容纳了精简后的五块，主要检验去重及精简元数据。140 题中仍有 5 题的精简证据超过 4096 字节。开发样本小、每组仅一次生成、同模型评审，不能推断全量效果。测试集未使用。

### 复验

Docker UI 选择 adaptive、data/engineering.db、data/chunks/engineering.jsonl，开启压缩并设为 4096，提问上一轮的 eng083。查看“生成用量与实际证据 ID”，检查 openapi_tags、application/jsonl、越界引用和证据原文。Docker API 抽测送入 3844 字节、输入 1176 Token、输出 578 Token、服务内总耗时 10.46 秒，两个要点均命中。下列第一条离线，第二条调用模型重放，不访问 Milvus。

```powershell
python -m pytest -q
python scripts/evaluate_context.py experiments/answer_eval/outputs/context_local.json
```

## 32.1 本地知识库增量维护与恢复

清单是本次同步的完整目标集合。新增记录即加入文档，修改源文件、标题或 URL 后重新同步即可更新。从清单移除记录将清理索引，原始文件仍保留。空清单会清空对应索引。先用 --dry-run 查看新增、更新、移除、未变化 ID 和 pending_recovery。预览不调用模型、不写文件，也不检查向量内容完整性。正式工程库本次仅预览，207 份文档未变化。

```powershell
python -m evidencebase sync --dry-run --manifest data/manifests/engineering.jsonl --chunks data/chunks/engineering.jsonl --uri data/engineering.db --state data/index/engineering.json
python -m pytest -q
python scripts/check_lifecycle.py experiments/lifecycle/outputs/local.json
```

最后一条会调用在线模型，自动在 data/index 下建立独立目录并验收，不写正式库。维护其他库时替换全部路径，确认变更后去掉 --dry-run。首次加 --graph-db 时选该清单专用的新 SQLite 文件，已有不同知识库的图谱不可混用。后续同步会从状态文件恢复图谱路径。状态与本机绝对路径绑定，Windows 和容器应分别建库与维护。不要让服务和同步进程同时打开同一个 Milvus Lite 库。状态文件、图谱缓存和向量库需整套保留。

同步使用同一状态文件旁的 SQLite 写锁。先完成分块及向量化，在更新图谱与向量前原子保存 .pending 中的受影响文档和待写 ID。图谱先抽取再在单个 SQLite 事务内批量替换，未变文档复用抽取缓存。向量写入、清理和文本块发布完成后才提交状态并清除日志。失败时保留日志，使用同一目标重跑 sync，按最新清单重算脏文档并清除上次尝试写入的多余 ID。即使撤回中断时的新增文档也可清理。跨库不具备原子可见性，出现未完成日志时应先恢复再提供查询。没有后台自动重试。锁只保护共享状态路径的 sync 写入。

### 真实隔离联测

[完整记录](../experiments/lifecycle/local.json) 使用小型合成 Markdown、text-embedding-v4、qwen4-max、Milvus Lite、BM25 和 SQLite。逐步比对主键及正文，执行真实向量查询、关键词检索，核查图谱块、悬空关系和缓存。统计为单次 sync 调用，不含验收查询时间。

| 操作 | 写入块 | 删除块 | 向量 Token | 新抽取文档 | 耗时 ms |
|---|---:|---:|---:|---:|---:|
| 初始两份文档 | 3 | 0 | 324 | 2 | 6827.76 |
| 原样重跑 | 0 | 0 | 0 | 0 | 38.54 |
| 新增 | 1 | 0 | 8 | 1 | 5291.43 |
| 缩短正文 | 1 | 1 | 8 | 1 | 2702.39 |
| 删除一份 | 0 | 1 | 0 | 0 | 63.94 |
| 写入后异常，撤回新增并恢复 | 0 | 1 | 0 | 0 | 63.37 |
| 清空测试库 | 0 | 2 | 0 | 0 | 44.89 |

成功步骤合计 340 个向量 Token，图谱抽取估价约 0.0242 元。未计故障注入中断的请求、查询探针和其他轮次。仅用于验证生命周期，不代表 207 文档吞吐。图谱沿用每文档前 12000 字符抽取。未接入 Neo4j 与 LightRAG 的外部副本同步。本轮管理入口是 CLI，网页资料管理和人工验收留至后续。

### Phase 32.2 外部副本增量同步

在 Phase 32.1 本地同步成功后，使用同一批完整 JSONL 与 SQLite 图谱。一次只允许一个写入者。首次使用空的专用数据库和工作目录，每套资料独占一对目标。先配置 NEO4J_URI、NEO4J_USERNAME、NEO4J_PASSWORD、NEO4J_DATABASE、LIGHTRAG_URL，按需设置 LIGHTRAG_API_KEY。LightRAG 服务需关闭回答缓存（ENABLE_LLM_CACHE=false）。Neo4j 驱动使用项目的 graph 可选依赖。

```powershell
python -m evidencebase.external --graph-db <SQLite文件> --chunks <完整JSONL文件> --neo4j --lightrag
```

请用实际路径替换尖括号及其中的文字。可只选一个后端。先校验两份输入的块数量、ID、正文和元数据。目标中缺失于本地快照的托管数据会被删除。空快照需显式加 --allow-empty。拒绝无 eb_owner=eb32 标记的 Neo4j 节点和非托管文件名的 LightRAG 文档。标记不区分资料集，请勿指向另一套托管库。历史导入库请保留，另建空库同步后再切换。

- Neo4j 在一个事务中读取全图，按节点和边的属性差异写入。输出为各类新增、修改、删除操作数，换边计删除与新增两次。
- LightRAG 按文档 ID 和有序块正文计算版本，核对文件名及处理状态。更新先删旧版再写新版，轮询每步最多 300 秒。中断期间可能暂缺文档。排除服务错误后重跑同一命令，已完成的版本跳过，failed 文档删除后重建。持续 pending 需检查服务端处理队列。
- 两端独立提交，先 Neo4j 后 LightRAG。任一失败命令以非零退出，已提交的后端不会跨库回滚。检查同步后再次运行应全部为零。LightRAG 自行分块和抽取，文档版本一致不保证图谱逐边一致。

[实测记录](../experiments/lifecycle/external.json) 使用单文档，涵盖初建、原样重跑、更新中断、重跑恢复、清空。Neo4j 回滚后旧正文可读。LightRAG 中断后为 0 份，恢复后用新旧关键词检索均得到新版正文，未见旧证据。该实验不衡量问答准确率或全库吞吐。

复测使用两个仅监听回环的空白临时服务，Neo4j 5.26 无认证 Bolt 17688，LightRAG 1.5.8 无认证 HTTP 19621，关闭回答缓存并配置可用的生成和向量模型。运行 `python scripts/check_external.py`，会调用真实模型并删除测试资料。常规离线回归使用 `python -m pytest -q`。

### Phase 32.3 多后端审计与差异修复

前置条件沿用 32.1 和 32.2。使用已经成功同步且绑定图谱的可信状态文件，停止同库查询与其他写入者，外部目标必须是这套资料独占的托管副本。以下路径仅为示例。首次检查可以先省略外部后端参数，仅审计本地。

```powershell
python -m evidencebase.audit --state data/index/engineering.json --neo4j --lightrag
python -m evidencebase.audit --state data/index/engineering.json --neo4j --lightrag --repair
```

- 默认只读检查索引，复用本地 sync 的 SQLite 锁。按 state 中的绝对路径检查块归属和顺序，再核对 SQLite 与 JSONL。若存在 .pending，先重跑原来的 sync。基准冲突时停止，避免误删。只有确认要传播空快照时才加 --allow-empty。
- Milvus 检查缺失、多余、同 ID 内容或元数据变化，修复时仅重新向量化缺失与变化块，沿用原库模型与维度。检查不比较浮点向量本身。达到 16384 条查询上限就停止，不能用截断结果修复。缺库或缺集合须先恢复本地库。
- Neo4j 检查托管节点属性及 MENTIONS、RELATED_TO 边，报告按类型统计需要的操作数。LightRAG 检查托管文件名中的版本摘要和文档处理状态，无法从清单判定底层向量、图边或回答质量。
- --repair 先检查全部选中目标，再按 Milvus、Neo4j、LightRAG 顺序处理差异，存在写入时重新读取全部选中目标。任一服务报错后排障并重跑。没有跨库事务。检查和修复之间不能更换目标。旧的 external 命令仍保留原语义。
- 可供管理界面调用的入口是 evidencebase.audit.audit。报告中 before 和 after 是各后端差异，writes 是实际执行的修复，未写入时 after 沿用本次检查。ok 仅覆盖选中目标。CLI 退出 0 表示通过，返回差异报告且退出 2 表示仍有差异，运行异常时按错误信息处理。embedding_tokens 只统计本地修复向量用量。
- 隔离复测沿用 32.2 两个空服务，另需本地 Milvus Lite、千问向量和图谱抽取配置。执行 `python scripts/check_audit.py data/index/audit-run.json`。脚本会调用模型，最终清空测试副本。结果见[多文档实验](../experiments/lifecycle/audit.json)。

本轮隔离实测从 3 份单块文档开始，新增、修改、删除、保留各 1 份，再移除 Milvus 的 d-0000、改写 b-0000、插入 orphan 并篡改 Neo4j 的保留块。首次检查耗时 73.03 ms，写入为零。修复含复检耗时 46905.41 ms，Milvus 补写 2 块并删除 1 块，Neo4j 修正 4 个块节点，LightRAG 删除 2 个版本并写入 2 个版本。再运行耗时 67.26 ms，各端零写入。最后清空并从新进程复核通过。计时包含本机临时 Bolt 转发开销，不外推全库性能。

本次成功实验本地向量用量为初建 17、变更 13、修复 13 Token。图谱抽取 5 次，用量见 JSON。LightRAG 删除时观察到对保留块重新抽取，服务未返回完整用量，记为 null。未计其他复测和中断请求。复测曾因 Milvus Lite 空闲心跳过密收到 too_many_pings，关闭空闲心跳后通过 70 秒空闲读和整轮实验。重开数据库后审计会先加载现有集合。

### Phase 33.1 个人资料管理

单人本地使用，端口仅绑定回环地址。网页不开放新的文件写入 API。实验库问答沿用 API，个人库由一个 Streamlit 进程串行维护并查询。不要同时从 CLI 或其他进程操作个人库。Compose 使用 data/index/personal-docker，单独启动且未设置 EVIDENCEBASE_API_URL 时使用 data/index/personal。设置 API 地址的本机进程也会选 personal-docker，请不要混用不同系统的绝对路径。备份前停止 UI，完整复制个人库目录。

1. 在侧栏选择「资料管理」。支持 MD、UTF-8 TXT、HTML、带文字层的 PDF、DOCX 和 PY，每次一个文件，最大 10 MiB。文档内容会发给配置的模型进行向量化及图谱抽取，问答会使用模型并记录问题。请勿上传敏感资料。
2. 选择「导入文档」，完成后检查版本和块数。文件名区分大小写，同名需确认覆盖。内容相同的文件共用本地副本。增量同步按清单检查变化。任务按阶段展示，最近 30 条保留状态、耗时、版本或错误类型。
3. 在「知识问答」选择「个人资料库」，也可切换资料浏览、关键词调试或图谱探索。删除需选择文件并确认，成功后移除本地索引和不再引用的上传副本。不会删除电脑上的原文件、历史提问或模型服务记录。
4. 「检查服务」探测 API、SQLite 和向量文件存在性。「只读审计」进一步读取 Milvus 并比对本地快照。先核对差异，再确认「修复并复检」。当本地库已清空时修复会清空所选托管副本。
5. 可选副本默认关闭。只有配置 PERSONAL_NEO4J_URI、PERSONAL_NEO4J_PASSWORD（可选 PERSONAL_NEO4J_USER）或 PERSONAL_LIGHTRAG_URL（可选 PERSONAL_LIGHTRAG_KEY）才在页面提供相应选项。仅使用个人库专用空目标，沿用 32.2 约束。修改环境后重建 UI 容器。外部同步由显式修复触发，导入或删除不会自动推送到外部。
6. 若同步中断，下一份清单 next.jsonl 会保留。先排查网络、模型余额或磁盘空间，再刷新并选「恢复同步」。恢复前暂停个人库问答和其他变更。不要手动删除锁和恢复日志。任务在前台执行，进程退出后不会自动重试。

验收使用以下命令。第二条需要已构建的 Compose UI 镜像和可用的模型配置，在独立容器临时目录中运行，不挂载个人资料。它会调用真实模型。

```powershell
python -m pytest -q
docker run --rm --env-file .env -e DASHSCOPE_API_KEY -v "${PWD}/scripts/check_library.py:/tmp/check_library.py:ro" evidencebase-ui:latest python /tmp/check_library.py
```

隔离实验先导入 SQLite 笔记，再同名改为 PostgreSQL。问答命中新正文。人为删除一条向量后只读审计报告差异，修复复检通过。删除文档后空库审计通过。另用两个独立容器挂载同一 D 盘测试目录，第一个写入版本 1，第二个重开审计、删除并审计版本 2，均成功。该实验验证操作流程，不改变检索评估基线。网页外部副本未连接正式服务。

### Phase 33.2 问答检索过程

在「知识问答」中提交问题，回答下方有四个标签。实验库走 API，个人资料库在 UI 进程内执行。同一请求的追踪来自本次检索，切换标签不会重复调用模型。当前会话保留最近一次结果供页面重绘，调整参数或问题后请重新提交。进入资料管理会清除这份页面缓存。

| 标签 | 核对方法 |
|---|---|
| 引用与上下文 | 对照模型收到的上下文、最终返回块原文和回答中识别出的引用。越界 ID 单独警告。原文可长于压缩后的输入。 |
| 检索路径 | 查看实际路线、各查询的分支名次、分数和正文。图谱路线可展开实体和关系。向量与 BM25 独立召回，经 RRF 融合后再与图谱结果做第二次融合。 |
| 排名变化 | 对比合并候选、重排接口返回、最终 Top-K 和上下文。重排截断外的项没有可观测名次。拆分查询合并采用轮流取块去重，保留分支分数，不能按该分数重建全局顺序。 |
| 耗时与用量 | 查看各阶段毫秒数与各模型实际返回的 Token。分支检索包含各路耗时，图谱检索包含实体规划。请求总耗时还包括客户端和传输开销，不能直接累加表中所有数字。 |

调用 POST /ask 时传入 `"details": true` 可获得 details。默认关闭以避免额外传输候选正文。branches 按查询顺序排列，sources 按块 ID 复用原文，context 是送入生成提示的证据段。原有 citations 表示检索返回 ID，generation.cited_ids 才是从回答解析的引用。引用范围检查不代表语义支持或答案正确。追踪中可能包含未引用正文，不要对外分享私人请求响应。

**隔离回归与复测**

```powershell
python -m pytest -q
python scripts/check_trace.py data/index/trace332.json
```

第二条要求本地 API 已启动并有初始实验库，调用真实模型。脚本重算混合 RRF、核对上下文 UTF-8 字节、引用集合和最终候选顺序。重跑请使用新文件名以保留历史记录。

[五条路线实测](../experiments/ranking/phase332_trace.json) 使用初始库、Top-K 3、候选参数 6、预算 1800 字节。Dense、Hybrid 加 Step-back、Rerank、Graph、Adaptive 各 1 次，分别送入 1777、1792、1777、1800、1797 字节。每次返回 3 块并送入 2 块，均无越界引用。Adaptive 复合问题拆成两个子问题，轮流取块后重排。两次重排分别报告 2104 和 2530 Token。该记录用于过程验证，未改变原检索评估基线。

### Phase 33.3 实验对照面板

打开 [本地工作台](http://127.0.0.1:8502)，选择「实验对照」。该页只读取 data/eval 与 experiments 的历史文件，不调用模型，也不读取个人库。Docker 仅需更新 UI。可在项目根目录执行 `python -m pytest tests/test_comparison.py -q` 离线复验。

1. **检索对照**。工程开发集 v2 使用 140 道可回答题、10 个方案；历史回归集使用 30 题、4 个方案。切换题集会重置对照，两个题集不合并。指标按来源计算，Top-5 内同来源只计首次出现，重复块仍占名次。Hit@5 是至少命中一个来源的题目比例，Recall@5 是逐题来源召回的平均值。全题集指标不会随下方的个案筛选改变。
2. **失败定位**。基线选 original · Rerank，对照选 decompose · Rerank，题型选全部，筛选召回退步。应看到 eng073，可逐名次核对命中、重复和遗漏来源。未标注不等于内容错误。eng093 的替代来源按题内映射去重。
3. **耗时与用量**。默认检索对照对应 [全量重排](../experiments/ranking/phase31_decompose.json) 和 [Adaptive](../experiments/ranking/phase31_adaptive.json)。来源召回均为 89.29%，均找齐 117/140 题，MRR 从 0.8788 降至 0.8400。重排调用从 140 次降至 44 次，重排 Token 从 440408 降至 139580，降幅 68.31%。用量页固定展示这组比较。检索计时范围不同，不计算加速比。重排 Token 降幅不能当成总费用降幅。
4. **答案与引用**。在 [7 题同证据重放](../experiments/answer_eval/phase31_context.json) 中查看 eng083 的三组回答和评审。完整、3000、4096 字节三组要点分别命中 11、10、11 项，共 12 项。估价只计生成，模型评审仍需人工核对。
5. **拒答抽查**。单列 [Hybrid 历史抽查](../experiments/answer_eval/refusal_probe.json)。20 道负例全部检出拒答措辞，6 道正例中 1 道疑似误拒。检测规则曾在该批样本上调整，不能外推为拒答准确率。
6. **复现条件**。展示报告路径、题集与文本块哈希、模型、候选数和 RRF 参数。校验题集哈希、题序、报告间配置，按历史块 ID 末尾的编号还原文档 ID，复算 1520 个题目与方案组合的得分并核对汇总。该验证不证明当前索引内容与历史一致。v2 标注仍待人工审核，未使用留出集。

### Phase 33.4 发布复验与交接

[使用手册](RUNBOOK.md) · [计划核对、演示及人工清单](HANDOVER.md) · [本轮结果与逐题排名](../experiments/release/phase334.json)

以 8edf54e 为应用基线，使用无缓存构建的 Python 3.11 Linux 镜像和独立克隆，未复用本机向量库。下载并校验 12 份原文，首次同步写入 177 块，嵌入用量 54294 Token，含图谱抽取共 281.08 秒。preflight 通过。真实提问 What is RAG? 使用 qwen4-max，5 个上下文块中引用 3 个，无越界。

原始题集与文本块的字节哈希和历史报告不同。现场对两份 JSONL 分别统一 LF 后与本机基准逐字节一致，逐行解析也一致。保留各次原始指纹。30 题 Dense、Hybrid 各自的有序 Top-5 与 [历史报告](../experiments/ranking/regression.json) 全部相同。来源 Hit@5 分别为 29/30、30/30，来源 Recall@5 为 95.00%、98.33%。这次验证复现性，不新增调优结论。

个人库隔离 AppTest 跑通上传、覆盖、真实问答、缺向量检测与修复、删除及空库审计。独立生命周期脚本覆盖无变化、缩短、删除、注入异常后恢复等七步。Compose 现同时等待 API 和 UI 健康。部署后在已有实验库上按 33.2 复测五条路线，均无越界引用。上述在线检查会消耗模型额度，不在 CI 中执行。

离线运行 python scripts/check_release.py。按题重算 30 × 4 与 140 × 10 组结果，核对发布排名、标注来源隔离、使用量、上下文引用集合及文档路径。仅检查保留集标注来源，未运行保留集推理。审核表可通过 python scripts/review_dev.py experiments/ranking/outputs/review_copy.csv 另存，勿覆盖已填写的文件。

### 审核后评估

[开发集 v3、冻结配置、40 题保留集结果和验收步骤](REVIEWED.md)。前文的待审与保留状态是相应阶段的历史记录。

### Phase 34 质量回归

[引用解析、精确块指标、上下文诊断和个人库验收](PHASE34.md)。原始答案与成绩保持冻结。

### Phase 35 证据扩展

[实现、盲测、验收和决策](PHASE35.md)。Docker API 实测问题“什么是 RAG？”，Hybrid、Top-2、4096 字节。none、neighbor、parent 分别增加 0、3、6 个候选，送入 2927、4096、4096 字节，引用 2、3、3 个块，无越界。扩展默认关闭。
