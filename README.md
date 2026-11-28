# 桥南口述史馆固定版走览服务

编排台核对并冻结每场路线。东、西馆各用自己的库接待访客，后站凭本站固定件和随访客交接的原执离线办讲。散场员收齐必做点的原执后，访客凭走览号查完程件。

## 运行

使用 Python 3.11 标准库。从项目根目录运行：

```console
python3 -B check_project.py
python3 -B workday_demo.py
```

标准核验入口由控制台物化。演示自行创建隔离临时目录和环回监听，关闭编排台及东馆后继续西馆办理，再以 `W、W、O` 回传、重开查件。`examples/river-crossing.json` 和 `examples/shared-wording.json` 分别用于独立固定场次。第二个样例的两个必做点使用同一句正文。

手工运行时，在项目下建立目录和本地部署密钥：

```console
mkdir -p run
python3 -B -c 'import secrets; from pathlib import Path; Path("run/shared.key").write_bytes(secrets.token_bytes(32))'
```

在四个终端从项目根目录启动。重开服务沿用同一密钥及库路径。

```console
python3 -B -m issue.http_service desk --db run/desk.sqlite --key run/shared.key --port 8100
python3 -B -m issue.http_service hall --hall east --desk-port 8100 --db run/east.sqlite --key run/shared.key --port 8101
python3 -B -m issue.http_service hall --hall west --desk-port 8100 --db run/west.sqlite --key run/shared.key --port 8102
python3 -B -m issue.http_service close --db run/close.sqlite --issue-db run/desk.sqlite --key run/shared.key --port 8103
```

启动只建缺失的数据表，现有草稿、装载、办讲与封存仍可读回。两馆固定库各接收一个发行的本馆装载件。另办固定场次使用各自独立的馆库。散场服务以只读方式访问编排库内的既有领单与固定发行，写入独立散场库。四个服务处于同一可信的本机部署内，使用部署密钥核对原单及原执的完整性。

## 一天的请求

各入口接收 `POST` 和 `Content-Type: application/json`。标识为非空字符串，响应中的单据对象按原值保存和转交。以下字段是请求 JSON 对象的顶层字段。

| 入口 | 服务 | 请求字段 | 正常结果 |
| --- | --- | --- | --- |
| `/draft` | 编排 | `draft_id`, `payload` | `check` 包含核对结果、路径和可定位的问题 |
| `/publish` | 编排 | `draft_id`, `request_id` | `edition_id` 及 `packages.east`、`packages.west` |
| `/mount` | 本馆 | `hall`, `package` | `readiness` 及是否已向编排台回报的 `reported` |
| `/admit` | 编排 | `edition_id`, `request_id` | `admission` 内有 `walk_id`、发行、起始馆与首点，待办时有 `missing_halls` |
| `/perform` | 本馆 | `request_id`, `walk_id`, `credential`（首讲可附 `next_stop`） | `text`、`receipt`、`handoff`，末站的 `handoff` 为 `null` |
| `/collect` | 散场 | `walk_id`, `receipt` | 已收原执号、尚欠点号、完程号 |
| `/lookup` | 散场 | `walk_id` | 尚欠点号或固定 `completion` |

1. 将样例整个路线对象放入 `/draft` 的 `payload`。字段 `start`、`required` 和各具名后继 `to` 引用同一草稿的点号。`stops` 每项含 `id`、`hall`、`text` 和 `next`，空后继表示终点。序号 `order` 使用整数。
2. 核对先定位字段及引用问题，再检查从起点可达的回边。程序逆序求所有可走分支共同保证的必做点，缺项报告一条可定位的漏讲分支。固定办理按数值最小的后继出发，同序取目标稳定编号较小者。
3. 核对通过后调用 `/publish`，将返回的两份 `package` 各交给对应馆的 `/mount`。每件含全场点馆和后继依据、本站原文、内容摘要与凭证。草稿修订只影响后续新发布。
4. 每馆先持久提交，然后尝试向编排台的 `/readiness` 交付原 `readiness`。如果 `reported` 为 `false`，可重送原装载件或用 `{"readiness": 原回报对象}` 重新交回。两馆都报妥后 `/admit` 才签发走览单，待办申请可用原号继续。
5. 首馆 `/perform` 的 `credential` 为 `{"admission": 原领单对象}`，后站为 `{"handoff": 原续走对象}`。首讲可附与 `request_id` 同层的 `next_stop`，在起点两个已核准的后继中择一固定本趟支路；省略则沿用原默认走览，详见 `BRANCH_CHOICE.md`。交错馆或串走览返回冲突，对应馆仍可凭原单办理。现场办讲以馆端成功提交为准。
6. 在本站库重开后，用原请求号及原业务参数重投 `/perform`，取回原正文、原执及后继。参数对象的键序不影响重投。已办同一点换号仍退回。
7. 向 `/collect` 递交实际原执。散场核对原走览、固定发行、馆点、前序及文本出处。后站原执可以先到，重传仍只认一个原执号。欠项按稳定点号和固定路线顺序计算。
8. 必做点第一次齐备时冻结当时已收的原执，并按固定路线排序。后收的有效可选点仍进入实收账，访客可继续查阅首次封存的完程件。

HTTP 200 包含业务成功、草稿核对报告或明确待办。请求形状不合规返回 400 或 422，找不到草稿、发行或走览返回 404，归属、固定装载和请求身份冲突返回 409。拒收响应携带 `error`。查询未知走览不会建账。
