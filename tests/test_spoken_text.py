from backend.app.services.spoken_text import normalize_for_llm_context, sanitize_for_speech


def test_strips_inline_latex_dollars():
    raw = (
        "It's convex because the constraints become linear—specifically, "
        "$ p_k g_{kk} \\geq \\bar{\\gamma}_k \\left( \\sum_{j\\neq k} p_j g_{kj} + \\sigma^2 \\right) $, "
        "which is affine in $p$."
    )
    clean = sanitize_for_speech(raw)
    assert "$" not in clean
    assert "dollar" not in clean.lower()
    assert "convex" in clean.lower()
    assert "affine" in clean.lower()


def test_strips_block_math():
    clean = sanitize_for_speech("See $$\\frac{a}{b}$$ here.")
    assert "$" not in clean
    assert "here" in clean


def test_plain_text_unchanged():
    text = "SINR is signal power divided by interference plus noise."
    assert sanitize_for_speech(text) == text


def test_empty_input():
    assert sanitize_for_speech("") == ""
    assert sanitize_for_speech("   ") == ""


def test_strips_markdown_asterisk_emphasis():
    raw = "On page 4, under *PCA*, it says variance *and* length matter."
    clean = sanitize_for_speech(raw)
    assert "*" not in clean
    assert "PCA" in clean
    assert "and" in clean


def test_phi_unicode_subscript():
    raw = "the first direction φ₁ maximizes variance"
    clean = sanitize_for_speech(raw)
    assert "φ" not in clean
    assert "₁" not in clean
    assert "phi" in clean.lower()
    assert "1" in clean


def test_overfitting_n_approx_p_user_example():
    raw = (
        "Great question — overfitting's a real pain point, especially when "
        "*n ≈ p* or *n < p*, as we saw on page 7 and 8."
    )
    clean = sanitize_for_speech(raw)
    assert "*" not in clean
    assert "≈" not in clean
    assert "approximately" in clean.lower()
    assert "less than" in clean.lower()
    assert "page 7" in clean


def test_conditional_probability_p_given():
    clean = sanitize_for_speech("We need P(Y|X) for Bayes rule.")
    assert "|" not in clean
    assert "given" in clean.lower()
    assert "probability" in clean.lower()


def test_lowercase_p_given():
    clean = sanitize_for_speech("Compare p(a|b) with the prior.")
    assert "given" in clean.lower()


def test_expected_value_notation():
    clean = sanitize_for_speech("Start with E[X] and E(Y).")
    assert "expected value" in clean.lower()


def test_greek_sigma_in_text():
    clean = sanitize_for_speech("Noise σ affects SINR.")
    assert "σ" not in clean
    assert "sigma" in clean.lower()


def test_normalize_for_llm_context_lighter():
    raw = "Section *PCA* with φ₁ and n≈p"
    norm = normalize_for_llm_context(raw)
    assert "*" not in norm
    assert "φ" not in norm
    assert "phi" in norm.lower()


def test_no_asterisk_in_pca_and_example():
    raw = (
        "On page 4, under *PCA*, it says the first direction φ₁ maximizes "
        "variance *and* has length 1."
    )
    clean = sanitize_for_speech(raw)
    assert "*" not in clean
    assert "phi" in clean.lower()
