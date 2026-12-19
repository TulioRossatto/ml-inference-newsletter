# Deploy do Portal Estático e API de Assinantes na GCP (`ml.otuliao.com.br`)

Este guia descreve como provisionar a infraestrutura na Google Cloud Platform (Opção B: **Cloud Storage + Cloud Load Balancer HTTPS + Cloud Run + Firestore**) e conectá-la ao GitHub Actions.

---

## Pré-requisitos
1. Conta na GCP com um **Project ID** e faturamento ativado.
2. `gcloud` CLI e `terraform` (>= 1.6) instalados localmente.
3. Domínio **`otuliao.com.br`** liberado no Registro.br.

---

## 1. Build e Push da Imagem da API (`api/`)

```powershell
# Autenticar na GCP
gcloud auth login
gcloud auth application-default login
gcloud config set project SEU_PROJECT_ID

# Criar o repositório no Artifact Registry (ou rodar terraform apply -target primeiro)
gcloud artifacts repositories create ml-em-foco `
  --repository-format=docker `
  --location=southamerica-east1

# Build & Push usando Cloud Build (não precisa de Docker local)
gcloud builds submit ./api `
  --tag southamerica-east1-docker.pkg.dev/SEU_PROJECT_ID/ml-em-foco/api:latest
```

---

## 2. Provisionar Infraestrutura com Terraform (`infra/`)

```powershell
cd infra
Copy-Item terraform.tfvars.example terraform.tfvars
# Edite terraform.tfvars com seu project_id

terraform init
terraform apply
```

Ao final do `terraform apply`, anote os `outputs`:
- `load_balancer_ip`
- `static_bucket_name`
- `wif_provider`
- `github_deploy_sa`

---

## 3. Apontar DNS no Registro.br (Modo Avançado)

No painel DNS do Registro.br (`otuliao.com.br` → **Modo Avançado**):
- Crie uma entrada **`A`** com nome **`ml`** apontando para o IP de `load_balancer_ip`.
- O certificado SSL gerenciado pela Google leva ~10–20 minutos após o DNS propagar para ficar ativo.

---

## 4. Subir os arquivos estáticos iniciais e configurar o GitHub

```powershell
# Sincronizar edições já existentes para o bucket
gcloud storage rsync ../output "gs://SEU_STATIC_BUCKET_NAME" --recursive
```

No GitHub (**Settings → Secrets and variables → Actions → aba Variables**), cadastre:
- `GCP_STATIC_BUCKET`: valor de `static_bucket_name`
- `GCP_WIF_PROVIDER`: valor de `wif_provider`
- `GCP_SERVICE_ACCOUNT`: valor de `github_deploy_sa`
- `SUBSCRIBER_SOURCE`: `firestore` *(quando quiser passar a ler os assinantes do Firestore em vez de `NEWSLETTER_TO_EMAIL`)*
