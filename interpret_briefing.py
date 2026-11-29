#!/usr/bin/env python3
"""
interpret_briefing.py

Interpretation layer for wearable health data (Garmin or Zepp).
Uses Claude Code (claude -p) or the Google Gemini API to analyze the numerical data and generate a personalized training recommendation.
"""

import os
import sys
import json
from dotenv import load_dotenv

from platform_config import platform_of

# Import the Google GenAI SDK
try:
    from google import genai
    from google.genai import errors
except ImportError:
    print("Error: google-genai library not installed. Run 'pip install -r requirements.txt'", file=sys.stderr)
    sys.exit(1)

# Load environment variables
load_dotenv()


INDICATOR_IDS = ["carga", "sono", "vfc", "fc_repouso", "prontidao", "volume_intensidade"]

OUTPUT_SCHEMA = """{
  "resumo": "2 a 4 frases com os dados observados mais relevantes do período (somente fatos dos dados).",
  "indicadores": {
    "<id>": {
      "o_que_e": "explicação simples do conceito",
      "o_que_mede": "o que o indicador mede e como o relógio/sistema obtém o valor",
      "como_interpretar": "como o indicador é interpretado segundo as referências",
      "relacoes": "como se relaciona com os outros indicadores",
      "refs": ["ids do catálogo que sustentam os 4 textos acima"],
      "observado": ["frases curtas com DADOS OBSERVADOS, citando números exatos do JSON"],
      "interpretacao": [{"texto": "interpretação dos dados à luz de uma referência", "refs": ["id"]}],
      "limitacoes": ["limitações do dado ou da métrica"]
    }
  },
  "relacoes": [
    {"titulo": "...", "observado": "...", "interpretacao": "...", "refs": ["id"], "limitacao": "..."}
  ],
  "padroes": [
    {"titulo": "...", "observado": "...", "interpretacao": "...", "refs": ["id"], "limitacao": "..."}
  ]
}"""


def _snapshot(data):
    """Today's device snapshot, without bulky/duplicated fields."""
    m = json.loads(json.dumps(data.get("metrics") or {}))
    ts = m.get("trainingStatus") or {}
    ts.pop("recentActivities", None)
    (m.get("bodyBattery") or {}).pop("events", None)
    m.pop("plannedWorkouts", None)
    return m


def get_briefing_prompt(data):
    from dashboard_data import build_context
    from platform_config import labels_for, platform_of
    from references import catalog_for_prompt

    platform = platform_of(data)
    lb = labels_for(platform)
    ctx = build_context(data)
    payload = {
        "perfil": {
            "sexo": (data.get("metadata") or {}).get("gender"),
            "data_nascimento": (data.get("metadata") or {}).get("birthDate"),
            "parametros_carga": (data.get("metrics") or {}).get("trainingStatus", {}).get("loadCalculationParams"),
        },
        "periodo": ctx["periodo"],
        "metricas_sem_dados_no_periodo": ctx["missing"],
        "estatisticas_observadas": ctx["stats"],
        "relacoes_observadas_correlacao_pearson": ctx["relations"],
        "volume_por_semana": ctx["weekly"],
        "atividades_periodo": ctx["activities"],
        "serie_diaria": ctx["rows"],
        "plataforma": lb["name"],
        "retrato_do_dia_dispositivo": _snapshot(data),
    }

    return f"""Analise meus dados de treino, sono e recuperação abaixo e produza o CONTEÚDO EDUCATIVO de um dashboard visual e interativo. Os gráficos já são gerados pelo sistema a partir dos mesmos dados; você escreve apenas os textos.

Quero usar a IA para entender melhor meus próprios dados e aprender a interpretar os indicadores do meu {lb['device']} (dados do {lb['source']}, com atividades do Strava quando houver).

O dashboard mostra:
* carga de treinamento e evolução ao longo do tempo;
* sono e sua tendência;
* HRV/VFC e frequência cardíaca de repouso;
* recuperação/readiness;
* volume e intensidade dos treinos;
* relação entre treino, sono e recuperação;
* principais padrões, mudanças e tendências encontradas nos dados.

Para cada indicador, explique de forma simples:
o que é → o que mede → como é interpretado → como se relaciona com os outros indicadores.

REGRAS FUNDAMENTAIS
1. Baseie cada explicação e interpretação em referências confiáveis, usando SOMENTE os ids do CATÁLOGO DE REFERÊNCIAS abaixo. Não cite nenhuma outra fonte. Se nenhuma referência do catálogo sustentar uma afirmação, não a apresente como fato: coloque-a em "limitacoes" ou omita.
2. Não invente dados, métricas, tendências ou conclusões. Use apenas números presentes nos DADOS (prefira "estatisticas_observadas" e "relacoes_observadas_correlacao_pearson", já calculadas pelo sistema; não recalcule).
3. Diferencie claramente: dado observado ("observado") × interpretação baseada em referência ("interpretacao", sempre com refs) × limitação do dado ("limitacoes"/"limitacao").
4. Correlações: informe r e n; com n pequeno (< 20) ou |r| < 0,3, diga que a relação é fraca ou incerta. Correlação não indica causa.
5. Métricas listadas em "metricas_sem_dados_no_periodo" devem aparecer como limitação, nunca com valores.
6. Priorize educação e compreensão. Linguagem simples, em português do Brasil. Sem recomendações médicas.
7. Os ids de indicadores são exatamente: {", ".join(INDICATOR_IDS)}.
   - carga: TRIMP diário, carga aguda (EWMA 7d), carga crônica (EWMA 28d), ACWR; {lb['promptCarga']}.
   - sono: duração, estágios, pontuação de sono.
   - vfc: {lb['promptVfc']}.
   - fc_repouso: frequência cardíaca de repouso.
   - prontidao: {lb['promptProntidao']}.
   - volume_intensidade: sessões, minutos, km, TRIMP por semana, intensidade (%FCmáx média, TRIMP/min, efeito de treino) e foco de carga (loadBalance).
8. "relacoes": 2 a 4 itens sobre treino × sono × recuperação, baseados nas correlações observadas.
   "padroes": 2 a 5 itens com mudanças/tendências (ex.: média dos últimos 7 dias vs dias anteriores).

FORMATO DE SAÍDA
Responda APENAS com um objeto JSON válido (sem markdown, sem ```), exatamente neste esquema:
{OUTPUT_SCHEMA}

CATÁLOGO DE REFERÊNCIAS (id: citação | tópicos)
{catalog_for_prompt(platform)}

DADOS (JSON)
{json.dumps(payload, ensure_ascii=False, default=str)}
"""


def _extract_json(text):
    """Parse the model's JSON answer, tolerating code fences or surrounding text."""
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in response")
    return json.loads(text[start:end + 1])


def validate_briefing(raw, platform="GARMIN"):
    """Keep only citations from the platform's catalog. Interpretations with no
    valid reference are removed (they cannot be presented as fact)."""
    from references import references_for

    REFERENCES_BY_ID = {r["id"]: r for r in references_for(platform)}

    report = {"refs_descartadas": [], "interpretacoes_removidas": 0}

    def clean_refs(refs):
        out = []
        for r in refs or []:
            if r in REFERENCES_BY_ID:
                if r not in out:
                    out.append(r)
            else:
                report["refs_descartadas"].append(str(r))
        return out

    def as_list(v):
        return [str(x) for x in v] if isinstance(v, list) else ([str(v)] if v else [])

    out = {"resumo": str(raw.get("resumo") or ""), "indicadores": {}, "relacoes": [], "padroes": []}
    for iid in INDICATOR_IDS:
        ind = (raw.get("indicadores") or {}).get(iid) or {}
        interps = []
        for it in ind.get("interpretacao") or []:
            if isinstance(it, str):
                it = {"texto": it, "refs": []}
            refs = clean_refs(it.get("refs"))
            if refs:
                interps.append({"texto": str(it.get("texto") or ""), "refs": refs})
            else:
                report["interpretacoes_removidas"] += 1
        out["indicadores"][iid] = {
            "o_que_e": str(ind.get("o_que_e") or ""),
            "o_que_mede": str(ind.get("o_que_mede") or ""),
            "como_interpretar": str(ind.get("como_interpretar") or ""),
            "relacoes": str(ind.get("relacoes") or ""),
            "refs": clean_refs(ind.get("refs")),
            "observado": as_list(ind.get("observado")),
            "interpretacao": interps,
            "limitacoes": as_list(ind.get("limitacoes")),
        }
    for section in ("relacoes", "padroes"):
        for it in raw.get(section) or []:
            if not isinstance(it, dict):
                continue
            refs = clean_refs(it.get("refs"))
            interp = str(it.get("interpretacao") or "")
            if interp and not refs:
                report["interpretacoes_removidas"] += 1
                interp = ""
            out[section].append({
                "titulo": str(it.get("titulo") or ""),
                "observado": str(it.get("observado") or ""),
                "interpretacao": interp,
                "refs": refs,
                "limitacao": str(it.get("limitacao") or ""),
            })
    report["refs_descartadas"] = sorted(set(report["refs_descartadas"]))
    out["validacao"] = report
    return out


def generate_local_fallback(data):
    """No AI available: the dashboard still shows every chart and observed
    number; the educational texts are left empty with a notice."""
    return json.dumps({
        "resumo": "",
        "indicadores": {},
        "relacoes": [],
        "padroes": [],
        "aviso": "A IA não estava disponível nesta execução. Os gráficos e números abaixo são os dados observados; as explicações e interpretações não foram geradas.",
    }, ensure_ascii=False)


CLAUDE_SYSTEM_PROMPT = (
    "Você é um educador em fisiologia do exercício e ciência do sono. "
    "Você só afirma o que os dados mostram ou o que as referências fornecidas sustentam. "
    "Responda apenas com o objeto JSON pedido, sem texto antes ou depois."
)


def generate_with_claude(prompt):
    """Generate the briefing via the Claude Code CLI (`claude -p`), using the
    logged-in Claude subscription. Returns the text, or None on failure."""
    import shutil
    import subprocess

    model = os.getenv("CLAUDE_MODEL", "sonnet").strip() or "sonnet"
    claude_bin = (
        os.getenv("CLAUDE_BIN")
        or shutil.which("claude")
        or os.path.expanduser("~/.local/bin/claude")
    )
    if not os.path.exists(claude_bin):
        print(f"Error: Claude Code CLI not found ('{claude_bin}'). Set CLAUDE_BIN in .env.", file=sys.stderr)
        return None

    # Drop ANTHROPIC_API_KEY so the call always uses the subscription login
    # instead of being billed to the pay-as-you-go API.
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}

    cmd = [
        claude_bin, "-p",
        "--model", model,
        "--tools", "",
        "--no-session-persistence",
        "--system-prompt", CLAUDE_SYSTEM_PROMPT,
        "--output-format", "json",
    ]

    print(f"Trying Claude Code (model: {model})...", file=sys.stderr)
    try:
        result = subprocess.run(
            cmd, input=prompt, capture_output=True, text=True, env=env, timeout=300
        )
    except subprocess.TimeoutExpired:
        print("Error: Claude Code timed out after 300s.", file=sys.stderr)
        return None

    try:
        out = json.loads(result.stdout)
    except json.JSONDecodeError:
        err = (result.stderr or result.stdout).strip()[:500]
        print(f"Error: Claude Code returned invalid output (exit {result.returncode}): {err}", file=sys.stderr)
        return None

    text = (out.get("result") or "").strip()
    if result.returncode != 0 or out.get("is_error") or not text:
        print(f"Error from Claude Code (exit {result.returncode}): {text[:500]}", file=sys.stderr)
        return None

    used_models = ", ".join(out.get("modelUsage") or {}) or model
    print(f"Successfully generated briefing using Claude Code ({used_models})!", file=sys.stderr)
    return text


def main():
    from pathlib import Path
    project_dir = Path(__file__).parent.resolve()

    if len(sys.argv) < 2:
        from platform_config import get_platform
        input_file = "zepp_report.json" if get_platform() == "ZEPP" else "garmin_data.json"
    else:
        input_file = sys.argv[1]

    if not os.path.isabs(input_file):
        input_file = os.path.abspath(project_dir / input_file)

    if not os.path.exists(input_file):
        print(f"Error: Input file '{input_file}' not found.", file=sys.stderr)
        sys.exit(1)

    try:
        with open(input_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"Error reading JSON data: {e}", file=sys.stderr)
        sys.exit(1)

    api_key = os.getenv("GEMINI_API_KEY")
    provider = os.getenv("AI_PROVIDER", "gemini").strip().lower()
    final_text = ""

    if provider == "claude":
        final_text = generate_with_claude(get_briefing_prompt(data)) or ""
        if final_text:
            try:
                _extract_json(final_text)
            except (ValueError, json.JSONDecodeError):
                print("Claude Code returned invalid JSON.", file=sys.stderr)
                final_text = ""
        if not final_text:
            print("Claude Code failed. Falling back to Gemini...", file=sys.stderr)
    elif provider != "gemini":
        print(f"Warning: unknown AI_PROVIDER '{provider}'. Using Gemini...", file=sys.stderr)

    if final_text:
        pass
    elif not api_key:
        print("Warning: GEMINI_API_KEY environment variable not set. Using local deterministic fallback rules...", file=sys.stderr)
        final_text = generate_local_fallback(data)
    else:
        # Call Gemini API using google-genai
        import time
        import random
        
        models_to_try = ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash", "gemini-2.5-flash"]
        success = False
        
        try:
            client = genai.Client(api_key=api_key)
        except Exception as e:
            print(f"Error initializing Gemini client: {e}. Falling back to deterministic analysis...", file=sys.stderr)
            final_text = generate_local_fallback(data)
            client = None
            
        if client:
            prompt = get_briefing_prompt(data)
            
            for model_name in models_to_try:
                if success:
                    break
                    
                print(f"Trying model: {model_name}...", file=sys.stderr)
                start_time = time.time()
                attempt = 0
                max_attempts = 3
                base_delay = 5.0
                factor = 2.0
                max_delay = 120.0
                max_total_time = 900.0  # 15 minutes limit per model
                
                while attempt < max_attempts:
                    attempt += 1
                    
                    # Check overall time budget for this model
                    elapsed = time.time() - start_time
                    if elapsed >= max_total_time:
                        print(f"Time limit of 15 minutes exceeded for model {model_name} ({elapsed:.1f}s elapsed).", file=sys.stderr)
                        break
                    
                    try:
                        response = client.models.generate_content(
                            model=model_name,
                            contents=prompt,
                        )
                        final_text = response.text
                        success = True
                        break
                    except errors.APIError as err:
                        # Do not retry on client configuration/permission errors
                        if err.code in (400, 401, 403, 404):
                            print(f"Gemini API Client Error (non-retryable) on model {model_name}: {err}.", file=sys.stderr)
                            break
                        
                        print(f"[Attempt {attempt}/{max_attempts}] Gemini API Error on model {model_name}: {err}.", file=sys.stderr)
                    except KeyboardInterrupt:
                        print("\nOperation cancelled by user.", file=sys.stderr)
                        sys.exit(1)
                    except Exception as err:
                        print(f"[Attempt {attempt}/{max_attempts}] Unexpected error on model {model_name}: {err}.", file=sys.stderr)
                    
                    if attempt < max_attempts:
                        # Calculate delay with exponential backoff + jitter
                        delay = min(base_delay * (factor ** (attempt - 1)), max_delay)
                        jitter = random.uniform(0.1, 1.0)
                        total_delay = delay + jitter
                        
                        remaining_time = max_total_time - (time.time() - start_time)
                        if remaining_time <= 0:
                            print(f"Time limit of 15 minutes reached for model {model_name} during backoff.", file=sys.stderr)
                            break
                        
                        sleep_time = min(total_delay, remaining_time)
                        print(f"Retrying model {model_name} in {sleep_time:.2f} seconds...", file=sys.stderr)
                        time.sleep(sleep_time)
                
                if success:
                    print(f"Successfully generated briefing using model {model_name}!", file=sys.stderr)
                    break
                else:
                    print(f"Model {model_name} failed all attempts or timed out.", file=sys.stderr)
            
            if not success:
                print("All models and retry attempts failed. Falling back to deterministic analysis...", file=sys.stderr)
                final_text = generate_local_fallback(data)
            
    # Parse + validate the AI answer (only catalog references survive)
    try:
        raw = _extract_json(final_text)
        briefing = raw if "aviso" in raw else validate_briefing(raw, platform_of(data))
    except (ValueError, json.JSONDecodeError) as e:
        print(f"Error: AI response is not valid JSON ({e}). Using local fallback...", file=sys.stderr)
        briefing = json.loads(generate_local_fallback(data))

    v = briefing.get("validacao") or {}
    if v.get("refs_descartadas") or v.get("interpretacoes_removidas"):
        print(f"Validation: discarded refs {v.get('refs_descartadas')}, "
              f"removed {v.get('interpretacoes_removidas')} unreferenced interpretation(s).", file=sys.stderr)

    briefing_out = project_dir / "briefing.json"
    with open(briefing_out, "w", encoding="utf-8") as f:
        json.dump(briefing, f, indent=2, ensure_ascii=False)
    print(f"Briefing saved to {briefing_out}")

if __name__ == "__main__":
    main()
