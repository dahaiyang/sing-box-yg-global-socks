"""Offline tests: python3 -m unittest discover -s tests

Configs are rendered from the templates inside sb.sh into a temp directory;
nothing under /etc is read or written and no service is touched.
"""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import apply_global_socks_exit as apply  # noqa: E402
import patch_sb_sh  # noqa: E402

SB = (ROOT / "sb.sh").read_text(encoding="utf-8")
TAGS = {"sb10.json": "socks-IPv4-out", "sb11.json": "socks-out"}
VARS = """
port_vl_re=10001 port_vm_ws=10002 port_hy2=10003 port_tu=10004 port_an=10005
uuid=u ym_vl_re=example.com ym_vm_ws=example.com private_key=k short_id=ab
tlsyn=false ipv=prefer_ipv4 endip=192.0.2.1 v6=2001:db8::1 pvk=k res='[1,2,3]'
"""


def template(name):
    m = re.search(rf"^cat > /etc/s-box/{name} <<EOF\n.*?^EOF\n", SB, re.S | re.M)
    script = VARS + m.group(0).replace(f"cat > /etc/s-box/{name}", "cat")
    return subprocess.run(
        ["bash", "-c", script], check=True, stdout=subprocess.PIPE
    ).stdout.decode()


class EditTest(unittest.TestCase):
    def test_enable_keeps_layout_and_restore_undoes_it(self):
        for name, tag in TAGS.items():
            with self.subTest(name):
                src = template(name)
                on, final = apply.fix_text(src)
                self.assertEqual(final, tag)
                route = json.loads(on)["route"]
                self.assertEqual(route["final"], tag)
                self.assertEqual(route["rules"][-1]["outbound"], tag)
                a, b = src.split("\n"), on.split("\n")
                self.assertEqual(len(a), len(b))
                # only `"route":{` and the catch-all outbound may differ
                self.assertEqual(sum(x != y for x, y in zip(a, b)), 2)
                self.assertTrue(apply.layout_ok(on))
                self.assertEqual(apply.fix_text(on)[0], on)

                off, final = apply.fix_text(on, restore=True)
                self.assertEqual(final, "direct")
                rules = json.loads(src)["route"]["rules"]
                self.assertEqual(json.loads(off)["route"]["rules"], rules)
                self.assertEqual(apply.fix_text(src, restore=True)[0], src)

    def test_sb_sh_split_routing_edits_still_land(self):
        """Replay the `sed -i "<n>s/.*/...` edits found in sb.sh."""
        edits = re.findall(r'^sed -i "(\d+)s/\.\*/\$\w+/" (.*)$', SB, re.M)
        self.assertGreater(len(edits), 10)
        for name in TAGS:
            lines = apply.fix_text(template(name))[0].split("\n")
            for num, files in edits:
                if name in files:
                    self.assertEqual(lines[int(num) - 1], '"yg_kkk"', (name, num))
                    lines[int(num) - 1] = '"example.org"'
            json.loads("\n".join(lines))

    def test_user_rules_are_kept(self):
        cfg = json.loads(template("sb10.json"))
        rules = cfg["route"]["rules"]
        rules[1]["geosite"] = ["netflix"]  # domain_suffix still yg_kkk
        rules.insert(1, {"domain": ["a.b"], "network": "tcp,udp", "outbound": "direct"})
        new = json.loads(apply.fix_text(json.dumps(cfg))[0])["route"]["rules"]
        self.assertEqual(new[:-1], rules[:-1])

    def test_no_socks_outbound_is_an_error(self):
        with self.assertRaises(apply.ConfigError):
            apply.fix_text('{"outbounds":[{"tag":"direct"}],"route":{}}')


class ShellTest(unittest.TestCase):
    def test_sb_sh_embeds_current_helper(self):
        self.assertIn(patch_sb_sh.build_helper(), SB)

    def run_helper(self, d, call, running=True, check_ok=True):
        core = d / "sing-box"
        core.write_text(f"#!/bin/sh\nexit {0 if check_ok else 1}\n")
        core.chmod(0o755)
        script = (
            "red(){ echo \"$1\"; }; green(){ echo \"$1\"; }; yellow(){ echo \"$1\"; }\n"
            f"pgrep(){{ return {0 if running else 1}; }}\n"
            f"restartsb(){{ echo x >> '{d}/restarts'; }}\n"
            + patch_sb_sh.build_helper().replace("/etc/s-box", str(d))
            + f"\n{call}\n"
        )
        subprocess.run(["bash", "-c", script], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT)
        log = d / "restarts"
        return len(log.read_text().split()) if log.exists() else 0

    def test_enable_stop_cycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for name in TAGS:
                (d / name).write_text(template(name))
            (d / "sb.json").write_text(template("sb11.json"))

            def finals():
                return [json.loads((d / n).read_text())["route"].get("final")
                        for n in ("sb.json", "sb10.json", "sb11.json")]

            self.assertEqual(self.run_helper(d, "restore_direct_exit"), 0)
            self.assertEqual(finals(), [None] * 3)
            self.run_helper(d, "ensure_global_socks_exit", running=False)
            self.assertEqual(finals(), [None] * 3)
            self.assertEqual(self.run_helper(d, "ensure_global_socks_exit"), 1)
            self.assertEqual(finals(), ["socks-out", "socks-IPv4-out", "socks-out"])
            self.assertEqual(self.run_helper(d, "restore_direct_exit"), 2)
            self.assertEqual(finals(), ["direct"] * 3)
            # failed `sing-box check`: undone, no restart
            n = self.run_helper(d, "ensure_global_socks_exit", check_ok=False)
            self.assertEqual(n, 2)
            self.assertEqual(finals(), ["direct"] * 3)


if __name__ == "__main__":
    unittest.main()
