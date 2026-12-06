"""登录与拼图签发共用服务端配置，客户端输入不能改变验证码策略。"""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.common.enums import EnvironmentEnum
from app.config.setting import settings

CAPTCHA = "/system/auth/captcha/get"
LOGIN = "/system/auth/login"


@pytest.mark.parametrize(
    ("environment", "host", "configured", "expected"),
    [
        (EnvironmentEnum.DEV, "127.0.0.1", False, False),
        (EnvironmentEnum.DEV, "::1", False, False),
        (EnvironmentEnum.DEV, "127.0.0.1", True, True),
        (EnvironmentEnum.DEV, "0.0.0.0", False, True),
        (EnvironmentEnum.PROD, "127.0.0.1", False, True),
        (EnvironmentEnum.PROD, "0.0.0.0", False, True),
    ],
)
def test_captcha_enable_agrees_with_login(test_client, monkeypatch, environment, host, configured, expected):
    monkeypatch.setattr(settings, "ENVIRONMENT", environment)
    monkeypatch.setattr(settings, "SERVER_HOST", host)
    monkeypatch.setattr(settings, "CAPTCHA_ENABLE", configured)
    headers = {"Referer": "https://untrusted.invalid/docs", "X-Captcha-Enable": "false"}
    captcha = test_client.get(CAPTCHA, params={"captcha_enable": "false"}, headers=headers)
    assert captcha.json()["data"]["enable"] is expected
    assert bool(captcha.json()["data"]["key"]) is expected

    login = test_client.post(
        LOGIN,
        params={"captcha_enable": "false"},
        headers=headers,
        data={"username": "super", "password": "intentionally-wrong", "captcha_enable": "false"},
    ).json()
    assert login["msg"] == ("验证码不能为空" if expected else "账号或密码错误")
    assert not login.get("data")


def test_production_unverified_challenge_does_not_issue_token(test_client: TestClient, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", EnvironmentEnum.PROD)
    monkeypatch.setattr(settings, "CAPTCHA_ENABLE", False)
    key = test_client.get(CAPTCHA).json()["data"]["key"]
    login = test_client.post(LOGIN, data={"username": "super", "password": "intentionally-wrong", "captcha_key": key}).json()
    assert login["msg"] == "请先完成滑块验证"
    assert not login.get("data")


def test_prod_cli_selects_environment_before_settings_import():
    probe = """
from typer.testing import CliRunner
import main

def check_startup(**kwargs):
    from app.config.setting import settings
    assert settings.ENVIRONMENT.value == "prod"
    assert settings.captcha_required is True

main.uvicorn.run = check_startup
result = CliRunner().invoke(main.perffast_cli, ["run", "--env=prod"])
if result.exception:
    raise result.exception
assert result.exit_code == 0
"""
    subprocess.run(
        [sys.executable, "-c", probe],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "ENVIRONMENT": "dev", "CAPTCHA_ENABLE": "false", "SERVER_HOST": "127.0.0.1"},
        check=True,
        timeout=30,
    )
