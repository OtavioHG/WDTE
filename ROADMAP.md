# Roadmap

| Fase | Entrega | Validação em aberto |
|---|---|---|
| 1 · Núcleo | SQLite, API, CLI, conectores e score | Executar uma coleta LIVE autorizada com rede |
| 2 · Inteligência | Agrupamento leve, perfil, tendências, revisões e alternativas | Medir precisão em conjunto rotulado e validar provedor local e externo |
| 3 · Experiência | Dashboard, Telegram, relatórios e worker | Executar Playwright com Chromium e loopback e comprovar entregas do bot |
| 4 · Distribuição | Instalador, benchmark, documentação, backup e bundle | Registrar capturas e testar outras distribuições Linux |

Expansões possíveis: PostgreSQL, FastAPI/SQLAlchemy/Alembic, Scrapy e Playwright para fontes específicas autorizadas, agrupamento com embeddings opt-in e descoberta competitiva com revisão humana.

## Plano de publicação no GitHub

1. Validar coleta, Playwright e Telegram onde rede e credenciais estiverem disponíveis.
2. Revisar termos das fontes, atribuição, licença do código, histórico e ausência de dados privados ou segredos.
3. Preparar README, capturas reais, CI e release portátil com SHA-256.
4. Definir organização e visibilidade, criar o remoto e enviar o histórico após autorização explícita.
5. Etiquetar a versão e anexar o pacote portátil após autorização para release. Manter backups de dados de uso fora da publicação.

O repositório desta entrega permanece local.
