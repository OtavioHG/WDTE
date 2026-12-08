# Capturas do dashboard

Status nesta execução: **BLOCKED**. O sandbox recusou a abertura da porta de loopback. A ferramenta de navegador também informou que o Chromium do Playwright estava ausente.

Em Linux com loopback e Chromium disponível:

```bash
scripts/install.sh
npm --prefix frontend exec -- playwright install chromium
WDTE_SCREENSHOTS=docs/screenshots npm --prefix frontend run test:e2e
```

O teste gera `visao-geral.png`, `ficha-oportunidade.png` e `radar-mobile.png`. Usa um banco temporário com demonstração MOCK e dois trechos públicos IMPORT.
