# Guia Funcional de Operação e Parâmetros

Este documento descreve como o sistema **Machine Learning em Foco** opera de ponta a ponta, onde ajustar cada configuração e quais são os valores permitidos.

---

## 1. Como a Aplicação Opera (Fluxo do Pipeline)

A cada execução (automática via GitHub Actions ou manual via CLI), o motor executa 6 etapas sequenciais:

1. **Carregamento e Validação (`src/config_loader.py`):**  
   Lê `config/settings.yaml` e o arquivo de tema `config/themes/<active_theme>.yaml`, validando tipos, limites e vínculos entre fontes e blocos via Pydantic.
2. **Coleta Resiliente (`src/collectors/`):**  
   Percorre todas as fontes com `enabled: true`. Cada fonte usa o coletor adequado (`rss`, `github_releases` ou `web_changelog`) dentro da janela de `lookback_days`. Se uma fonte falhar (timeout, 403/404, mudança de layout), o erro é registrado no relatório e o pipeline segue normalmente.
3. **Deduplicação (`src/pipeline/deduplicator.py`):**  
   - Descarta URLs já registradas em `state/sent_history.json` (comparação por hash SHA-256 da URL canonicalizada, sem parâmetros `utm_*`).
   - Remove duplicatas dentro da mesma coleta (URL repetida ou título com similaridade `>= 85%`).
4. **Curadoria e Adaptação via LLM (`src/pipeline/curator.py`):**  
   Envia até 60 candidatos por bloco para o modelo configurado (`LLM_PROVIDER` / `LLM_MODEL`) usando `persona_prompt` e `language_mode`. Inclui retry com backoff (até 3 tentativas), fallback automático de modelo (`gemini-3.5-flash` / `gemini-3.8-flash`) em picos `503` e registro de tokens (`input_tokens`, `output_tokens`, `total_tokens`).
5. **Renderização (`src/pipeline/renderer.py` & `src/delivery/static_publisher.py`):**  
   Gera em `output/editions/AAAA-MM-DD.*` e atualiza `output/index.html` + `output/CNAME`:
   - `.email.html` (layout Editorial Clean 640px com CSS inline para clientes de e-mail)
   - `.html` e `output/index.html` (portal web em 3 colunas com filtro por empresa, disciplina, datas e formulário conectado ao `api_base_url`)
   - `.md` (resumo em Markdown para Pull Requests de preview)
   - `.json` (snapshot estruturado da edição)
6. **Entrega, Estado e Deploy do Portal (`src/delivery/` & `.github/workflows/`):**  
   - Lê os destinatários ativos via `load_subscribers()` (`env` ou `firestore`). Quando há `unsubscribe_token`, envia com link individual de descadastro no rodapé.
   - Se `preview_mode: true`: abre um Pull Request (`preview/AAAA-MM-DD`) e aguarda merge.
   - Se `preview_mode: false`: envia os e-mails, grava `state/sent_history.json`, faz push na `main` e aciona o workflow `Deploy Portal to GitHub Pages` (`workflow_run`) para publicar em `https://ml.otuliao.com.br`.

---

## 2. Parâmetros Globais (`config/settings.yaml`)

| Parâmetro | Tipo / Valores Permitidos | Padrão Atual | Descrição |
| :--- | :--- | :--- | :--- |
| `active_theme` | `string` (nome em `config/themes/` sem `.yaml`) | `ml-inference` | Define qual tema será carregado. |
| `preview_mode` | `true` \| `false` | `false` | `true` abre PR para revisão antes do envio; `false` envia direto. |
| `language_mode` | `original` \| `pt-br` | `pt-br` | `original` mantém idioma das fontes (EN); `pt-br` traduz preservando termos técnicos. |
| `lookback_days` | `int` (`1` a `90`) | `7` | Janela em dias para buscar novos posts/releases. |
| `max_items_per_block` | `int` (`1` a `30`) | `8` | Limite máximo de notícias selecionadas por bloco editorial. |
| `request_timeout_seconds` | `int` (`3` a `120`) | `15` | Timeout HTTP por fonte durante a coleta. |
| `state_file` | `string` (caminho relativo) | `state/sent_history.json` | Arquivo JSON com hashes das URLs já enviadas. |
| `output_dir` | `string` (caminho relativo) | `output` | Diretório dos HTMLs, Markdown, JSON e `CNAME`. |
| `portal_base_url` | `string` (URL pública) | `https://ml.otuliao.com.br` | URL base usada nos links de descadastro por e-mail. |
| `api_base_url` | `string` (URL da API Cloud Run ou `""`) | `https://ml-em-foco-api-v2bdbxi5vq-rj.a.run.app` | Endpoint base chamado pelo formulário `/api/subscribe` no portal estático. |
| `subscriber_source` | `env` \| `firestore` | `env` *(sobrescrito por Variable `SUBSCRIBER_SOURCE=firestore` em prod)* | Origem dos destinatários no envio. |

---

## 3. Parâmetros de Tema (`config/themes/<tema>.yaml`)

### Cabeçalho, Disciplinas e Persona
- `theme_id` (`string`): identificador único do tema.
- `brand_tag` (`string`): tag/eyebrow exibida no topo (ex: `ML EM FOCO`).
- `title` (`string`): título principal da newsletter e assunto do e-mail (ex: `Machine Learning em Foco`).
- `subtitle` (`string`): subtítulo exibido abaixo do título.
- `disciplines` (`list[string]`): badges/disciplinas exibidas na edição (ex: `Core Stack`, `Inferência`, `Feature Store`, `Treinamento`).
- `persona_prompt` (`string`): instrução editorial que guia o LLM na seleção e no tom dos resumos.

### Blocos Editoriais (`blocks`)
- `id` (`string`): identificador referenciado pelas fontes (`sources[].block`).
- `title` (`string`): título da seção.
- `description` (`string`): descrição curta exibida abaixo do título.
- `featured` (`true` \| `false`): quando `true`, renderiza o bloco com card de destaque no topo (usado para **AWS & Databricks**).
- `empty_message` (`string`): texto exibido caso nenhuma novidade do bloco seja selecionada.

### Fontes (`sources`)
- `name` (`string`): nome exibido na newsletter e nos logs.
- `block` (`string`): deve corresponder a um `id` declarado em `blocks`.
- `type` (`rss` \| `github_releases` \| `web_changelog`): coletor utilizado.
- `url` (`string`): URL do feed, repositório GitHub ou página de blog/changelog.
- `keywords` (`list[string]`): palavras-chave (case-insensitive). Se `[]`, aceita todos os itens da fonte.
- `enabled` (`true` \| `false`, padrão `true`): ativa/desativa a fonte sem removê-la.

---

## 4. Agendamento, Secrets e Variables (GitHub Actions)

### Agendamento (`.github/workflows/weekly-newsletter.yml`)
- Cron atual: `"17 8 * * 1,3,5"` → **Segunda, Quarta e Sexta às 05:17 BRT** (`08:17 UTC`), com folga antes das 08:00 BRT.
- Deploy automático do portal: `.github/workflows/deploy-pages.yml` dispara via `push` em `output/**`, via `workflow_run` após o `Weekly Newsletter` concluir com sucesso, ou manualmente via `workflow_dispatch`.

### Secrets (`Settings → Secrets and variables → Actions → Secrets`)
| Secret | Obrigatório | Descrição / Valores |
| :--- | :--- | :--- |
| `LLM_API_KEY` | Sim | Chave da API do provedor escolhido em `LLM_PROVIDER`. |
| `EMAIL_FROM` | Sim | `Machine Learning em Foco <news@otuliao.com.br>` |
| `RESEND_API_KEY` | Se `EMAIL_PROVIDER=resend` | Chave de API do Resend. |
| `NEWSLETTER_TO_EMAILS` / `NEWSLETTER_TO_EMAIL` | Se `SUBSCRIBER_SOURCE=env` | Destinatários separados por vírgula (fallback). |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` | Se `EMAIL_PROVIDER=smtp` | Credenciais SMTP alternativas ao Resend. |

### Variables (`Settings → Secrets and variables → Actions → Variables`)
| Variable | Valores Permitidos | Produção Atual |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `gemini` \| `openai` \| `anthropic` | `gemini` |
| `LLM_MODEL` | Qualquer modelo válido do provedor | `gemini-3.5-flash-lite` |
| `EMAIL_PROVIDER` | `resend` \| `smtp` | `resend` |
| `SUBSCRIBER_SOURCE` | `env` \| `firestore` | `firestore` |
| `GCP_WIF_PROVIDER` | Resource name do provider OIDC na GCP | Configurado para `ml-em-foco-otuliao` |
| `GCP_SERVICE_ACCOUNT` | E-mail da Service Account deployer | `ml-em-foco-gha@ml-em-foco-otuliao.iam.gserviceaccount.com` |

---

## 5. Comandos da CLI (`python -m src.main`)

- **`validate-config`**: valida `settings.yaml` e o tema ativo (`--theme <nome>` opcional).
- **`run`**: executa o pipeline completo. Flags opcionais:
  - `--theme <nome>`: sobrescreve `active_theme`.
  - `--preview` / `--no-preview`: sobrescreve `preview_mode`.
  - `--language original|pt-br`: sobrescreve `language_mode`.
  - `--dry-run`: gera os arquivos em `output/` sem enviar e-mail nem atualizar `state/sent_history.json`.
  - `--no-llm`: pula a chamada ao LLM (modo bruto para testar coletores e layout).
- **`publish --edition-json <caminho>`**: envia por e-mail uma edição já gerada e atualiza `state/sent_history.json` (aceita `--dry-run`).
