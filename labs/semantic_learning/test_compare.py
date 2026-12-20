"""Offline comparison-runner regressions. No weights, Internet or GPU needed."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import compare
import run
from test_engine import item, model_plan


class CompareTest(unittest.TestCase):
    def test_isolated_cli_outside_project_with_spaces(self):
        with tempfile.TemporaryDirectory(prefix="AlexIA test ") as cwd:
            r=subprocess.run([sys.executable,"-I","-B",str(Path(compare.__file__).resolve()),"--help"],
                             cwd=cwd,capture_output=True,text=True,timeout=30)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertIn("--executar",r.stdout)
            self.assertIn("--somente-4b",r.stdout)

    def test_hash_failure_no_original_write(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"8B.gguf"
            path.write_bytes(b"partial")
            with self.assertRaisesRegex(ValueError,"SHA-256"):
                compare.verify(path,compare.CURRENT)
            self.assertEqual(path.read_bytes(),b"partial")

    def test_verified_small_file_download(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"4B.gguf"
            def curl(args):
                self.assertIn("--continue-at",args)
                Path(args[-2]).write_bytes(b"example")
                return Mock(returncode=0)
            with patch.dict(compare.DIGESTS,{compare.NEW:hashlib.sha256(b"example").hexdigest()}), \
                    patch("compare.shutil.which",return_value="curl.exe"), \
                    patch("compare.shutil.disk_usage",return_value=Mock(free=4000000000)), \
                    patch("compare.subprocess.run",side_effect=curl):
                result=compare.download(path)
            self.assertEqual(result["path"],str(path))
            self.assertEqual(path.read_bytes(),b"example")
            self.assertFalse(path.with_suffix(".gguf.partial").exists())

    def test_semantic_scoring_detects_extras_review_and_wrong_property(self):
        chat=json.dumps(dict(action="chat",reply="Por nada!"))
        q=Mock(side_effect=[chat,chat,model_plan(item("Rebecca")),
                            model_plan(item("Python",review=True),item("Linux")),
                            model_plan(item("Canadá")),
                            model_plan(item("Linux"),dict(item("Austrália"),property="capital")),
                            model_plan(dict(item("Canoa Quebrada"),property="município"))])
        scores=compare.probes(q)
        self.assertEqual([x for x in scores if not scores[x]["ok"]],["homonimo","mudanca"])
        self.assertTrue(scores["correcao"]["ok"])
        self.assertIn("historical_target_discarded",scores["correcao"]["events"])
        self.assertEqual(len(scores["correcao"]["targets"]),1)
        self.assertTrue(all(s["events"][0]=="sinapse_lookup" for s in scores.values()))
        self.assertTrue(all({"message","history","last_targets","supplied_sources"}<=set(c.args[2])
                            for c in q.call_args_list if c.args[0]=="interpret"))

    def test_repeat_fixture_uses_latest_valid_report_and_no_answers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            fixture=dict(zip(compare.FIXTURE_FIELDS,["Z"+"a"*7,"Z"+"b"*7,"Z"+"c"*7,"Z"+"d"*7,"Z"+"e"*7]))
            for label,data in (("comparacao-20261220-170000-000001",
                                {"models":{compare.NEW:{"fixture":fixture,"answer":"ignore"}}}),
                               ("comparacao-20261220-170001-000001",{"models":{}})):
                p=root/label
                p.mkdir()
                (p/"report.json").write_text(json.dumps(data),encoding="utf-8")
            spec,source=compare.previous_fixture(root)
            self.assertEqual(spec,fixture)
            self.assertEqual(source,"comparacao-20261220-170000-000001")

    def test_metrics_no_gpu_is_unknown(self):
        sample=dict(ram_mb=5000,vram_mb=None,cpu=12,gpu=None,ram_reserve=True,vram_reserve=None)
        r=compare.metrics([sample,dict(sample,ram_mb=7500,ram_reserve=False),sample])
        self.assertIsNone(r["peak_vram_mb"])
        self.assertIsNone(r["vram_reserve"])
        self.assertFalse(r["ram_reserve"])
        self.assertEqual(r["delta_ram_mb"],2500)

    def test_model_switch_and_request_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            model=root/"Qwen3.5-4B.gguf"
            model.write_bytes(b"4B")
            config=root/"Configuracoes"/"local_model.json"
            config.parent.mkdir()
            config.write_text("{}",encoding="utf-8")
            desc=dict(path=str(model),name="4B",size=2,mtime=model.stat().st_mtime_ns)
            statuses=[dict(server_running=False),dict(runtime_installed=True,model_installed=True,
                      model_path=str(model),server_running=False),dict(provider_ready=True,server_build_info="test")]
            port=run.PORT
            with patch.object(run.local,"get_local_status",side_effect=statuses), \
                    patch.object(run.local,"_process",Mock()),patch.object(run.local,"ensure_local_server"), \
                    patch.object(run.local,"_post_server_json",return_value={"input_tokens":42}) as post, \
                    patch("run.guard_resources"):
                with run.runtime(root,root,True,desc):
                    self.assertTrue(run.local._inspect_model_file(model)["looks_complete"])
                    self.assertEqual(run.local._count_prompt_tokens([],run.PORT),42)
                    request=post.call_args.args[2]
                    self.assertEqual(request["model"],"4B")
                    self.assertFalse(request["chat_template_kwargs"]["enable_thinking"])
                    model.write_bytes(b"changed")
                    with self.assertRaisesRegex(ValueError,"changed_model"):
                        run.local._inspect_model_file(model)
            self.assertEqual(run.PORT,port)
            self.assertFalse(run.local._inspect_model_file(model)["looks_complete"])
            self.assertEqual(config.read_bytes(),b"{}")
