from app.core.agent.local_input import prepare_local_prompt


def test_replaces_labeled_google_key_with_opaque_candidate_id():
    raw = "Провайдер: Gemini\n🔑 Ключ\n`AIzaSyA1234567890abcdefghijklmnopqrstuvwxyz`\nМодель: gemini-3.5-flash"

    prepared = prepare_local_prompt(raw)

    assert len(prepared.candidates) == 1
    candidate = prepared.candidates[0]
    assert candidate.value == "AIzaSyA1234567890abcdefghijklmnopqrstuvwxyz"
    assert candidate.candidate_id == "secret_1"
    assert candidate.value not in prepared.text
    assert "[СЕКРЕТ secret_1]" in prepared.text
    assert "gemini-3.5-flash" in prepared.text


def test_extracts_explicit_key_labels_without_disclosing_values_in_safe_prompt():
    raw = "API Key: sk-test-key-abcdefghijklmnop\nBase URL: https://api.example/v1"

    prepared = prepare_local_prompt(raw)

    assert len(prepared.candidates) == 1
    assert prepared.candidates[0].value == "sk-test-key-abcdefghijklmnop"
    assert "sk-test-key-abcdefghijklmnop" not in prepared.text
    assert "https://api.example/v1" in prepared.text


def test_extracts_new_aq_token_format_but_does_not_mistake_model_ids_for_keys():
    raw = "Model: AQ/llama-3.1\nProvider token: AQ.AbCDef1234567890-0123456789abcdefgh"
    prepared = prepare_local_prompt(raw)

    assert len(prepared.candidates) == 1
    assert prepared.candidates[0].value.startswith("AQ.")
    assert "AQ.AbCDef1234567890-0123456789abcdefgh" not in prepared.text
    assert "AQ/llama-3.1" in prepared.text


def test_without_secret_candidate_keeps_input_and_returns_empty_candidates():
    raw = "Переименуй подключение Gemini в Основной"
    prepared = prepare_local_prompt(raw)
    assert prepared.text == raw
    assert prepared.candidates == ()
