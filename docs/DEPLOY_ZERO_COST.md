# Deploy Custo Zero (`GitHub Pages` + `ml.otuliao.com.br`)

Para evitar o custo fixo de ~US$ 18/mês do Cloud Load Balancer da GCP, o portal estático é publicado **gratuitamente no GitHub Pages** com HTTPS automático.

---

## 1. Ativar o GitHub Pages no Repositório
1. Acesse **Settings → Pages** no repositório `TulioRossatto/ml-inference-newsletter`.
2. Em **Build and deployment → Source**, selecione **GitHub Actions**.
3. O workflow `.github/workflows/deploy-pages.yml` publicará automaticamente a pasta `output/` sempre que uma nova edição for gerada.

## 2. Apontar `ml.otuliao.com.br` no Registro.br
Quando o domínio `otuliao.com.br` sair da transição no Registro.br (**Modo Avançado**):
- Crie uma entrada **`CNAME`** com nome **`ml`** apontando para:
  ```text
  tuliorossatto.github.io.
  ```
- No GitHub (**Settings → Pages → Custom domain**), informe `ml.otuliao.com.br` e marque **Enforce HTTPS**.

## 3. API de Assinantes (`/api/subscribe`) sem Load Balancer
Quando quiser ativar a captação de assinantes no formulário do portal:
- Basta ativar o billing na GCP para usar apenas **Cloud Run + Firestore** (sem Load Balancer = **R$ 0/mês** dentro do Free Tier), pois o backend `api/main.py` já está configurado com CORS liberado para `https://ml.otuliao.com.br`.
