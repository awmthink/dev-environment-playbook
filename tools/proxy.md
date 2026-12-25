# tool: 网络代理（proxy）

> Shell 和应用连接本机 [Mihomo](mihomo.md)。实际代理地址和凭据只保存在本地。

## 为什么用

开发工具共享一个本地入口。Mihomo 负责国内直连、境外分流和出口故障转移，切换节点时无需逐个修改 Git、包管理器或编辑器的配置。

## 最低版本要求

代理开关使用 Bash 或 Zsh。Linux 用 `ss` 检查监听端口，macOS 用 `nc` 探测本机入口。

## 版本与安装策略

所有 shell 共用一份 `~/.config/shell/proxy.env`，权限设为 600。参照 [脱敏模板](../configs/shell/proxy.env.example) 合并开关函数和本机变量，再更新 rc 中的调用。

| 变量 | 用途 |
| --- | --- |
| `MIHOMO_URL` | 本机 HTTP 入口，默认 `http://127.0.0.1:7890`。渲染脚本和 shell 自动探测都使用这里的端口。 |
| `MIHOMO_SUB_URL` | 订阅 URL，供渲染脚本读取。 |
| `MIHOMO_NODE_URLS` | 自有节点 URL 按[出口优先级](mihomo.md#出口优先级)从高到低排列，用空格分隔。留空时只用订阅。 |
| `NO_PROXY_LIST` | shell 与 macOS 系统代理共用的绕过列表，用逗号分隔。按本机需要调整内网域名后缀和网段。各客户端对 CIDR 的支持不同。 |

## 配置思路

### Shell 启动与手动切换

[.bashrc](../configs/bash/.bashrc) 和 [.zshrc](../configs/zsh/.zshrc) 加载 `proxy.env` 后调用 `proxy_on_if_running`。只有本机入口正在监听时才自动启用代理，服务未启动时保留继承的环境。单独 `source` 文件只定义变量和函数。

- `proxy_on` 将大小写两套 `http_proxy`、`https_proxy`、`all_proxy` 指向本机入口，并设置 `no_proxy` 和 `NO_PROXY`。订阅 URL 与自有节点凭据不导出。
- `proxy_off` 清除当前 shell 的代理变量。端口只在启动时检查一次，停止 Mihomo 前先执行 `proxy_off`。服务启动后可在已有 shell 执行 `proxy_on`。
- 修改端口后先[重新渲染并加载 Mihomo 配置](mihomo.md#入口与配置来源)。已有 shell 执行 `source ~/.config/shell/proxy.env && proxy_on_if_running` 更新变量。长期运行的进程（如 Codex 后台服务）仍保留启动时的环境，需从更新后的环境重新启动。容器内的回环地址指向容器自身。

### 工具与系统代理

Git、pnpm、npm、Homebrew 和 curl 优先使用环境变量。工具内单独设置的代理可能不会随 `proxy_off` 关闭。Docker 守护进程等独立服务需要单独检查其环境。

macOS GUI 应用使用系统代理。执行 `proxy_sys_on` 会为已启用的网络服务设置当前入口和绕过列表，将 `.local` 这样的后缀转换为 `*.local`。修改变量后需重新执行。设置会跨重启保留，停用 Mihomo 前先执行 `proxy_sys_off`。

## 参考

- [Mihomo 配置与验证](mihomo.md)
- [Shell 代理模板](../configs/shell/proxy.env.example)

## 验证

启动 Mihomo 后新开终端，确认自动启用并验证手动切换。子 shell 结束后保留原会话的代理状态。

```sh
(
  test -n "$MIHOMO_URL" && test "$HTTPS_PROXY" = "$MIHOMO_URL" && echo 'proxy on'   # 期望 proxy on
  curl -sS --max-time 15 -o /dev/null -w '%{http_code}\n' https://www.google.com/generate_204   # 期望 204
  proxy_off
  test -z "${HTTPS_PROXY:-}" && echo 'proxy cleared'   # 期望 proxy cleared
  proxy_on
)
```

macOS 执行 `proxy_sys_on` 后，`scutil --proxy | grep HTTPEnable` 应显示启用值 1。
