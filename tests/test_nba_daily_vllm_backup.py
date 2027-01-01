"""2027-01-01 备用写手：智谱免费链全失败后才调 System Duo（vllm-sr/auto）。

全部 mock，不联网、不调真实接口、无真实 key。
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
sys.path.insert(0, os.path.dirname(__file__))
import nba_daily as nd  # noqa: E402
from test_nba_daily_audit20261223 import NOW, _data_with_sec3  # noqa: E402

VKEY = "vsr-test-secret-key-123"


class _R:
    def __init__(self, code=200, payload=None, text="", headers=None,
                 model="vllm-sr/auto"):
        self.status_code, self.text = code, text
        self.headers = headers or {}
        self._payload, self._model = payload, model

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        content = (json.dumps(self._payload, ensure_ascii=False)
                   if isinstance(self._payload, dict) else (self._payload or ""))
        return {"model": self._model,
                "choices": [{"message": {"content": content}}]}


def _setup(monkeypatch, vllm=True, glm=True):
    nd.SOURCE_STATUS.clear()
    if glm:
        monkeypatch.setenv("LLM_API_KEY", "glm-mock")
    else:
        monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODELS", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    if vllm:
        monkeypatch.setenv("VLLM_SR_API_KEY", VKEY)
    else:
        monkeypatch.delenv("VLLM_SR_API_KEY", raising=False)


def _glm_fail_then(vllm_resp, calls):
    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append((url, json.get("model"), dict(headers or {})))
        if "vllm-sr.ai" in url:
            if isinstance(vllm_resp, Exception):
                raise vllm_resp
            return vllm_resp
        return _R(429, text='{"error":{"code":"1305","message":"访问量过大"}}')
    return fake_post


def test_glm_all_fail_then_vllm_used(monkeypatch, capsys):
    _setup(monkeypatch)
    data = _data_with_sec3()
    fb = nd.template_narrative(NOW.date(), data)
    payload = {"summary": fb["summary"], "sec3_items": [
        {"id": "s3-1", "subhead": "杜兰特代言解约",
         "body": "耐克官方宣布与杜兰特终止合作，双方结束代言关系"}]}
    calls = []
    resp = _R(200, payload, headers={"x-vsr-selected-model": "qwen4-35b-a3b"})
    monkeypatch.setattr(nd.requests, "post", _glm_fail_then(resp, calls))
    out = nd.llm_narrative(NOW.date(), data, fb)
    glm_models = [m for u, m, _ in calls if "bigmodel" in u]
    assert glm_models == nd.ZHIPU_FREE_CHAIN  # 先把智谱四个都试完
    vcalls = [c for c in calls if "vllm-sr.ai" in c[0]]
    assert len(vcalls) == 1  # 只试一次
    url, model, hdrs = vcalls[0]
    assert url == "https://app.vllm-sr.ai/v1/chat/completions"
    assert model == "vllm-sr/auto" and hdrs["Authorization"] == f"Bearer {VKEY}"
    assert out["source"] == "llm:vllm-sr/auto→qwen4-35b-a3b"
    assert "成功" in nd.SOURCE_STATUS["LLM备用System Duo"]
    # 同一套校验：ID 锚定、来源由代码拼接
    joined = "".join(out["sec3_items"])
    assert "（来源：直播吧）" in joined
    assert VKEY not in capsys.readouterr().out
    assert VKEY not in json.dumps(nd.SOURCE_STATUS, ensure_ascii=False)


def test_vllm_output_same_validation_numbers(monkeypatch):
    _setup(monkeypatch)
    data = _data_with_sec3()
    fb = nd.template_narrative(NOW.date(), data)
    calls = []
    resp = _R(200, {"summary": "詹姆斯一夜砍下99分刷新纪录，湖人110比100取胜。"})
    monkeypatch.setattr(nd.requests, "post", _glm_fail_then(resp, calls))
    out = nd.llm_narrative(NOW.date(), data, fb)
    assert out["source"].startswith("llm:vllm-sr/auto")
    assert out["summary"] == fb["summary"]  # 白名单外数字照样回退


def test_no_vllm_key_behaviour_unchanged(monkeypatch):
    _setup(monkeypatch, vllm=False)
    data = _data_with_sec3()
    fb = nd.template_narrative(NOW.date(), data)
    calls = []
    monkeypatch.setattr(nd.requests, "post",
                        _glm_fail_then(_R(200, {"summary": "x"}), calls))
    out = nd.llm_narrative(NOW.date(), data, fb)
    assert not any("vllm-sr.ai" in c[0] for c in calls)
    assert out["source"].startswith("template（LLM失败：")
    assert "vllm" not in out["source"]
    assert "LLM备用System Duo" not in nd.SOURCE_STATUS


def test_no_keys_at_all_unchanged(monkeypatch):
    _setup(monkeypatch, vllm=False, glm=False)
    data = _data_with_sec3()
    fb = nd.template_narrative(NOW.date(), data)
    monkeypatch.setattr(nd.requests, "post",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("不应联网")))
    out = nd.llm_narrative(NOW.date(), data, fb)
    assert out["source"] == "template（未配置LLM_API_KEY）"


def test_glm_success_never_calls_vllm(monkeypatch):
    _setup(monkeypatch)
    data = _data_with_sec3()
    fb = nd.template_narrative(NOW.date(), data)
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(url)
        return _R(200, {"summary": fb["summary"]})
    monkeypatch.setattr(nd.requests, "post", fake_post)
    out = nd.llm_narrative(NOW.date(), data, fb)
    assert out["source"] == "llm:glm-4.7-flash"
    assert not any("vllm-sr.ai" in u for u in calls)


def test_vllm_429_falls_back_to_template_with_reason(monkeypatch):
    _setup(monkeypatch)
    data = _data_with_sec3()
    fb = nd.template_narrative(NOW.date(), data)
    calls = []
    resp = _R(429, text=f'{{"error":{{"code":"rate_limit_exceeded","k":"{VKEY}"}}}}')
    monkeypatch.setattr(nd.requests, "post", _glm_fail_then(resp, calls))
    out = nd.llm_narrative(NOW.date(), data, fb)
    assert sum("vllm-sr.ai" in c[0] for c in calls) == 1  # 无重试循环
    assert out["source"].startswith("template（LLM失败：")
    assert "glm-4.7-flash" in out["source"] or "glm" in out["source"]
    st = nd.SOURCE_STATUS["LLM备用System Duo"]
    assert "失败" in st and "429" in st
    assert VKEY not in st and VKEY not in out["source"]
    assert "vllm-sr/auto" in nd.SOURCE_STATUS["LLM叙述"]


def test_vllm_timeout_and_bad_json_fall_back(monkeypatch):
    for vresp in (TimeoutError("read timed out"), _R(200, "不是JSON"),
                  _R(200, "")):
        _setup(monkeypatch)
        data = _data_with_sec3()
        fb = nd.template_narrative(NOW.date(), data)
        calls = []
        monkeypatch.setattr(nd.requests, "post", _glm_fail_then(vresp, calls))
        out = nd.llm_narrative(NOW.date(), data, fb)
        assert out["source"].startswith("template（LLM失败：")
        assert "失败" in nd.SOURCE_STATUS["LLM备用System Duo"]


def test_only_vllm_key_configured_uses_backup(monkeypatch):
    _setup(monkeypatch, glm=False)
    data = _data_with_sec3()
    fb = nd.template_narrative(NOW.date(), data)
    calls = []
    monkeypatch.setattr(nd.requests, "post",
                        _glm_fail_then(_R(200, {"summary": fb["summary"]}), calls))
    out = nd.llm_narrative(NOW.date(), data, fb)
    assert [c[0] for c in calls] == ["https://app.vllm-sr.ai/v1/chat/completions"]
    assert out["source"] == "llm:vllm-sr/auto"
