# 问题与标准答案（每题 2 分，a、b 各 1 分）。页面制作前写定。

## requests — psf/requests#6655（base eea3bbf9 → head c0813a2d）

Q1 同一个 Session 先用 verify=False 请求某主机，再用 verify=True 请求同一主机：改动前会怎样，改动后会怎样，靠什么机制？
a 改动前连接池只按 URL 选，第二次请求可能复用没校验过证书的连接（base/src/requests/adapters.py:330-359）
b 改动后 cert_reqs / ca_certs 随 pool_kwargs 参与选池，两种 verify 落到不同的池（head/src/requests/adapters.py:75-94, 377-383）
Q2 哪些没有出现在 diff 里的代码（库内或库外）会受这次改动影响？受什么影响？
a 覆写了公开方法 get_connection 的 HTTPAdapter 子类：send() 不再调用它，覆写失效（head adapters.py:386, 512；issue https://github.com/psf/requests/issues/6707）
b get_connection 仍保留，但库内已没有调用者（或等价说法：send 改走私有的 _get_connection，子类没有公开的替代入口；PR https://github.com/psf/requests/pull/6710）
Q3 改动后 send() 从拿连接到发请求，TLS 设置分别在哪几步起作用，先后顺序是什么？
a 先由请求 URL 和 verify 算出 host_params 与 pool_kwargs，再据此选池（head adapters.py:357-384）
b 选到池之后 cert_verify 仍会在该连接池上再写一次 cert_reqs / ca_certs / 客户端证书，然后才 urlopen（head adapters.py:512-516, 264-318）
Q4 有没有哪种 TLS 相关设置，这次没有被纳入选池依据？会带来什么后果？
a 客户端证书 cert（mTLS）没有传进 _get_connection（head adapters.py:357, 512）
b 后果：不同 cert 的请求仍共用一个池 / 可能复用带另一张证书的连接（两天后 a94e9b53 补上 cert_file、key_file）
Q5 这次新增的测试怎么证明修复有效？它有什么弱点？
a 对 invalid.badssl.com 先 verify=False 成功，再默认校验应抛 SSLError（head/tests/test_requests.py:2831-2836）
b 弱点：依赖外网真实站点，不稳定（评审 https://github.com/psf/requests/pull/6655#discussion_r1518892861）

## glab — gitlab-org/cli!4309（base 9c05bdfd → head d776738b）

Q1 不带参数运行 `glab mr view`，而本地分支名对不上任何 MR：改动前后分别会怎样？
a 改动前直接报 no open merge request available；改动后，且仅在第一次查找报「没有 MR」时，用跟踪的远端分支名再查一次（head mrutils.go:338-363）
b 只在跟踪的是 fork（同主机、不是基准仓库）时才回退，并且只接受来源项目是该 fork 的 MR（mrutils.go:233-246, 363-369, 453-457）
Q2 哪些没有出现在 diff 里的命令会因此改变行为？哪些同样查 MR 却不受影响？
a 不带参数的 mr 子命令经 MRFromArgs / MRsFromArgs 都受影响，包括会改动 MR 的 close、merge、approve、delete 等（至少说出一个写操作命令）（mr_close.go:47, mr_merge.go:125, mr_approve.go:42, mr_delete.go:44）
b 不受影响：ci run 直接调 GetMRForBranch，stack sync / reorder 显式传分支名，或显式给了参数的调用（至少说对一类）（ci/run/run.go:136, stack_sync.go:238, stack_reorder.go:570）
Q3 新的查找过程按什么顺序做哪些事？中途不满足条件时返回什么？
a 顺序：本地分支名查 → 读跟踪分支配置 → 解析远端并判断是否 fork → 查 fork 项目、跳过其默认分支 → 带来源项目 ID 再查（mrutils.go:338-372；大体顺序对即可）
b 条件不满足或回退也没查到时，返回最初那条以本地分支名报的错误（mrutils.go:347-349, 351-353, 358-361, 370-372）
Q4 在什么情况下，新逻辑仍可能选中一个和当前工作无关的 MR？
a 原因：git 的跟踪配置常常只表示「从哪条分支创建」，不表示对应的 MR（https://gitlab.com/gitlab-org/cli/-/merge_requests/4402 的描述）
b 场景：从 fork 的某条非默认分支新建分支，而那条分支自己有 MR（同上；讨论 note_4215413983「non-default base such as origin/develop」）
Q5 如果选错了 MR，最坏会发生什么？代码里有没有拦一道的地方？
a 最坏：close / merge / approve / delete 作用到无关的 MR（讨论 note_4215413983）
b 没有拦：只匹配到一个时直接返回，不询问（mrutils.go:476-478）

## hono — honojs/hono#5541（base 466f7795 → head 42c4528d）

Q1 对已经在用 onError() 的应用，写法和多次注册的含义分别怎么变？
a 处理函数从 (err, c) 变成 (c, next)，错误从 c.error 读（head docs/MIGRATION.md:11-29）
b 多次注册从「后者替换前者」变成按路径匹配、依次组合，next() 往下传（MIGRATION.md:45-48; base hono-base.ts onError）
Q2 错误处理和 404 处理现在以什么形式存放？哪些没有出现在 diff 里的代码会读到它们？
a 以 @ERROR / @NOT_FOUND 为方法名的内部路由，进入 router 和 app.routes（head hono-base.ts:29-30, 230-233, 303-314）
b 遍历 app.routes 的代码会读到：如 ssg 的 filterStaticGenerateRoutes（它只收 GET / ALL，所以不受害）或第三方遍历 routes 的工具（至少说出一类）（head src/helper/ssg/utils.ts:66-75）
Q3 某个处理函数抛出错误后，到返回错误响应为止，依次发生什么？
a 设置 c.error，再用请求路径和内部方法名 @ERROR 到路由器里匹配（hono-base.ts:365-368, 322-326）
b 匹配到的处理按挂载深度从深到浅排序后组合执行，都不返回时落到内置错误处理（hono-base.ts:332, 345-350, 47）
Q4 如果有人把 method 为 "@ERROR" 的请求交给 app.fetch()，会发生什么？
a request.method 原样传给路由器，没有校验（hono-base.ts:384-397）
b 错误处理中间件会像普通路由一样被直接执行（https://github.com/honojs/hono/pull/5629 风险 1）
Q5 子应用里注册的 onError 会处理哪些错误？会不会处理到父应用自己的路由？
a 作用范围按请求路径算，不按路由属于哪个应用算（MIGRATION.md:48）
b 会：父应用在同一路径范围内的路由出错，也可能由子应用的 onError 处理（https://github.com/honojs/hono/pull/5629 风险 2）
