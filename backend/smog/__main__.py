"""Командная строка: python -m smog <команда>.

    demo                 сгенерировать демо-данные, обучить модель, выпустить прогноз
    backfill --days 120  загрузить историю реальных данных (нужен интернет, лучше с ключом OpenAQ)
    collect              один цикл сбора свежих показаний
    weather              обновить прогноз погоды и CAMS
    train                обучить модель на данных из базы
    forecast             выпустить прогноз
    tick                 один такт автопилота: сам решает, что пора сделать (для расписания)
    export --out DIR     выгрузить прогноз и данные в JSON для статического сайта
    serve                запустить веб-сервер (API + сайт)
"""
import argparse
import json
import logging
import os
from pathlib import Path

from smog import pipeline
from smog.config import get_settings


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m smog", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo")
    demo.add_argument("--days", type=int, default=400)
    backfill = sub.add_parser("backfill")
    backfill.add_argument("--days", type=int, default=120)
    backfill.add_argument("--sensor-community-archive", action="store_true",
                          help="ещё и архив sensor.community (медленно: файл на каждый датчик и день)")
    for name in ("collect", "weather", "train", "forecast"):
        sub.add_parser(name)
    tick = sub.add_parser("tick")
    tick.add_argument("--github-output", action="store_true",
                      help="записать changed=true|false в $GITHUB_OUTPUT для следующих шагов workflow")
    export = sub.add_parser("export")
    export.add_argument("--out", type=Path, required=True)
    serve = sub.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    if args.command == "demo":
        os.environ["SMOG_MODE"] = "demo"
    settings = get_settings()

    if args.command == "serve":
        import uvicorn
        uvicorn.run("smog.api:app", host=args.host, port=args.port)
        return
    if args.command == "demo":
        metrics = pipeline.build_demo(settings, days=args.days)
        print(json.dumps(metrics["by_horizon"], ensure_ascii=False, indent=2))
        return
    if args.command == "tick":
        from smog.autopilot import tick as run_tick
        result = run_tick(settings)
        if args.github_output and os.getenv("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
                out.write(f"changed={'true' if result.changed else 'false'}\n"
                          f"more={'true' if result.more else 'false'}\n"
                          f"steps={','.join(result.steps)}\n")
        return
    if args.command == "export":
        from smog.export import export_site
        print(json.dumps(export_site(settings, args.out), ensure_ascii=False))
        return

    conn, districts = pipeline.context(settings)
    if args.command == "backfill":
        pipeline.backfill(settings, conn, districts, args.days, args.sensor_community_archive)
    elif args.command == "collect":
        print(f"Новых показаний: {pipeline.collect(settings, conn, districts)}")
    elif args.command == "weather":
        pipeline.refresh_weather_and_cams(settings, conn, districts)
    elif args.command == "train":
        metrics = pipeline.train_model(settings, conn, districts)
        print(json.dumps(metrics["by_horizon"], ensure_ascii=False, indent=2))
    elif args.command == "forecast":
        pipeline.issue_forecast(settings, conn, districts)


if __name__ == "__main__":
    main()
