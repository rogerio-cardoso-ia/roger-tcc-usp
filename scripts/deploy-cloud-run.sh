#!/usr/bin/env bash
# Publica a PoC no Google Cloud Run. Feito para rodar no Cloud Shell (shell.cloud.google.com).
# Os segredos são digitados sem eco e vão direto para o Secret Manager; nada fica no repositório.
set -euo pipefail

REGIAO="${REGIAO:-southamerica-east1}"
SERVICO="${SERVICO:-pedidos-tcc}"
SUPABASE_URL="${SUPABASE_URL:-https://oqrgiyrnogwqtbqhtdlm.supabase.co}"
SUPABASE_PUBLISHABLE_KEY="${SUPABASE_PUBLISHABLE_KEY:-sb_publishable_e3-kj6hRFWmd2Mg8e1PcZw_KHXK7c-X}"

PROJETO="${PROJETO:-$(gcloud config get-value project 2>/dev/null || true)}"
if [[ -z "$PROJETO" ]]; then
  read -rp "ID do projeto no Google Cloud: " PROJETO
fi
gcloud config set project "$PROJETO" >/dev/null
echo "Projeto: $PROJETO · Região: $REGIAO · Serviço: $SERVICO"

echo "Ativando APIs (pode levar 1 a 2 minutos na primeira vez)..."
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com

NUMERO_PROJETO="$(gcloud projects describe "$PROJETO" --format='value(projectNumber)')"
CONTA_RUNTIME="${NUMERO_PROJETO}-compute@developer.gserviceaccount.com"

# guardar_segredo <nome_no_secret_manager> <VARIAVEL_DO_APP> <obrigatorio:sim|nao>
SEGREDOS=()
guardar_segredo() {
  local nome="$1" variavel="$2" obrigatorio="$3" valor="" dica=""
  [[ "$obrigatorio" == "nao" ]] && dica="; Enter vazio pula"
  if gcloud secrets describe "$nome" >/dev/null 2>&1; then
    read -rsp "$variavel já existe no Secret Manager. Enter mantém; ou cole um valor novo: " valor; echo
  else
    read -rsp "$variavel (cole e Enter${dica}): " valor; echo
    if [[ -z "$valor" ]]; then
      [[ "$obrigatorio" == "sim" ]] && { echo "  $variavel é obrigatório."; exit 1; }
      echo "  pulado."; return
    fi
    gcloud secrets create "$nome" --replication-policy=automatic >/dev/null
  fi
  if [[ -n "$valor" ]]; then
    printf '%s' "$valor" | gcloud secrets versions add "$nome" --data-file=- >/dev/null
  fi
  gcloud secrets add-iam-policy-binding "$nome" \
    --member="serviceAccount:${CONTA_RUNTIME}" --role=roles/secretmanager.secretAccessor >/dev/null
  SEGREDOS+=("${variavel}=${nome}:latest")
}

echo
echo "Segredos (o que você digita não aparece na tela):"
LLM_PROVEDOR="${LLM_PROVEDOR:-anthropic}"
if [[ "$LLM_PROVEDOR" == "anthropic" ]]; then
  guardar_segredo anthropic-api-key ANTHROPIC_API_KEY sim
else
  guardar_segredo gemini-api-key GEMINI_API_KEY sim
fi
guardar_segredo supabase-secret SUPABASE_SECRET_KEY sim
guardar_segredo wa-token WHATSAPP_ACCESS_TOKEN nao
guardar_segredo wa-app-secret WHATSAPP_APP_SECRET nao
guardar_segredo wa-verify-token WHATSAPP_VERIFY_TOKEN nao

VARIAVEIS="INFRA=cloud,LLM_PROVEDOR=${LLM_PROVEDOR},LIMITE_POR_MINUTO=10,SUPABASE_URL=${SUPABASE_URL},SUPABASE_PUBLISHABLE_KEY=${SUPABASE_PUBLISHABLE_KEY}"
if [[ -n "${WHATSAPP_PHONE_NUMBER_ID:-}" ]]; then
  VARIAVEIS+=",WHATSAPP_PHONE_NUMBER_ID=${WHATSAPP_PHONE_NUMBER_ID}"
fi
if [[ -n "${WHATSAPP_NUMERO_DEMO:-}" ]]; then
  VARIAVEIS+=",WHATSAPP_NUMERO_DEMO=${WHATSAPP_NUMERO_DEMO}"
fi

echo
echo "Publicando (o build leva uns 3 a 5 minutos)..."
gcloud run deploy "$SERVICO" --source . --region "$REGIAO" \
  --allow-unauthenticated --min-instances 0 --max-instances 2 --timeout 3600 \
  --set-env-vars "$VARIAVEIS" \
  --set-secrets "$(IFS=,; echo "${SEGREDOS[*]}")"

URL="$(gcloud run services describe "$SERVICO" --region "$REGIAO" --format='value(status.url)')"
echo
echo "Pronto!"
echo "  Simulador: ${URL}/"
echo "  PDV:       ${URL}/pdv"
echo "  Webhook do WhatsApp (cadastrar na Meta): ${URL}/webhook/whatsapp"
