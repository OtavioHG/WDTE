from datetime import datetime, timedelta, timezone

from .collect import import_records

CASES = [
    ("Conciliação manual de faturas em planilhas", "Eu pagaria por uma ferramenta para conciliação de faturas e planilhas. Freelancers conferem duplicatas toda semana."),
    ("Conciliação de faturas e planilhas", "Estou procurando um sistema que faça conciliação de faturas e planilhas. Confiro duplicatas toda semana."),
    ("Conferência de faturas e planilhas", "Não existe uma ferramenta para conciliação de faturas e planilhas que permita revisar duplicatas."),
    ("Verificação de backups locais", "I wish there was an app for testing backup restore. Developers need to check the same files every week."),
    ("Restauração de backups locais", "Is there a tool that tests restore of backup files automatically? Developers do it manually every Friday."),
    ("Resumo de assinaturas recorrentes", "I would pay for an app to track subscriptions and flag duplicate charges each month."),
    ("Conferência de assinaturas recorrentes", "I wish there was an app that finds duplicate subscriptions in local statements."),
    ("Triagem de solicitações de suporte", "Esse aplicativo é muito ruim para comparar solicitações repetidas de atendimento."),
    ("Exportação de comentários de vídeo", "Preciso de uma ferramenta para revisar e exportar comentários. Criadores perdem horas organizando feedback."),
]


def seed():
    clock = datetime.now(timezone.utc)
    return import_records(
        [{"id": str(i), "url": f"https://example.invalid/demo/{i}", "title": title, "body": body,
          "published_at": (clock - timedelta(days=i * 3)).isoformat()}
         for i, (title, body) in enumerate(CASES, 1)], source="demo", mock=True)
