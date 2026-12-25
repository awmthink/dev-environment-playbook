#!/usr/bin/env python3
"""从 proxy.env 渲染 mihomo config.yaml（幂等）。

- MIHOMO_URL       ：本机 HTTP 入口，决定 mixed-port
- MIHOMO_SUB_URL   ：订阅连接（必填）
- MIHOMO_NODE_URLS ：按优先级排列的 HTTP、HTTPS 或 SOCKS5 代理 URL，空格分隔，留空只使用订阅
- 节点入口 DNS：自动从 providers/sub.yaml（mihomo 订阅缓存，每日自动刷新）提取 dns 段的
  proxy-server-nameserver 继承——机场入口域名为 CNAME 链 + IP 轮转型，公共 DNS 拿到死 IP；
  sub.yaml 不存在时回退复用现有 config.yaml 里的 DoH（首次落地需 mihomo 拉取订阅后重跑一次）

用法：render.py [--restart]
  --restart 渲染后重启服务（Linux: systemd 用户服务；macOS: brew services）
依赖：~/.config/mihomo/config.example.yaml 模板（本仓库 configs/mihomo/config.example.yaml 的落地副本）
幂等：已有 config.yaml 的 API secret 会被复用，不重复生成。
"""
import ipaddress
import json
import os
import re
import subprocess
import sys
import urllib.parse

MIHOMO_DIR = os.path.expanduser('~/.config/mihomo')
PROXY_ENV = os.path.expanduser('~/.config/shell/proxy.env')
TEMPLATE = os.path.join(MIHOMO_DIR, 'config.example.yaml')
TARGET = os.path.join(MIHOMO_DIR, 'config.yaml')
SUB_CACHE = os.path.join(MIHOMO_DIR, 'providers', 'sub.yaml')


def extract_nameservers(text):
    """提取 yaml 中 proxy-server-nameserver 的列表项（无关缩进层级），无则空列表。"""
    m = re.search(r'(?m)^\s*proxy-server-nameserver:\s*$', text)
    if not m:
        return []
    urls = []
    for line in text[m.end():].splitlines():
        if re.match(r'^\s+-\s', line):
            u = line.strip()[2:].strip().strip('"\'')
            if u:
                urls.append(u)
        elif line.strip():
            break
    return urls


def load_proxy_env():
    env = {}
    for line in open(PROXY_ENV):
        m = re.match(r'^([A-Z_]+)="([^"]*)"\s*(?:#.*)?$', line.strip())
        if m:
            env[m.group(1)] = m.group(2)
    return env


def existing_secret():
    try:
        return re.search(r'^secret:\s*"?([^"\s]+)"?', open(TARGET).read(), re.M).group(1)
    except Exception:
        return subprocess.check_output(['openssl', 'rand', '-hex', '16']).decode().strip()


def sub_direct_rule(sub_url):
    """订阅服务器对应的 DIRECT 规则。

    订阅拉取若不直连，会命中 MATCH→PROXY；当订阅节点全挂时，
    订阅因此拉不到新节点，形成无法自愈的死锁。
    """
    host = urllib.parse.urlparse(sub_url).hostname
    if not host:
        sys.exit('MIHOMO_SUB_URL 缺少主机名')
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return f'DOMAIN,{host},DIRECT'
    # 仅匹配订阅服务器本身，避免在域名分流前触发 DNS 查询。
    kind = 'IP-CIDR' if ip.version == 4 else 'IP-CIDR6'
    return f'{kind},{ip}/{ip.max_prefixlen},DIRECT,no-resolve'


def render_nodes(node_urls):
    """按声明顺序给自有节点编号，为域名入口单独指定系统 DNS。"""
    blocks = []
    names = []
    dns_policy = {}
    for i, url in enumerate(node_urls, start=1):
        u = urllib.parse.urlparse(url)
        default_port = {'http': 8080, 'https': 443, 'socks5': 1080}.get(u.scheme)
        if not default_port:
            sys.exit('第 %d 个自定义节点仅支持 HTTP、HTTPS 或 SOCKS5' % i)
        if not u.hostname:
            sys.exit('第 %d 个自定义节点缺少主机名' % i)
        try:
            ipaddress.ip_address(u.hostname)
        except ValueError:
            dns_policy[u.hostname] = ['system']
        name = '自有节点' if i == 1 else '自有节点%d' % i
        names.append(name)
        lines = [
            '  - name: %s' % name,
            '    type: %s' % ('socks5' if u.scheme == 'socks5' else 'http'),
            '    server: %s' % json.dumps(u.hostname),
            '    port: %d' % (u.port or default_port),
        ]
        if u.scheme == 'https':
            lines.append('    tls: true')
        user = urllib.parse.unquote(u.username or '')
        pw = urllib.parse.unquote(u.password or '')
        if user:
            lines.append('    username: %s' % json.dumps(user))
        if pw:
            lines.append('    password: %s' % json.dumps(pw))
        blocks.append('\n'.join(lines))
    return '\n'.join(blocks), names, dns_policy


def render():
    env = load_proxy_env()
    entry = re.fullmatch(r'http://127\.0\.0\.1:([1-9][0-9]{0,4})', env.get('MIHOMO_URL', ''))
    if not entry or int(entry.group(1)) > 65535:
        sys.exit('MIHOMO_URL 应为 http://127.0.0.1:<端口>，端口范围 1–65535')
    sub_url = env.get('MIHOMO_SUB_URL', '').strip()
    node_urls = env.get('MIHOMO_NODE_URLS', '').split()
    if not sub_url:
        sys.exit('proxy.env 缺少 MIHOMO_SUB_URL（订阅连接）')

    cfg = open(TEMPLATE).read()
    cfg = cfg.replace('__MIXED_PORT__', entry.group(1))
    cfg = cfg.replace('__SUB_URL__', sub_url)
    cfg = cfg.replace('__SECRET__', existing_secret())
    cfg = cfg.replace('__SUB_DIRECT_RULE__', sub_direct_rule(sub_url))

    nodes_yaml, names, dns_policy = render_nodes(node_urls)
    cfg = cfg.replace('__NODES__', nodes_yaml or '  []')
    cfg = cfg.replace('__NODE_DNS_POLICY__', json.dumps(dns_policy))
    cfg = cfg.replace('__PRIORITY_ORDER__', ', '.join(names + ['自动选择']))

    # 节点入口 DoH：优先从订阅缓存提取（机场轮换后重跑即自动跟随）；回退复用现有配置
    ns = extract_nameservers(open(SUB_CACHE).read()) if os.path.exists(SUB_CACHE) else []
    if not ns and os.path.exists(TARGET):
        ns = extract_nameservers(open(TARGET).read())
    if ns:
        cfg = cfg.replace('__PROXY_SERVER_NS__', ''.join("\n    - '%s'" % u for u in ns))
    else:
        # 配置了节点域名策略时，Mihomo 要求默认入口 DNS 非空。
        cfg = cfg.replace('__PROXY_SERVER_NS__', ' [system]' if dns_policy else ' []')

    with open(TARGET, 'w') as f:
        f.write(cfg)
    os.chmod(TARGET, 0o600)
    print('已渲染 %s（sub=yes, node=%d, 入口DoH=%d）' % (TARGET, len(node_urls), len(ns)))


if __name__ == '__main__':
    render()
    if '--restart' in sys.argv:
        cmd = (['brew', 'services', 'restart', 'mihomo'] if sys.platform == 'darwin'
               else ['systemctl', '--user', 'restart', 'mihomo'])
        subprocess.run(cmd, check=True)
        print('mihomo 已重启')
