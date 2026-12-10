import argparse
import json
import logging
import os
import sqlite3
import sys
from pathlib import Path

from . import service
from .api import STATIC, serve
from .collect import MAX_IMPORT, collect, import_records, parse_import, ready
from .db import db_path, init, load_env
from . import jobs
from .demo import seed
from .intelligence import analyze
from .network import NetworkError
from .storage import copy_database, lock, verify


def parser():
    cli = argparse.ArgumentParser(prog="wdte", description="WDTE 2.0 · Inteligência de oportunidades")
    sub = cli.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="cria e migra o banco")
    sub.add_parser("doctor", help="verifica banco, dashboard e configuração")
    collection = sub.add_parser("collect", help="executa coletores autorizados")
    collection.add_argument("--source")
    analysis = sub.add_parser("analyze", help="analisa documentos pendentes")
    analysis.add_argument("--all", action="store_true")
    for name in ("rank", "search"):
        command = sub.add_parser(name, help="lista oportunidades" if name == "rank" else "busca oportunidades")
        if name == "search":
            command.add_argument("query")
        command.add_argument("--origin", choices=["LIVE", "IMPORT", "MOCK"])
        command.add_argument("--limit", type=int, default=20)
        command.add_argument("--min-score", type=int, default=0)
    sub.add_parser("sources", help="lista fontes e estados")
    configure = sub.add_parser("source-config",
                               help="configura feed, consulta, busca no GitHub ou unidade Trustpilot")
    configure.add_argument("source")
    group = configure.add_mutually_exclusive_group(required=True)
    group.add_argument("--url")
    group.add_argument("--query")
    group.add_argument("--business-unit-id", dest="business_unit_id")
    configure.add_argument("--labels", help="labels do GitHub separadas por vírgula")
    configure.add_argument("--min-reactions", type=int, default=None)
    configure.add_argument("--repos", help="repositórios do GitHub separados por vírgula")
    imp = sub.add_parser("import", help="importa CSV ou JSON")
    imp.add_argument("file", type=Path)
    imp.add_argument("--source", default="import")
    sub.add_parser("demo", help="insere dados MOCK e roda análise")
    report = sub.add_parser("report", help="gera relatório Markdown")
    report.add_argument("--period", choices=["daily", "weekly"], default="weekly")
    report.add_argument("--output", type=Path)
    export = sub.add_parser("export", help="exporta plano de MVP")
    export.add_argument("id", type=int)
    export.add_argument("--output", type=Path)
    web = sub.add_parser("dashboard", help="inicia o dashboard local")
    web.add_argument("--port", type=int, default=8765)
    worker = sub.add_parser("worker", help="executa a automação recorrente")
    worker.add_argument("--once", action="store_true")
    backup = sub.add_parser("backup", help="cria cópia consistente e verifica integridade")
    backup.add_argument("file", type=Path)
    restore = sub.add_parser("restore", help="restaura cópia SQLite verificada")
    restore.add_argument("file", type=Path)
    restore.add_argument("--replace", action="store_true")
    telegram = sub.add_parser("telegram", help="diagnóstico do Telegram")
    telegram.add_argument("action", choices=["test"])
    sub.add_parser("ai-doctor", help="valida o gateway OpenAI-compatible (NEXUS)")
    sub.add_parser("auth-token", help="mostra o token de operador (uso local)")
    evaluation = sub.add_parser("eval", help="avalia o detector no corpus rotulado")
    evaluation.add_argument("--split", default="eval", choices=["dev", "eval", "all", "holdout"])
    queue = sub.add_parser("queue", help="inspeciona ou drena a fila de tarefas")
    queue.add_argument("action", nargs="?", default="list", choices=["list", "drain"])
    queue.add_argument("--limit", type=int, default=4)
    return cli


def print_json(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def doctor():
    from .telegram import configured
    verify(db_path())
    return {"database": str(db_path()), "integrity": "ok", "dashboard_built": (STATIC / "index.html").exists(),
            "python": sys.version.split()[0], "telegram_configured": configured(),
            "connectors": {row["id"]: {"configured": ready(row["kind"], row["config"]), "status": row["status"]}
                           for row in service.sources()}}


def run(args):
    cmd = args.command
    if cmd == "restore":
        with lock(exclusive=True):
            verify(args.file)
            print(copy_database(args.file, db_path(), overwrite=args.replace))
        return 0
    with lock():
        init()
        if cmd == "init":
            print(db_path())
        elif cmd == "doctor":
            print_json(doctor())
        elif cmd == "collect":
            rows = collect(args.source)
            print_json(rows)
            if not rows or any(row["status"] != "LIVE" for row in rows):
                return 3
        elif cmd == "analyze":
            totals = {"scanned": 0, "problems": 0, "opportunities": 0, "batches": 0}
            while True:
                batch = analyze()
                if batch["scanned"]:
                    totals["batches"] += 1
                    for key in batch:
                        totals[key] += batch[key]
                if not args.all or not batch["scanned"]:
                    break
            print_json(totals)
        elif cmd in {"rank", "search"}:
            print_json(service.query_page("opportunities", q=getattr(args, "query", ""), size=args.limit,
                                          origin=args.origin or "", minimum=args.min_score))
        elif cmd == "sources":
            print_json(service.sources())
        elif cmd == "source-config":
            payload = {"url": args.url or "", "query": args.query or "",
                       "business_unit_id": args.business_unit_id or ""}
            if args.labels:
                payload["labels"] = [v.strip() for v in args.labels.split(",") if v.strip()]
            if args.repos:
                payload["repos"] = [v.strip() for v in args.repos.split(",") if v.strip()]
            if args.min_reactions is not None:
                payload["min_reactions"] = args.min_reactions
            print_json(service.configure_source(args.source, payload))
        elif cmd == "import":
            with args.file.open("rb") as file:
                records = parse_import(file.read(MAX_IMPORT + 1), args.file.suffix.lower().lstrip("."))
            result = import_records(records, source=args.source)
            print_json(result)
            if result["rejected"]:
                return 3
        elif cmd == "demo":
            print_json(seed())
            while analyze()["scanned"]:
                pass
        elif cmd in {"report", "export"}:
            content = service.report(args.period)["body"] if cmd == "report" else service.export_plan(args.id)
            if args.output:
                with args.output.open("x", encoding="utf-8") as file:
                    file.write(content)
                print(args.output.resolve())
            else:
                print(content)
        elif cmd == "dashboard":
            if not 0 <= args.port <= 65535:
                raise ValueError("Porta inválida.")
            serve(args.port)
        elif cmd == "worker":
            from .worker import cycle
            result = cycle(args.once)
            print_json(result)
            if result["worker_status"] != "OK":
                return 3
        elif cmd == "backup":
            print(copy_database(db_path(), args.file))
        elif cmd == "telegram":
            from .telegram import api
            user = api("getMe", {})
            print_json({"connected": True, "bot": user.get("username")})
        elif cmd == "ai-doctor":
            from .ai import Client
            client = Client()
            if not client.base:
                print_json({"configured": False,
                            "hint": "Defina NEXUS_BASE_URL (ex.: http://127.0.0.1:8787/v1) e "
                                    "NEXUS_MODEL, ou WDTE_AI_BASE_URL/WDTE_AI_MODEL. "
                                    "Rode scripts/wdte ai-doctor depois de configurar."})
            else:
                print_json(client.health())
        elif cmd == "auth-token":
            from . import auth
            print(auth.ensure_token())
        elif cmd == "eval":
            from . import evaluate
            path = evaluate.HOLDOUT if args.split == "holdout" else None
            result = evaluate.evaluate(split=args.split, path=path)
            print_json(result)
            return 0 if result["thresholds_met"] else 3
        elif cmd == "queue":
            jobs.register_defaults()
            if args.action == "drain":
                print_json({"processed": jobs.run_next(args.limit)})
            else:
                print_json({"pending": jobs.pending_count(), "items": jobs.list_tasks(50)})
    return 0


def main():
    os.umask(0o077)
    load_env()
    jobs.register_defaults()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        return run(parser().parse_args())
    except KeyboardInterrupt:
        return 130
    except (ValueError, LookupError, OSError, sqlite3.Error, RecursionError) as exc:
        print(f"WDTE: {exc}", file=sys.stderr)
        return 3 if isinstance(exc, NetworkError) else 1


if __name__ == "__main__":
    sys.exit(main())
