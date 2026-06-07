"""Normalize assistant text for display and TTS (no LaTeX / markdown math / Unicode symbols)."""

import re

# LaTeX / dollar math
_INLINE_MATH = re.compile(r"\$([^$]+)\$")
_BLOCK_MATH = re.compile(r"\$\$([^$]+)\$\$", re.DOTALL)
_BACKSLASH_CMD = re.compile(r"\\[a-zA-Z]+")
_LATEX_BRACES = re.compile(r"[{}]")
_SUBSCRIPT = re.compile(r"_\{([^}]*)\}|_(\w)")
_SUPERSCRIPT = re.compile(r"\^\{([^}]*)\}|\^(\w)")
_LEFT_RIGHT = re.compile(r"\\left|\\right")
_NEQ = re.compile(r"\\neq|≠")
_GEQ = re.compile(r"\\geq|≥")
_LEQ = re.compile(r"\\leq|≤")
_SUM = re.compile(r"\\sum")
_SIGMA = re.compile(r"\\sigma|σ")
_GAMMA = re.compile(r"\\bar\{\\gamma\}|\\gamma|γ")

# Markdown emphasis
_BOLD = re.compile(r"\*\*([^*]+)\*\*")
_ITALIC_STAR = re.compile(r"\*([^*\n]+)\*")
_ITALIC_UNDERSCORE = re.compile(r"(?<!\w)_([^_\n]+)_(?!\w)")
_CODE = re.compile(r"`([^`]+)`")

# Probability / expectation
_P_GIVEN = re.compile(
    r"\b([Pp])\s*\(\s*([^)|]+?)\s*\|\s*([^)]+?)\s*\)",
)
_E_BRACKET = re.compile(r"\bE\s*\[\s*([^\]]+)\s*\]")
_E_PAREN = re.compile(r"\bE\s*\(\s*([^)]+)\s*\)")

# Single-letter variable comparisons (after symbol normalization)
_VAR_APPROX = re.compile(
    r"\b([A-Za-z])\s*(?:≈|~|approximately equal to)\s*([A-Za-z])\b",
    re.I,
)
_VAR_LT = re.compile(r"\b([A-Za-z])\s*<\s*([A-Za-z])\b")
_VAR_GT = re.compile(r"\b([A-Za-z])\s*>\s*([A-Za-z])\b")
_VAR_LE = re.compile(
    r"\b([A-Za-z])\s*(?:<=|≤|at most)\s*([A-Za-z])\b",
    re.I,
)
_VAR_GE = re.compile(
    r"\b([A-Za-z])\s*(?:>=|≥|at least)\s*([A-Za-z])\b",
    re.I,
)

_MULTIPLE_SPACES = re.compile(r"\s+")

_GREEK_TO_WORD = (
    ("φ", "phi"),
    ("Φ", "phi"),
    ("θ", "theta"),
    ("Θ", "theta"),
    ("λ", "lambda"),
    ("Λ", "lambda"),
    ("μ", "mu"),
    ("σ", "sigma"),
    ("Σ", "sigma"),
    ("γ", "gamma"),
    ("Γ", "gamma"),
    ("π", "pi"),
    ("Π", "pi"),
    ("α", "alpha"),
    ("Α", "alpha"),
    ("β", "beta"),
    ("Β", "beta"),
)

_UNICODE_MATH_TO_WORDS = (
    ("≈", " is approximately equal to "),
    ("≤", " is at most "),
    ("≥", " is at least "),
    ("≠", " is not equal to "),
    ("∈", " in "),
)

_SUBSCRIPT_TRANSLATION = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_SUPERSCRIPT_TRANSLATION = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")


def _replace_math_block(match: re.Match[str]) -> str:
    inner = (match.group(1) or "").strip()
    if not inner:
        return ""
    return _plain_math_fragment(inner)


def _plain_math_fragment(text: str) -> str:
    t = text
    t = _SUM.sub("the sum of", t)
    t = _SIGMA.sub("sigma", t)
    t = _GAMMA.sub("gamma", t)
    t = _GEQ.sub(" is at least ", t)
    t = _LEQ.sub(" is at most ", t)
    t = _NEQ.sub(" is not equal to ", t)
    t = _LEFT_RIGHT.sub("", t)
    t = _BACKSLASH_CMD.sub("", t)
    t = _SUBSCRIPT.sub(lambda m: f" sub {m.group(1) or m.group(2)}", t)
    t = _SUPERSCRIPT.sub(lambda m: f" to the {m.group(1) or m.group(2)}", t)
    t = _LATEX_BRACES.sub(" ", t)
    t = t.replace("\\", " ")
    return t.strip()


def _strip_latex_dollars(text: str) -> str:
    out = text
    out = _BLOCK_MATH.sub(lambda m: _replace_math_block(m), out)
    out = _INLINE_MATH.sub(lambda m: _replace_math_block(m), out)
    out = out.replace("$", "")
    out = _BACKSLASH_CMD.sub("", out)
    out = _SUBSCRIPT.sub(lambda m: f" sub {m.group(1) or m.group(2)}", out)
    out = _SUPERSCRIPT.sub(lambda m: f" to the {m.group(1) or m.group(2)}", out)
    out = _LATEX_BRACES.sub(" ", out)
    return out.replace("\\", " ")


def _strip_markdown_emphasis(text: str) -> str:
    out = text
    out = _BOLD.sub(r"\1", out)
    out = _ITALIC_STAR.sub(r"\1", out)
    out = _ITALIC_UNDERSCORE.sub(r"\1", out)
    out = _CODE.sub(r"\1", out)
    return out.replace("`", "").replace("*", "")


def _replace_probability_notation(text: str) -> str:
    def _p_given(match: re.Match[str]) -> str:
        left = match.group(2).strip()
        right = match.group(3).strip()
        return f"the probability of {left} given {right}"

    out = _P_GIVEN.sub(_p_given, text)
    out = _E_BRACKET.sub(r"the expected value of \1", out)
    out = _E_PAREN.sub(r"the expected value of \1", out)
    return out


def _replace_unicode_math_symbols(text: str) -> str:
    out = text.translate(_SUBSCRIPT_TRANSLATION).translate(_SUPERSCRIPT_TRANSLATION)
    for src, dst in _GREEK_TO_WORD:
        out = out.replace(src, f" {dst} ")
    for src, dst in _UNICODE_MATH_TO_WORDS:
        out = out.replace(src, dst)
    # phi1 -> phi 1
    out = re.sub(
        r"\b(phi|theta|lambda|mu|sigma|gamma|pi|alpha|beta)(\d+)\b",
        r"\1 \2",
        out,
        flags=re.I,
    )
    return out


def _replace_variable_comparisons(text: str) -> str:
    out = _VAR_APPROX.sub(r"\1 is approximately equal to \2", text)
    out = _VAR_LT.sub(r"\1 is less than \2", out)
    out = _VAR_GT.sub(r"\1 is greater than \2", out)
    out = _VAR_LE.sub(r"\1 is at most \2", out)
    out = _VAR_GE.sub(r"\1 is at least \2", out)
    return out


def normalize_for_llm_context(text: str) -> str:
    """
    Light normalization for material injected into LLM system prompts.
    Does not expand full spoken phrases; reduces symbol copying by the model.
    """
    if not text:
        return ""
    out = _strip_latex_dollars(text)
    out = _strip_markdown_emphasis(out)
    out = _replace_unicode_math_symbols(out)
    out = _MULTIPLE_SPACES.sub(" ", out)
    return out.strip()


def sanitize_for_speech(text: str) -> str:
    """
    Strip LaTeX, markdown, and Unicode math so TTS reads natural spoken English.
    """
    if not text:
        return ""

    out = _strip_latex_dollars(text)
    out = _replace_probability_notation(out)
    out = _strip_markdown_emphasis(out)
    out = _replace_unicode_math_symbols(out)
    out = _replace_variable_comparisons(out)
    out = _MULTIPLE_SPACES.sub(" ", out)
    return out.strip()
