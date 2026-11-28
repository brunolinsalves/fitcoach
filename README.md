# FitCoach: Garmin & Strava Daily Briefing

O **FitCoach** é um assistente pessoal de treinamento e fisiologia esportiva. Ele coleta dados diários de saúde, sono e prontidão do **Garmin Connect** e consolida com o histórico de atividades do **Strava** (incluindo treinos virtuais de plataformas como o MyWhoosh). 

Com base nessas informações, o sistema calcula métricas avançadas de carga de treino (**TRIMP** e **ACWR**), e gera um **dashboard educativo e interativo em HTML** com 28 dias de histórico. A IA (Claude Code ou Google Gemini) explica cada indicador (o que é → o que mede → como é interpretado → como se relaciona com os outros), sempre diferenciando **dado observado × interpretação baseada em referência × limitação do dado**.

---

## 🚀 Funcionalidades

- **Coleta Automatizada**: Integração com as APIs do Garmin Connect e Strava para buscar métricas diárias de sono, HRV, Training Readiness, peso, VO2 Max, previsões de prova e atividades recentes.
- **Cálculo Fisiológico Avançado**:
  - **TRIMP (Training Impulse)**: Medição da intensidade/volume do treino baseada em frequência cardíaca e potência (FTP/LTHR).
  - **ACWR (Acute:Chronic Workload Ratio)**: Razão entre a carga aguda (fadiga dos últimos 7 dias) e a carga crônica (aptidão dos últimos 28 dias) para prever o risco de lesões.
- **Deduplicação Inteligente**: Mescla atividades do Garmin e Strava de forma inteligente, evitando duplicar registros de treinos sincronizados em ambas as plataformas.
- **Interpretação por Inteligência Artificial**: Utiliza o modelo `gemini-4-hydrogen` (com fallback resiliente para `gemini-3.8-flash`, `gemini-3.5-flash` e `gemini-2.5-flash`) para analisar a saúde física, a tendência de carga e sugerir a melhor ação do dia (ex: treino intervalado, rodagem regenerativa ou descanso total).
- **Dashboard educativo**: gráficos de carga (TRIMP, cargas aguda/crônica, ACWR), sono e estágios, VFC com a faixa de base, FC de repouso, prontidão e Body Battery, volume e intensidade, e gráficos de dispersão com as correlações entre treino, sono e recuperação. Filtro de 7/14/28 dias, tabela de dados em cada gráfico e modo claro/escuro.
- **Referências controladas**: a IA só pode citar fontes do catálogo fixo em `references.py` (artigos científicos e documentação oficial da Garmin). Citações fora do catálogo são descartadas, e interpretações sem referência são removidas automaticamente.
- **Números determinísticos**: médias, variações e correlações são calculadas pelo código (`dashboard_data.py`), nunca pela IA.

---

## 🛠️ Arquitetura do Projeto

O fluxo de execução é orquestrado de forma sequencial pelo script `briefing.py`:

```mermaid
graph TD
    A[briefing.py] --> B[fetch_garmin.py]
    A --> C[fetch_strava.py]
    B --> D[calc_training_load.py]
    C --> D
    D --> E[interpret_briefing.py]
    E --> F[generate_dashboard.py]
    F --> G[dashboard.html & Browser]
```

1. **Camada de Coleta (Layer 1a & 1b)**: `fetch_garmin.py` busca o retrato do dia e o histórico diário dos últimos `HISTORY_DAYS` dias (sono, VFC, FC de repouso, prontidão, Body Battery e estresse, usando os endpoints de intervalo da Garmin); `fetch_strava.py` busca as atividades dos últimos 70 dias.
2. **Camada de Cálculo (Layer 1c)**: `calc_training_load.py` calcula o TRIMP, a relação ACWR combinada e a série diária de carga do período.
3. **Camada de Inteligência (Layer 2)**: `interpret_briefing.py` envia os dados e as estatísticas (de `dashboard_data.py`), junto com o catálogo de referências, ao Claude ou ao Gemini. Ele valida a resposta e gera o `briefing.json`. Sem IA disponível, o dashboard mostra só os dados observados.
4. **Camada de Visualização (Layer 3)**: `generate_dashboard.py` preenche o `dashboard_template.html` com os dados e os textos da IA e gera o `dashboard.html`, que é aberto automaticamente no navegador. Os gráficos usam Chart.js via CDN, então é preciso internet para vê-los. No e-mail, os gráficos não aparecem, porque os clientes de e-mail bloqueiam JavaScript.

---

## 📦 Instalação e Pré-requisitos

1. **Clone o repositório:**
   ```bash
   git clone https://github.com/brunolinsalves/fitcoach.git
   cd fitcoach
   ```

2. **Crie e ative um ambiente virtual (recomendado):**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate  # No Linux/macOS
   # ou
   .venv\Scripts\activate          # No Windows
   ```

3. **Instale as dependências:**
   ```bash
   pip install -r requirements.txt
   ```

---

## ⚙️ Configuração (.env)

Crie um arquivo `.env` na raiz do projeto (use o `.env.example` como base):

```bash
cp .env.example .env
```

Abra o `.env` e preencha as variáveis de configuração:

### 1. Credenciais Garmin
- `GARMIN_EMAIL`: Seu e-mail do Garmin Connect.
- `GARMIN_PASSWORD`: Sua senha do Garmin Connect.
- `GARMINTOKENS`: Diretório para salvar os tokens de sessão (`.garminconnect` por padrão) para evitar múltiplos logins e bloqueios de limite de taxa (rate limits).

### 2. Provedor de IA: Claude ou Gemini (Opcional)
- `AI_PROVIDER`: `claude` ou `gemini` (padrão: `gemini`).
  - `claude`: usa o Claude Code CLI (`claude -p`) com a sua assinatura Claude (Pro/Max), sem custo extra além da cota do plano. Requer o Claude Code instalado e logado (rode `claude` uma vez para fazer login). A variável `ANTHROPIC_API_KEY` é removida do ambiente da chamada para garantir que nunca haja cobrança pela API.
  - Se o Claude falhar, o sistema tenta o Gemini e, por último, as regras locais.
- `CLAUDE_MODEL`: modelo do Claude Code (`sonnet`, `opus` ou `haiku`; padrão: `sonnet`).
- `CLAUDE_BIN`: caminho do executável `claude` (opcional; útil no cron, onde o `PATH` é reduzido).
- `HISTORY_DAYS`: dias de histórico do dashboard (padrão: `28`).
- `GEMINI_API_KEY`: Sua chave de API da Google AI Studio. Se nenhum provedor de IA funcionar, o sistema usará um algoritmo heurístico determinístico local para gerar as recomendações diárias.

### 3. Integração com o Strava (Opcional)
Para buscar treinos externos (como MyWhoosh ou Zwift sincronizados no Strava):
- Crie um aplicativo na página de [Configurações de API do Strava](https://www.strava.com/settings/api).
- Configure a URL de callback para `http://localhost:5000/callback`.
- Copie e configure as chaves `STRAVA_CLIENT_ID` e `STRAVA_CLIENT_SECRET`.

### 4. Parâmetros Fisiológicos Individuais
Essenciais para o cálculo correto do TRIMP e zonas de intensidade:
- `MAX_HR`: Frequência cardíaca máxima (ex: `189`).
- `RESTING_HR`: Frequência cardíaca em repouso de referência (ex: `50`).
- `CYCLING_FTP`: FTP de ciclismo em Watts (ex: `178`).
- `RUNNING_LTHR`: Frequência cardíaca no Limiar de Lactato para corrida (ex: `168`).
- `SWIM_PACE`: Ritmo médio para 100m de natação (formato `M:SS`, ex: `2:00`).
- `RUNNING_ECONOMY_PENALTY`: Fator de penalidade para corrida (ex: `0.10`).

### 5. Envio por E-mail (Opcional)
Se desejar enviar o dashboard HTML por e-mail automaticamente a cada execução:
- `SEND_EMAIL`: Define se envia o e-mail (`true` ou `false`).
- `SMTP_SERVER`: Servidor SMTP de saída (pré-configurado para Gmail: `smtp.gmail.com`).
- `SMTP_PORT`: Porta SMTP (geralmente `587` com TLS ou `465` com SSL. Gmail usa `587`).
- `SMTP_USERNAME`: Usuário do e-mail de envio (ex: `seu-email@gmail.com`).
- `SMTP_PASSWORD`: Senha de autenticação.
  > [!IMPORTANT]
  > Se você utiliza o **Gmail**, não utilize sua senha padrão. Por questões de segurança e políticas do Google, você deve gerar uma **Senha de App** no link [Google App Passwords](https://myaccount.google.com/apppasswords) e preenchê-la aqui.
- `EMAIL_TO`: E-mail de destino (ex: `seu-email@gmail.com`).
- `EMAIL_FROM`: E-mail de origem (ex: `seu-email@gmail.com`).

---

## 🚀 Como Executar

O projeto possui um único orquestrador central. Para rodar o fluxo completo de sincronização e abrir o dashboard:

```bash
python briefing.py
```

### Argumentos Úteis
- **Usar cache local** (evita chamadas às APIs do Garmin e Strava se você já rodou hoje):
  ```bash
  python briefing.py --cached
  ```
- **Ignorar dados do Strava** (usa apenas os dados diretos do Garmin):
  ```bash
  python briefing.py --no-strava
  ```
- **Coletar uma data específica** (formato YYYY-MM-DD):
  ```bash
  python briefing.py --date 2026-06-17
  ```
- **Definir arquivo de saída personalizado**:
  ```bash
  python briefing.py --output meu_treino.json
  ```

---

## 🔐 Autenticação e Segurança

- **Garmin Connect**: No primeiro acesso, se a sua conta exigir Autenticação de Dois Fatores (MFA), o terminal solicitará o código enviado ao seu e-mail/SMS. As sessões subsequentes usarão tokens criptografados salvos localmente na pasta `.garminconnect`.
- **Strava**: O primeiro login abrirá uma janela no seu navegador solicitando autorização de acesso de leitura para o aplicativo. Um servidor web temporário rodará na porta `5000` para receber o token de acesso de volta, salvando-o localmente em `strava_tokens.json`.
