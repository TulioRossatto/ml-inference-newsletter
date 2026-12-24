# Machine Learning em Foco — Modular Newsletter & Portal Engine

Sistema modular em Python para coletar, curar e distribuir a newsletter **Machine Learning em Foco** (publicada às **Segundas, Quartas e Sextas**, antes das 08h BRT) com **bloco de destaque fixo para AWS e Databricks**, acompanhamento de startups de inferência do Vale do Silício, labs de modelos fundacionais, **Feature Store**, **Treinamento** e releases open-source.

Construído com arquitetura **Theme-as-Config**: para mudar de tema ou fazer fork para outra newsletter, basta editar ou duplicar um arquivo YAML em `config/themes/`.

> **Documentação detalhada:**
> - Operação e parâmetros: [docs/OPERACAO_E_PARAMETROS.md](docs/OPERACAO_E_PARAMETROS.md)
> - Arquitetura custo zero (GitHub Pages + Cloud Run/Firestore): [docs/DEPLOY_ZERO_COST.md](docs/DEPLOY_ZERO_COST.md)
> - Infraestrutura GCP completa (Terraform): [docs/DEPLOY_GCP.md](docs/DEPLOY_GCP.md)

---

## Principais Recursos

- **Core Stack Spotlight (AWS & Databricks):** Bloco fixo em destaque visual no topo de cada edição.
- **Portal Web em 3 Colunas (`https://ml.otuliao.com.br`):**
  - Barra superior com filtro por empresa (AWS & Databricks em destaque + ecossistema).
  - Menu lateral esquerdo de disciplinas (`Core Stack`, `Inferência`, `Treinamento`, `Feature Store`, `Open-Source`).
  - Barra lateral direita para navegar entre as edições publicadas (**Seg • Qua • Sex**).
  - Formulário de inscrição conectado ao **Cloud Run + Firestore** (`/api/subscribe` e `/api/unsubscribe`).
- **Coletores Resilientes:** Suporte a `rss`, `github_releases` e `web_changelog` — falhas em uma fonte não interrompem o pipeline.
- **Deduplicação Persistente:** Canonicalização de URLs + hash SHA-256 em `state/sent_history.json` para nunca repetir notícias entre edições.
- **Curadoria via LLM com Resiliência:** Suporte a Gemini (`google-genai`), OpenAI e Anthropic, retry com backoff e fallback automático de modelo em picos `503`, além de metrificador de tokens nos logs.
- **Idioma Configurável (`language_mode`):** `original` ou `pt-br` *(padrão atual)*.
- **Feature Toggle de Preview (`preview_mode`):** `true` abre PR de revisão antes do envio; `false` *(padrão atual)* envia automaticamente e publica no portal.

---

## Como Rodar Localmente

```powershell
# 1. Criar ambiente virtual e instalar
python -m venv .venv
.\.venv\Scripts\activate
pip install -e ".[dev]"

# 2. Configurar variáveis de ambiente
Copy-Item .env.example .env      # Preencha LLM_API_KEY

# 3. Validar configuração
python -m src.main validate-config

# 4. Rodar em modo dry-run (gera HTML em output/ sem enviar e-mail nem alterar state/)
python -m src.main run --dry-run

# 5. Rodar testes e lint
pytest
ruff check src api tests
```

---

## Configuração no GitHub Actions

**Secrets** (*Settings → Secrets and variables → Actions → Secrets*):
- `LLM_API_KEY`: chave da API Gemini (ou OpenAI/Anthropic).
- `RESEND_API_KEY`: chave da API do Resend (ou credenciais `SMTP_*` se `EMAIL_PROVIDER=smtp`).
- `EMAIL_FROM`: `Machine Learning em Foco <news@otuliao.com.br>` (domínio `otuliao.com.br` verificado no Resend).
- `NEWSLETTER_TO_EMAILS` / `NEWSLETTER_TO_EMAIL`: usado apenas quando `SUBSCRIBER_SOURCE=env`.

**Variables** (*Settings → Secrets and variables → Actions → Variables*):
- `LLM_PROVIDER`: `gemini` *(padrão)* | `openai` | `anthropic`
- `LLM_MODEL`: `gemini-3.5-flash-lite` *(padrão)*
- `EMAIL_PROVIDER`: `resend` *(padrão)* | `smtp`
- `SUBSCRIBER_SOURCE`: `firestore` *(em produção)* | `env` *(padrão local)*
- `GCP_WIF_PROVIDER` e `GCP_SERVICE_ACCOUNT`: autenticação OIDC sem chave JSON para ler assinantes do Firestore.

---

## Como Mudar o Tema ou Fazer Fork

1. Copie `config/themes/_template.yaml` para `config/themes/meu-tema.yaml`.
2. Edite `brand_tag`, `title`, `disciplines`, `persona_prompt`, `blocks` e `sources`.
3. Altere `active_theme: meu-tema` em `config/settings.yaml` (ou rode `python -m src.main run --theme meu-tema`).

---

## Melhorias Futuras (Backlog)

- **Double Opt-in:** enviar link de confirmação antes de ativar novos assinantes no Firestore.
- **Proteção avançada contra bots:** adicionar Cloudflare Turnstile ou reCAPTCHA v3 além do campo honeypot atual.
- **Rate limiting por IP** no endpoint `POST /api/subscribe` do Cloud Run.
