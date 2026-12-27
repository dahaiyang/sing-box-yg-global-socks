# sing-box-yg-global-socks

基于 [yonggekkk/sing-box-yg](https://github.com/yonggekkk/sing-box-yg) 的修复分支：解决「多地区 Psiphon 已选国家，但节点出口仍是 VPS 本地 IP」的问题。

## 结论：是上游脚本逻辑问题（不是单纯内核太旧）

| 环节 | 上游行为 | 结果 |
|------|----------|------|
| 启用多地区 Psiphon | 只启动 `sbwpph --country XX -b 127.0.0.1:40000` | socks 出口已是目标国 |
| sing-box 路由 | 占位 `domain_suffix: yg_kkk` + 兜底 `direct` | **节点流量仍走 VPS IP** |
| 域名分流填 `geolocation-!cn` | 依赖 geosite 数据库；1.11+ 模板无 geosite 字段 | 规则可能无效 |
| 升级到最新内核 | 切到 `sb11.json` 模板，再次 `direct` 兜底 | 全局落地配置丢失 |

本机实测（Oracle 大阪 VPS）：

- socks `127.0.0.1:40000` → London / GB
- 修复前节点出口 → Osaka / JP
- `route.final = socks-out`（或 1.10 的 `socks-IPv4-out`）后 → GB

## 修复策略

统一、可靠的全局落地：

```text
route.final = socks-IPv4-out   # sing-box 1.10 模板
route.final = socks-out        # sing-box 1.11+ 模板
```

并把会抢走流量的 `direct` 全量兜底规则改指向同一 socks 出站。用户自定义的分流规则保留不动。

修改按文本进行，**不改变 json 的行号**：`sb.sh` 用 `sed -i "<行号>s/..."` 修改端口、证书、WARP 与分流域名，重新格式化 json 会使这些菜单失效或写坏配置。

停止 WARP-plus-Socks5（菜单 3）或启动失败时，自动恢复为 `direct` 出口。

换国家 **不必改路由**：只需 `sb` 菜单重开多地区 Psiphon 选新国家代码。

## 仓库内容

```text
sb.sh                          # 已打补丁的一键脚本（fork）
scripts/
  apply_global_socks_exit.py   # 只改 json，可单独跑
  apply_global_socks_exit.sh   # root 一键：备份 + 改配置 + restart
  patch_sb_sh.py               # 把补丁打进上游 sb.sh（内嵌 apply_global_socks_exit.py）
tests/                         # 离线测试：python3 -m unittest discover -s tests
samples/                       # 修复后的配置样例（脱敏前请勿当密钥源）
docs/BUG-GLOBAL-SOCKS.md       # 问题说明
```

## 在已安装 sing-box-yg 的 VPS 上使用

### A. 只修配置（推荐先做）

```bash
# 上传本仓库 scripts/ 后：
sudo bash scripts/apply_global_socks_exit.sh
```

停用 socks 后恢复直连（随后重启 sing-box）：

```bash
sudo python3 scripts/apply_global_socks_exit.py --templates --restore
```

> 用过旧版补丁（`global-socks.1`）的机器：配置已被重新格式化，新版会输出 `line layout differs` 警告。请用旧版补丁之前的备份恢复 `sb.json`、`sb10.json`、`sb11.json`，或通过 `sb` 重装，再重新启用全局落地。恢复前不要使用分流、端口、证书等修改菜单。

### B. 替换 sb 菜单脚本（持久）

```bash
sudo cp /usr/bin/sb /usr/bin/sb.bak.$(date +%Y%m%d)
sudo cp sb.sh /usr/bin/sb
sudo chmod +x /usr/bin/sb
sudo sb
# WARP-plus-Socks5 菜单：
#   2 = 多地区 Psiphon（成功后会自动 ensure_global_socks_exit）
#   4 = 仅启用全局落地（不重装 Psiphon）
```

补丁挂载点：

1. Psiphon / 本地 Warp socks **获取 IP 成功后**自动 `ensure_global_socks_exit`
2. **切换 sing-box 内核成功后**若 sbwpph 在跑则自动恢复 `final`
3. 菜单新增 **4：仅启用全局落地**
4. 停止 sbwpph 或启动失败时自动 `restore_direct_exit`

注意：`sb` 菜单内的「更新脚本」会从上游下载 `sb.sh`，覆盖本补丁；更新后需重新执行上面的替换步骤。

## 与上游的关系

- 协议安装、节点分享、Argo 等仍来自上游脚本逻辑
- 本 fork 只增强「socks 落地」闭环，避免用户误以为「选了 GB 就会全局 GB」
- 上游若更新 `sb.sh`，可重新执行：

```bash
curl -fsSL -o sb.upstream.sh https://raw.githubusercontent.com/yonggekkk/sing-box-yg/main/sb.sh
python3 scripts/patch_sb_sh.py sb.upstream.sh -o sb.sh
```

## License

上游 sing-box-yg 以其仓库为准。本仓库新增补丁与文档按 MIT 许可。
