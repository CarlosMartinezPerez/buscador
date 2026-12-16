import datetime
import time
import json
from typing import List, Optional
from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from config import Config


class EditalEvaluation(BaseModel):
    is_valid: bool = Field(
        description="True SOMENTE se for capacitação/residência/bolsa em TI, oferecer bolsa financeira E estiver vigente/aberto na data atual."
    )
    is_expired: bool = Field(
        description="True se o edital for de anos anteriores (ex: 2024, 2025) ou se a data limite de inscrição já tiver passado em relação à data atual."
    )
    institution: str = Field(
        description="Sigla ou nome curto da instituição promotora principal em minúsculas (ex: 'usp', 'cepedi', 'ifba', 'ita', 'irede', 'samsung')."
    )
    program_name: str = Field(
        description="Nome canônico curto do programa (ex: 'embarcatech', 'bolsa-futuro-digital', 'ai-labs', 'residencia-tic-29')."
    )
    edital_code: str = Field(
        description="Número do edital se houver (ex: '03-2024', '28-2026', '01-2026') ou 'sem-numero'."
    )
    edital_year: int = Field(
        description="Ano principal de referência do edital (ex: 2026). Use 0 se não for possível identificar."
    )
    title: str = Field(description="Título claro e objetivo do edital ou programa.")
    topics: List[str] = Field(
        description="Principais tecnologias ou tópicos abordados (ex: IA, IoT, Embarcados, Web, ML)."
    )
    has_scholarship: bool = Field(
        description="True se especifica a existência de bolsa de estudo, estipêndio ou auxílio financeiro."
    )
    stipend_info: str = Field(
        description="Valor ou resumo da bolsa/remuneração (ex: 'R$ 2.500/mês' ou 'Bolsa integral mencionada')."
    )
    deadline: str = Field(
        description="Data limite de inscrição legível (ex: '30/12/2026' ou 'Não especificado')."
    )
    deadline_iso: Optional[str] = Field(
        default=None,
        description="Data limite de inscrição no formato YYYY-MM-DD se identificada no texto, ou null se não houver data exata.",
    )
    summary: str = Field(
        description="Resumo de 2 a 3 frases destacando o objetivo do programa, público-alvo e como se inscrever."
    )


def _is_date_expired(evaluation: EditalEvaluation, today: datetime.date) -> bool:
    """Validação determinística complementar para barrar editais antigos."""
    if evaluation.is_expired:
        return True

    # Rejeita editais cujo ano de referência é anterior ao ano atual
    if evaluation.edital_year and evaluation.edital_year < today.year:
        return True

    # Verifica deadline_iso (YYYY-MM-DD)
    if evaluation.deadline_iso:
        try:
            deadline_date = datetime.date.fromisoformat(evaluation.deadline_iso.strip())
            if deadline_date < today:
                return True
        except ValueError:
            pass

    return False


def analyze_candidate_with_gemini(
    title: str, url: str, snippet: str, full_content: str = ""
) -> Optional[EditalEvaluation]:
    """Uses Gemini API to analyze candidate web page content and filter valid IT scholarship calls."""
    if not Config.GEMINI_API_KEY:
        print("[FilterAI] Erro: GEMINI_API_KEY não foi configurada.")
        return None

    client = genai.Client(api_key=Config.GEMINI_API_KEY)
    today = datetime.date.today()
    today_str = today.strftime("%d/%m/%Y")

    text_to_analyze = (
        f"DATA ATUAL DE REFERÊNCIA: {today_str} (Ano vigente: {today.year})\n"
        f"Título da página: {title}\n"
        f"URL: {url}\n"
        f"Resumo/Snippet: {snippet}\n\n"
        f"Conteúdo extraído da página:\n{full_content if full_content else snippet}"
    )

    prompt = f"""Você é um especialista rigoroso em analisar editais de TI, programas de capacitação tecnológica, residências de software e bolsas de estudo no Brasil.
A data de hoje é {today_str}.

Analise a página fornecida e aplique TODOS os critérios abaixo:
1. ÁREA: É um edital, programa de formação, residência tecnológica ou curso de capacitação em Tecnologia da Informação (IA, Machine Learning, IoT, Sistemas Embarcados, Desenvolvimento Web, Ciência de Dados, Engenharia de Software, Saúde Digital, etc.)?
2. BOLSA: Oferece explicitamente bolsa de estudo, estipêndio mensal, auxílio financeiro ou remuneração para o participante?
3. VIGÊNCIA TEMPORAL (CRÍTICO): O edital deve ser vigente para {today.year} ou {today.year + 1}.
   - Se o edital for de 2024, 2025 ou anterior, marque `is_expired = true` e `is_valid = false`.
   - Se a data final de inscrição já passou em relação a {today_str}, marque `is_expired = true` e `is_valid = false`.
4. IDENTIFICAÇÃO CANÔNICA: Extraia a instituição promotora, o nome canônico do programa e o número do edital para evitar duplicatas entre notícias diferentes sobre o mesmo edital.

Retorne estritamente um JSON de acordo com o esquema."""

    models_to_try = [
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
        "gemini-3.6-flash",
    ]

    for model_name in models_to_try:
        for attempt in range(1, 3):  # até 2 tentativas por modelo
            try:
                print(
                    f"    -> Chamando {model_name} (tentativa {attempt}/2)...",
                    flush=True,
                )
                response = client.models.generate_content(
                    model=model_name,
                    contents=[prompt, text_to_analyze],
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=EditalEvaluation,
                        temperature=0.1,
                    ),
                )
                if response.text:
                    data = json.loads(response.text)
                    evaluation = EditalEvaluation(**data)
                    if _is_date_expired(evaluation, today):
                        evaluation.is_expired = True
                        evaluation.is_valid = False
                    return evaluation
                break
            except Exception as e:
                err_str = str(e)
                print(
                    f"\nModelo {model_name} falhou (tentativa {attempt}/2): "
                    f"{type(e).__name__} - {e}",
                    flush=True,
                )
                if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                    print("    -> Limite por minuto (RPM) atingido. Aguardando 16s...", flush=True)
                    time.sleep(16)
                    continue
                if "503" in err_str or "UNAVAILABLE" in err_str:
                    time.sleep(2 * attempt)
                    continue
                break

    print(
        f"[FilterAI] Falha ao analisar URL {url} com todos os modelos do Gemini.",
        flush=True,
    )
    return None