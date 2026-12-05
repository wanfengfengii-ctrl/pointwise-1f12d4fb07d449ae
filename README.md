# 社区电台返听值班服务

值班员用这个服务核对返听台正在听谁和实际取得的节目拍。节目员提交有序整数拍，线路员登记跳线，交班员凭台端原执核齐改线并签存场册。服务使用 Python 3.11 标准库，通过环回 JSON HTTP 交互。控台和每个返听台各用一个 SQLite 文件。

## 运行

从仓库根目录运行完整回归和演练。标准回归入口由物化平台提供。

```sh
python3 -B check_project.py
python3 -B -m examples.demo
```

可直接运行 `python3 -B -m unittest discover -s tests -t . -v`。演练创建临时库、启动真实服务并输出签存场册。`examples/chain.json` 中 B 初始听 A，A 听 S。`examples/branches.json` 中三台初始直听 S，A 和 B 可改听 C。

独立启动台端用 `python3 -B -m desk.server --desk A --db a.sqlite --key 616263 --port 8101`。控台用 `python3 -B -m show.server --db control.sqlite --desks desks.json --port 8100`。`desks.json` 是按台名索引的对象，每项须给出 `url` 和与台端匹配的十六进制 `key`，例如 `{"A":{"url":"http://127.0.0.1:8101","key":"616263"}}`。示例密钥用于本地演练。端口省略或设为 0 会分配空闲端口，服务就绪时输出实际端口。重启沿用原库、台名和密钥。初始化保留已有节目、实接、流水、原执和签册。每个台端库固定归属一台。

## 开场与值班

1. 节目员向控台 `POST /programs` 提交 `{"program_id":"P","beats":[4,9,6]}`，取得 201、`edition_id` 和 `beat_count`。每次有效提交产生独立版号。同节目号的新版不改变旧版。零和负整数有效，空数组、小数、布尔值和缺失拍序返回 422。
2. 线路员向控台 `POST /shows` 提交 `show_id`、`edition_id`、各台的 `connections` 和 `inputs`，后两项可直接取样例。S 是唯一节目源。每台必须有一个已登记输入，循上游必须到达 S。登记错误、缺边、环、未知节目版或改参重用场次返回 409。图核定后才发送安装。缺确认返回 202 和 `awaiting`，同参重投后可续办。200 开场单包含冻结版、`clock`、初始输入和各台初装确认。
3. 值班员用控台 `POST /listen` 点听，提交 `show_id`、`probe_id`、`desk`、`start`、`stop`。合法拍窗为 `0 ≤ start < stop ≤ beat_count`，两端是整数且不接受布尔值。样例 B 的 `[1,3)` 得 `[9,6]`，初始 `path` 为 `B,A,S`。`hops` 逐项记录台、实接输入和当前流水，初装为 0，S 无流水。拍窗非法返回 422，路径不可读返回 202，恢复后同号可重试。成功后同号同参复领原记录，改参返回 409。
4. 线路员用控台 `POST /changes` 申请，提交 `show_id`、`change_id`、`desk`、`input`。200 返回普通许可，绑定场次、改线号、台及前后输入。控台保留许可及原已核图。有待核许可时新的申请返回 409，同号同参可复领该待核许可。非法连接、成环、已占用的已核改线号和关闭场次返回 409。
5. 值班员向指定台 `POST /desk/apply`，提交 `show_id`、`desk`、原 `permit`。台端可脱离控台完成校验和落线。200 为实际首执，包含前后输入、台内实际流水和台端校验字段。错台、错场、改参及首次实接前置不符返回 409。重投原许可按原执返回，首次实接与原执提交后即使丢回包也可复领。
6. 交班员用控台 `POST /reconcile` 提交 `show_id` 和原 `receipt`。200 返回 `reconciled`、原执和该次入账后的 `confirmed_inputs`。相同原执可重复核回，冲突返回 409。省略 `receipt` 或传 null 可读当前状态，有待核返回 202 和原改线号，空闲返回 200 `idle`。在 B 已换到 S 但未核回时，点听读到 `B,S`，控台已核图仍记 B 听 A。控台在一次采集期间串行办理授权和核回，因而一条成功路径上的读数可对应于实际状态。
7. 使用控台 `POST /close` 交班，提交 `show_id` 与 `close_id`。有待核改线时返回 409，核齐后返回 200 和 `report_id`。原收场号复领同一册号。签成后仍可读旧点听；首次点听或普通改线返回 409。
8. 下一班用控台 `GET /reports/{id}` 读回固定场册。正文包含开场单、按核回顺序列出的原首执和按采集顺序列出的原点听。重开控台或台端断联时仍可复领。未知号返回 404。

## 台端与控台读口

`GET /desk/line?show_id=X` 读取该台实接及当前流水，`GET /desk/receipts?show_id=X&change_id=K` 读取已落线原执，未知记录返回 404。`GET /shows/X` 读取控台生命周期、开场单、当前已核图及普通待核许可。正在安装时开场单和已核图为 null。控台通过 `POST /desk/install` 发送逐台签名的 `install-request`，字段为 `kind`、`show_id`、`desk`、`edition_id`、`input` 和 `signature`。台端本地提交并返回初装确认，同参重投保留当前实接和流水。该调用由控台随开场办理。

## 回归场景

`tests/test_opening.py` 核对版本冻结、连接登记、初始环拒绝、逐台安装及安装失答后原库续办。`tests/test_operation.py` 核对独立手算的拍值与实际路线、读台失答、错台和改参、请求扣留与提交后丢回包、单笔普通待核、台端原库复领和首执归属。`tests/test_closing.py` 核对待核时仍可点听、核齐后原号签册、先后次序及原库重开的固定正文。
