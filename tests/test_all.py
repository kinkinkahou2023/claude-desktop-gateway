"""单元测试：URL 规则、模型解析、路径定位。

运行：  python -m pytest tests/ -v
或：    python tests/test_all.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from claude_desktop_gateway import models, paths, urlrules  # noqa: E402


def test_https_any_host_allowed() -> None:
    for url in (
        "https://10.0.0.14:8443",
        "https://example.com",
        "https://192.168.1.50:443/gateway",
    ):
        assert urlrules.validate_gateway_url(url) == url


def test_http_loopback_allowed() -> None:
    for url in (
        "http://127.0.0.1:18080",
        "http://localhost:18080",
        "http://[::1]:18080",
    ):
        assert urlrules.validate_gateway_url(url) == url


def test_http_lan_rejected() -> None:
    for url in (
        "http://10.0.0.14:8686",
        "http://192.168.1.50:8080",
        "http://example.com",
    ):
        try:
            urlrules.validate_gateway_url(url)
        except urlrules.UrlRejected as e:
            assert "https" in e.reason
        else:
            raise AssertionError(f"{url} 应当被拒绝")


def test_other_schemes_rejected() -> None:
    for url in ("ftp://x/y", "ws://10.0.0.14:8686", "gopher://a"):
        try:
            urlrules.validate_gateway_url(url)
        except urlrules.UrlRejected:
            pass
        else:
            raise AssertionError(f"{url} 应当被拒绝")


def test_missing_scheme_becomes_https() -> None:
    assert urlrules.validate_gateway_url("10.0.0.14:8443") == "https://10.0.0.14:8443"


def test_empty_rejected() -> None:
    try:
        urlrules.validate_gateway_url("")
    except urlrules.UrlRejected:
        pass
    else:
        raise AssertionError("空 URL 应当被拒绝")


def test_explain_mentions_verdict() -> None:
    assert "OK" in urlrules.explain("https://10.0.0.14:8443")
    assert "会被拒绝" in urlrules.explain("http://10.0.0.14:8686")


# --------------------------------------------------------------- models
def test_model_plain() -> None:
    assert models.parse("qwen3.6-35b") == ["qwen3.6-35b"]


def test_model_1m() -> None:
    out = models.parse("qwen3.6-35b,1m")
    assert out == [{"name": "qwen3.6-35b", "supports1m": True, "prefer1m": True}]


def test_model_1m_extra() -> None:
    out = models.parse("qwen3.6-35b,1m-extra")
    assert out == [{"name": "qwen3.6-35b", "supports1m": True}]


def test_model_behaves_as() -> None:
    out = models.parse("my-alias,as=claude-sonnet-5")
    assert out == [{"name": "my-alias", "behavesAs": "claude-sonnet-5"}]


def test_model_label_and_effort() -> None:
    out = models.parse("m,label=Qwen 3.6,effort=max")
    assert out == [{"name": "m", "labelOverride": "Qwen 3.6", "maxEffort": "max"}]


def test_models_multiple() -> None:
    out = models.parse("a,1m;b,as=claude-sonnet-5")
    assert len(out) == 2
    assert out[0]["supports1m"] is True
    assert out[1]["behavesAs"] == "claude-sonnet-5"


def test_model_bad_option() -> None:
    try:
        models.parse("a,bogus")
    except models.ModelSpecError:
        pass
    else:
        raise AssertionError("未知选项应当报错")


def test_model_bad_effort() -> None:
    try:
        models.parse("a,effort=ultra")
    except models.ModelSpecError:
        pass
    else:
        raise AssertionError("非法 effort 应当报错")


# ---------------------------------------------------------------- paths
def test_windows_user_data_path() -> None:
    d = paths.user_data_dir()
    assert d.name == "Claude-3p"
    if sys.platform == "win32":
        # %LOCALAPPDATA%\Claude-3p  ->  ...\AppData\Local\Claude-3p
        assert d.parent.name.lower() == "local"
        assert d.parent.parent.name.lower() == "appdata"
    elif sys.platform == "darwin":
        assert "Application Support" in str(d)
    else:
        assert str(d).startswith(str(Path.home()))


def test_config_library_paths() -> None:
    assert paths.config_library_dir().name == "configLibrary"
    assert paths.meta_path().name == "_meta.json"
    assert paths.entry_path("abc").name == "abc.json"


def test_env_override() -> None:
    import os
    old = os.environ.get("CLAUDE_USER_DATA_DIR")
    os.environ["CLAUDE_USER_DATA_DIR"] = "/tmp/custom-claude"
    try:
        assert str(paths.user_data_dir()) == str(Path("/tmp/custom-claude"))
    finally:
        if old is None:
            os.environ.pop("CLAUDE_USER_DATA_DIR", None)
        else:
            os.environ["CLAUDE_USER_DATA_DIR"] = old


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for fn in fns:
        try:
            fn()
            print(f"  PASS  {fn.__name__}")
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"  FAIL  {fn.__name__}: {e}")
    print(f"\n{len(fns) - failed}/{len(fns)} 通过")
    sys.exit(1 if failed else 0)
