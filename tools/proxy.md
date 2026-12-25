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
| `MIHOMO_URL` | 本机 HTTP 入口，默认 `http://127.0.0.1:7890`，端口与 Mihomo 的 `mixed-port` 保持一致。 |
| `MIHOMO_SUB_URL` | 订阅 URL，供渲染脚本读取。 |
| `MIHOMO_NODE_URLS` | 自有节点 URL 按[出口优先级](mihomo.md#出口优先级)从高到低排列，用空格分隔。留空时只用订阅。 |
| `NO_PROXY_LIST` | 客户端直接访问的地址，包含回环地址和 `.local`。需要绕过本地代理的内网域名后缀只在本机追加。 |

## 配置思路

### Shell 启动与手动切换

[.bashrc](../configs/bash/.bashrc) 和 [.zshrc](../configs/zsh/.zshrc) 加载 `proxy.env` 后调用 `proxy_on_if_running`。只有本机入口正在监听时才自动启用代理，服务未启动时保留继承的环境。单独 `source` 文件只定义变量和函数。

- `proxy_on` 将大小写两套 `http_proxy`、`https_proxy`、`all_proxy` 指向本机入口，并设置 `no_proxy` 和 `NO_PROXY`。订阅 URL 与自有节点凭据不导出。
- `proxy_off` 清除当前 shell 的代理变量。端口只在启动时检查一次，停止 Mihomo 前先执行 `proxy_off`。服务启动后可在已有 shell 执行 `proxy_on`。
- 未读取 rc 的进程可能已从父进程继承代理变量。排查时先检查该进程的环境。容器的回环地址指向容器自身，需确认本机入口在相应网络环境中可达。

### 工具与系统代理

Git、pnpm、npm、Homebrew 和 curl 优先使用环境变量。工具内单独设置的代理可能不会随 `proxy_off` 关闭。Docker 守护进程等独立服务需要单独检查其环境。

macOS GUI 应用使用系统代理。用 `proxy_sys_on` 和 `proxy_sys_off` 单独管理，设置会跨重启保留。停用 Mihomo 前先关闭系统代理，避免应用继续连接已停用的端口。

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
