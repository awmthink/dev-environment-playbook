# tool: mihomo（Clash Meta）

> [shell 代理开关](proxy.md)把请求交给本机 Mihomo。内网和国内站点直连，需代理的流量优先走自有节点，订阅节点兜底。

## 为什么用

各工具只需要知道本机入口。Mihomo 逐个连接判断是否直连，并在可用出口之间切换。自有节点有明确的使用顺序，订阅节点则按延迟选择。这样可以分别控制出口优先级和测速范围。

## 最低版本要求

- >= v1.19（v1.19.33 实测）

## 版本与安装策略

**多版本需求：否**（单一常驻客户端，无多版本场景）。

**各平台安装**（推荐方案，不是铁律——达到上方最低版本即可）：

| 平台 | 推荐方式 |
|------|----------|
| macOS | `brew install mihomo`（homebrew-core formula；`brew services start mihomo` 常驻） |
| Linux | GitHub Releases 预编译二进制 → `~/.local/bin`（RHEL 系无系统包） |

首次配置还需下载三样到配置目录（`~/.config/mihomo/`），境外源不畅时先临时 `curl -x` 任一可用上游代理获取：
- geodata：`geoip.metadb` + `geosite.dat`（MetaCubeX/meta-rules-dat，`releases/latest`）
- 面板：metacubexd（`codeload.github.com/MetaCubeX/metacubexd/zip/refs/heads/gh-pages` 解压为 `ui/`）

macOS 注意：brew services 的服务单元以 `-d /opt/homebrew/etc/mihomo` 为配置目录，而真实配置在 `~/.config/mihomo/`（跨平台统一）——用软链对齐：`mv /opt/homebrew/etc/mihomo{,.default} && ln -s ~/.config/mihomo /opt/homebrew/etc/mihomo`；重启用 `brew services restart mihomo`（render.py 的 `--restart` 已按平台分派）。

Linux 下用 systemd 用户服务常驻（无 sudo 依赖）+ `loginctl enable-linger`（退出登录不中断），见 `configs/mihomo/mihomo.service`。

## 配置思路

### 入口与配置来源

- 将 [模板](../configs/mihomo/config.example.yaml) 和 [渲染脚本](../configs/mihomo/render.py) 配套放到 `~/.config/mihomo/`。脚本从 [proxy.env](proxy.md) 读取 `MIHOMO_URL`、`MIHOMO_SUB_URL` 和可选的 `MIHOMO_NODE_URLS`，均用单行双引号赋值。
- `MIHOMO_URL` 使用 `http://127.0.0.1:<端口>`。渲染出的 `mixed-port` 在该端口接收 HTTP 和 SOCKS5。控制器仅监听 `127.0.0.1:9090`，远程访问面板使用 SSH 隧道。
- 在配置目录执行 `./render.py` 生成 `config.yaml`，用 `mihomo -t -d "$HOME/.config/mihomo"` 校验后再加载。`./render.py --restart` 会重新渲染并重启服务。重新渲染会保留控制器密钥。订阅链接和节点凭据仅留在本机，`proxy.env` 与 `config.yaml` 的权限设为 600。
- 订阅由 `proxy-providers` 每日刷新。策略组和分流规则由本地模板维护，订阅只提供节点和解析其入口所需的 DNS。

### 出口优先级

| 策略组 | 行为 |
| --- | --- |
| `PROXY`（select） | 默认选中「故障转移」，也可以在面板手动选组或单个节点。`store-selected` 会恢复上次选择，已有配置需确认面板选中「故障转移」。 |
| 故障转移（fallback） | 每 60 秒主动检查可用性（`lazy: false`），按优先级选第一个可用出口。自有节点全部不可用时使用「自动选择」。 |
| 自动选择（url-test） | 只在订阅节点之间比较延迟，每 300 秒测速，容差 50 毫秒。 |

`MIHOMO_NODE_URLS` 用空格分隔，从左到右就是故障转移顺序。支持 HTTP、HTTPS 和 SOCKS5，省略端口时分别使用 8080、443 和 1080。HTTPS 节点启用 TLS。把首选 URL 放在最前，调整顺序后重新渲染并加载配置。留空时只使用订阅组。

节点名按位置生成。迁移已有配置时，先按实际出口的优先级排列 URL。若面板固定了某个节点，调序后需核对该名称对应的出口。

### DNS 与分流顺序

**节点入口解析**与目标站点分流分开配置。自有节点中的主机名通过 `proxy-server-nameserver-policy` 精确指定系统 DNS，便于在不同内网中解析。IP 地址无需添加策略。订阅节点使用订阅提供的 `proxy-server-nameserver`，避免公共 DNS 返回不可用的入口地址。

1. 首条规则仅让**订阅服务器本身直连**，避免更新订阅依赖失效的节点。域名用 `DOMAIN` 精确匹配，IPv4 用 `IP-CIDR` 的 `/32`，IPv6 用 `IP-CIDR6` 的 `/128`。两种 IP 规则都加 `no-resolve`，避免提前解析无关域名。
2. **按域名分流时**，`GEOSITE,cn` 优先直连，`category-ai-!cn` 和 `google` 走 `PROXY`。复用域名库覆盖 ChatGPT、Codex、Gemini 和 Antigravity 等服务，避免异常 DNS 结果导致误直连。
3. 剩余请求**按 IP 分流**，`GEOIP,private` 和 `GEOIP,CN` 直连。允许在这一步解析域名，让指向私有地址的内网站点也能直连。
4. 自有 HTTP 代理可能拒绝向 80 端口建立隧道。对尚未匹配的请求，仅将 `ocsp.digicert.com` 和 `crl3.digicert.com` 的 **80 端口**交给「自动选择」，其余流量由 `MATCH` 交给 `PROXY`。

### 排查

- **刚启动时连接失败**，先确认面板里「自动选择」已选出订阅节点，且「故障转移」已完成健康检查。本地端口开始监听时，上游检查可能仍在进行。
- **订阅节点全部超时**时，先确认 `providers/sub.yaml` 中的入口 DoH 已写入 `config.yaml`。缓存暂缺时沿用已有配置中的 DoH。首次配置尚无 DoH 且自有节点使用域名时，先用系统 DNS 启动。首次拉取订阅或 DoH 地址轮换后，重新渲染并加载配置，再用订阅指定的解析器返回的 IP 测试。
- **订阅无法更新**时，检查订阅地址是否命中首条直连规则。订阅更新依赖失效的节点时，客户端无法自行恢复。
- **出口与优先级不一致**时，先看面板中 `PROXY` 选中了哪个组。手动固定节点或「自动选择」会绕过故障转移。组测速可用 `/group/{name}/delay`。

## 参考

- `configs/mihomo/config.example.yaml`（脱敏配置模板，render.py 的输入）
- `configs/mihomo/render.py`（从 proxy.env 渲染入口、节点和订阅直连规则，自动提取节点入口 DoH）
- `configs/mihomo/mihomo.service`（systemd 用户服务单元）
- `~/.config/mihomo/`（真实配置，**本地、不提交**）

## 验证

```sh
mihomo -v                            # 期望：>= v1.19
mihomo -t -d "$HOME/.config/mihomo"   # 期望：test is successful，确认本机 geosite.dat 包含所需分组
systemctl --user is-active mihomo    # 期望：active（Linux）
brew services list | grep mihomo     # 期望：started（macOS）
# 确认 PROXY 首选故障转移，自有节点排在自动选择之前，主动检查间隔为 60 秒
sed -n '/^proxy-groups:/,/^rules:/p' "$HOME/.config/mihomo/config.yaml" | grep -E 'name:|proxies:|interval:|lazy:'
source ~/.config/shell/proxy.env
curl -sx "$MIHOMO_URL" -o /dev/null -w '%{http_code}\n' --max-time 15 https://www.baidu.com   # 期望 200（直连）
curl -sx "$MIHOMO_URL" -o /dev/null -w '%{http_code}\n' --max-time 15 \
     https://www.google.com/generate_204   # 期望 204（走 PROXY，实际出口在面板确认）
systemctl --user status mihomo --no-pager | grep -E 'sub pull.*EOF|err code: 403' \
     && echo '订阅拉取异常（疑似死锁）' || echo '订阅拉取正常'   # 死锁检查（Linux；macOS 换 brew services output/-f 日志）
```
