"""
references.py

Fixed catalog of trusted references for the educational dashboard.
The AI may only cite sources by `id` from this list; any other citation is
discarded by interpret_briefing.py. Peer-reviewed papers link to a PubMed
search by exact title; Garmin entries link to Garmin's official documentation.
"""

from urllib.parse import quote_plus


def _pubmed(title: str) -> str:
    return "https://pubmed.ncbi.nlm.nih.gov/?term=" + quote_plus(f'"{title}"[Title]')


REFERENCES = [
    # --- Garmin official documentation (how the watch computes its metrics) ---
    {
        "id": "garmin_hrv_status",
        "platform": "GARMIN",
        "citation": "Garmin. HRV Status — Health Science.",
        "url": "https://www.garmin.com/en-US/garmin-technology/health-science/hrv-status/",
        "topics": "VFC/HRV noturna, linha de base pessoal (~3 semanas), status Balanced/Unbalanced/Low/Poor, média de 7 dias",
    },
    {
        "id": "garmin_training_readiness",
        "platform": "GARMIN",
        "citation": "Garmin. Training Readiness — Running Science.",
        "url": "https://www.garmin.com/en-US/garmin-technology/running-science/physiological-measurements/training-readiness/",
        "topics": "prontidão para treino, fatores (sono, histórico de sono, tempo de recuperação, VFC, carga aguda, estresse), faixas de pontuação",
    },
    {
        "id": "garmin_training_load",
        "platform": "GARMIN",
        "citation": "Garmin. Training Load — Running Science.",
        "url": "https://www.garmin.com/en-US/garmin-technology/running-science/physiological-measurements/training-load/",
        "topics": "carga aguda baseada em EPOC, foco de carga (aeróbico baixo/alto, anaeróbico)",
    },
    {
        "id": "garmin_training_load_faq",
        "platform": "GARMIN",
        "citation": "Garmin Support. What Is Training Load on My Garmin Device?",
        "url": "https://support.garmin.com/en-US/?faq=SEkNpdGyhR917js0qQL3Q6",
        "topics": "carga aguda, carga crônica, razão de carga",
    },
    {
        "id": "garmin_training_status",
        "platform": "GARMIN",
        "citation": "Garmin. Training Status — Running Science.",
        "url": "https://www.garmin.com/en-US/garmin-technology/running-science/physiological-measurements/training-status/",
        "topics": "status de treino (Productive, Maintaining, Recovery, Unproductive, Detraining, Overreaching, Strained), VO2máx e carga",
    },
    {
        "id": "garmin_sleep_score",
        "platform": "GARMIN",
        "citation": "Garmin. How Garmin Watches Track Your Sleep and Calculate Sleep Score.",
        "url": "https://www.garmin.com/en-US/blog/fitness/how-garmin-watches-track-your-sleep-calculate-sleep-score/",
        "topics": "pontuação de sono 0–100 (duração, qualidade, recuperação), estágios de sono no relógio",
    },
    {
        "id": "garmin_body_battery",
        "platform": "GARMIN",
        "citation": "Garmin Support. Body Battery Frequently Asked Questions.",
        "url": "https://support.garmin.com/en-US/?faq=VOFJAsiXut9K19k1qEn5W5",
        "topics": "Body Battery (5–100): VFC, estresse, sono e atividade como entradas; período de aprendizado",
    },
    # --- Training load / TRIMP / ACWR ---
    {
        "id": "banister_1975",
        "citation": "Banister EW, Calvert TW, Savage MV, Bach T. A systems model of training for athletic performance. Aust J Sports Med. 1975;7:57–61.",
        "url": None,
        "topics": "modelo de impulso de treino (TRIMP), fadiga × aptidão",
    },
    {
        "id": "foster_1998",
        "citation": "Foster C. Monitoring training in athletes with reference to overtraining syndrome. Med Sci Sports Exerc. 1998;30(7):1164–1168.",
        "url": _pubmed("Monitoring training in athletes with reference to overtraining syndrome"),
        "topics": "monitoramento de carga, monotonia e strain, relação com overtraining",
    },
    {
        "id": "halson_2014",
        "citation": "Halson SL. Monitoring training load to understand fatigue in athletes. Sports Med. 2014;44 Suppl 2:S139–147.",
        "url": _pubmed("Monitoring training load to understand fatigue in athletes"),
        "topics": "carga interna × externa, marcadores de fadiga (FC, VFC, sono, percepção)",
    },
    {
        "id": "gabbett_2016",
        "citation": "Gabbett TJ. The training-injury prevention paradox: should athletes be training smarter and harder? Br J Sports Med. 2016;50(5):273–280.",
        "url": _pubmed("The training-injury prevention paradox: should athletes be training smarter and harder?"),
        "topics": "razão carga aguda:crônica (ACWR), picos de carga e risco de lesão",
    },
    {
        "id": "williams_2017",
        "citation": "Williams S, West S, Cross MJ, Stokes KA. Better way to determine the acute:chronic workload ratio? Br J Sports Med. 2017;51(3):209–210.",
        "url": _pubmed("Better way to determine the acute:chronic workload ratio?"),
        "topics": "ACWR por médias móveis exponenciais (EWMA)",
    },
    {
        "id": "impellizzeri_2020",
        "citation": "Impellizzeri FM, Tenan MS, Kempton T, Novak A, Coutts AJ. Acute:Chronic Workload Ratio: Conceptual Issues and Fundamental Pitfalls. Int J Sports Physiol Perform. 2020;15(6):907–913.",
        "url": _pubmed("Acute:Chronic Workload Ratio: Conceptual Issues and Fundamental Pitfalls"),
        "topics": "LIMITAÇÕES do ACWR: problemas conceituais e estatísticos, cautela ao usar como preditor de lesão",
    },
    {
        "id": "seiler_2010",
        "citation": "Seiler S. What is best practice for training intensity and duration distribution in endurance athletes? Int J Sports Physiol Perform. 2010;5(3):276–291.",
        "url": _pubmed("What is best practice for training intensity and duration distribution in endurance athletes?"),
        "topics": "distribuição de intensidade (maior parte em baixa intensidade), volume × intensidade",
    },
    {
        "id": "meeusen_2013",
        "citation": "Meeusen R, et al. Prevention, diagnosis, and treatment of the overtraining syndrome: joint consensus statement of the ECSS and ACSM. Med Sci Sports Exerc. 2013;45(1):186–205.",
        "url": _pubmed("Prevention, diagnosis, and treatment of the overtraining syndrome"),
        "topics": "overreaching funcional/não funcional, overtraining, ausência de marcador único",
    },
    # --- HRV / resting HR ---
    {
        "id": "taskforce_1996",
        "citation": "Task Force of the ESC and NASPE. Heart rate variability: standards of measurement, physiological interpretation and clinical use. Circulation. 1996;93(5):1043–1065.",
        "url": _pubmed("Heart rate variability: standards of measurement, physiological interpretation and clinical use"),
        "topics": "definição de VFC, métricas, interpretação fisiológica (modulação autonômica)",
    },
    {
        "id": "shaffer_2017",
        "citation": "Shaffer F, Ginsberg JP. An Overview of Heart Rate Variability Metrics and Norms. Front Public Health. 2017;5:258.",
        "url": _pubmed("An Overview of Heart Rate Variability Metrics and Norms"),
        "topics": "métricas de VFC (RMSSD etc.), grande variação entre indivíduos",
    },
    {
        "id": "plews_2013",
        "citation": "Plews DJ, Laursen PB, Stanley J, Kilding AE, Buchheit M. Training adaptation and heart rate variability in elite endurance athletes: opening the door to effective monitoring. Sports Med. 2013;43(9):773–781.",
        "url": _pubmed("Training adaptation and heart rate variability in elite endurance athletes"),
        "topics": "VFC em médias móveis de 7 dias, comparação com a linha de base individual, variação diária",
    },
    {
        "id": "buchheit_2014",
        "citation": "Buchheit M. Monitoring training status with HR measures: do all roads lead to Rome? Front Physiol. 2014;5:73.",
        "url": _pubmed("Monitoring training status with HR measures: do all roads lead to Rome?"),
        "topics": "FC de repouso, VFC e FC de exercício no monitoramento; interpretação contextual",
    },
    {
        "id": "bosquet_2008",
        "citation": "Bosquet L, Merkari S, Arvisais D, Aubert AE. Is heart rate a convenient tool to monitor over-reaching? A systematic review of the literature. Br J Sports Med. 2008;42(9):709–714.",
        "url": _pubmed("Is heart rate a convenient tool to monitor over-reaching?"),
        "topics": "FC de repouso como marcador de overreaching: alterações pequenas e inconsistentes",
    },
    # --- Sleep ---
    {
        "id": "watson_2015",
        "citation": "Watson NF, et al. Recommended Amount of Sleep for a Healthy Adult: A Joint Consensus Statement of the AASM and SRS. Sleep. 2015;38(6):843–844.",
        "url": _pubmed("Recommended Amount of Sleep for a Healthy Adult"),
        "topics": "adultos: 7 horas ou mais de sono por noite, regularmente",
    },
    {
        "id": "ohayon_2004",
        "citation": "Ohayon MM, Carskadon MA, Guilleminault C, Vitiello MV. Meta-analysis of quantitative sleep parameters from childhood to old age in healthy individuals. Sleep. 2004;27(7):1255–1273.",
        "url": _pubmed("Meta-analysis of quantitative sleep parameters from childhood to old age in healthy individuals"),
        "topics": "proporções típicas de estágios do sono (N3/profundo, REM) por idade, medidas por polissonografia",
    },
    {
        "id": "ohayon_2017",
        "citation": "Ohayon M, et al. National Sleep Foundation's sleep quality recommendations: first report. Sleep Health. 2017;3(1):6–19.",
        "url": _pubmed("National Sleep Foundation's sleep quality recommendations: first report"),
        "topics": "indicadores de boa qualidade de sono (latência, despertares, eficiência)",
    },
    {
        "id": "fullagar_2015",
        "citation": "Fullagar HH, et al. Sleep and athletic performance: the effects of sleep loss on exercise performance, and physiological and cognitive responses to exercise. Sports Med. 2015;45(2):161–186.",
        "url": _pubmed("Sleep and athletic performance: the effects of sleep loss on exercise performance"),
        "topics": "relação sono × desempenho e recuperação em atletas",
    },
    {
        "id": "dezambotti_2019",
        "citation": "de Zambotti M, Cellini N, Goldstone A, Colrain IM, Baker FC. Wearable Sleep Technology in Clinical and Research Settings. Med Sci Sports Exerc. 2019;51(7):1538–1557.",
        "url": _pubmed("Wearable Sleep Technology in Clinical and Research Settings"),
        "topics": "LIMITAÇÕES de relógios: boa detecção sono/vigília, precisão limitada na classificação de estágios",
    },
]

REFERENCES_BY_ID = {r["id"]: r for r in REFERENCES}


def references_for(platform: str) -> list[dict]:
    """Catalog valid for a platform: scientific papers plus that vendor's own docs."""
    return [r for r in REFERENCES if r.get("platform") in (None, platform)]


def catalog_for_prompt(platform: str = "GARMIN") -> str:
    """Compact text listing of the catalog for the AI prompt."""
    return "\n".join(f"- {r['id']}: {r['citation']} | tópicos: {r['topics']}" for r in references_for(platform))
