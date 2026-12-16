import argparse
import time

import database
from filter_ai import analyze_candidate_with_gemini
from notifier import send_notification_email
from searcher import fetch_page_content, search_web_candidates


def main():
    parser = argparse.ArgumentParser(
        description="Buscador de Editais de Capacitação em TI com Bolsa"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Executa a busca e análise com IA sem enviar e-mail real nem salvar no banco",
    )
    parser.add_argument(
        "--test-search",
        action="store_true",
        help="Testa apenas a coleta de links via web search",
    )
    parser.add_argument(
        "--test-email",
        action="store_true",
        help="Envia um e-mail de teste com dados fictícios",
    )
    args = parser.parse_args()

    database.init_db()

    if args.test_email:
        print("[Main] Testando envio de e-mail...")
        test_data = [
            {
                "title": "Edital de Teste - Residência em IA & Sistemas Embarcados",
                "stipend_info": "R$ 2.500/mês",
                "deadline": "30/12/2026",
                "topics": ["IA", "Sistemas Embarcados", "IoT"],
                "summary": (
                    "Este é um e-mail de teste para verificar "
                    "as configurações do servidor SMTP."
                ),
                "url": "https://github.com/CarlosMartinezPerez/buscador",
            }
        ]
        send_notification_email(test_data, dry_run=args.dry_run)
        return

    print("🔍 [1/4] Pesquisando candidatos a editais na web...")
    candidates = search_web_candidates()
    print(f"➜ Encontradas {len(candidates)} páginas candidatas.")

    if args.test_search:
        print("\n--- Resultados Brutos da Busca ---")
        for idx, item in enumerate(candidates, 1):
            print(f"{idx}. {item['title']} - {item['url']}")
        return

    unseen_candidates = [
        candidate
        for candidate in candidates
        if not database.is_url_seen(candidate["url"])
    ]
    print(
        f"➜ {len(unseen_candidates)} candidata(s) com URL inédita "
        "(não processadas anteriormente)."
    )

    if not unseen_candidates:
        print("✅ Nenhuma novidade hoje. Finalizando.")
        return

    print("\n🤖 [2/4] Analisando conteúdo com Gemini AI...")
    valid_editais = []
    seen_keys_in_batch = set()

    for idx, candidate in enumerate(unseen_candidates, 1):
        url = candidate["url"]
        title = candidate["title"]
        snippet = candidate["snippet"]

        print(f" [{idx}/{len(unseen_candidates)}] Analisando: {title[:50]}...")

        full_content = fetch_page_content(url, fallback_text=snippet)
        evaluation = analyze_candidate_with_gemini(
            title,
            url,
            snippet,
            full_content,
        )

        print("=" * 80)
        print(f"URL: {url}")

        if evaluation is None:
            print("❌ Rejeitado: falha na resposta do Gemini.")
            print("=" * 80)
            time.sleep(5)
            continue

        canonical_key = database.normalize_canonical_key(
            institution=evaluation.institution,
            program_name=evaluation.program_name,
            edital_code=evaluation.edital_code,
            year=str(evaluation.edital_year),
        )

        print(f"is_valid........: {evaluation.is_valid}")
        print(f"is_expired......: {evaluation.is_expired}")
        print(f"has_scholarship.: {evaluation.has_scholarship}")
        print(f"canonical_key...: {canonical_key}")
        print(f"title...........: {evaluation.title}")
        print(f"deadline........: {evaluation.deadline} ({evaluation.deadline_iso})")

        approved = (
            evaluation.is_valid
            and evaluation.has_scholarship
            and not evaluation.is_expired
        )

        if not approved:
            reason = "EXPIRADO" if evaluation.is_expired else "FORA DOS CRITÉRIOS"
            print(f"❌ Rejeitado ({reason}).")
            if not args.dry_run:
                database.save_edital(
                    url=url,
                    canonical_key=canonical_key,
                    title=evaluation.title or title,
                    topics=", ".join(evaluation.topics),
                    stipend=evaluation.stipend_info,
                    deadline=evaluation.deadline,
                    summary=evaluation.summary,
                    status="REJECTED",
                )
            print("=" * 80)
            time.sleep(5)
            continue

        # Verifica duplicata semântica (no histórico do SQLite ou no lote atual)
        if canonical_key in seen_keys_in_batch or database.is_edital_seen(canonical_key):
            print(f"🔁 Ignorado (Duplicata canônica já registrada: {canonical_key})")
            if not args.dry_run:
                database.save_edital(
                    url=url,
                    canonical_key=canonical_key,
                    title=evaluation.title or title,
                    topics=", ".join(evaluation.topics),
                    stipend=evaluation.stipend_info,
                    deadline=evaluation.deadline,
                    summary=evaluation.summary,
                    status="DUPLICATE",
                )
            print("=" * 80)
            time.sleep(5)
            continue

        print(f"✨ APROVADO! Bolsa: {evaluation.stipend_info}")
        seen_keys_in_batch.add(canonical_key)

        edital_dict = {
            "url": url,
            "title": evaluation.title or title,
            "topics": evaluation.topics,
            "has_scholarship": evaluation.has_scholarship,
            "stipend_info": evaluation.stipend_info,
            "deadline": evaluation.deadline,
            "summary": evaluation.summary,
        }
        valid_editais.append(edital_dict)

        if not args.dry_run:
            database.save_edital(
                url=url,
                canonical_key=canonical_key,
                title=evaluation.title or title,
                topics=", ".join(evaluation.topics),
                stipend=evaluation.stipend_info,
                deadline=evaluation.deadline,
                summary=evaluation.summary,
                status="APPROVED",
            )

        print("=" * 80)
        time.sleep(5)

    print(
        f"\n📧 [3/4] Preparando notificação para "
        f"{len(valid_editais)} edital(is) realmente inédito(s)..."
    )

    if valid_editais:
        send_notification_email(valid_editais, dry_run=args.dry_run)
    else:
        print("ℹ️ Nenhum edital novo atendeu aos critérios hoje.")

    print("\n🎉 [4/4] Processo concluído com sucesso!")


if __name__ == "__main__":
    main()