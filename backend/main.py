import os
from typing import Annotated, Literal

import typer
import uvicorn
from alembic import command
from alembic.config import Config
from typer.main import Typer

perffast_cli: Typer = typer.Typer()
alembic_cfg: Config = Config(file_="alembic.ini")
EnvironmentOption = Annotated[Literal["dev", "prod"], typer.Option("--env", envvar="ENVIRONMENT")]


@perffast_cli.command(
    name="run",
    help="启动 PerfFast 服务, 运行 python(或uv run) main.py run --env=dev 不加参数默认 dev 环境",
)
def run(
    env: EnvironmentOption = "dev",
) -> None:
    """按指定环境加载配置并启动 Uvicorn（dev 环境 DEBUG=True 自动开启 reload）。

    参数:
    - env: 运行环境，对应 `--env`。

    返回:
    - None
    """
    os.environ["ENVIRONMENT"] = env

    from app.utils.banner import worship

    typer.secho(message=f"{worship()}", fg=typer.colors.GREEN)
    from app.config.path_conf import BASE_DIR
    from app.config.setting import settings

    uvicorn.run(
        app="app:create_app",
        factory=True,
        host=settings.SERVER_HOST,
        port=settings.SERVER_PORT,
        reload=settings.DEBUG,
        # 未安装 watchfiles 时 uvicorn 退化为 StatReload：每 0.25s 递归扫描 reload_dirs，
        # 默认扫整个 backend（含 .venv 上万文件）会把一个核跑满；限定到 app/ 后只扫业务代码。
        reload_dirs=[str(BASE_DIR / "app")] if settings.DEBUG else None,
        workers=settings.WORKERS,
        log_config=None,
        timeout_graceful_shutdown=5,
    )


@perffast_cli.command(
    name="revision",
    help="生成新的 Alembic 迁移脚本, 运行 python(或uv run) main.py revision --env=dev",
)
def revision(
    env: EnvironmentOption = "dev",
    message: Annotated[str, typer.Option("--message", "-m", help="迁移说明（进入迁移文件名 slug）")] = "迁移脚本",
) -> None:
    """使用 Alembic 自动生成迁移脚本（autogenerate）。

    参数:
    - env: 运行环境，用于加载对应数据库模型元数据。
    - message (str): 迁移说明，写入迁移文件 message 与文件名 slug。

    返回:
    - None
    """
    os.environ["ENVIRONMENT"] = env
    command.revision(config=alembic_cfg, autogenerate=True, message=message)
    typer.echo(message="迁移脚本已生成")


@perffast_cli.command(
    name="upgrade",
    help="应用最新的 Alembic 迁移, 运行 python(或uv run) main.py upgrade --env=dev",
)
def upgrade(
    env: EnvironmentOption = "dev",
) -> None:
    """将数据库升级到 Alembic 最新版本（head）。

    参数:
    - env: 运行环境。

    返回:
    - None
    """
    os.environ["ENVIRONMENT"] = env
    command.upgrade(config=alembic_cfg, revision="head")
    typer.echo(message="所有迁移已应用。")


if __name__ == "__main__":
    perffast_cli()
