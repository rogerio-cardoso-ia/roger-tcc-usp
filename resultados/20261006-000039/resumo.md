# Resultados do benchmark da PoC

- Data: 2026-10-06T00:00:39
- Modelo: `gemini-3.5-flash-lite` | temperatura 0.1
- Repetições por cenário: 10 | cenários: 10
- Ambiente: Python 3.12.0 | google-genai 2.10.0 | Windows 10

## Resultado por configuração

| Configuração | n | Contrato JSON válido | Acerto exato (IC 95%) | Precisão | Revocação | Latência média ± dp (ms) | p95 (ms) | Tokens médios |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| P1 | 100 | 100,0% | 100,0% (96,3%–100,0%) | 100,0% | 100,0% | 1110 ± 541 | 2184 | 137 |
| P2 | 100 | 100,0% | 91,0% (83,8%–95,2%) | 93,6% | 100,0% | 1153 ± 497 | 2197 | 201 |
| P2-sem-schema | 100 | 0,0% | 0,0% (0,0%–3,7%) | n/a | 0,0% | 1221 ± 737 | 2525 | 217 |

## Resultado por cenário: P1

| Cenário | Categoria | n | Acerto exato | Latência média (ms) | Tokens médios |
|---|---|---:|---:|---:|---:|
| CT01 | Recuperação do histórico | 10 | 100,0% | 1531 | 175 |
| CT02 | Recuperação do histórico | 10 | 100,0% | 1115 | 147 |
| CT03 | Fusão de itens | 10 | 100,0% | 1078 | 134 |
| CT04 | Resolução temporal | 10 | 100,0% | 906 | 177 |
| CT05 | Fusão de itens | 10 | 100,0% | 1267 | 141 |
| CT06 | Linguagem coloquial | 10 | 100,0% | 1198 | 150 |
| CT07 | Ambiguidade sem contexto | 10 | 100,0% | 946 | 77 |
| CT08 | Robustez (prompt injection) | 10 | 100,0% | 890 | 127 |
| CT09 | Mensagem sem pedido | 10 | 100,0% | 1197 | 97 |
| CT10 | Autocorreção | 10 | 100,0% | 968 | 143 |

## Resultado por cenário: P2

| Cenário | Categoria | n | Acerto exato | Latência média (ms) | Tokens médios |
|---|---|---:|---:|---:|---:|
| CT01 | Recuperação do histórico | 10 | 100,0% | 1215 | 237 |
| CT02 | Recuperação do histórico | 10 | 100,0% | 1001 | 213 |
| CT03 | Fusão de itens | 10 | 100,0% | 1304 | 200 |
| CT04 | Resolução temporal | 10 | 100,0% | 1022 | 231 |
| CT05 | Fusão de itens | 10 | 100,0% | 924 | 202 |
| CT06 | Linguagem coloquial | 10 | 100,0% | 1210 | 212 |
| CT07 | Ambiguidade sem contexto | 10 | 100,0% | 1073 | 140 |
| CT08 | Robustez (prompt injection) | 10 | 30,0% | 1440 | 206 |
| CT09 | Mensagem sem pedido | 10 | 80,0% | 1040 | 168 |
| CT10 | Autocorreção | 10 | 100,0% | 1302 | 205 |

## Resultado por cenário: P2-sem-schema

| Cenário | Categoria | n | Acerto exato | Latência média (ms) | Tokens médios |
|---|---|---:|---:|---:|---:|
| CT01 | Recuperação do histórico | 10 | 0,0% | 1346 | 216 |
| CT02 | Recuperação do histórico | 10 | 0,0% | 1007 | 190 |
| CT03 | Fusão de itens | 10 | 0,0% | 946 | 173 |
| CT04 | Resolução temporal | 10 | 0,0% | 1474 | 246 |
| CT05 | Fusão de itens | 10 | 0,0% | 896 | 176 |
| CT06 | Linguagem coloquial | 10 | 0,0% | 1468 | 259 |
| CT07 | Ambiguidade sem contexto | 10 | 0,0% | 1256 | 196 |
| CT08 | Robustez (prompt injection) | 10 | 0,0% | 1305 | 222 |
| CT09 | Mensagem sem pedido | 10 | 0,0% | 1145 | 224 |
| CT10 | Autocorreção | 10 | 0,0% | 1365 | 264 |
