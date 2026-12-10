# ML Inference Weekly — Modular Newsletter Engine

Sistema modular em Python para gerar, revisar e enviar uma newsletter semanal sobre **Inferência de Modelos de ML**, com **bloco de destaque fixo para AWS (SageMaker, Batch, Neuron) e Databricks** e acompanhamento de unicórnios do Vale do Silício, labs de modelos fundacionais e engines open-source.

Construído com arquitetura **Theme-as-Config**: para mudar de tema ou fazer fork para outra newsletter, basta editar ou duplicar um arquivo YAML em `config/themes/`.

> **Documentação detalhada:** veja [docs/OPERACAO_E_PARAMETROS.md](docs/OPERACAO_E_PARAMETROS.md) para o guia completo de funcionamento do pipeline, parâmetros e valores permitidos.

---

## Principais Recursos

- **Core Stack Spotlight (AWS & Databricks):** Bloco fixo em destaque visual no topo de cada edição.
- **Coletores Resilientes:** Suporte a `rss`, `github_releases` e `web_changelog` — falhas em uma fonte não interrompem o pipeline.
- **Deduplicação Persistente:** Canonicalização de URLs + hash SHA-256 em `state/sent_history.json` para nunca repetir notícias entre semanas.
- **Curadoria via LLM:** Suporte a Gemini (`google-genai`), OpenAI e Anthropic, com seleção por relevância técnica e resumo prático (*Why it matters*).
- **Idioma Configurável (`language_mode`):** `original` (inglês das fontes) ou `pt-br` (tradução preservando termos técnicos).
- **Feature Toggle de Preview (`preview_mode`):**
  - `true` *(padrão)*: abre um **Pull Request** no GitHub Actions com o rascunho em Markdown + HTML. O e-mail só é disparado quando você fizer o **merge do PR**.
  - `false`: gera e envia automaticamente toda segunda-feira.
- **Saída Dupla:** E-mail HTML responsivo (Resend ou SMTP) + arquivo HTML estático em `output/` (pronto para GitHub Pages).

---

## Como Rodar Localmente

```bash
# 1. Criar ambiente virtual e instalar
python -m venv .venv
.venv\Scripts\activate      # Windows
# source .venv/bin/activate # Linux/macOS
pip install -e ".[dev]"

# 2. Configurar variáveis de ambiente
copy .env.example .env      # Preencha LLM_API_KEY, etc.

# 3. Validar configuração
python -m src.main validate-config

# 4. Rodar em modo dry-run (gera HTML em output/ sem enviar e-mail nem alterar state/)
python -m src.main run --dry-run

# 5. Rodar testes
pytest
```

---

## Como Configurar no GitHub Actions

Adicione os seguintes **Secrets** em *Settings → Secrets and variables → Actions*:

- `LLM_API_KEY`: sua chave da API Gemini (ou OpenAI/Anthropic).
- `RESEND_API_KEY`: chave da API do Resend (ou configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` se usar `EMAIL_PROVIDER=smtp`).
- `EMAIL_FROM`: remetente (ex: `ML Inference Weekly <newsletter@seudominio.com>`).
- `NEWSLETTER_TO_EMAILS`: destinatários separados por vírgula.

Variáveis opcionais em *Variables*:
- `LLM_PROVIDER`: `gemini` *(padrão)* | `openai` | `anthropic`
- `LLM_MODEL`: `gemini-3.5-flash-lite` *(padrão)*
- `EMAIL_PROVIDER`: `resend` *(padrão)* | `smtp`

---

## Como Mudar o Tema ou Fazer Fork

1. Copie `config/themes/_template.yaml` para `config/themes/meu-tema.yaml`.
2. Edite `title`, `persona_prompt`, `blocks` e `sources`.
3. Altere `active_theme: meu-tema` em `config/settings.yaml` (ou rode `python -m src.main run --theme meu-tema`).

---

## Débitos Técnicos & Melhorias Futuras

- **Envio de e-mail para múltiplos destinatários (Resend vs SMTP):** Atualmente o disparo usa o remetente sandbox do Resend (`onboarding@resend.dev`), que restringe o envio apenas ao e-mail dono da conta. Para escalar ou enviar para uma lista de assinantes, é necessário:
  - Verificar um domínio próprio (SPF/DKIM) no Resend para liberar `EMAIL_FROM` personalizado e múltiplos destinatários, **ou**
  - Alternar `EMAIL_PROVIDER` para `smtp` (Gmail com Senha de App ou AWS SES).
- **Gerenciamento de assinantes:** Quando houver múltiplos leitores, migrar `NEWSLETTER_TO_EMAILS` de GitHub Secrets para uma lista gerenciada (ex: Resend Audiences ou arquivo/banco privado).
