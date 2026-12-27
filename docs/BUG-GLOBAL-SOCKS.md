# Bug: Psiphon 多地区已启用，节点出口仍是 VPS IP

## 环境

- 脚本：yonggekkk/sing-box-yg（VPS 上 `sb` → `/usr/bin/sb`）
- 内核：1.10.7 与 1.13.15 均可复现「未全局落地」
- 辅助进程：`/etc/s-box/sbwpph -b 127.0.0.1:40000 --cfon --country GB ...`

## 复现

1. `sudo sb` → 启用 WARP-plus-Socks5 → 多地区 Psiphon → 输入 `GB`
2. 本机验证 socks：

```bash
curl -4 --socks5-hostname 127.0.0.1:40000 https://ipinfo.io
# country: GB  ✓
```

3. 客户端连接 Vless/Vmess/Hy2/Tuic 节点后再查 IP → **仍是 VPS 国家（如 JP）**

## 根因

### 1. 职责分离被产品文案掩盖

`inssbwpph` 成功后只提示「可进行 Socks5 代理分流」，**并不会**修改 `route` 让入站节点默认走 socks。

### 2. 占位分流规则不匹配任何流量

1.10 模板常见形态：

```json
{
  "outbound": "socks-IPv4-out",
  "domain_suffix": ["yg_kkk"],
  "geosite": ["yg_kkk"]
}
```

`yg_kkk` 只是占位值，不匹配任何真实域名，因此默认没有流量走 socks。同一 rule 内 `domain_suffix` 与 `geosite` 是 **OR** 关系（见 sing-box 文档 default rule 匹配逻辑）：只填其中一项、另一项仍为 `yg_kkk` 的规则有效，补丁不得删除。

### 3. geosite 依赖不完整

即使用户按菜单填写 `geolocation-!cn` / `all`，若未正确提供 geosite 数据库（1.10），或内核 ≥1.11 已移除旧 geosite 字段语义，规则仍无效。

### 4. 全量 direct 兜底

```json
{ "outbound": "direct", "network": "udp,tcp" }
```

匹配失败后全部直出 → 出口 = VPS IP。

### 5. 升内核重置模板

切换到最新正式版时脚本使用 `sb11.json` 覆盖 `sb.json`，再次出现 `yg_kkk` + `direct` 兜底，此前手工/补丁的全局落地丢失。

## 修复

```json
{
  "route": {
    "final": "socks-out",
    "rules": [
      { "action": "sniff" },
      { "outbound": "socks-out", "network": "udp,tcp" }
    ]
  }
}
```

（示意，省略了保留的占位/分流规则。实际修改不改变文件行号与规则顺序，否则 `sb.sh` 中按行号执行的 `sed` 会失效。）

1.10 系列则 `final: "socks-IPv4-out"`（该 tag 为 `direct` + `detour: socks-out`）。

## 回归建议

1. 启 Psiphon 成功后：`jq -r .route.final /etc/s-box/sb.json` 应为 socks 相关 tag  
2. `journalctl -u sing-box` 客户端访问应出现 `outbound/socks[socks-out]`  
3. 切换内核后重复 1–2  
4. 更换 `--country US` 后 socks 与节点出口同为 US，无需再改 final  
5. 菜单 3 停止 socks 后，`route.final` 应为 `direct`，节点出口恢复为 VPS IP  
