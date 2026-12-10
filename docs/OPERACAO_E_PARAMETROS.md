# Guia Funcional de Operação e Parâmetros

Este documento descreve como o sistema **ML Inference Weekly** opera de ponta a ponta, onde ajustar cada configuração e quais são os valores permitidos.

---

## 1. Como a Aplicação Opera (Fluxo do Pipeline)

A cada execução (automática via GitHub Actions ou manual via CLI), o motor executa 6 etapas sequenciais:

1. **Carregamento e Validação (`src/config_loader.py`):**  
   Lê `config/settings.yaml` e o arquivo de tema `config/themes/<active_theme>.yaml`, validando tipos, limites e vínculos entre fontes e blocos via Pydantic.
2. **Coleta Resiliente (`src/collectors/`):**  
   Percorre todas as fontes com `enabled: true`. Cada fonte usa o coletor adequado (`rss`, `github_releases` ou `web_changelog`) dentro da janela de `lookback_days`. Se uma fonte falhar (timeout, 404, mudança de layout), o erro é registrado no relatório e o pipeline segue normalmente.
3. **Deduplicação (`src/pipeline/deduplicator.py`):**  
   - Descarta URLs já registradas em `state/sent_history.json` (comparação por hash SHA-256 da URL canonicalizada, sem parâmetros `utm_*`).
   - Remove duplicatas dentro da mesma coleta (URL repetida ou título com similaridade `>= 85%`).
4. **Curadoria e Adaptação via LLM (`src/pipeline/curator.py`):**  
   Envia os itens agrupados por bloco para o modelo configurado (`LLM_PROVIDER` / `LLM_MODEL`) usando `persona_prompt` e `language_mode`. O modelo seleciona até `max_items_per_block` itens por bloco, gera o resumo, o *"Why it matters"* e a nota de introdução.
5. **Renderização (`src/pipeline/renderer.py` & `src/delivery/static_publisher.py`):**  
   Gera simultaneamente em `output/editions/AAAA-MM-DD.*`:
   - `.email.html` (layout responsivo 640px com CSS inline para clientes de e-mail)
   - `.html` (versão web estática) + atualização de `output/index.html`
   - `.md` (resumo em Markdown para Pull Requests de preview)
   - `.json` (snapshot estruturado da edição)
6. **Entrega e Estado (`src/delivery/email_sender.py`):**  
   - Se `preview_mode: true`: abre um Pull Request (`preview/AAAA-MM-DD`) no GitHub e **aguarda merge** para enviar.
   - Se `preview_mode: false`: envia o e-mail imediatamente e grava as URLs publicadas em `state/sent_history.json`.

---

## 2. Parâmetros Globais (`config/settings.yaml`)

| Parâmetro | Tipo / Valores Permitidos | Padrão Atual | Descrição |
| :--- | :--- | :--- | :--- |
| `active_theme` | `string` (nome de arquivo em `config/themes/` sem `.yaml`) | `ml-inference` | Define qual tema será carregado. |
| `preview_mode` | `true` \| `false` | `false` | `true` abre PR para revisão antes do envio; `false` envia direto. |
| `language_mode` | `original` \| `pt-br` | `pt-br` | `original` mantém o idioma das fontes (EN); `pt-br` traduz mantendo termos técnicos. |
| `lookback_days` | `int` (`1` a `90`) | `7` | Janela em dias para buscar novos posts/releases. |
| `max_items_per_block` | `int` (`1` a `30`) | `8` | Limite máximo de notícias selecionadas por bloco editorial. |
| `request_timeout_seconds` | `int` (`3` a `120`) | `15` | Timeout HTTP por fonte durante a coleta. |
| `state_file` | `string` (caminho relativo) | `state/sent_history.json` | Arquivo JSON que armazena hashes de URLs já enviadas. |
| `output_dir` | `string` (caminho relativo) | `output` | Diretório onde são salvos os HTMLs, Markdown e JSON das edições. |

---

## 3. Parâmetros de Tema (`config/themes/<tema>.yaml`)

### Cabeçalho e Persona
- `theme_id` (`string`): identificador único do tema.
- `title` (`string`): título principal da newsletter e assunto do e-mail.
- `subtitle` (`string`): subtítulo exibido no cabeçalho.
- `persona_prompt` (`string`): instrução editorial que guia o LLM na seleção e no tom dos resumos.

### Blocos Editoriais (`blocks`)
Cada item da lista `blocks` define uma seção na ordem em que aparecerá na newsletter:
- `id` (`string`): identificador referenciado pelas fontes (`sources[].block`).
- `title` (`string`): título da seção.
- `description` (`string`): descrição curta exibida abaixo do título.
- `featured` (`true` \| `false`): quando `true`, renderiza o bloco com card/borda de destaque no topo (usado para **AWS & Databricks**).
- `empty_message` (`string`): texto exibido caso nenhuma novidade do bloco seja selecionada na semana.

### Fontes (`sources`)
Cada item da lista `sources` configura uma origem de dados:
- `name` (`string`): nome exibido na newsletter e nos logs.
- `block` (`string`): deve corresponder a um `id` declarado em `blocks`.
- `type` (`rss` \| `github_releases` \| `web_changelog`):
  - `rss`: lê feeds RSS/Atom.
  - `github_releases`: consulta a API de releases de um repositório GitHub.
  - `web_changelog`: extrai links de artigos/changelogs em páginas HTML.
- `url` (`string`): URL do feed, repositório GitHub ou página de blog/changelog.
- `keywords` (`list[string]`): lista de palavras-chave (case-insensitive). Se vazia (`[]`), aceita todos os itens da fonte.
- `enabled` (`true` \| `false`, padrão `true`): permite desativar temporariamente uma fonte sem removê-la.

---

## 4. Agendamento, Secrets e Variables (GitHub Actions)

### Agendamento (`.github/workflows/weekly-newsletter.yml`)
Controlado pela expressão `cron` (sempre em **UTC** — Brasília é **UTC-3**):
- Atual: `"0 11 * * 4"` → **toda quinta-feira às 08:00 BRT** (`11:00 UTC`).
- Exemplos úteis:
  - Segunda às 08:00 BRT: `"0 11 * * 1"`
  - Sexta às 09:00 BRT: `"0 12 * * 5"`

### Secrets (`Settings → Secrets and variables → Actions → Secrets`)
| Secret | Obrigatório | Descrição / Valores |
| :--- | :--- | :--- |
| `LLM_API_KEY` | Sim | Chave da API do provedor escolhido em `LLM_PROVIDER`. |
| `EMAIL_FROM` | Sim | Remetente (no Resend sem domínio próprio, usar `ML Inference Weekly <onboarding@resend.dev>`). |
| `NEWSLETTER_TO_EMAILS` ou `NEWSLETTER_TO_EMAIL` | Sim | E-mail(s) destinatário(s), separados por vírgula. |
| `RESEND_API_KEY` | Se `EMAIL_PROVIDER=resend` | Chave de API do Resend. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` | Se `EMAIL_PROVIDER=smtp` | Credenciais SMTP (ex: `smtp.gmail.com`, `587`, e-mail e Senha de App). |

### Variables (`Settings → Secrets and variables → Actions → Variables`)
| Variable | Valores Permitidos | Padrão |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `gemini` \| `openai` \| `anthropic` | `gemini` |
| `LLM_MODEL` | Qualquer modelo válido do provedor | `gemini-3.5-flash-lite` |
| `EMAIL_PROVIDER` | `resend` \| `smtp` | `resend` |

---

## 5. Comandos da CLI (`python -m src.main`)

- **`validate-config`**: valida `settings.yaml` e o tema ativo (`--theme <nome>` opcional).
- **`run`**: executa o pipeline completo. Flags opcionais:
  - `--theme <nome>`: sobrescreve `active_theme`.
  - `--preview` / `--no-preview`: sobrescreve `preview_mode`.
  - `--language original|pt-br`: sobrescreve `language_mode`.
  - `--dry-run`: gera os arquivos em `output/` sem enviar e-mail nem atualizar `state/sent_history.json`.
  - `--no-llm`: pula a chamada ao LLM (útil para testar coletores e layout offline de custo zero).
- **`publish --edition-json <caminho>`**: envia por e-mail uma edição já gerada e atualiza `state/sent_history.json` (aceita `--dry-run`).
